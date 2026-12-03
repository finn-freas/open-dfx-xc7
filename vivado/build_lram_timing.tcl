set workroot [lindex $argv 0]

proc lr_cells {reftypes} {
    set cells {}
    foreach pat [split $reftypes +] {
        foreach c [get_cells -quiet -hierarchical -filter "REF_NAME =~ $pat"] { lappend cells $c }
    }
    return $cells
}

proc lr_dump_arcs {fn cells} {
    set f [open $fn w]
    foreach c $cells {
        set arcs [get_timing_arcs -quiet -of_objects $c]
        puts $f "CELL\t$c\t[get_property REF_NAME $c]\t[get_property LOC $c]\t[get_property BEL $c]\t[llength $arcs]"
        if {![llength $arcs]} { continue }
        set props [list_property [lindex $arcs 0]]
        puts $f "PROPS\t[join $props \t]"
        foreach a $arcs {
            set row {}
            foreach p $props { if {[catch { lappend row [get_property $p $a] }]} { lappend row ? } }
            puts $f "ARC\t[join $row \t]"
        }
    }
    close $f
}

proc lr_dump_pins {fn cells} {
    set f [open $fn w]
    foreach c $cells {
        foreach p [get_pins -quiet -of_objects $c] {
            set bp [get_bel_pins -quiet -of_objects $p]
            set net [get_nets -quiet -of_objects $p]
            puts $f "PIN\t$c\t[get_property REF_NAME $c]\t[get_property BEL $c]\t[get_property REF_PIN_NAME $p]\t[get_property DIRECTION $p]\t[join $bp ,]\t$net"
        }
    }
    close $f
}

proc lr_dump_nets {fn cells} {
    set f [open $fn w]
    puts $f "PIN	DIR	NET	FROM	TO	SLOW_MAX	FAST_MIN"
    foreach c $cells {
        foreach p [get_pins -quiet -of_objects $c] {
            set n [get_nets -quiet -of_objects $p]
            if {$n eq ""} { continue }
            set dir [get_property DIRECTION $p]
            if {[catch {
                if {$dir eq "IN"} {
                    set ds [get_net_delays -quiet -of_objects $n -to $p]
                } else {
                    set ds [get_net_delays -quiet -of_objects $n]
                }
                foreach d $ds {
                    puts $f "$p	$dir	$n	[get_property -quiet FROM_PIN $d]	[get_property -quiet TO_PIN $d]	[get_property -quiet SLOW_MAX $d]	[get_property -quiet FAST_MIN $d]"
                }
            } err]} { puts $f "$p	$dir	$n	ERROR $err" }
        }
    }
    close $f
}

proc lr_dump_paths {out cells} {
    set props {SLACK REQUIREMENT DATAPATH_DELAY DATAPATH_LOGIC_DELAY DATAPATH_NET_DELAY SKEW UNCERTAINTY CLOCK_PESSIMISM \
               LOGIC_LEVELS STARTPOINT_PIN ENDPOINT_PIN STARTPOINT_CLOCK ENDPOINT_CLOCK}
    foreach kind {setup hold} {
        foreach dir {from to through} {
            set f [open $out/paths_${kind}_${dir}.txt w]
            puts $f [join $props \t]
            if {[catch { set paths [get_timing_paths -quiet -$kind -$dir $cells -max_paths 5000 -nworst 1 -unique_pins] } err]} {
                puts $f "ERROR $err"
                set paths {}
            }
            foreach p $paths {
                set row {}
                foreach q $props { if {[catch { lappend row [get_property $q $p] }]} { lappend row ? } }
                puts $f [join $row \t]
            }
            close $f
            catch { report_timing -$kind -$dir $cells -max_paths 200 -nworst 1 -unique_pins -input_pins -file $out/rpt_${kind}_${dir}.txt }
        }
    }
}

set jf [open $workroot/jobs.txt]
set jobs [split [string trim [read $jf]] "\n"]
close $jf
foreach job $jobs {
    set job [string trim $job]
    if {$job eq "" || [string index $job 0] eq "#"} { continue }
    lassign $job mode name top part reftypes nets
    set src $workroot/designs/$name
    set out $workroot/out/$name
    file mkdir $out
    puts "LRT_BEGIN $name $mode"
    set rc [catch {
        if {$mode ne "synth"} { error "unknown mode $mode" }
        create_project -in_memory -part $part
        read_verilog [glob $src/*.v]
        read_xdc $src/$name.xdc
        synth_design -top $top -part $part
        if {[file exists $src/${name}_loc.xdc]} { read_xdc $src/${name}_loc.xdc }
        lr_dump_arcs $out/arcs_synth.txt [lr_cells $reftypes]
        foreach stepcmd {opt_design place_design route_design} {
            if {[catch { $stepcmd } perr]} {
                set ef [open $out/pnr_errors.txt a]
                puts $ef "$stepcmd: $perr"
                close $ef
                break
            }
        }
        set cells [lr_cells $reftypes]
        puts "LRT_CELLS $name [llength $cells]"
        lr_dump_arcs $out/arcs.txt $cells
        lr_dump_pins $out/pins.txt $cells
        lr_dump_paths $out $cells
        if {$nets eq "nets"} {
            lr_dump_nets $out/nets.txt $cells
            catch { write_checkpoint -force $out/route.dcp }
        }
        report_timing_summary -file $out/timing_summary.txt
        report_utilization -file $out/utilization.txt
    } err]
    set sf [open $out/status.txt w]
    puts $sf "rc $rc $err"
    close $sf
    puts "LRT_END $name rc $rc $err"
    catch { close_design }
    catch { close_project }
}
puts "BUILD_LRAM_TIMING_DONE"
