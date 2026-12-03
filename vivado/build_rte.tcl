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

proc xf_on {src} { return [expr {([info exists ::env(RTE_XF)] && $::env(RTE_XF) eq "1") || [file exists $src/xf.flag]}] }

source [file join [file dirname [file normalize [info script]]] mux_group.tcl]
set ::tcl_run_dir [file dirname [file normalize [info script]]]
proc tcl_md5_record {out} {
    set f [file join $::tcl_run_dir tcl_md5.txt]
    if {[file exists $f]} { file copy -force $f [file join $out tcl_md5.txt] }
}

proc xf_ram_tie {cell loc lf} {
    set n 0
    set site [lindex [split $loc /] 0]
    if {![regexp {^([A-D])5?FF$} [lindex [split $loc /] end] -> L]} { return 0 }
    set dnet [get_nets -quiet -of_objects [get_pins -quiet -of_objects [get_cells $cell] -filter {REF_PIN_NAME == D}]]
    if {$dnet eq ""} { return 0 }
    set tops {}
    foreach c [get_cells -quiet -of_objects [get_bels -of_objects [get_sites $site]]] {
        set pc [get_property PARENT $c]
        set top $c
        if {$pc ne "" && [get_cells -quiet $pc] ne "" && [get_property PRIMITIVE_LEVEL [get_cells $pc]] eq "MACRO"} { set top [get_cells $pc] }
        if {[string match RAM* [get_property REF_NAME $top]] && [lsearch -exact $tops $top] < 0} { lappend tops $top }
    }
    foreach top $tops {
        set outs [get_pins -quiet -of_objects $top -filter "DIRECTION == OUT && REF_PIN_NAME =~ DO${L}*"]
        set ins [get_pins -quiet -of_objects $top -filter "DIRECTION == IN && REF_PIN_NAME =~ DI${L}*"]
        if {![llength $outs] || ![llength $ins]} { continue }
        set read 0
        foreach p $outs {
            set on [get_nets -quiet -of_objects $p]
            if {$on ne "" && [llength [get_pins -quiet -leaf -of_objects $on -filter {DIRECTION == IN}]]} { set read 1 }
        }
        if {$read} { continue }
        foreach p $ins {
            set net [get_nets -quiet -of_objects $p]
            if {$net ne "" && [get_property TYPE $net] ni {GROUND POWER}} { continue }
            if {$net ne ""} { disconnect_net -objects $p }
            connect_net -net $dnet -objects $p
            set_false_path -to [get_pins -leaf -of_objects [get_nets -of_objects $p] -filter "NAME =~ [get_property NAME $top]/*"]
            puts $lf "xf_ram_tie $p [expr {$net eq {} ? {-} : $net}] -> $dnet"
            incr n
        }
    }
    return $n
}

proc xr_ram_tie_bits {cell loc lf} {
    set n 0
    set site [lindex [split $loc /] 0]
    if {![regexp {^([A-D])5?FF$} [lindex [split $loc /] end] -> L]} { return 0 }
    set dnet [get_nets -quiet -of_objects [get_pins -quiet -of_objects [get_cells $cell] -filter {REF_PIN_NAME == D}]]
    if {$dnet eq ""} { return 0 }
    set tops {}
    foreach c [get_cells -quiet -of_objects [get_bels -of_objects [get_sites $site]]] {
        set pc [get_property PARENT $c]
        set top $c
        if {$pc ne "" && [get_cells -quiet $pc] ne "" && [get_property PRIMITIVE_LEVEL [get_cells $pc]] eq "MACRO"} { set top [get_cells $pc] }
        if {[string match RAM* [get_property REF_NAME $top]] && [lsearch -exact $tops $top] < 0} { lappend tops $top }
    }
    foreach top $tops {
        set tn [get_property NAME $top]
        foreach p [get_pins -quiet -of_objects $top -filter "DIRECTION == OUT && REF_PIN_NAME =~ DO${L}*"] {
            set on [get_nets -quiet -of_objects $p]
            if {$on ne "" && [llength [get_pins -quiet -leaf -of_objects $on -filter {DIRECTION == IN}]]} { continue }
            set suffix [string range [get_property NAME $p] [string length "$tn/DO$L"] end]
            set q [get_pins -quiet "$tn/DI$L$suffix"]
            if {$q eq ""} { continue }
            set net [get_nets -quiet -of_objects $q]
            if {$net ne "" && [get_property TYPE $net] ni {GROUND POWER}} { continue }
            if {$net ne ""} { disconnect_net -objects $q }
            connect_net -net $dnet -objects $q
            set_false_path -to [get_pins -leaf -of_objects [get_nets -of_objects $q] -filter "NAME =~ $tn/*"]
            puts $lf "xr_ram_tie_bit $q [expr {$net eq {} ? {-} : $net}] -> $dnet"
            incr n
        }
    }
    return $n
}

proc xf_place_lines {lines lf} {
    set carry [xf_carry_members $lines]
    set member [dict merge $carry [xf_mux_members $lines]]
    if {[dict size $carry]} { puts $lf "xf_carry_groups [llength [lsort -unique [dict values $carry]]]" }
    set groups {}
    foreach k {1 2 3 4} {
        foreach line $lines {
            if {[xf_class [lindex $line 1]] == $k && [dict exists $member [lindex $line 1]]} {
                dict lappend groups [dict get $member [lindex $line 1]] $line
            }
        }
    }
    set todo {}
    foreach k {1 2 3 4} {
        foreach line $lines {
            if {[xf_class [lindex $line 1]] != $k} { continue }
            if {[dict exists $member [lindex $line 1]]} { continue }
            lappend todo $line
        }
        if {$k == 2} { dict for {site gl} $groups { lappend todo [list GROUP $gl] } }
    }
    set placed {}
    set fail {}
    set ramdone 0
    for {set round 0} {$round < 6 && [llength $todo]} {incr round} {
        set fail {}
        set again {}
        foreach line $todo {
            lassign $line cell loc
            if {$cell eq "GROUP"} {
                lassign [xf_place_group $loc $lf] ok bad
                lappend placed {*}$ok
                foreach b $bad { lappend fail $b; lappend again [lrange $b 0 1] }
                continue
            }
            set c [get_cells -quiet $cell]
            if {$c eq ""} { puts $lf "missing $cell"; continue }
            if {[catch { place_cell $c $loc } err]} {
                lappend fail [list $cell $loc [string map {"\n" " "} $err]]
                lappend again [list $cell $loc]
                continue
            }
            lappend placed $c
        }
        puts $lf "xf_round $round tried [llength $todo] refused [llength $again]"
        if {$round > 0 && [llength $again] == [llength $todo]} {
            set k 0
            while {$k == 0 && $ramdone < 2} {
                incr ramdone
                foreach line $again {
                    if {$ramdone == 1} {
                        incr k [xf_ram_tie [lindex $line 0] [lindex $line 1] $lf]
                    } else {
                        incr k [xr_ram_tie_bits [lindex $line 0] [lindex $line 1] $lf]
                    }
                }
            }
            if {$k == 0} { break }
        }
        set todo $again
    }
    foreach f $fail { puts $lf "fail [lindex $f 0] [lindex $f 1] [lindex $f 2]" }
    return [list $placed [llength $fail]]
}

proc xf_verify_place {src out} {
    set vf [open $out/verify_place.txt w]
    set bad 0
    foreach line [read_lines $src/place.txt] {
        lassign $line cell loc
        set c [get_cells -quiet $cell]
        if {$c eq ""} { incr bad; puts $vf "MISSING $cell"; continue }
        if {[string first / $loc] < 0} {
            set have [get_property LOC $c]
        } else {
            set have [get_property LOC $c]/[lindex [split [get_property BEL $c] .] end]
        }
        if {$have ne $loc} { incr bad; puts $vf "MOVED $cell want $loc have $have" }
    }
    foreach line [read_lines $src/macros.txt] {
        set m [lindex $line 0]
        foreach {sub loc} [lrange $line 1 end] {
            set c [get_cells -quiet $m/$sub]
            set have [expr {$c eq "" ? "" : [get_bels -quiet -of_objects $c]}]
            if {$have ne $loc} { incr bad; puts $vf "MOVED $m/$sub want $loc have $have" }
        }
    }
    puts $vf "SUMMARY moved $bad"
    close $vf
}

proc lr_on {src} { return [expr {([info exists ::env(RTE_LR)] && $::env(RTE_LR) eq "1") || [file exists $src/lr.flag]}] }

proc lr_place_macros {src lf} {
    set placed {}
    set rpm {}
    set nfail 0
    set singles {}
    foreach line [read_lines $src/macros_lr.txt] {
        set m [lindex $line 0]
        set subs [lrange $line 1 end]
        if {[llength $subs] == 2} {
            lassign $subs sub loc
            set b [lindex [split $loc /] end]
            lappend singles [list [lindex [split $loc /] 0] [string map {D 0 A 1 B 2 C 3} [string index $b 0]] $m/$sub $loc]
            continue
        }
        set site [lindex [split [lindex $subs 1] /] 0]
        if {[catch { set_property LOC $site [get_cells $m] } err]} { puts $lf "lr_fail $m $site [string map {"\n" " "} $err]"; incr nfail; continue }
        foreach {sub loc} $subs {
            set c [get_cells $m/$sub]
            set got [get_bels -quiet -of_objects $c]
            if {$got ne $loc} { puts $lf "lr_bel $m/$sub want $loc got $got" }
            lappend rpm $c
        }
    }
    foreach s [lsort -index 1 [lsort -index 0 $singles]] {
        lassign $s site k cell loc
        set c [get_cells -quiet $cell]
        if {$c eq ""} { puts $lf "lr_missing $cell"; incr nfail; continue }
        if {[catch { place_cell $c $loc } err]} { puts $lf "lr_fail $cell $loc [string map {"\n" " "} $err]"; incr nfail; continue }
        set got [get_bels -quiet -of_objects $c]
        if {$got ne $loc} { puts $lf "lr_bel $cell want $loc got $got" }
        lappend placed $c
    }
    if {[llength $rpm]} { set_property IS_LOC_FIXED 1 $rpm }
    if {[llength $placed]} {
        set_property IS_LOC_FIXED 1 $placed
        set_property IS_BEL_FIXED 1 $placed
    }
    set n [expr {[llength $rpm] + [llength $placed]}]
    puts $lf "lr_placed $n lr_failed $nfail"
    return [list $n $nfail]
}

proc lr_want_add {name loc} {
    set c [get_cells -quiet $name]
    if {[llength $c] == 1} { set ::lr_want([get_property NAME $c]) $loc } else { set ::lr_nocell($name) $loc }
}

proc lr_verify_all {src out} {
    array unset ::lr_want
    array unset ::lr_nocell
    foreach line [read_lines $src/place.txt] { lr_want_add [lindex $line 0] [lindex $line 1] }
    foreach f {macros.txt macros_lr.txt} {
        foreach line [read_lines $src/$f] {
            set m [lindex $line 0]
            foreach {sub loc} [lrange $line 1 end] { lr_want_add $m/$sub $loc }
        }
    }
    foreach line [read_lines $src/io_lr.txt] { lr_want_add [lindex $line 0] [lindex $line 1] }
    set cs [get_cells -hierarchical -filter {IS_PRIMITIVE && PRIMITIVE_LEVEL != MACRO && REF_NAME != GND && REF_NAME != VCC}]
    set vf [open $out/verify_all.txt w]
    set checked 0
    set moved 0
    set unlisted 0
    set ul {}
    foreach n [get_property NAME $cs] ref [get_property REF_NAME $cs] loc [get_property LOC $cs] bel [get_property BEL $cs] {
        if {![info exists ::lr_want($n)]} {
            incr unlisted
            dict incr ul $ref
            puts $vf "UNLISTED $n $ref $loc/[lindex [split $bel .] end]"
            continue
        }
        set w $::lr_want($n)
        unset ::lr_want($n)
        incr checked
        set have [expr {[string first / $w] < 0 ? $loc : "$loc/[lindex [split $bel .] end]"}]
        if {$have ne $w} { incr moved; puts $vf "MOVED $n $ref want $w have $have" }
    }
    set missing [expr {[array size ::lr_want] + [array size ::lr_nocell]}]
    foreach n [lrange [concat [array names ::lr_nocell] [array names ::lr_want]] 0 49] { puts $vf "MISSING $n" }
    puts $vf "UNLISTED_BY_TYPE $ul"
    puts $vf "SUMMARY checked $checked moved $moved unlisted $unlisted missing $missing"
    close $vf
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
    if {[lr_on $src]} { incr placed [lindex [lr_place_macros $src $lf] 0] }
    set nfail 0
    set xf [xf_on $src]
    if {$xf} {
        lassign [xf_place_lines [read_lines $src/place.txt] $lf] fixed nfail
        incr placed [llength $fixed]
    }
    foreach line [if {$xf} { list } else { read_lines $src/place.txt }] {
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

proc set_routes {src out} {
    set rf [open $out/route_log.txt w]
    set ok 0
    set fixednets {}
    set nfail 0
    set nnone 0
    foreach line [read_lines $src/routes.txt] {
        set ident [lindex $line 0]
        set nnm [lindex $line 1]
        set pips [lrange $line 2 end]
        set net [get_nets -quiet -of_objects [get_pins -quiet $ident]]
        if {$net eq ""} { incr nnone; puts $rf "nonet {$ident} {$nnm}"; continue }
        lassign [build_tree $pips] roots bad
        if {[llength $bad]} { puts $rf "badpips $net [llength $bad] [lrange $bad 0 3]" }
        set done 0
        foreach style $::CONFIG_STYLES {
            set rs [route_string $roots $style]
            if {[catch { set_property ROUTE $rs $net } err]} {
                catch { set_property ROUTE {} $net }
                continue
            }
            set st [get_property ROUTE_STATUS $net]
            if {$st ne "ROUTED"} { catch { set_property ROUTE {} $net }; continue }
            set done 1
            break
        }
        if {$done} { incr ok; lappend fixednets $net }
        if {!$done} {
            catch { set_property ROUTE [route_string $roots abs] $net }
            incr nfail
            puts $rf "partial $net"
        }
    }
    if {[llength $fixednets]} { set_property IS_ROUTE_FIXED 1 $fixednets }
    puts $rf "ok $ok partial $nfail nonet $nnone"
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
    set top [string trim [read [open $src/top.txt]]]
    set mode [string trim [read [open $src/mode.txt]]]
    set imf [open $out/import_mode.txt w]
    puts $imf "mode $mode xf [xf_on $src] lr [lr_on $src]"
    close $imf
    tcl_md5_record $out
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
            if {[xf_on $src]} { xf_verify_place $src $out }
            if {[lr_on $src] || ([info exists ::env(RTE_VALL)] && $::env(RTE_VALL) eq "1")} { lr_verify_all $src $out }
            step $tf setroute { set_routes $src $out }
            step $tf route { if {[catch { route_design -preserve } rerr]} { set ef2 [open $out/route_error.txt w]; puts $ef2 $rerr; close $ef2 } }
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
        report_timing -setup -max_paths 10 -nworst 1 -from $seqc -to $seqc -file $out/paths_noicap.rpt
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
        if {$::CONFIG_ROUTE_DUMP} { catch { dump_routes $out/routes_dump.txt } }
        if {[info exists ::env(RTE_LUT_ARCS)] && $::env(RTE_LUT_ARCS) eq "1"} { catch { dump_lut_arcs $out/lut_arcs.txt } }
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
