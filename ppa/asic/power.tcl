# Innovus: power of a routed design with the switching activity of a simulation.
# Environment: PPA_TOP, ASIC_VCD (default activity.vcd), ASIC_SCOPE (default tb_power/dut)
# Run in ppa/runs/<NAME>/asic/ after innovus.tcl. Writes power.rpt.
proc setting {name default} { global env; expr {[info exists env($name)] ? $env($name) : $default} }
restoreDesign checkpoint.enc.dat $env(PPA_TOP)
setMultiCpuUsage -localCpu 2
set_power_analysis_mode -reset
set_power_analysis_mode -method static -corner max -create_binary_db false -write_static_currents false
read_activity_file -reset
read_activity_file -format VCD -scope [setting ASIC_SCOPE tb_power/dut] [setting ASIC_VCD activity.vcd]
report_power -hierarchy 3 > power.rpt
exit 0
