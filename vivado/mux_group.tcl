
proc xf_class {loc} {
    set b [lindex [split $loc /] end]
    if {[regexp {^[A-D][56]LUT$} $b]} { return 1 }
    if {[regexp {^F[78][A-D]?MUX$} $b]} { return 2 }
    if {$b eq "CARRY4"} { return 3 }
    return 4
}

proc xf_mux_members {lines} {
    set muxes {}
    foreach line $lines {
        lassign [split [lindex $line 1] /] site b
        if {[regexp {^F[78][A-D]?MUX$} $b]} { dict lappend muxes $site $b }
    }
    set member {}
    dict for {site bels} $muxes {
        set lb {}
        if {"F8MUX" in $bels} {
            set lb {A6LUT B6LUT C6LUT D6LUT}
        } else {
            if {"F7AMUX" in $bels} { lappend lb A6LUT B6LUT }
            if {"F7BMUX" in $bels} { lappend lb C6LUT D6LUT }
        }
        foreach b [concat $lb $bels] { dict set member $site/$b $site }
    }
    return $member
}

proc xf_carry_members {lines} {
    set bysite {}
    set cellloc {}
    foreach line $lines {
        set site [lindex [split [lindex $line 1] /] 0]
        dict lappend bysite $site $line
        dict set cellloc [lindex $line 0] [lindex $line 1]
    }
    set member {}
    foreach line $lines {
        lassign $line cell loc
        lassign [split $loc /] site b
        if {$b ne "CARRY4"} { continue }
        set c [get_cells -quiet $cell]
        if {$c eq ""} { continue }
        set hit 0
        foreach p [get_pins -quiet -of_objects $c] {
            if {![regexp {^DI\[([0-3])\]$} [get_property REF_PIN_NAME $p] -> k]} { continue }
            set letter [lindex {A B C D} $k]
            set n [get_nets -quiet -of_objects $p]
            if {$n eq ""} { continue }
            foreach d [get_pins -quiet -leaf -of_objects $n -filter {DIRECTION == OUT}] {
                set dc [get_cells -quiet -of_objects $d]
                if {$dc eq "" || [get_property REF_NAME $dc] in {GND VCC}} { continue }
                set dn [get_property NAME $dc]
                if {![dict exists $cellloc $dn] || [dict get $cellloc $dn] ne "$site/${letter}5LUT"} { set hit 1 }
            }
        }
        if {$hit} { foreach l [dict get $bysite $site] { dict set member [lindex $l 1] $site } }
    }
    return $member
}

proc xf_place_group {gl lf} {
    set pairs {}
    set cells {}
    set site [lindex [split [lindex $gl 0 1] /] 0]
    foreach l $gl {
        lassign $l cell loc
        set c [get_cells -quiet $cell]
        if {$c eq ""} { puts $lf "missing $cell"; continue }
        lappend pairs $c $loc
        lappend cells $c
    }
    if {![catch { place_cell {*}$pairs } err]} {
        puts $lf "xf_group $site [llength $cells] together"
        return [list $cells {} together]
    }
    puts $lf "xf_group_refused $site [string map {"\n" " "} $err]"
    foreach c $cells { if {[get_property IS_PLACED $c]} { catch { unplace_cell $c } } }
    set muxl {}
    set lutl {}
    foreach l $gl { if {[xf_class [lindex $l 1]] == 2} { lappend muxl $l } else { lappend lutl $l } }
    set ok {}
    set bad {}
    foreach l [concat [lsort -index 1 -decreasing $muxl] $lutl] {
        lassign $l cell loc
        set c [get_cells -quiet $cell]
        if {$c eq ""} { continue }
        if {[catch { place_cell $c $loc } e]} { lappend bad [list $cell $loc [string map {"\n" " "} $e]] } else { lappend ok $c }
    }
    puts $lf "xf_group $site [llength $ok] muxes_first refused [llength $bad]"
    return [list $ok $bad muxes_first]
}
