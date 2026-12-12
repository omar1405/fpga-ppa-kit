# Vivado out-of-context synthesis + place + route for one PPA configuration.
# Environment: PPA_TOP PPA_CLK PPA_PARAMS PPA_FILES VIVADO_PART
#
# Run by run_ppa.sh from the run folder ppa/runs/<NAME>/vivado/. Writes there:
#   synth_util.rpt   utilisation after synthesis
#   util.rpt         utilisation after route
#   util_hier.rpt    utilisation after route, per hierarchy instance
#   timing.rpt       timing summary (setup, hold, pulse width)
#   power.rpt        vectorless power estimate
#   summary.txt      part, clock_ns, wns_ns, version (read by parse_reports.py)
foreach v {PPA_TOP PPA_CLK PPA_PARAMS PPA_FILES VIVADO_PART} {
    if {![info exists env($v)]} { puts "ERROR: environment variable $v is not set"; exit 2 }
}
set top    $env(PPA_TOP)
set clk_ns $env(PPA_CLK)
set part   $env(VIVADO_PART)

set_part $part
foreach f [split [string trim $env(PPA_FILES)]] {
    if {[string match *.sv $f]} { read_verilog -sv $f } else { read_verilog $f }
}

# PPA_PARAMS is NAME=VALUE,NAME=VALUE: one -generic option per pair.
set generics {}
if {$env(PPA_PARAMS) ne ""} {
    foreach kv [split $env(PPA_PARAMS) ","] { lappend generics -generic $kv }
}

# The hierarchy is rebuilt after synthesis, so reports can name the instances.
synth_design -top $top -part $part -mode out_of_context -flatten_hierarchy rebuilt {*}$generics
if {[llength [get_ports -quiet clk]] == 0} { puts "ERROR: top $top has no port named clk"; exit 2 }
create_clock -name clk -period $clk_ns [get_ports clk]
# Time port-to-register and register-to-port paths too (zero external delay).
set io_in  [get_ports -quiet -filter {DIRECTION == IN && NAME != clk}]
set io_out [get_ports -quiet -filter {DIRECTION == OUT}]
if {[llength $io_in]}  { set_input_delay  -clock clk 0 $io_in }
if {[llength $io_out]} { set_output_delay -clock clk 0 $io_out }
report_utilization    -file synth_util.rpt
opt_design
place_design
phys_opt_design
route_design
report_utilization    -file util.rpt
# Per-instance utilisation (parse_reports.py --hier). Optional: a failure here
# must not lose the run.
if {[catch {report_utilization -hierarchical -file util_hier.rpt} e]} {
    puts "WARNING: hierarchical utilisation report failed: $e"
}
report_timing_summary -max_paths 5 -file timing.rpt
report_power          -file power.rpt
# Worst setup slack. A design with no timed setup path has no slack to report:
# the field is then left empty and no Fmax is derived.
set wns ""
set paths [get_timing_paths -quiet -max_paths 1 -setup]
if {[llength $paths]} { set wns [get_property SLACK [lindex $paths 0]] }
set fp [open summary.txt w]
puts $fp "part $part"
puts $fp "clock_ns $clk_ns"
puts $fp "wns_ns $wns"
puts $fp "version [version -short]"
close $fp
