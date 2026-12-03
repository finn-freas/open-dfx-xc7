set CONFIG_PART      xc7a35tcsg324-1
set CONFIG_SRCROOT   [lindex $argv 0]
set CONFIG_OUTROOT   [lindex $argv 1]
set CONFIG_NAMES     [lrange $argv 2 end]
set CONFIG_STYLES    {abs rel}
set CONFIG_ROUTE_DUMP [expr {[info exists ::env(RTE_ROUTE_DUMP)] && $::env(RTE_ROUTE_DUMP) eq "1"}]

proc step {fh name script} {
    set ::cur_step $name
    set t0 [clock milliseconds]
    uplevel 1 $script
    puts $fh [format "%s %.2f" $name [expr {([clock milliseconds] - $t0) / 1000.0}]]
    flush $fh
}

proc node_of {tw} {
    if {[info exists ::nodecache($tw)]} { return $::nodecache($tw) }
    set n [get_nodes -quiet -of_objects [get_wires -quiet $tw]]
    set ::nodecache($tw) $n
    return $n
}

proc nname {n style} {
    if {$style eq "abs"} { return $n }
    return [lindex [split $n /] end]
}

proc emit {node style} {
    set out [nname $node $style]
    if {![info exists ::kids($node)]} { return $out }
    set ks $::kids($node)
    foreach k [lrange $ks 0 end-1] { append out " \{ " [emit $k $style] " \}" }
    append out " " [emit [lindex $ks end] $style]
    return $out
}

proc build_tree {pips} {
    array unset ::kids
    set ups {}
    set dns {}
    set bad {}
    foreach p $pips {
        lassign [split $p /] tile src dst
        set u [node_of $tile/$src]
        set d [node_of $tile/$dst]
        if {$u eq "" || $d eq ""} { lappend bad $p; continue }
        if {[info exists seen($u,$d)]} { continue }
        set seen($u,$d) 1
        lappend ::kids($u) $d
        lappend ups $u
        lappend dns $d
    }
    set roots {}
    foreach u [lsort -unique $ups] { if {[lsearch -exact $dns $u] < 0} { lappend roots $u } }
    return [list $roots $bad]
}

proc route_string {roots style} {
    set parts {}
    foreach r $roots { lappend parts "\{ [emit $r $style] \}" }
    return [join $parts " "]
}

proc read_lines {path} {
    set out {}
    if {![file exists $path]} { return $out }
    set f [open $path]
    while {[gets $f line] >= 0} { if {[string trim $line] ne ""} { lappend out $line } }
    close $f
    return $out
}

proc slack_of {paths} {
    if {[llength $paths] == 0} { return "none" }
    return [get_property SLACK [lindex $paths 0]]
}

proc write_slack {fn} {
    set f [open $fn w]
    set seq [get_cells -hierarchical -filter {IS_SEQUENTIAL && REF_NAME != ICAPE2}]
    puts $f "wns [slack_of [get_timing_paths -setup -max_paths 1]]"
    puts $f "whs [slack_of [get_timing_paths -hold -max_paths 1]]"
    set p [get_timing_paths -setup -max_paths 1 -from $seq -to $seq]
    puts $f "wns_noicap [slack_of $p]"
    if {[llength $p]} {
        puts $f "noicap_path [get_property STARTPOINT_PIN $p] [get_property ENDPOINT_PIN $p] logic [get_property DATAPATH_LOGIC_DELAY $p] net [get_property DATAPATH_NET_DELAY $p] levels [get_property LOGIC_LEVELS $p]"
    }
    puts $f "whs_noicap [slack_of [get_timing_paths -hold -max_paths 1 -from $seq -to $seq]]"
    set tns 0.0
    foreach q [get_timing_paths -setup -max_paths 100000 -nworst 1 -unique_pins -slack_lesser_than 0 -from $seq -to $seq] {
        set tns [expr {$tns + [get_property SLACK $q]}]
    }
    puts $f "tns_noicap $tns"
    close $f
}

proc dump_cells {fn} {
    set f [open $fn w]
    foreach c [get_cells -hierarchical -filter {IS_PRIMITIVE}] {
        puts $f [join [list [get_property NAME $c] [get_property REF_NAME $c] [get_property LOC $c] [get_property BEL $c]] "\t"]
    }
    close $f
}

proc dump_paths_cells {fn n} {
    set f [open $fn w]
    foreach p [get_timing_paths -setup -max_paths $n -nworst 1 -unique_pins] {
        set cells {}
        foreach c [get_cells -of_objects $p] { lappend cells [get_property NAME $c] }
        puts $f [join [list [get_property SLACK $p] [get_property DATAPATH_DELAY $p] [get_property DATAPATH_LOGIC_DELAY $p] \
                           [get_property DATAPATH_NET_DELAY $p] [get_property STARTPOINT_PIN $p] [get_property ENDPOINT_PIN $p] \
                           [join $cells " "]] "\t"]
    }
    close $f
}

proc place_fixed {src out} {
    set lf [open $out/place_log.txt w]
    set nlock 0
    foreach line [read_lines $src/lockpins.txt] {
        lassign $line cell lp
        set c [get_cells -quiet $cell]
        if {$c eq ""} { puts $lf "lock_missing $cell"; continue }
        set_property LOCK_PINS $lp $c
        incr nlock
    }
    set placed 0
    set fixed {}
    set mfixed {}
    foreach line [read_lines $src/macros.txt] {
        set m [lindex $line 0]
        set site [lindex [split [lindex $line 2] /] 0]
        if {[catch { set_property LOC $site [get_cells $m] } err]} { puts $lf "macro_fail $m $err"; continue }
        foreach {sub loc} [lrange $line 1 end] {
            set c [get_cells $m/$sub]
            set got [get_bels -quiet -of_objects $c]
            if {$got ne $loc} { puts $lf "macro_bel $m/$sub want $loc got $got" }
            lappend mfixed $c
            incr placed
        }
    }
    if {[llength $mfixed]} { set_property IS_LOC_FIXED 1 $mfixed }
    set nfail 0
    foreach line [read_lines $src/place.txt] {
        lassign $line cell loc
        set c [get_cells -quiet $cell]
        if {$c eq ""} { puts $lf "missing $cell"; continue }
        if {[catch { place_cell $c $loc } err]} { puts $lf "fail $cell $loc $err"; incr nfail; continue }
        incr placed
        lappend fixed $c
    }
    set nloc 0
    foreach line [read_lines $src/loc.txt] {
        lassign $line cell site
        set c [get_cells -quiet $cell]
        if {$c eq ""} { puts $lf "missing $cell"; continue }
        if {[catch { set_property LOC $site $c } err]} { puts $lf "locfail $cell $site $err"; continue }
        incr nloc
    }
    if {$nloc} { puts $lf "loc_only $nloc" }
    if {[llength $fixed]} {
        set_property IS_LOC_FIXED 1 $fixed
        set_property IS_BEL_FIXED 1 $fixed
    }
    puts $lf "placed $placed failed $nfail lockpins $nlock"
    close $lf
}

proc try_route {net roots} {
    foreach style $::CONFIG_STYLES {
        set rs [route_string $roots $style]
        if {[catch { set_property ROUTE $rs $net } err]} { catch { set_property ROUTE {} $net }; continue }
        if {[get_property ROUTE_STATUS $net] eq "ROUTED"} { return 1 }
    }
    return 0
}

proc set_routes {src out} {
    set rf [open $out/route_log.txt w]
    set fixednets {}
    set pend {}
    set nnone 0
    foreach line [read_lines $src/routes.txt] {
        set ident [lindex $line 0]
        set net [get_nets -quiet -of_objects [get_pins -quiet $ident]]
        if {$net eq ""} { incr nnone; puts $rf "nonet {$ident} {[lindex $line 1]}"; continue }
        lassign [build_tree [lrange $line 2 end]] roots bad
        if {[llength $bad]} { puts $rf "badpips $net [llength $bad] [lrange $bad 0 3]" }
        if {[try_route $net $roots]} { lappend fixednets $net } else {
            puts $rf "pass1 $net [get_property ROUTE_STATUS $net]"
            catch { set_property ROUTE {} $net }
            lappend pend [list $net $roots]
        }
    }
    set n1 [llength $fixednets]
    if {[llength $fixednets]} { set_property IS_ROUTE_FIXED 1 $fixednets }
    set n2 0
    set left {}
    if {[llength $pend]} {
        set pn {}
        foreach p $pend { lappend pn [lindex $p 0] }
        route_retry $rf [file dirname $out]/vivado_[file tail $out].log [list route_design -nets [get_nets $pn]]
        foreach p $pend { catch { set_property ROUTE [route_string [lindex $p 1] abs] [lindex $p 0] } }
        set fx2 {}
        foreach p $pend {
            lassign $p net roots
            if {[get_property ROUTE_STATUS $net] eq "ROUTED"} { lappend fx2 $net; incr n2 } else {
                puts $rf "vivado $net [get_property ROUTE_STATUS $net]"
                catch { set_property ROUTE {} $net }
                lappend left $net
            }
        }
        if {[llength $fx2]} { set_property IS_ROUTE_FIXED 1 $fx2 }
    }
    puts $rf "ok $n1 pass2 $n2 vivado [llength $left] nonet $nnone"
    close $rf
}

proc route_retry {rf log cmd} {
    for {set round 0} {$round < 5} {incr round} {
        if {![catch { uplevel #0 $cmd } rerr]} { puts $rf "ok round $round: [lrange $cmd 0 1]"; return 1 }
        set blk {}
        if {[file exists $log]} {
            set f [open $log]; set txt [read $f]; close $f
            foreach {m n} [regexp -all -inline {Route 35-341\] Fixed routing constraint on net (\S+) conflicts} $txt] {
                if {![info exists ::rrt_unfixed($n)] && [lsearch -exact $blk $n] < 0} { lappend blk $n }
            }
        }
        puts $rf "failed round $round: [lrange $cmd 0 1]: [llength $blk] blocking nets"
        if {[llength $blk] == 0} { puts $rf "route_error $rerr"; return 0 }
        foreach n $blk {
            set ::rrt_unfixed($n) 1
            set net [get_nets -quiet $n]
            if {$net eq ""} { puts $rf "unfix_missing $n"; continue }
            set_property IS_ROUTE_FIXED 0 $net
            catch { route_design -unroute -nets $net }
            puts $rf "unfixed $n"
        }
    }
    return 0
}

proc finish_routes {out name} {
    set rf [open $out/route_log.txt a]
    if {![route_retry $rf [file dirname $out]/vivado_$name.log [list route_design -preserve]]} {
        set ef2 [open $out/route_error.txt w]; puts $ef2 "route_design -preserve failed"; close $ef2
    }
    close $rf
}

proc dump_lut_arcs {fn} {
    set f [open $fn w]
    foreach c [get_cells -hierarchical -filter {PRIMITIVE_GROUP == LUT}] {
        set bel [get_property BEL $c]
        set ref [get_property REF_NAME $c]
        set init [get_property INIT $c]
        foreach a [get_timing_arcs -quiet -of_objects $c] {
            set fp [get_property FROM_PIN $a]
            set tp [get_property TO_PIN $a]
            set bp [get_bel_pins -quiet -of_objects $fp]
            puts $f "$c\t$ref\t$bel\t$init\t[get_property REF_PIN_NAME $fp]\t[lindex [split $bp /] end]\t[get_property REF_PIN_NAME $tp]\t[get_property DELAY_SLOW_MAX_RISE $a]\t[get_property DELAY_SLOW_MAX_FALL $a]"
        }
    }
    close $f
}

proc dump_cell_arcs {fn} {
    set f [open $fn w]
    foreach c [get_cells -hierarchical -filter {IS_PRIMITIVE && REF_NAME != GND && REF_NAME != VCC}] {
        set bel [lindex [split [get_property BEL $c] .] end]
        set ref [get_property REF_NAME $c]
        set site [get_property SITE $c]
        foreach a [get_timing_arcs -quiet -of_objects $c] {
            set fp [get_property FROM_PIN $a]
            set tp [get_property TO_PIN $a]
            set bp [lindex [split [get_bel_pins -quiet -of_objects $fp] /] end]
            set ty [string map {" " _} [get_property -quiet TYPE $a]]
            set dref -; set dbel -; set dsp -; set dsame 0
            catch {
                set net [get_nets -quiet -of_objects $fp]
                set drv [get_pins -quiet -leaf -of_objects $net -filter {DIRECTION == OUT}]
                if {$drv ne ""} {
                    set dc [get_cells -quiet -of_objects $drv]
                    set dref "[get_property REF_NAME $dc]/[get_property REF_PIN_NAME $drv]"
                    set dbel [lindex [split [get_property BEL $dc] .] end]
                    set ds [get_property SITE $dc]
                    set dsame [expr {$ds eq $site}]
                    set sps {}
                    foreach sp [get_site_pins -quiet -of_objects $net -filter {DIRECTION == OUT}] {
                        if {[string first $ds/ $sp] == 0} { lappend sps [lindex [split $sp /] end] }
                    }
                    if {[llength $sps]} { set dsp [join $sps ,] }
                }
            }
            puts $f "$c\t$ref\t$bel\t[get_property REF_PIN_NAME $fp]\t$bp\t[get_property REF_PIN_NAME $tp]\t$ty\t[get_property -quiet DELAY_SLOW_MAX_RISE $a]\t[get_property -quiet DELAY_SLOW_MAX_FALL $a]\t$dref\t$dbel\t$dsp\t$dsame"
        }
    }
    close $f
}

proc dump_routes {fn} {
    set f [open $fn w]
    set t0 [clock milliseconds]
    foreach n [get_nets -hierarchical -top_net_of_hierarchical_group -filter {TYPE == SIGNAL}] {
        set pips [get_pips -quiet -of_objects $n]
        if {[llength $pips] == 0} { continue }
        set loads [get_pins -quiet -leaf -of_objects $n -filter {DIRECTION == IN}]
        puts $f "N	$n	[llength $loads]"
        foreach dp [get_pins -quiet -leaf -of_objects $n -filter {DIRECTION == OUT}] {
            puts $f "D	$dp	[get_nodes -quiet -of_objects [get_site_pins -quiet -of_objects $dp]]"
        }
        foreach p $pips {
            puts $f "P	[get_nodes -quiet -uphill -of_objects $p]	[get_nodes -quiet -downhill -of_objects $p]"
        }
        foreach lp $loads {
            puts $f "S	$lp	[get_nodes -quiet -of_objects [get_site_pins -quiet -of_objects $lp]]"
        }
    }
    puts $f "T	[expr {[clock milliseconds] - $t0}]"
    close $f
}

file mkdir $CONFIG_OUTROOT
foreach name $CONFIG_NAMES {
    set src $CONFIG_SRCROOT/$name
    set out $CONFIG_OUTROOT/$name
    file mkdir $out
    if {[file exists $out/status.txt]} { puts "skip: $out/status.txt exists"; continue }
    puts "RTE_BEGIN $name"
    array unset ::nodecache
    array unset ::rrt_unfixed
    set top [string trim [read [open $src/top.txt]]]
    set mode [string trim [read [open $src/mode.txt]]]
    set tf [open $out/times.txt w]
    set ::cur_step read
    set rc [catch {
        create_project -in_memory -part $CONFIG_PART
        file copy -force $src/netlist.edf $out/$top.edf
        read_edif $out/$top.edf
        link_design -top $top -part $CONFIG_PART
        read_xdc $src/constraints.xdc
        if {$mode eq "vref" || $mode eq "vref_po"} {
            step $tf place { place_design }
            if {$mode eq "vref_po"} { step $tf physopt { phys_opt_design -fanout_opt -critical_cell_opt } }
            step $tf route { route_design }
            dump_cells $out/cells.txt
        } elseif {$mode eq "fixed_po"} {
            step $tf place { place_fixed $src $out; place_design }
            step $tf physopt {
                set_property IS_LOC_FIXED 0 [get_cells -hierarchical -filter {IS_LOC_FIXED}]
                set_property IS_BEL_FIXED 0 [get_cells -hierarchical -filter {IS_BEL_FIXED}]
                phys_opt_design -fanout_opt -critical_cell_opt
            }
            step $tf route { route_design }
        } elseif {$mode eq "fixed_rt" || $mode eq "fixed_unfix"} {
            step $tf place { place_fixed $src $out; place_design }
            if {$mode eq "fixed_unfix"} {
                set_property IS_LOC_FIXED 0 [get_cells -hierarchical -filter {IS_LOC_FIXED}]
                set_property IS_BEL_FIXED 0 [get_cells -hierarchical -filter {IS_BEL_FIXED}]
            }
            step $tf route { route_design }
        } else {
            step $tf place { place_fixed $src $out; place_design }
            step $tf setroute { set_routes $src $out }
            step $tf route { finish_routes $out $name }
        }
        report_route_status -file $out/route_status.rpt
        report_timing_summary -file $out/timing.rpt
        report_timing -setup -max_paths 20 -nworst 1 -file $out/paths_setup.rpt
        write_slack $out/slack.txt
        if {[file exists $src/dump.flag]} {
            dump_cells $out/cells.txt
            catch {
                set lpf [open $out/lut_pins.txt w]
                foreach c [get_cells -hierarchical -filter {PRIMITIVE_GROUP == LUT}] {
                    foreach pn [get_pins -of_objects $c -filter {DIRECTION == IN}] {
                        set bp [lindex [split [get_bel_pins -quiet -of_objects $pn] /] end]
                        puts $lpf "[get_property NAME $c]\t[get_property REF_PIN_NAME $pn]\t$bp\t[get_property -quiet SETUP_SLACK $pn]"
                    }
                }
                close $lpf
            }
            dump_paths_cells $out/paths.txt 1000
        }
        set seqc [get_cells -hierarchical -filter {IS_SEQUENTIAL && REF_NAME != ICAPE2}]
        report_timing -setup -max_paths 50 -nworst 1 -from $seqc -to $seqc -file $out/paths_noicap.rpt
        set pf [open $out/paths_noicap.txt w]
        foreach p [get_timing_paths -setup -max_paths 200 -nworst 1 -from $seqc -to $seqc] {
            set pins {}
            foreach pn [get_pins -of_objects $p] { lappend pins [get_property NAME $pn] }
            puts $pf "[get_property SLACK $p]\t[get_property DATAPATH_NET_DELAY $p]\t[get_property DATAPATH_LOGIC_DELAY $p]\t[join $pins { }]"
        }
        close $pf
        if {![info exists ::env(RTE_NET_DELAYS)] || $::env(RTE_NET_DELAYS) ne "0"} {
        set df [open $out/net_delays.txt w]
        foreach n [get_nets -hierarchical -top_net_of_hierarchical_group -filter {ROUTE_STATUS != NOLOADS}] {
            catch {
                foreach d [get_net_delays -quiet -of_objects $n] {
                    puts $df "[get_property -quiet TO_PIN $d]\t[get_property -quiet SLOW_MAX $d]"
                }
            }
        }
        close $df
        }
        catch {
            set rf [open $out/route_log.txt a]
            set nfx [llength [get_nets -quiet -hierarchical -top_net_of_hierarchical_group -filter {IS_ROUTE_FIXED}]]
            puts $rf "final fixed $nfx"
            close $rf
        }
        if {$::CONFIG_ROUTE_DUMP} { catch { dump_routes $out/routes_dump.txt } }
        if {[info exists ::env(RTE_LUT_ARCS)] && $::env(RTE_LUT_ARCS) eq "1"} { catch { dump_lut_arcs $out/lut_arcs.txt } }
        if {[info exists ::env(RTE_CELL_ARCS)] && $::env(RTE_CELL_ARCS) eq "1"} { if {[catch { dump_cell_arcs $out/cell_arcs.txt } cerr]} { puts "cell_arcs: $cerr" } }
    } err]
    close $tf
    set sf [open $out/status.txt w]
    puts $sf "rc $rc"
    if {$rc} { puts $sf "step $::cur_step"; puts $sf "error $err" }
    close $sf
    catch { close_project }
}
set fh [open $CONFIG_OUTROOT/version.txt w]
puts $fh [version]
close $fh
