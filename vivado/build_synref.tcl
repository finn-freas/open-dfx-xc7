set CONFIG_PART    xc7a35tcsg324-1
set CONFIG_SRCROOT [lindex $argv 0]
set CONFIG_OUTROOT [lindex $argv 1]
set CONFIG_NAMES   [lrange $argv 2 end]
set CONFIG_NPATHS  2000
set CONFIG_RAMPROPS {DOA_REG DOB_REG RAM_MODE READ_WIDTH_A READ_WIDTH_B WRITE_MODE_A WRITE_MODE_B}
set CONFIG_DSPPROPS {AREG BREG ACASCREG BCASCREG CREG DREG ADREG MREG PREG OPMODEREG ALUMODEREG CARRYINREG INMODEREG USE_MULT A_INPUT B_INPUT}

proc dump_paths {fname npaths} {
    set wf [open $fname w]
    foreach p [get_timing_paths -setup -max_paths $npaths -nworst 1 -unique_pins] {
        set cells [get_cells -quiet -of_objects $p]
        puts $wf [format "%s %s %s %s %s %s %s %s %s %s %s" [get_property SLACK $p] [get_property REQUIREMENT $p] \
            [get_property LOGIC_LEVELS $p] [llength [filter -quiet $cells {REF_NAME =~ LUT*}]] \
            [llength [filter -quiet $cells {REF_NAME == CARRY4}]] [llength [filter -quiet $cells {REF_NAME =~ MUXF*}]] \
            [get_property DATAPATH_DELAY $p] [get_property DATAPATH_LOGIC_DELAY $p] [get_property DATAPATH_NET_DELAY $p] \
            [get_property STARTPOINT_PIN $p] [get_property ENDPOINT_PIN $p]]
    }
    close $wf
}

file mkdir $CONFIG_OUTROOT
foreach name $CONFIG_NAMES {
    set src $CONFIG_SRCROOT/$name
    set out $CONFIG_OUTROOT/$name
    file mkdir $out
    if {[file exists $out/status.txt]} { puts "skip: $out/status.txt exists"; continue }
    set step read
    set t0 [clock seconds]
    set rc [catch {
        create_project -in_memory -part $CONFIG_PART
        cd $src
        set top [string trim [read [open $src/top.txt]]]
        foreach f [concat [glob -nocomplain $src/*.v] [glob -nocomplain $src/*.sv]] { read_verilog -sv $f }
        read_xdc [glob $src/*.xdc]
        set step synth
        synth_design -top $top -part $CONFIG_PART
        report_utilization -file $out/synth_util.rpt
        set step opt
        opt_design
        report_utilization -file $out/opt_util.rpt
        set step reports
        report_design_analysis -logic_level_distribution -logic_level_dist_paths 5000 -file $out/opt_lld.rpt
        dump_paths $out/opt_paths.txt $CONFIG_NPATHS
        set wf [open $out/hard_regs.txt w]
        foreach c [get_cells -quiet -hier -filter {REF_NAME =~ RAMB*}] {
            set l [list [get_property NAME $c] [get_property REF_NAME $c]]
            foreach p $CONFIG_RAMPROPS { lappend l $p=[get_property $p $c] }
            puts $wf [join $l "\t"]
        }
        foreach c [get_cells -quiet -hier -filter {REF_NAME == DSP48E1}] {
            set l [list [get_property NAME $c] DSP48E1]
            foreach p $CONFIG_DSPPROPS { lappend l $p=[get_property $p $c] }
            puts $wf [join $l "\t"]
        }
        close $wf
        set wf [open $out/refs.txt w]
        foreach c [get_cells -quiet -hier -filter {IS_PRIMITIVE}] { puts $wf "[get_property REF_NAME $c]\t[get_property NAME $c]" }
        close $wf
        set step netlist
        write_verilog -force -mode design $out/netlist.v
        write_edif -force $out/netlist.edf
    } msg]
    set sf [open $out/status.txt w]
    puts $sf "rc $rc"
    puts $sf "step $step"
    puts $sf "seconds [expr {[clock seconds] - $t0}]"
    if {$rc} { puts $sf $msg }
    close $sf
    catch { close_project }
}
