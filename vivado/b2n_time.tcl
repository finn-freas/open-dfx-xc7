set src [lindex $argv 0]
set out [lindex $argv 1]
set top [lindex $argv 2]
set part [lindex $argv 3]
file mkdir $out
set t0 [clock seconds]
set tcl_md5 [file join [file dirname [file normalize [info script]]] tcl_md5.txt]
if {[file exists $tcl_md5]} { file copy -force $tcl_md5 [file join $out tcl_md5.txt] }
set_param tcl.collectionResultDisplayLimit 0
create_project -in_memory -part $part
read_verilog $src/design.v
synth_design -top $top -part $part -flatten_hierarchy none -no_lc -no_srlextract -keep_equivalent_registers \
    -resource_sharing off -fsm_extraction off -shreg_min_size 1000 -max_dsp 0 -max_bram 0 -max_uram 0
read_xdc $src/constraints.xdc
source $src/design.xdc
set_property IS_ENABLED 0 [get_drc_checks {LUTLP-1}]

set f [open $out/cells_loaded.txt w]
foreach c [lsort [get_cells]] {
    set init [get_property -quiet INIT $c]
    puts $f "$c\t[get_property REF_NAME $c]\t$init"
}
close $f

set f [open $out/gate_vivado.txt w]
set bad 0
foreach n [get_nets -hier -filter {TYPE != POWER && TYPE != GROUND}] {
    set s [get_property ROUTE_STATUS $n]
    if {$s ni {ROUTED INTRASITE NOLOADS}} { puts $f "signal_net $s $n"; incr bad }
}
set unpl [get_cells -hier -filter {IS_PRIMITIVE && STATUS == UNPLACED && REF_NAME != GND && REF_NAME != VCC}]
foreach c $unpl { puts $f "unplaced $c [get_property REF_NAME $c]"; incr bad }
set constpins 0
set cf [open $out/route_status_const.rpt w]
foreach n [get_nets -quiet -hierarchical -top_net_of_hierarchical_group -filter {(TYPE == POWER || TYPE == GROUND) && ROUTE_STATUS != ROUTED}] {
    set rpt [report_route_status -of_objects $n -show_all -return_string]
    puts $cf $rpt
    foreach tok [regexp -all -inline {\S+/\S+} $rpt] {
        set p [get_pins -quiet $tok]
        if {[llength $p] != 1} continue
        set rn [get_property REF_NAME [get_cells -of_objects $p]]
        if {[string match LUT* $rn]} { incr constpins } else { puts $f "const_pin_unrouted $n $p $rn"; incr bad }
    }
}
close $cf
puts $f "summary bad $bad const_lut_input_pins_unrouted $constpins"
close $f
report_route_status -file $out/route_status.rpt
set f [open $out/pips_all.txt w]
foreach n [get_nets -quiet -hierarchical -top_net_of_hierarchical_group] {
    set ps [get_pips -quiet -of_objects $n]
    if {[llength $ps]} { puts $f "$n\t[join $ps { }]" }
}
close $f

proc slack_of {paths} {
    if {[llength $paths] == 0} { return "none" }
    return [get_property SLACK [lindex $paths 0]]
}
set seq [get_cells -hierarchical -filter {IS_SEQUENTIAL && REF_NAME != ICAPE2}]
set f [open $out/slack.txt w]
puts $f "wns [slack_of [get_timing_paths -setup -max_paths 1]]"
puts $f "whs [slack_of [get_timing_paths -hold -max_paths 1]]"
set p [get_timing_paths -setup -max_paths 1 -from $seq -to $seq]
puts $f "wns_noicap [slack_of $p]"
puts $f "whs_noicap [slack_of [get_timing_paths -hold -max_paths 1 -from $seq -to $seq]]"
if {[llength $p]} { puts $f "noicap_path [get_property STARTPOINT_PIN $p] [get_property ENDPOINT_PIN $p]" }
close $f
proc pathlist {fn typ seq} {
    set f [open $fn w]
    puts $f "slack\tdatapath\tstart_pin\tstart_site\tstart_bel\tend_pin\tend_site\tend_bel\tlevels"
    foreach p [get_timing_paths -$typ -max_paths 200 -nworst 1 -from $seq -to $seq] {
        set sp [get_property STARTPOINT_PIN $p]
        set ep [get_property ENDPOINT_PIN $p]
        set sc [get_cells -of_objects $sp -quiet]
        set ec [get_cells -of_objects $ep -quiet]
        puts $f "[get_property SLACK $p]\t[get_property DATAPATH_DELAY $p]\t$sp\t[get_property -quiet LOC $sc]\t[get_property -quiet BEL $sc]\t$ep\t[get_property -quiet LOC $ec]\t[get_property -quiet BEL $ec]\t[get_property LOGIC_LEVELS $p]"
    }
    close $f
}
pathlist $out/paths_setup.tsv setup $seq
pathlist $out/paths_hold.tsv hold $seq
report_timing_summary -file $out/timing.rpt
report_timing -setup -max_paths 10 -nworst 1 -from $seq -to $seq -file $out/paths_noicap.rpt
if {[file exists $src/probe.txt]} {
    set pf [open $src/probe.txt]
    set pd [open $out/pips_probe.txt w]
    foreach p [split [read $pf] "\n"] {
        set p [string trim $p]
        if {$p eq ""} continue
        report_timing -setup -to [get_pins $p] -max_paths 1 -nworst 1 -input_pins -file $out/paths_probe.rpt -append
        set tp [get_timing_paths -setup -to [get_pins $p] -max_paths 1 -nworst 1]
        foreach n [get_nets -quiet -of_objects $tp] {
            puts $pd "net\t$p\t$n\t[lsort [get_pips -quiet -of_objects $n]]"
        }
    }
    close $pf
    close $pd
}
set f [open $out/status.txt w]; puts $f "rc 0 secs [expr {[clock seconds] - $t0}]"; close $f
