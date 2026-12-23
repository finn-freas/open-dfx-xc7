set CONFIG_PART      xc7a35tcsg324-1
source [file join [file dirname [file normalize [info script]]] mux_group.tcl]
set ::tcl_run_dir [file dirname [file normalize [info script]]]
set CONFIG_STYLES    {abs rel}
if {![info exists ::FIMP_LIB_ONLY]} {
    set CONFIG_SRCROOT   [lindex $argv 0]
    set CONFIG_OUTROOT   [lindex $argv 1]
    set CONFIG_NAMES     [lrange $argv 2 end]
}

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
    set nodes {}
    set ::bt_pips {}
    foreach p $pips {
        lassign [split $p /] tile src dst
        set u [node_of $tile/$src]
        set d [node_of $tile/$dst]
        if {$u eq "" || $d eq ""} { lappend bad $p; continue }
        lappend nodes $u $d
        if {$u eq $d} { continue }
        lappend ::bt_pips $p
        if {[info exists seen($u,$d)]} { continue }
        set seen($u,$d) 1
        lappend ::kids($u) $d
        lappend ups $u
        lappend dns $d
    }
    set roots {}
    foreach u [lsort -unique $ups] { if {[lsearch -exact $dns $u] < 0} { lappend roots $u } }
    return [list $roots $bad [lsort -unique $nodes]]
}

proc route_string {roots style} {
    set parts {}
    foreach r $roots { lappend parts "\{ [emit $r $style] \}" }
    return [join $parts " "]
}

proc chain_string {roots style} {
    set s ""
    foreach r [lrange $roots 0 end-1] {
        set n [nname $r $style]
        set rest [string trim [string range [emit $r $style] [string length $n] end]]
        append s [expr {$rest eq "" ? "$n " : "$n \{ $rest \} "}]
    }
    append s [emit [lindex $roots end] $style]
    return "\{ $s \}"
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
    return [list $checked $moved $unlisted $missing]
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
        if {[catch { set_property LOC $site [get_cells $m] } err]} { puts $lf "macro_fail $m $err"; incr ::fimp_bad(place); continue }
        foreach {sub loc} [lrange $line 1 end] {
            set c [get_cells $m/$sub]
            set got [get_bels -quiet -of_objects $c]
            if {$got ne $loc} { puts $lf "macro_bel $m/$sub want $loc got $got"; incr ::fimp_bad(place) }
            lappend mfixed $c
            incr placed
        }
    }
    if {[llength $mfixed]} { set_property IS_LOC_FIXED 1 $mfixed }
    if {[file exists $src/macros_lr.txt]} {
        lassign [lr_place_macros $src $lf] nlr nlrfail
        incr placed $nlr
        incr ::fimp_bad(place) $nlrfail
    }
    set nfail 0
    set lines [read_lines $src/place.txt]
    set member [xf_mux_members $lines]
    set groups {}
    foreach line $lines {
        if {[dict exists $member [lindex $line 1]]} { dict lappend groups [dict get $member [lindex $line 1]] $line }
    }
    set ::fimp_mux [dict create placed 0 fallback 0 failed 0]
    dict for {site gl} $groups {
        lassign [xf_place_group $gl $lf] ok bad how
        foreach c $ok { incr placed; lappend fixed $c }
        foreach b $bad { puts $lf "fail [lindex $b 0] [lindex $b 1] [lindex $b 2]"; incr nfail; incr ::fimp_bad(place) }
        dict incr ::fimp_mux [expr {[llength $bad] ? "failed" : ($how eq "together" ? "placed" : "fallback")}]
    }
    foreach line $lines {
        lassign $line cell loc
        if {[dict exists $member $loc]} { continue }
        set c [get_cells -quiet $cell]
        if {$c eq ""} { puts $lf "missing $cell"; incr ::fimp_bad(place); continue }
        if {[catch { place_cell $c $loc } err]} { puts $lf "fail $cell $loc $err"; incr nfail; incr ::fimp_bad(place); continue }
        incr placed
        lappend fixed $c
    }
    if {[llength $fixed]} {
        set_property IS_LOC_FIXED 1 $fixed
        set_property IS_BEL_FIXED 1 $fixed
    }
    set unpl [get_cells -quiet -hierarchical -filter {IS_PRIMITIVE && STATUS == UNPLACED && PRIMITIVE_LEVEL != INTERNAL}]
    puts $lf "placed $placed failed $nfail lockpins $nlock unplaced_before_place_design [llength $unpl]"
    foreach c [lrange $unpl 0 50] { puts $lf "unplaced $c [get_property REF_NAME $c]" }
    close $lf
}

proc set_site_pips {src out} {
    set lf [open $out/sitepips_log.txt w]
    set ok 0
    foreach line [read_lines $src/sitepips.txt] {
        lassign $line site pips
        set ::fimp_sitelist($site) $pips
        if {([info exists ::env(FIMP_ROUTES)] && $::env(FIMP_ROUTES) eq "free") || [o6tile_on]} { set pips [lsort -unique [string map {AOUTMUX:O6 AUSED:0 BOUTMUX:O6 BUSED:0 COUTMUX:O6 CUSED:0 DOUTMUX:O6 DUSED:0} $pips]] }
        set s [get_sites -quiet $site]
        if {$s eq ""} { puts $lf "nosite $site"; incr ::fimp_bad(sitepips); continue }
        if {[catch {
            set_property MANUAL_ROUTING [get_property SITE_TYPE $s] $s
            set_property SITE_PIPS $pips $s
        } err]} { puts $lf "fail $site {$pips} $err"; incr ::fimp_bad(sitepips); continue }
        incr ok
    }
    puts $lf "ok $ok"
    if {[o6tile_ignored]} {
        set m "o6exit_tile ignored: FIMP_ROUTES=$::env(FIMP_ROUTES) (Vivado routes), the xOUTMUX:O6 site pips stay ours"
        puts $lf $m
        puts "NOTE $m"
    }
    close $lf
}

proc o6exit_value {} {
    if {[catch { set v $::env(FIMP_O6EXIT) }]} { set v "" }
    if {$v in {"" tile}} { return tile }
    if {$v eq "site"} { return site }
    error "FIMP_O6EXIT=$v is not a known value: unset or tile = fimp-v2 (the default), site = fimp-v1 (site-pip O6 exit)"
}
proc o6tile_asked {} {
    return [expr {[o6exit_value] eq "tile"}]
}
proc fimp_desc {} {
    if {[info exists ::env(FIMP_ROUTES)] && $::env(FIMP_ROUTES) eq "free"} { return "X free pins" }
    if {[info exists ::env(FIMP_ROUTES)] && $::env(FIMP_ROUTES) eq "0"} { return "X our pins (site-pip O6 exit)" }
    if {[o6tile_on]} { return "fimp-v2" }
    return "fimp-v1 (site-pip O6 exit)"
}
proc o6tile_ignored {} {
    return [expr {[o6tile_asked] && [info exists ::env(FIMP_ROUTES)] && $::env(FIMP_ROUTES) in {0 free}}]
}
proc o6tile_on {} {
    return [expr {[o6tile_asked] && ![o6tile_ignored]}]
}

proc o6tile_reasons {} {
    if {![o6tile_on]} { return {} }
    set r {}
    if {$::fimp_no6fail} { lappend r "o6exit_tile_failed $::fimp_no6fail" }
    set want 0
    foreach site [array names ::fimp_sitelist] {
        foreach L {A B C D} { if {[lsearch -exact $::fimp_sitelist($site) ${L}OUTMUX:O6] >= 0} { incr want } }
    }
    set have [array size ::fimp_o6acc]
    if {$have != $want} { lappend r "o6exit count mismatch: $want xOUTMUX:O6 exits, $have imposed (tile $::fimp_no6tile, chained [expr {$have - $::fimp_no6tile}]); fimp-v2 imposes a two-exit net only in chained form, an unchained or split one is not supported in fimp-v2 and no composed pair rescues it: the split / composed-pair paths are fimp-v1 only (FIMP_O6EXIT=site, new tag)" }
    return $r
}

proc o6tile_account {net roots} {
    set c [get_cells -quiet -of_objects [get_pins -quiet -leaf -of_objects $net -filter {DIRECTION == OUT}]]
    if {[llength $c] != 1} { return }
    set bel [lindex [split [get_property BEL $c] .] end]
    if {![regexp {^([A-D])6LUT$} $bel -> L]} { return }
    set site [get_property LOC $c]
    if {![info exists ::fimp_sitelist($site)] || [lsearch -exact $::fimp_sitelist($site) ${L}OUTMUX:O6] < 0} { return }
    foreach r $roots { if {[string match *_${L}MUX $r]} { set ::fimp_o6acc($site/$L) $net; return } }
}

proc o6exit_tile {net xr rf} {
    if {![regexp {_([A-D])MUX$} $xr -> L]} { return 0 }
    set c [get_cells -quiet -of_objects [get_pins -quiet -leaf -of_objects $net -filter {DIRECTION == OUT}]]
    if {[llength $c] != 1 || [lindex [split [get_property BEL $c] .] end] ne "${L}6LUT"} { return 0 }
    set site [get_property LOC $c]
    if {![info exists ::fimp_sitelist($site)] || [lsearch -exact $::fimp_sitelist($site) ${L}OUTMUX:O6] < 0} { return 0 }
    set dr [get_nodes -quiet [regsub {MUX$} $xr ""]]
    if {[llength $dr] != 1} { return 0 }
    set done 0
    foreach style $::CONFIG_STYLES {
        catch { set_property ROUTE {} $net }
        if {[catch { set_property ROUTE [chain_string [list $dr $xr] $style] $net }]} { continue }
        if {[get_property ROUTE_STATUS $net] eq "ROUTED"} { set done 1; break }
    }
    if {!$done} {
        catch { set_property ROUTE {} $net }
        puts $rf "o6exit_tile_failed $net $xr"
        incr ::fimp_no6fail
        return 0
    }
    set want [lsort [list $dr $xr]]
    set joins {}
    foreach p [get_pips -quiet -of_objects $net] {
        set k [pipkey $p]
        if {[lsearch -sorted -exact $::fimp_pips($net) $k] >= 0} { continue }
        if {![regexp {^([^/]+)/[^.]+\.(.+?)(?:<<->>|->>|->)(.+)$} $p -> t a b]} { continue }
        if {[lsort [list [node_of $t/$a] [node_of $t/$b]]] eq $want} { lappend joins $k }
    }
    set ::fimp_pips($net) [lsort -unique [concat $::fimp_pips($net) $joins]]
    set ::fimp_nodes($net) [lsort -unique [concat $::fimp_nodes($net) [list $dr]]]
    puts $rf "o6exit_tile $net $dr -> $xr, tile pip {$joins}: ROUTED"
    set ::fimp_o6acc($site/$L) $net
    incr ::fimp_nchained
    incr ::fimp_no6tile
    return 1
}

proc set_routes {src out} {
    set rf [open $out/route_log.txt w]
    set fixednets {}
    set ::fimp_nets {}
    set ::fimp_nchained 0
    set ::fimp_no6tile 0
    set ::fimp_no6fail 0
    array unset ::fimp_o6acc
    foreach line [read_lines $src/routes.txt] {
        set ident [lindex $line 0]
        set net [get_nets -quiet -of_objects [get_pins -quiet $ident]]
        if {$net eq ""} { puts $rf "nonet {$ident} {[lindex $line 1]}"; incr ::fimp_bad(nonet); continue }
        lassign [build_tree [lrange $line 2 end]] roots bad nodes
        set ::fimp_nodes($net) $nodes
        set ::fimp_pips($net) [lsort -unique [lmap p $::bt_pips { pipkey $p }]]
        set ::fimp_pipstr($net) $::bt_pips
        lappend ::fimp_nets $net
        if {[llength $bad]} { puts $rf "badpips $net [llength $bad] [lrange $bad 0 3]"; incr ::fimp_bad(badpips) }
        set done 0
        set msg ""
        if {[o6tile_on] && [llength $roots] == 1 && [o6exit_tile $net [lindex $roots 0] $rf]} { lappend fixednets $net; continue }
        foreach style $::CONFIG_STYLES {
            if {[catch { set_property ROUTE [route_string $roots $style] $net } err]} {
                if {$msg eq ""} { set msg [string map {"\n" " "} [string range $err 0 300]] }
                catch { set_property ROUTE {} $net }
                continue
            }
            if {[get_property ROUTE_STATUS $net] eq "ROUTED"} { set done 1; break }
        }
        if {$done} { lappend fixednets $net; continue }
        if {[llength $roots] > 1 && !([info exists ::env(FIMP_CHAIN)] && $::env(FIMP_CHAIN) eq "0")} {
            set rnodes [lsort -unique $roots]
            foreach order [list $roots [lreverse $roots]] {
                foreach style $::CONFIG_STYLES {
                    catch { set_property ROUTE {} $net }
                    if {[catch { set_property ROUTE [chain_string $order $style] $net }]} { continue }
                    if {[get_property ROUTE_STATUS $net] eq "ROUTED"} { set done 1; break }
                }
                if {$done} { break }
            }
            if {$done} {
                set joins {}
                foreach p [get_pips -quiet -of_objects $net] {
                    set k [pipkey $p]
                    if {[lsearch -sorted -exact $::fimp_pips($net) $k] >= 0} { continue }
                    regexp {^([^/]+)/[^.]+\.(.+?)(?:<<->>|->>|->)(.+)$} $p -> t a b
                    if {[lsearch -sorted -exact $rnodes [node_of $t/$a]] >= 0 && [lsearch -sorted -exact $rnodes [node_of $t/$b]] >= 0} {
                        lappend joins $k
                    }
                }
                set ::fimp_pips($net) [lsort -unique [concat $::fimp_pips($net) $joins]]
                puts $rf "chained $net [llength $roots] roots [join $order { -> }], join pips {$joins}: ROUTED"
                if {[o6tile_on]} { o6tile_account $net $roots }
                incr ::fimp_nchained
                lappend fixednets $net
                continue
            }
            catch { set_property ROUTE {} $net }
        }
        set st [get_property ROUTE_STATUS $net]
        if {[llength $roots] > 1} {
            set best ""
            set bestn -1
            set opin [get_nodes -quiet -of_objects [get_site_pins -quiet -of_objects $net -filter {DIRECTION == OUT}]]
            foreach r $roots {
                set n [llength [regexp -all -inline {\S+} [emit $r abs]]]
                if {[lsearch -exact $opin $r] >= 0} { incr n 1000000 }
                if {$n > $bestn} { set best $r; set bestn $n }
            }
            catch { set_property ROUTE {} $net }
            foreach r $roots { set ::fimp_subs($net,$r) [emit $r abs] }
            set ::fimp_roots($net) $roots
            set ::fimp_root($net) $best
            set sub [emit $best abs]
            if {![catch { set_property ROUTE "\{ $sub \}" $net }]} {
                puts $rf "multiroot $net [llength $roots] roots, imposed $best: [get_property ROUTE_STATUS $net] | {[lindex $line 1]}"
                set ::fimp_multi($net) [lsort -unique [regexp -all -inline {[^\s\{\}]+} $sub]]
                set ::fimp_allpips($net) $::bt_pips
                set ::fimp_subpips($net) [subtree_pips $::bt_pips $::fimp_multi($net)]
                incr ::fimp_bad(multiroot)
                continue
            }
        }
        puts $rf "notrouted $net $st | {[lindex $line 1]} | $msg"
        set ::fimp_pending($net) [list $roots]
        catch { set_property ROUTE {} $net }
    }
    if {[llength $fixednets]} { set_property IS_ROUTE_FIXED 1 $fixednets }
    puts $rf "ok [llength $fixednets] notrouted [array size ::fimp_pending]"
    if {$::fimp_nchained} { puts $rf "chained_nets $::fimp_nchained" }
    if {[o6tile_on]} { puts $rf "o6exit_tile_nets $::fimp_no6tile failed $::fimp_no6fail" }
    close $rf
}

proc subtree_pips {pips subnodes} {
    set out {}
    foreach p $pips {
        lassign [split $p /] tile src dst
        if {[lsearch -sorted -exact $subnodes [node_of $tile/$src]] >= 0} { lappend out [pipkey $p] }
    }
    return [lsort -unique $out]
}

proc pipkey {p} {
    if {[regexp {^([^/]+)/[^.]+\.(.+?)(?:<<->>|->>|->)(.+)$} $p -> t a b]} {
    } else { lassign [split $p /] t a b }
    if {[string compare $a $b] > 0} { return "$t/$b|$a" }
    return "$t/$a|$b"
}

proc verify_nets {out} {
    set vf [open $out/verify.txt w]
    set ::fimp_pinf [open $out/verify_pins.txt w]
    set ::fimp_aliasf [open $out/verify_alias.txt w]
    set ::fimp_nalias 0
    set ::fimp_nsplit 0
    array unset ::fimp_badpin
    set nok 0
    set nbad 0
    foreach net $::fimp_nets {
        set mine $::fimp_nodes($net)
        set viv [lsort -unique [get_nodes -quiet -of_objects $net]]
        set miss {}
        set extra {}
        foreach n $mine { if {[lsearch -sorted -exact $viv $n] < 0} { lappend miss $n } }
        foreach n $viv { if {[lsearch -sorted -exact $mine $n] < 0} { lappend extra $n } }
        set st [get_property ROUTE_STATUS $net]
        if {$st eq "CONFLICTS"} {
            if {![info exists ::fimp_conff]} { set ::fimp_conff [open $out/verify_conflicts.txt w] }
            foreach n $viv {
                set others [lsearch -all -inline -not -exact [get_nets -quiet -of_objects $n] $net]
                if {[llength $others]} { puts $::fimp_conff "$net\t$n\t$others" }
            }
        }
        set fx [get_property IS_ROUTE_FIXED $net]
        set vpo [get_pips -quiet -of_objects $net]
        set vp [lsort -unique [lmap p $vpo { pipkey $p }]]
        set mp $::fimp_pips($net)
        set pmiss 0
        set pextra 0
        set lmiss {}
        set lextra {}
        foreach p $mp { if {[lsearch -sorted -exact $vp $p] < 0} { incr pmiss; lappend lmiss $p } }
        foreach p $vp { if {[lsearch -sorted -exact $mp $p] < 0} { incr pextra; lappend lextra $p } }
        set alias 0
        if {$pmiss && $pmiss == $pextra && [llength $miss] == 0 && [llength $extra] == 0} {
            set pm {}
            foreach s $::fimp_pipstr($net) {
                if {[lsearch -exact $lmiss [pipkey $s]] < 0} { continue }
                lassign [split $s /] t a b
                lappend pm "[node_of $t/$a]>[node_of $t/$b]"
            }
            set pv {}
            foreach po $vpo {
                if {[lsearch -exact $lextra [pipkey $po]] < 0} { continue }
                lappend pv "[get_nodes -quiet -uphill -of_objects $po]>[get_nodes -quiet -downhill -of_objects $po]"
            }
            if {[lsort $pm] eq [lsort $pv]} {
                set alias $pmiss
                puts $::fimp_aliasf "$net\tours {$lmiss}\tvivado {$lextra}\tnodes {[lsort $pm]}"
            } else {
                puts $::fimp_aliasf "NOT_ALIAS\t$net\tours {$lmiss}\tvivado {$lextra}\tours_nodes {[lsort $pm]}\tvivado_nodes {[lsort $pv]}"
            }
        } elseif {$pmiss || $pextra} {
            puts $::fimp_aliasf "DIFF_PIPS\t$net\tours {[lrange $lmiss 0 5]}\tvivado {[lrange $lextra 0 5]}"
        }
        if {$alias} { incr ::fimp_nalias; set pmiss 0; set pextra 0 }
        set ::fimp_pipdiff($net) [list $pmiss $pextra]
        if {[llength $miss] == 0 && [llength $extra] == 0 && $pmiss == 0 && $pextra == 0 && $st eq "ROUTED" && ![info exists ::fimp_roots($net)]} {
            incr nok
            set v OURS
            foreach p [get_pins -quiet -leaf -of_objects $net -filter {DIRECTION == IN}] { puts $::fimp_pinf "OURS\t$net\t$p" }
        } else { incr nbad; set v DIFF }
        if {$v eq "DIFF" && [info exists ::fimp_multi($net)] && $st eq "ROUTED"} {
            set sm 0
            foreach n $::fimp_multi($net) { if {[lsearch -sorted -exact $viv $n] < 0} { incr sm } }
            foreach p $::fimp_subpips($net) { if {[lsearch -sorted -exact $vp $p] < 0} { incr sm } }
            if {$sm == 0} {
                set v SPLIT
                incr nbad -1
                incr ::fimp_nsplit
                foreach p [get_pins -quiet -leaf -of_objects $net -filter {DIRECTION == IN}] {
                    set sp [get_site_pins -quiet -of_objects $p]
                    if {$sp eq ""} { puts $::fimp_pinf "OURS\t$net\t$p"; continue }
                    set pn [get_nodes -quiet -of_objects $sp]
                    set in 0
                    foreach x $pn { if {[lsearch -sorted -exact $::fimp_multi($net) $x] >= 0} { set in 1 } }
                    if {!$in} { set ::fimp_badpin($p) 1; puts $::fimp_pinf "VIVADO\t$net\t$p" } else { puts $::fimp_pinf "OURS\t$net\t$p" }
                }
            }
        }
        puts $vf "$v\t$net\t$st\tfixed=$fx\tours=[llength $mine]\tviv=[llength $viv]\tmissing=[llength $miss]\textra=[llength $extra]\t[lrange $miss 0 5]\t[lrange $extra 0 5]\tpips_missing=$pmiss\tpips_extra=$pextra"
    }
    puts $vf "SUMMARY nets [llength $::fimp_nets] ours $nok split $::fimp_nsplit diff $nbad vivado_routed_sinks [array size ::fimp_badpin] pip_alias_nets $::fimp_nalias"
    close $vf
    close $::fimp_pinf
    if {[info exists ::fimp_conff]} { close $::fimp_conff; unset ::fimp_conff }
    puts $::fimp_aliasf "SUMMARY pip_alias_nets $::fimp_nalias"
    close $::fimp_aliasf
    return [list $nok $nbad]
}

proc verify_sitepips {src out} {
    set vf [open $out/verify_sitepips.txt w]
    set nok 0
    set nbad 0
    array set manual {}
    foreach l [read_lines $src/sitepips.txt] { set manual([lindex $l 0]) 1 }
    foreach line [read_lines $src/sitepips_all.txt] {
        lassign $line site pips
        if {[info exists ::fimp_swpips($site)]} { set pips $::fimp_swpips($site) }
        set s [get_sites -quiet $site]
        if {$s eq ""} { incr nbad; continue }
        set have {}
        foreach p [get_site_pips -quiet -of_objects $s -filter {IS_USED}] { lappend have [lindex [split $p /] end] }
        set miss {}
        set man [info exists manual($site)]
        foreach p $pips { if {$p ne "PRECYINIT:CIN" && !(!$man && [string match {?USED:0} $p]) && [lsearch -exact $have $p] < 0} { lappend miss $p } }
        if {[llength $miss]} { incr nbad; puts $vf "MISS $site {$miss} have {$have}" } else { incr nok }
    }
    puts $vf "SUMMARY sites [expr {$nok + $nbad}] ours $nok diff $nbad"
    close $vf
    return $nbad
}

proc dump_routes {fn} {
    set f [open $fn w]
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
    close $f
}

proc free_const_ram_inputs {src out} {
    set f [open $out/netlist_edits.txt w]
    set n 0
    foreach line [read_lines $src/ram_free.txt] {
        lassign $line m pn other
        set p [get_pins -quiet "$m/$pn"]
        if {$p eq ""} { puts $f "nopin $m/$pn"; continue }
        set net [get_nets -quiet -of_objects $p]
        if {$net ne ""} {
            if {[catch { disconnect_net -objects $p } err]} { puts $f "fail $p $err"; continue }
            puts $f "disconnected $p ($net)"
            incr n
        }
        if {$other ne ""} {
            set onet [get_nets -quiet -of_objects [get_pins -quiet $other]]
            if {$onet eq "" || [catch { connect_net -net $onet -objects $p } err]} { puts $f "connect_fail $p $other"; continue }
            puts $f "connected $p to $onet (the net nextpnr has on that pin)"
        }
    }
    close $f
    return $n
}

proc retry_failed_placements {src out} {
    set lf [open $out/place_log.txt a]
    set again 0
    foreach line [read_lines $src/place.txt] {
        lassign $line cell loc
        set c [get_cells -quiet $cell]
        if {$c eq "" || [get_property STATUS $c] ne "UNPLACED"} { continue }
        if {[catch { place_cell $c $loc } err]} { puts $lf "refail $cell $loc [string map {"\n" " "} $err]"; continue }
        set_property IS_LOC_FIXED 1 $c
        set_property IS_BEL_FIXED 1 $c
        incr again
        incr ::fimp_bad(place) -1
    }
    puts $lf "placed_after_sitepips $again"
    close $lf
}

proc verify_placement {src out} {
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
    puts $vf "SUMMARY moved $bad"
    close $vf
    return $bad
}

proc route_retry {rf log cmd} {
    for {set round 0} {$round < 5} {incr round} {
        set rc [catch { uplevel #0 $cmd } rerr]
        set blk {}
        if {[file exists $log]} {
            set f [open $log]; set txt [read $f]; close $f
            foreach {m n} [regexp -all -inline {Route 35-341\] Fixed routing constraint on net (\S+) conflicts} $txt] {
                if {![info exists ::fimp_unfixed($n)] && [lsearch -exact $blk $n] < 0} { lappend blk $n }
            }
        }
        if {!$rc && [llength $blk] == 0} { puts $rf "ok round $round: $cmd"; return 1 }
        puts $rf "round $round: $cmd rc $rc: [llength $blk] blocking nets [string map {"\n" " "} [string range $rerr 0 200]]"
        if {[llength $blk] == 0} { return [expr {!$rc}] }
        foreach n $blk {
            set ::fimp_unfixed($n) 1
            incr ::fimp_bad(unfixed)
            set net [get_nets -quiet $n]
            if {$net eq ""} { continue }
            set_property IS_ROUTE_FIXED 0 $net
            catch { route_design -unroute -nets $net }
            puts $rf "unfixed $n"
        }
    }
    return 0
}

proc split_dump {out} {
    set f [open $out/split_sinks.txt w]
    foreach n [lsort -unique [concat [array names ::fimp_split] [array names ::fimp_roots]]] {
        foreach d [get_net_delays -quiet -of_objects [get_nets $n]] {
            set tp [get_property -quiet TO_PIN $d]
            puts $f "[expr {[info exists ::fimp_badpin($tp)] ? {VIVADO} : {OURS}}]\t$n\t$tp\t[get_property -quiet SLOW_MAX $d]\t[get_property -quiet FAST_MIN $d]"
        }
    }
    close $f
    set seq [get_cells -hierarchical -filter {IS_SEQUENTIAL && REF_NAME != ICAPE2}]
    set wns [get_property SLACK [lindex [get_timing_paths -setup -max_paths 1 -from $seq -to $seq] 0]]
    set whs [get_property SLACK [lindex [get_timing_paths -hold -max_paths 1 -from $seq -to $seq] 0]]
    set f [open $out/split_paths.txt w]
    foreach {typ lim} [list setup [expr {$wns + 1.5}] hold [expr {$whs + 0.5}]] {
        set ps [get_timing_paths -$typ -from $seq -to $seq -max_paths 30000 -nworst 5 -slack_lesser_than $lim]
        array unset epn
        array unset epbad
        array unset epo
        foreach q $ps {
            set bad {}
            set qpins [get_pins -quiet -of_objects $q]
            foreach qp $qpins { if {[info exists ::fimp_badpin($qp)]} { lappend bad $qp } }
            set ep [get_property ENDPOINT_PIN $q]
            puts $f "$typ\t[get_property SLACK $q]\t$ep\t[llength $bad]\t$bad\t[get_property STARTPOINT_PIN $q]"
            set epo($ep) [lindex $qpins end]
            incr epn($ep)
            if {[llength $bad]} { incr epbad($ep) }
        }
        puts $f "LIMIT\t$typ\t$lim\t[llength $ps]"
        foreach ep [array names epn] {
            if {$epn($ep) < 5 || ![info exists epbad($ep)] || $epbad($ep) < $epn($ep)} { continue }
            set last none
            set found 0
            set depth [expr {[info exists ::env(FIMP_CLEAN_DEPTH)] ? $::env(FIMP_CLEAN_DEPTH) : 200}]
            foreach q [get_timing_paths -$typ -from $seq -to $epo($ep) -max_paths $depth -nworst $depth] {
                set last [get_property SLACK $q]
                set nb 0
                foreach qp [get_pins -quiet -of_objects $q] { if {[info exists ::fimp_badpin($qp)]} { incr nb } }
                if {$nb == 0} { set found 1; break }
            }
            puts $f "c$typ\t$last\t$ep\t[expr {$found ? {clean} : {none}}]"
        }
    }
    set bp [get_pins -quiet [array names ::fimp_badpin]]
    if {[llength $bp]} {
        foreach {typ lim} [list setup [expr {$wns + 1.5}] hold [expr {$whs + 0.5}]] {
            set ps [get_timing_paths -$typ -through $bp -from $seq -to $seq -max_paths 30000 -nworst 10 -slack_lesser_than $lim]
            foreach q $ps {
                set bad {}
                foreach qp [get_pins -quiet -of_objects $q] { if {[info exists ::fimp_badpin($qp)]} { lappend bad $qp } }
                puts $f "t$typ\t[get_property SLACK $q]\t[get_property ENDPOINT_PIN $q]\t[llength $bad]\t$bad\t[get_property STARTPOINT_PIN $q]"
            }
            puts $f "LIMIT\tt$typ\t$lim\t[llength $ps]"
        }
        foreach p $bp {
            foreach typ {setup hold} {
                set q [get_timing_paths -quiet -$typ -through $p -from $seq -to $seq -max_paths 1 -nworst 1]
                puts $f "p$typ\t[expr {[llength $q] ? [get_property SLACK $q] : {none}}]\t$p"
            }
        }
    }
    set icap [get_cells -quiet -hierarchical -filter {REF_NAME == ICAPE2}]
    if {[llength $icap]} {
        set all [get_cells -hierarchical -filter {IS_SEQUENTIAL}]
        set fw [get_property SLACK [lindex [get_timing_paths -setup -max_paths 1] 0]]
        set fh [get_property SLACK [lindex [get_timing_paths -hold -max_paths 1] 0]]
        foreach {typ lim} [list setup [expr {$fw + 1.5}] hold [expr {$fh + 1.5}]] {
            set ps [concat [get_timing_paths -quiet -$typ -from $icap -to $all -max_paths 30000 -nworst 10 -slack_lesser_than $lim] \
                           [get_timing_paths -quiet -$typ -from $all -to $icap -max_paths 30000 -nworst 10 -slack_lesser_than $lim]]
            foreach q $ps {
                set bad {}
                foreach qp [get_pins -quiet -of_objects $q] { if {[info exists ::fimp_badpin($qp)]} { lappend bad $qp } }
                puts $f "i$typ\t[get_property SLACK $q]\t[get_property ENDPOINT_PIN $q]\t[llength $bad]\t$bad\t[get_property STARTPOINT_PIN $q]"
            }
            puts $f "LIMIT\ti$typ\t$lim\t[llength $ps]"
        }
    }
    close $f
}

proc split_clean {out} {
    set f [open $out/split_clean.txt w]
    set n 0
    set nf 0
    foreach p [get_pins -quiet [array names ::fimp_badpin]] {
        set c [get_cells -of_objects $p]
        set rp [get_property REF_PIN_NAME $p]
        if {[get_property IS_SEQUENTIAL $c]} {
            set e1 1
            foreach ck [get_pins -quiet -of_objects $c -filter {IS_CLOCK}] {
                if {![catch { set_disable_timing -from [get_property REF_PIN_NAME $ck] -to $rp $c } err]} { set e1 0 }
            }
            set e2 [catch { set_disable_timing -from $rp $c } err2]
        } else {
            set e1 [catch { set_disable_timing -from $rp $c } err]
            set e2 1
        }
        if {$e1 && $e2} {
            incr nf
            puts $f "nodisable\t$p\t[string map {"\n" " "} [string range $err 0 150]]"
        } else { incr n }
    }
    set seq [get_cells -hierarchical -filter {IS_SEQUENTIAL && REF_NAME != ICAPE2}]
    foreach typ {setup hold} {
        set q [get_timing_paths -$typ -from $seq -to $seq -max_paths 1 -nworst 1]
        set nb 0
        foreach qp [get_pins -quiet -of_objects $q] { if {[info exists ::fimp_badpin($qp)]} { incr nb } }
        puts $f "clean$typ\t[expr {[llength $q] ? [get_property SLACK $q] : {none}}]\t[get_property -quiet ENDPOINT_PIN $q]\t[get_property -quiet STARTPOINT_PIN $q]\t$nb"
    }
    puts $f "disabled\t$n\tfailed\t$nf"
    close $f
}

proc fimp_top {net} {
    set t [get_property -quiet PARENT $net]
    if {$t eq "" || $t eq $net} { return $net }
    set tn [get_nets -quiet $t]
    if {$tn eq ""} { return $net }
    return $tn
}

proc verify_paths {out n} {
    set seq [get_cells -hierarchical -filter {IS_SEQUENTIAL && REF_NAME != ICAPE2}]
    set pf [open $out/verify_paths.txt w]
    set k 0
    set firstclean ""
    set nclean 0
    set firstunclean ""
    foreach p [get_timing_paths -setup -max_paths $n -nworst 1 -from $seq -to $seq] {
        incr k
        set bad {}
        foreach net [get_nets -quiet -of_objects $p] {
            set net [fimp_top $net]
            if {[info exists ::fimp_ok($net)]} { continue }
            if {[get_property TYPE $net] ne "SIGNAL"} { continue }
            if {![info exists ::fimp_nodes($net)]} { continue }
            if {[info exists ::fimp_split($net)]} { continue }
            lappend bad $net
        }
        foreach pin [get_pins -quiet -of_objects $p] {
            if {[info exists ::fimp_badpin($pin)]} { lappend bad $pin }
        }
        if {[llength $bad] == 0} {
            incr nclean
            if {$firstclean eq ""} { set firstclean "$k [get_property SLACK $p]" }
        } elseif {$firstunclean eq ""} { set firstunclean "$k [get_property SLACK $p]" }
        puts $pf "$k\t[get_property SLACK $p]\t[expr {[llength $bad] == 0}]\t$bad"
    }
    puts $pf "SUMMARY paths $k clean $nclean first_clean $firstclean first_unclean $firstunclean"
    close $pf
    return [list $k $nclean $firstclean $firstunclean]
}

proc impose_subtree {n r pips site} {
    set net [get_nets $n]
    set rc [catch {
        set_property IS_ROUTE_FIXED 0 $net
        route_design -unroute -nets $net
        set s [get_sites $site]
        set_property MANUAL_ROUTING [get_property SITE_TYPE $s] $s
        set_property SITE_PIPS $pips $s
        set_property ROUTE "\{ $::fimp_subs($n,$r) \}" $net
        set_property IS_ROUTE_FIXED 1 $net
        route_design -nets $net
        set_property MANUAL_ROUTING {} $s
    } err]
    catch { set_property MANUAL_ROUTING {} [get_sites $site] }
    set st [get_property ROUTE_STATUS $net]
    if {$rc || $st ne "ROUTED"} { return "rc $rc $st [string map {"\n" " "} [string range $err 0 150]]" }
    return ""
}

proc switch_splits {out margin} {
    set seq [get_cells -hierarchical -filter {IS_SEQUENTIAL && REF_NAME != ICAPE2}]
    set paths [get_timing_paths -setup -max_paths 200 -nworst 1 -from $seq -to $seq]
    if {[llength $paths] == 0} { return 0 }
    set wns [get_property SLACK [lindex $paths 0]]
    set todo {}
    foreach p $paths {
        if {[get_property SLACK $p] > $wns + $margin} { break }
        foreach pin [get_pins -quiet -of_objects $p] {
            if {![info exists ::fimp_badpin($pin)]} { continue }
            set n [get_nets -quiet -of_objects $pin]
            if {$n ne "" && $::fimp_lr} { set n [fimp_top $n] }
            if {$n ne "" && [info exists ::fimp_roots($n)] && ![info exists ::fimp_switched($n)] && [lsearch -exact $todo $n] < 0} { lappend todo $n }
        }
    }
    set rf [open $out/route_log.txt a]
    set k 0
    foreach n $todo {
        set ::fimp_switched($n) 1
        set other ""
        foreach r $::fimp_roots($n) { if {$r ne $::fimp_root($n)} { set other $r; break } }
        set drv [get_pins -quiet -leaf -of_objects [get_nets $n] -filter {DIRECTION == OUT}]
        set c [get_cells -of_objects $drv]
        set site [get_property LOC $c]
        set L [string index [lindex [split [get_property BEL $c] .] end] 0]
        if {$other eq "" || ![info exists ::fimp_sitelist($site)]} { puts $rf "switch_skip $n"; continue }
        set pips $::fimp_sitelist($site)
        if {[string match "*MUX" $other]} {
            set pips [lsearch -all -inline -not -exact $pips ${L}USED:0]
            if {[lsearch -exact $pips ${L}OUTMUX:O6] < 0} { lappend pips ${L}OUTMUX:O6 }
        } else {
            set pips [lsearch -all -inline -not -exact $pips ${L}OUTMUX:O6]
            if {[lsearch -exact $pips ${L}USED:0] < 0} { lappend pips ${L}USED:0 }
        }
        set old $::fimp_root($n)
        set oldpips [expr {[info exists ::fimp_swpips($site)] ? $::fimp_swpips($site) : $::fimp_sitelist($site)}]
        set err [impose_subtree $n $other $pips $site]
        if {$err eq ""} {
            set ::fimp_swpips($site) $pips
            set ::fimp_multi($n) [lsort -unique [regexp -all -inline {[^\s\{\}]+} $::fimp_subs($n,$other)]]
            set ::fimp_subpips($n) [subtree_pips $::fimp_allpips($n) $::fimp_multi($n)]
            set ::fimp_root($n) $other
            puts $rf "switched $n to $other: rc 0 [get_property ROUTE_STATUS [get_nets $n]]"
            incr k
        } else {
            set err2 [impose_subtree $n $old $oldpips $site]
            puts $rf "switch_failed $n to $other ($err), restored $old: [expr {$err2 eq {} ? {ok} : $err2}] [get_property ROUTE_STATUS [get_nets $n]]"
        }
    }
    close $rf
    return $k
}

proc fimp_one {src out top} {
    array unset ::nodecache
    array unset ::fimp_bad
    array unset ::fimp_pending
    array unset ::fimp_multi
    array unset ::fimp_unfixed
    array unset ::fimp_nodes
    array unset ::fimp_ok
    array unset ::fimp_split
    array unset ::fimp_badpin
    array unset ::fimp_subs
    array unset ::fimp_roots
    array unset ::fimp_root
    array unset ::fimp_switched
    array unset ::fimp_sitelist
    array unset ::fimp_swpips
    array unset ::fimp_pips
    array unset ::fimp_pipdiff
    array unset ::fimp_allpips
    array unset ::fimp_subpips
    array unset ::fimp_pipstr
    set_param tcl.collectionResultDisplayLimit 0
    set ::fimp_lr [file exists $src/macros_lr.txt]
    foreach k {place sitepips nonet badpips multiroot unfixed} { set ::fimp_bad($k) 0 }
    set tf [open $out/times.txt w]
    create_project -in_memory -part $::CONFIG_PART
    file copy -force $src/netlist.edf $out/$top.edf
    read_edif $out/$top.edf
    link_design -top $top -part $::CONFIG_PART
    read_xdc $src/constraints.xdc
    step $tf netlist { set nd [free_const_ram_inputs $src $out] }
    step $tf place { place_fixed $src $out }
    step $tf sitepips {
        set_site_pips $src $out
        retry_failed_placements $src $out
        if {[catch { place_design -no_psip } perr]} {
            set lf [open $out/place_log.txt a]
            puts $lf "place_design: [string map [list "\n" " "] $perr]"
            close $lf
        }
    }
    set ::fimp_exact [expr {[info exists ::env(FIMP_ROUTES)] && $::env(FIMP_ROUTES) in {0 free}}]
    set ::fimp_free [expr {[info exists ::env(FIMP_ROUTES)] && $::env(FIMP_ROUTES) eq "free"}]
    set ::fimp_nets {}
    if {!$::fimp_exact} { step $tf setroute { set_routes $src $out } }
    set rf [open $out/route_log.txt a]
    set rest [concat [array names ::fimp_multi] [array names ::fimp_pending]]
    set ::fimp_nconflict 0
    if {![llength $rest]} {
        set rest [get_property -quiet NAME [get_nets -quiet -hierarchical -top_net_of_hierarchical_group -filter {ROUTE_STATUS == CONFLICTS}]]
        set ::fimp_nconflict [llength $rest]
    }
    set rok 1
    if {[array size ::fimp_multi]} { catch { set_property IS_ROUTE_FIXED 1 [get_nets [array names ::fimp_multi]] } }
    if {[llength $rest]} {
        step $tf route { set rok [route_retry $rf [file dirname $out]/vivado_[file tail $out].log [list route_design -nets [get_nets $rest]]] }
        set left {}
        foreach n $rest { if {[get_property ROUTE_STATUS [get_nets $n]] ne "ROUTED"} { lappend left $n } }
        if {[llength $left]} {
            puts $rf "incomplete after route_design: [llength $left] nets, unfixed and routed again"
            set_property IS_ROUTE_FIXED 0 [get_nets $left]
            set rok [route_retry $rf [file dirname $out]/vivado_[file tail $out].log [list route_design -nets [get_nets $left]]]
        }
    }
    close $rf
    step $tf release {
        foreach line [read_lines $src/sitepips.txt] {
            set s [get_sites -quiet [lindex $line 0]]
            if {$s ne "" && [get_property MANUAL_ROUTING $s] ne ""} {
                set_property MANUAL_ROUTING {} $s
            }
        }
    }
    if {$::fimp_exact} {
        set rf [open $out/route_log.txt a]
        step $tf route { set rok [route_retry $rf [file dirname $out]/vivado_[file tail $out].log {route_design}] }
        close $rf
    }
    set msw [expr {[info exists ::env(FIMP_SPLIT_MARGIN)] ? $::env(FIMP_SPLIT_MARGIN) : 0.5}]
    if {!$::fimp_exact && [array size ::fimp_roots] && !([info exists ::env(FIMP_SWITCH)] && $::env(FIMP_SWITCH) eq "0")} {
        step $tf splits {
            for {set i 0} {$i < 3} {incr i} {
                verify_nets $out
                if {[switch_splits $out $msw] == 0} { break }
            }
        }
    }
    step $tf verify {
        lassign [verify_nets $out] nok nbad
        set vh [open $out/verify.txt]
        foreach line [split [read $vh] "\n"] {
            if {[string match "OURS\t*" $line]} { set ::fimp_ok([lindex [split $line "\t"] 1]) 1 }
            if {[string match "SPLIT\t*" $line]} { set ::fimp_split([lindex [split $line "\t"] 1]) 1 }
        }
        close $vh
        set spbad [expr {$::fimp_exact ? 0 : [verify_sitepips $src $out]}]
        set moved [verify_placement $src $out]
        set lrbad {}
        if {[file exists $src/macros_lr.txt]} { set lrbad [lr_verify_all $src $out] }
    }
    report_route_status -file $out/route_status.rpt
    set unrouted [llength [get_nets -quiet -hierarchical -top_net_of_hierarchical_group -filter {TYPE == SIGNAL && ROUTE_STATUS != ROUTED && ROUTE_STATUS != NOLOADS && ROUTE_STATUS != INTRASITE}]]
    report_timing_summary -file $out/timing.rpt
    report_timing -setup -max_paths 20 -nworst 1 -file $out/paths_setup.rpt
    write_slack $out/slack.txt
    set seqc [get_cells -hierarchical -filter {IS_SEQUENTIAL && REF_NAME != ICAPE2}]
    report_timing -setup -max_paths 10 -nworst 1 -from $seqc -to $seqc -file $out/paths_noicap.rpt
    set pf [open $out/paths_noicap.txt w]
    foreach p [get_timing_paths -setup -max_paths 200 -nworst 1 -from $seqc -to $seqc] {
        set pins {}
        foreach pn [get_pins -of_objects $p] { lappend pins [get_property NAME $pn] }
        puts $pf "[get_property SLACK $p]\t[get_property DATAPATH_NET_DELAY $p]\t[get_property DATAPATH_LOGIC_DELAY $p]\t[join $pins { }]"
    }
    close $pf
    lassign [verify_paths $out 200] npaths nclean firstclean firstunclean
    if {[info exists ::env(FIMP_SPLIT_DUMP)] && $::env(FIMP_SPLIT_DUMP) eq "1"} { step $tf split_dump { split_dump $out } }
    set rh [open $out/paths_noicap.rpt]; set rtxt [read $rh]; close $rh
    set est [regexp -all -nocase {estimated|unplaced|unrouted} $rtxt]
    if {![info exists ::env(FIMP_NET_DELAYS)] || $::env(FIMP_NET_DELAYS) ne "0"} {
        set df [open $out/net_delays.txt w]
        foreach n [get_nets -hierarchical -top_net_of_hierarchical_group -filter {ROUTE_STATUS != NOLOADS}] {
            catch { foreach d [get_net_delays -quiet -of_objects $n] { puts $df "[get_property -quiet TO_PIN $d]\t[get_property -quiet SLOW_MAX $d]" } }
        }
        close $df
    }
    if {[info exists ::env(FIMP_DUMP)] && $::env(FIMP_DUMP) eq "1"} { catch { dump_routes $out/routes_dump.txt } }
    set ef [open $out/verify_intrasite.txt w]
    set nintra 0
    set nest 0
    foreach n [get_nets -quiet -hierarchical -top_net_of_hierarchical_group -filter {TYPE == SIGNAL && ROUTE_STATUS != NOLOADS}] {
        if {$::fimp_exact || [info exists ::fimp_nodes($n)]} { continue }
        foreach d [get_net_delays -quiet -of_objects $n] {
            incr nintra
            set v [get_property -quiet SLOW_MAX $d]
            if {$v ne "" && $v > 300} { incr nest; puts $ef "ESTIMATE\t$n\t[get_property -quiet TO_PIN $d]\t$v\t[get_property ROUTE_STATUS $n]" }
        }
    }
    puts $ef "SUMMARY sinks $nintra above_300ps $nest"
    close $ef
    set reasons {}
    if {$nest} { lappend reasons "$nest sinks of site-internal nets with an estimated delay" }
    if {$nbad} { lappend reasons "$nbad of [expr {$nok + $nbad}] nets not on our pips" }
    if {$spbad} { lappend reasons "$spbad sites with other site pips" }
    if {$moved} { lappend reasons "$moved cells not on our bel" }
    if {[llength $lrbad]} {
        lassign $lrbad lrc lrm lru lrx
        if {$lrm + $lru + $lrx} { lappend reasons "leaf cells: $lrm moved, $lru placed by Vivado, $lrx missing of $lrc (verify_all.txt)" }
    }
    if {$unrouted} { lappend reasons "$unrouted signal nets not routed" }
    if {$est} { lappend reasons "$est estimated/unrouted marks in the worst-path report" }
    if {!$rok && $unrouted != 0} { lappend reasons "route_design of the remaining nets failed" }
    foreach k {nonet badpips} { if {$::fimp_bad($k)} { lappend reasons "$k $::fimp_bad($k)" } }
    lappend reasons {*}[o6tile_reasons]
    set margin [expr {[info exists ::env(FIMP_SPLIT_MARGIN)] ? $::env(FIMP_SPLIT_MARGIN) : 0.5}]
    set wns [get_property SLACK [lindex [get_timing_paths -setup -max_paths 1 -nworst 1 -from $seqc -to $seqc] 0]]
    set constu [llength [get_nets -quiet -hierarchical -top_net_of_hierarchical_group -filter {(TYPE == GROUND || TYPE == POWER) && ROUTE_STATUS != ROUTED && ROUTE_STATUS != NOLOADS && ROUTE_STATUS != INTRASITE}]]
    set vf [open $out/verdict.txt w]
    if {[llength $reasons]} {
        puts $vf "INVALID [join $reasons {; }]"
    } elseif {$::fimp_nsplit == 0} {
        puts $vf [expr {$::fimp_exact ? "FAITHFUL_PLACEMENT every cell on our bel, Vivado routes" : "FAITHFUL every net on our pips"}]
    } elseif {$firstunclean eq "" || [lindex $firstunclean 1] > $wns + $margin} {
        puts $vf "FAITHFUL_FMAX $::fimp_nsplit split nets ([array size ::fimp_badpin] sinks Vivado-routed), none on a path within $margin ns of WNS"
    } else {
        puts $vf "INVALID_FMAX $::fimp_nsplit split nets; a Vivado-routed sink sits on path rank [lindex $firstunclean 0] (slack [lindex $firstunclean 1], WNS $wns)"
    }
    puts $vf "nets_ours $nok nets_split $::fimp_nsplit nets_diff $nbad vivado_routed_sinks [array size ::fimp_badpin] sites_diff $spbad cells_moved $moved unrouted_signal $unrouted unrouted_const_nets $constu ram_inputs_edited $nd first_route_failed [expr {!$rok}] pip_alias_nets $::fimp_nalias mux_groups_placed [dict get $::fimp_mux placed] mux_groups_fallback [dict get $::fimp_mux fallback] mux_groups_failed [dict get $::fimp_mux failed] chained_nets $::fimp_nchained conflicts_to_route_design $::fimp_nconflict[expr {[o6tile_on] && [info exists ::fimp_no6tile] ? " o6exit_tile_nets $::fimp_no6tile o6exit_tile_failed $::fimp_no6fail o6exit_imposed [array size ::fimp_o6acc]" : ""}][expr {[o6tile_ignored] ? " o6exit_tile_ignored 1" : ""}]"
    puts $vf "worst_paths $npaths clean $nclean first_clean_rank_slack $firstclean first_unclean_rank_slack $firstunclean wns_noicap $wns"
    if {[llength $lrbad]} { puts $vf "leaf_cells checked [lindex $lrbad 0] moved [lindex $lrbad 1] vivado_placed [lindex $lrbad 2] missing [lindex $lrbad 3]" }
    close $vf
    if {![info exists ::env(FIMP_DCP)] || $::env(FIMP_DCP) ne "0"} { step $tf dcp { write_checkpoint -force $out/fimp.dcp } }
    if {[info exists ::env(FIMP_SPLIT_DUMP)] && $::env(FIMP_SPLIT_DUMP) eq "1" && [array size ::fimp_badpin]} { step $tf split_clean { split_clean $out } }
    close $tf
}

if {![info exists ::FIMP_LIB_ONLY]} {
    if {[catch { o6exit_value } err]} { puts "ERROR $err"; exit 2 }
    puts "description: [fimp_desc]"
    file mkdir $CONFIG_OUTROOT
    foreach name $CONFIG_NAMES {
        set src $CONFIG_SRCROOT/$name
        set out $CONFIG_OUTROOT/$name
        file mkdir $out
        if {[file exists $out/status.txt]} { puts "skip: $out/status.txt exists"; continue }
        if {[file exists [file join $::tcl_run_dir tcl_md5.txt]]} {
            file copy -force [file join $::tcl_run_dir tcl_md5.txt] [file join $out tcl_md5.txt]
        }
        set df [open $out/fimp_desc.txt w]
        puts $df [fimp_desc]
        close $df
        set top [string trim [read [open $src/top.txt]]]
        set ::cur_step read
        set rc [catch { fimp_one $src $out $top } err]
        set sf [open $out/status.txt w]
        puts $sf "rc $rc"
        if {$rc} {
            puts $sf "step $::cur_step"
            puts $sf "error $err"
            if {![file exists $out/verdict.txt]} { set vf [open $out/verdict.txt w]; puts $vf "INVALID run failed in $::cur_step"; close $vf }
        }
        close $sf
        catch { close_project }
    }
    set fh [open $CONFIG_OUTROOT/version.txt w]
    puts $fh [version]
    close $fh
}
