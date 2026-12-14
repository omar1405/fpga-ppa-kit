# Genus: synthesize one configuration to SKY130 HD cells.
# Environment: PPA_TOP PPA_CLK PPA_PARAMS PPA_FILES SKY130_DIR
#              ASIC_CLOCK_GATING, ASIC_RETIME, ASIC_KEEP_HIERARCHY (1 or 0)
#              ASIC_MACROS (folder or empty), ASIC_DEFINES (or empty)
#
# Run by run_asic.sh from ppa/runs/<NAME>/asic/. Writes synth.v and synth.sdc
# for place and route, and synth_{area,gates,timing,gating}.rpt.
foreach v {PPA_TOP PPA_CLK PPA_PARAMS PPA_FILES SKY130_DIR ASIC_CLOCK_GATING
           ASIC_RETIME ASIC_KEEP_HIERARCHY ASIC_MACROS ASIC_DEFINES} {
    if {![info exists env($v)]} { puts "ERROR: environment variable $v is not set"; exit 2 }
}
set top $env(PPA_TOP)
set lib [lindex [glob $env(SKY130_DIR)/lib/*tt_025C_1v80.lib] 0]
set macro_libs {}; set macro_lefs {}
if {$env(ASIC_MACROS) ne ""} {
    set macro_libs [glob $env(ASIC_MACROS)/*.lib]
    set macro_lefs [glob $env(ASIC_MACROS)/*.lef]
}

set_db max_cpus_per_server 2
set_db hdl_error_on_blackbox true
set_db hdl_error_on_latch true
set_db information_level 3
# No dots in the instance names of generate blocks: Icarus takes a dot in an SDF
# name for a hierarchy level.
set_db hdl_generate_separator _
set_db hdl_generate_index_style %s_%d
read_libs [concat $lib $macro_libs]
read_physical -lefs [concat tech.lef $env(SKY130_DIR)/lef/sky130_fd_sc_hd_merged.lef $macro_lefs]
# Cells for other power domains, probe points, and the delay cells, which hold
# fixing may use later but synthesis should not.
foreach pattern {*probe* *lpflow* *dlygate* *dlymetal* *macro_sparecell*} {
    set cells [get_db lib_cells $pattern]
    if {[llength $cells]} { set_db $cells .avoid true }
}
set_db lp_insert_clock_gating [expr {$env(ASIC_CLOCK_GATING) ? "true" : "false"}]
if {$env(ASIC_KEEP_HIERARCHY)} { set_db auto_ungroup none }

foreach f [split [string trim $env(PPA_FILES)]] {
    if {$env(ASIC_DEFINES) ne ""} {
        read_hdl -language sv -define $env(ASIC_DEFINES) $f
    } else {
        read_hdl -language sv $f
    }
}
set params {}
if {$env(PPA_PARAMS) ne ""} {
    foreach kv [split $env(PPA_PARAMS) ","] { lappend params [split $kv "="] }
}
if {[llength $params]} { elaborate $top -parameters $params } else { elaborate $top }
# One name for the top module whatever the parameters are.
set design [lindex [get_db designs .name] 0]
if {$design ne $top} { rename_obj [get_db designs] $top }
check_design -unresolved

create_clock -name clk -period $env(PPA_CLK) [get_ports clk]
set_clock_uncertainty -setup 0.10 [get_clocks clk]
set_clock_uncertainty -hold  0.05 [get_clocks clk]
set_clock_transition 0.10 [get_clocks clk]
# Ports are timed as if a register of the same clock sits 20 % of a period away.
set io [expr {0.2 * $env(PPA_CLK)}]
set data_in [remove_from_collection [all_inputs] [get_ports clk]]
set_input_delay  $io -clock clk $data_in
set_output_delay $io -clock clk [all_outputs]
set_driving_cell -lib_cell sky130_fd_sc_hd__buf_4 $data_in
set_load 0.02 [all_outputs]
set_max_transition 0.75 [current_design]

# Retiming moves the registers that follow an operator into it, as an FPGA
# tool does with the registers behind a DSP block.
if {$env(ASIC_RETIME)} { set_db [get_db designs $top] .retime true }
syn_generic
syn_map
syn_opt

report_area          > synth_area.rpt
report_gates         > synth_gates.rpt
report_timing -nworst 3 > synth_timing.rpt
report_clock_gating  > synth_gating.rpt
write_hdl > synth.v
write_sdc > synth.sdc
exit 0
