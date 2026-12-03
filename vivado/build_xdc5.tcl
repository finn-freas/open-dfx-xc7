set CONFIG_PART    xc7a35tcsg324-1
set CONFIG_SRCROOT [lindex $argv 0]
set CONFIG_OUTROOT [lindex $argv 1]
set CONFIG_NAMES   [lrange $argv 2 end]

file mkdir $CONFIG_OUTROOT

proc path_lines {fh kind paths} {
    foreach p $paths {
        puts $fh [format "%s start %s end %s sclk {%s} sedge %s eclk {%s} eedge %s req %s slack %s datapath %s skew %s exception {%s}" \
            $kind [get_property STARTPOINT_PIN $p] [get_property ENDPOINT_PIN $p] \
            [get_property -quiet STARTPOINT_CLOCK $p] [get_property -quiet STARTPOINT_CLOCK_EDGE $p] \
            [get_property -quiet ENDPOINT_CLOCK $p] [get_property -quiet ENDPOINT_CLOCK_EDGE $p] \
            [get_property REQUIREMENT $p] [get_property SLACK $p] [get_property DATAPATH_DELAY $p] \
            [get_property -quiet SKEW $p] [get_property -quiet EXCEPTION $p]]
    }
}

foreach name $CONFIG_NAMES {
    set src $CONFIG_SRCROOT/$name
    set out $CONFIG_OUTROOT/$name
    file mkdir $out
    if {[file exists $out/status.txt]} { puts "skip: $out/status.txt exists"; continue }
    puts "XDC_BEGIN $name"
    set ::cur_step read
    set rc [catch {
        create_project -in_memory -part $CONFIG_PART
        foreach f [glob -nocomplain $src/*.v] { read_verilog -sv $f }
        read_xdc [glob $src/*.xdc]
        set ::cur_step synth
        synth_design -top $name -part $CONFIG_PART
        set cf [open $out/synth_cells.txt w]
        foreach c [get_cells -hierarchical -filter {IS_PRIMITIVE}] { puts $cf [format "%s %s" [get_property REF_NAME $c] $c] }
        close $cf
        set ::cur_step opt
        opt_design
        set ::cur_step place
        place_design
        set ::cur_step route
        route_design
        set ::cur_step report
        report_timing_summary -file $out/timing.rpt
        report_clocks -file $out/clocks.rpt
        report_clock_interaction -file $out/clock_interaction.rpt
        report_exceptions -file $out/exceptions.rpt
        report_exceptions -ignored -file $out/exceptions_ignored.rpt
        check_timing -verbose -file $out/check_timing.rpt
        report_methodology -file $out/methodology.rpt
        report_timing -setup -from [all_inputs] -max_paths 100 -nworst 4 -file $out/in_setup.rpt
        report_timing -hold -from [all_inputs] -max_paths 100 -nworst 4 -file $out/in_hold.rpt
        report_timing -setup -to [all_outputs] -max_paths 100 -nworst 4 -file $out/out_setup.rpt
        report_timing -hold -to [all_outputs] -max_paths 100 -nworst 4 -file $out/out_hold.rpt
        set pf [open $out/paths.txt w]
        path_lines $pf setup [get_timing_paths -quiet -setup -max_paths 3000 -nworst 4]
        path_lines $pf hold [get_timing_paths -quiet -hold -max_paths 3000 -nworst 4]
        path_lines $pf setup_in [get_timing_paths -quiet -setup -from [all_inputs] -max_paths 300 -nworst 4]
        path_lines $pf hold_in [get_timing_paths -quiet -hold -from [all_inputs] -max_paths 300 -nworst 4]
        path_lines $pf setup_out [get_timing_paths -quiet -setup -to [all_outputs] -max_paths 300 -nworst 4]
        path_lines $pf hold_out [get_timing_paths -quiet -hold -to [all_outputs] -max_paths 300 -nworst 4]
        close $pf
        set kf [open $out/clock_pins.txt w]
        foreach c [get_cells -hierarchical -filter {IS_SEQUENTIAL}] {
            foreach pin [get_pins -quiet -of_objects $c -filter {IS_CLOCK}] {
                puts $kf [format "%s clocks {%s}" $pin [get_clocks -quiet -of_objects $pin]]
            }
        }
        close $kf
    } err]
    set sf [open $out/status.txt w]
    puts $sf "rc $rc"
    if {$rc} { puts $sf "step $::cur_step"; puts $sf "error $err" }
    close $sf
    catch { close_project }
}
set fh [open $CONFIG_OUTROOT/version.txt w]
puts $fh [version]
close $fh
