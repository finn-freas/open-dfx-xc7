set workroot [lindex $argv 0]

proc gt_cells {reftypes} {
    set cells {}
    foreach pat [split $reftypes +] {
        foreach c [get_cells -quiet -hierarchical -filter "REF_NAME =~ $pat"] { lappend cells $c }
    }
    return $cells
}

proc xt_dump_cells {fn} {
    set f [open $fn w]
    foreach c [get_cells -hierarchical -filter {IS_PRIMITIVE}] {
        puts $f [join [list [get_property NAME $c] [get_property REF_NAME $c] [get_property LOC $c] [get_property BEL $c]] "\t"]
    }
    close $f
}

proc gt_dump_arcs {fn cells} {
    set f [open $fn w]
    foreach c $cells {
        set arcs [get_timing_arcs -quiet -of_objects $c]
        puts $f "CELL\t$c\t[get_property REF_NAME $c]\t[get_property LOC $c]\t[llength $arcs]"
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

proc gt_dump_paths {out cells} {
    set props {SLACK REQUIREMENT DATAPATH_DELAY DATAPATH_LOGIC_DELAY DATAPATH_NET_DELAY SKEW UNCERTAINTY CLOCK_PESSIMISM \
               LOGIC_LEVELS STARTPOINT_PIN ENDPOINT_PIN STARTPOINT_CLOCK ENDPOINT_CLOCK}
    foreach kind {setup hold} {
        foreach dir {from to} {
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
            catch { report_timing -$kind -$dir $cells -max_paths 40 -nworst 1 -input_pins -file $out/rpt_${kind}_${dir}.txt }
        }
    }
}

set jf [open $workroot/jobs.txt]
set jobs [split [string trim [read $jf]] "\n"]
close $jf
foreach job $jobs {
    set job [string trim $job]
    if {$job eq "" || [string index $job 0] eq "#"} { continue }
    lassign $job mode name top part reftypes
    set src $workroot/designs/$name
    set out $workroot/out/$name
    file mkdir $out
    puts "GTT_BEGIN $name $mode"
    set rc [catch {
        if {$mode eq "dcp"} {
            open_checkpoint $src/$name.dcp
        } elseif {$mode eq "synth"} {
            create_project -in_memory -part $part
            read_verilog [glob $src/*.v]
            foreach x [glob -nocomplain $src/*.xdc] { if {[file tail $x] ne "extra.xdc"} { read_xdc $x } }
            synth_design -top $top -part $part
            gt_dump_arcs $out/arcs_synth.txt [gt_cells $reftypes]
            foreach stepcmd {opt_design place_design route_design} {
                if {[catch { $stepcmd } perr]} {
                    set ef [open $out/pnr_errors.txt a]
                    puts $ef "$stepcmd: $perr"
                    close $ef
                    break
                }
            }
            catch { report_timing -from [all_inputs] -max_paths 60 -nworst 1 -input_pins -file $out/io_in.rpt }
            catch { report_timing -hold -from [all_inputs] -max_paths 60 -nworst 1 -input_pins -file $out/io_in_hold.rpt }
            catch { report_timing -to [all_outputs] -max_paths 60 -nworst 1 -input_pins -file $out/io_out.rpt }
            catch { report_timing -hold -to [all_outputs] -max_paths 60 -nworst 1 -input_pins -file $out/io_out_hold.rpt }
            catch {
                set_property BITSTREAM.GENERAL.COMPRESS FALSE [current_design]
                write_bitstream -force $out/$name.bit
            }
        } else {
            create_project -in_memory -part $part
            file copy -force $src/netlist.edf $out/$top.edf
            read_edif $out/$top.edf
            link_design -top $top -part $part
            read_xdc $src/constraints.xdc
            set placed 0
            set missed {}
            set fixed {}
            set pf [open $src/place.txt]
            while {[gets $pf line] >= 0} {
                lassign $line cell loc
                set c [get_cells -quiet $cell]
                if {$c eq ""} { lappend missed $cell; continue }
                if {[catch { place_cell $c $loc } err]} { lappend missed "$cell $loc $err"; continue }
                incr placed
                lappend fixed $c
            }
            close $pf
            set mf [open $out/place_missed.txt w]
            puts $mf "placed $placed"
            foreach m $missed { puts $mf $m }
            close $mf
            if {[llength $fixed]} {
                set_property IS_LOC_FIXED 1 $fixed
                set_property IS_BEL_FIXED 1 $fixed
            }
            foreach stepcmd {place_design route_design} {
                if {[catch { $stepcmd } perr]} {
                    set ef [open $out/pnr_errors.txt a]
                    puts $ef "$stepcmd: $perr"
                    close $ef
                    break
                }
            }
            catch { xt_dump_cells $out/cells.txt }
        }
        if {[file exists $src/extra.xdc]} { read_xdc $src/extra.xdc }
        set cells [gt_cells $reftypes]
        puts "GTT_CELLS $name [llength $cells]"
        gt_dump_arcs $out/arcs.txt $cells
        gt_dump_paths $out $cells
        report_timing_summary -file $out/timing_summary.txt
        report_clocks -file $out/clocks.txt
    } err]
    set sf [open $out/status.txt w]
    puts $sf "rc $rc $err"
    close $sf
    puts "GTT_END $name rc $rc $err"
    catch { close_design }
    catch { close_project }
}
puts "BUILD_GT_TIMING_DONE"
