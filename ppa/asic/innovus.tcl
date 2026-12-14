# Innovus: place, clock tree, route and analyse one configuration.
# Environment: PPA_TOP PPA_CLK SKY130_DIR ASIC_UTIL (core utilisation, e.g. 0.65)
#              ASIC_SETUP_MARGIN (setup slack to aim for, in ns)
#
# Run by run_asic.sh from ppa/runs/<NAME>/asic/ after genus.tcl. Writes
#   route.v route.sdf         the routed netlist
#   area.rpt setup.rpt hold.rpt drc.rpt connectivity.rpt
#   power_default.rpt         power with the tool's default switching activity
#   summary.txt               read by parse_asic.py
#   checkpoint.enc            for power.tcl
set top $env(PPA_TOP)
set sky $env(SKY130_DIR)
set lib [lindex [glob $sky/lib/*tt_025C_1v80.lib] 0]
set macro_libs {}; set macro_lefs {}
if {$env(ASIC_MACROS) ne ""} {
    set macro_libs [glob $env(ASIC_MACROS)/*.lib]
    set macro_lefs [glob $env(ASIC_MACROS)/*.lef]
}

set fp [open mmmc.tcl w]
puts $fp "create_library_set -name tt -timing {$lib $macro_libs}"
puts $fp "create_rc_corner -name rc -T 25"
puts $fp "create_delay_corner -name tt_rc -library_set tt -rc_corner rc"
puts $fp "create_constraint_mode -name func -sdc_files synth.sdc"
puts $fp "create_analysis_view -name tt_view -constraint_mode func -delay_corner tt_rc"
puts $fp "set_analysis_view -setup tt_view -hold tt_view"
close $fp

setMultiCpuUsage -localCpu 2
set init_verilog  synth.v
set init_top_cell $top
set init_design_settop 1
set init_lef_file [concat tech.lef $sky/lef/sky130_fd_sc_hd_merged.lef $macro_lefs]
set init_mmmc_file mmmc.tcl
set init_pwr_net VPWR
set init_gnd_net VGND
init_design
setDesignMode -process 130
setAnalysisMode -analysisType onChipVariation -cppr both
foreach cell {sky130_fd_sc_hd__probe* sky130_fd_sc_hd__lpflow* sky130_fd_sc_hd__macro_sparecell*} {
    catch { setDontUse $cell true }
}
foreach {net pins} {VPWR {VPWR VPB vdd} VGND {VGND VNB vss}} {
    foreach pin $pins {
        globalNetConnect $net -type pgpin -pin $pin -inst * -override
    }
}
globalNetConnect VPWR -type tiehi
globalNetConnect VGND -type tielo

# Floorplan: square core, power ring and stripes on met4 and met5, cell rails on met1.
floorPlan -site unithd -r 1.0 $env(ASIC_UTIL) 14 14 14 14
# Hard macros: placed by the floorplanner, with room for wires around them.
set macros [dbGet -e [dbGet -p2 top.insts.cell.subClass block*].name]
if {[llength $macros]} {
    addHaloToBlock 8 8 8 8 -allBlock
    planDesign
    refineMacro
    setInstancePlacementStatus -allHardMacros -status fixed
    cutRow
    # Keep power rails and vias away from the signal pins at the macro edges.
    foreach box [dbGet [dbGet -p2 top.insts.cell.subClass block*].box] {
        lassign $box x1 y1 x2 y2
        foreach strip [list [list [expr {$x1-5}] [expr {$y1-5}] $x1 [expr {$y2+5}]] \
                            [list $x2 [expr {$y1-5}] [expr {$x2+5}] [expr {$y2+5}]] \
                            [list $x1 [expr {$y1-5}] $x2 $y1] [list $x1 $y2 $x2 [expr {$y2+5}]]] {
            createRouteBlk -box $strip -layer {met1 met2} -pgnetonly
        }
    }
}
addRing -nets {VPWR VGND} -type core_rings -follow core \
    -layer {top met5 bottom met5 left met4 right met4} -width 3.2 -spacing 1.8 -offset 1.8
addStripe -nets {VPWR VGND} -layer met4 -direction vertical -width 1.6 -spacing 1.8 \
    -set_to_set_distance 54.28 -start_offset 13.57
addStripe -nets {VPWR VGND} -layer met5 -direction horizontal -width 1.6 -spacing 1.8 \
    -set_to_set_distance 54.4 -start_offset 13.6
sroute -connect {corePin} -nets {VPWR VGND}
addWellTap -cell sky130_fd_sc_hd__tapvpwrvgnd_1 -cellInterval 26 -checkerBoard
set ins {}; set outs {}
foreach_in_collection p [all_inputs]  { lappend ins  [get_property $p hierarchical_name] }
foreach_in_collection p [all_outputs] { lappend outs [get_property $p hierarchical_name] }
setPinAssignMode -pinEditInBatch true
# Inputs go to the left side. What does not fit there (met3 has a 0.68 um pitch) is
# divided between the top and the bottom.
set room [expr {int(0.9 * [lindex [dbGet top.fPlan.box_sizey] 0] / 0.68)}]
set more [lrange $ins $room end]
set half [expr {([llength $more] + 1) / 2}]
foreach {side layer pins} [list Left met3 [lrange $ins 0 [expr {$room - 1}]] \
                                Top met2 [lrange $more 0 [expr {$half - 1}]] \
                                Bottom met2 [lrange $more $half end]] {
    if {[llength $pins]} {
        editPin -side $side -layer $layer -spreadType side -pin $pins -fixedPin 1 -snap TRACK
    }
}
editPin -side Right -layer met3 -spreadType side -pin $outs -fixedPin 1 -snap TRACK
setPinAssignMode -pinEditInBatch false

setTieHiLoMode -cell {sky130_fd_sc_hd__conb_1} -maxFanout 16
# Layer 1 is the local interconnect li1, which only the cells use.
setNanoRouteMode -routeBottomRoutingLayer 2 -routeTopRoutingLayer 6
setPlaceMode -place_global_max_density 0.85
setOptMode -fixFanoutLoad true -setupTargetSlack $env(ASIC_SETUP_MARGIN)
place_opt_design
addTieHiLo

set_ccopt_property buffer_cells   {sky130_fd_sc_hd__clkbuf_2 sky130_fd_sc_hd__clkbuf_4 sky130_fd_sc_hd__clkbuf_8 sky130_fd_sc_hd__clkbuf_16}
set_ccopt_property inverter_cells {sky130_fd_sc_hd__clkinv_2 sky130_fd_sc_hd__clkinv_4 sky130_fd_sc_hd__clkinv_8 sky130_fd_sc_hd__clkinv_16}
set_ccopt_property target_max_trans 0.4
create_ccopt_clock_tree_spec
clock_opt_design
setOptMode -holdTargetSlack 0.02
optDesign -postCTS
optDesign -postCTS -hold

setNanoRouteMode -routeWithTimingDriven true -routeWithSiDriven true
routeDesign -globalDetail
setExtractRCMode -engine postRoute -effortLevel low
optDesign -postRoute -setup -hold
addFiller -cell {sky130_fd_sc_hd__fill_8 sky130_fd_sc_hd__fill_4 sky130_fd_sc_hd__fill_2 sky130_fd_sc_hd__fill_1} -prefix FILL
ecoRoute -fix_drc
# Removes power vias that overlap the edge of a macro pin.
if {[llength $macros]} { verify_drc -limit 1000; fixVia -short }

extractRC
report_timing -late  -max_paths 3 > setup.rpt
report_timing -early -max_paths 3 > hold.rpt
report_area > area.rpt
verify_drc -limit 1000 -report drc.rpt
verifyConnectivity -type all -report connectivity.rpt
saveNetlist route.v
write_sdf -edges noedge route.sdf
rcOut -spef route.spef
set_power_analysis_mode -reset
set_power_analysis_mode -method static -corner max -create_binary_db false -write_static_currents false
report_power -hierarchy all > power_default.rpt
saveDesign checkpoint.enc

proc worst {args} {
    set path [report_timing -collection -max_paths 1 {*}$args]
    if {[sizeof_collection $path] == 0} { return "" }
    return [get_property $path slack]
}
set fp [open summary.txt w]
puts $fp "library sky130_fd_sc_hd tt 25C 1.80V"
puts $fp "tool Genus and Innovus [getVersion]"
puts $fp "clock_ns $env(PPA_CLK)"
puts $fp "setup_slack_ns [worst -late]"
puts $fp "hold_slack_ns [worst -early]"
puts $fp "reg2reg_slack_ns [worst -late -from [all_registers -clock_pins] -to [all_registers -data_pins]]"
puts $fp "core_area_um2 [dbGet top.fPlan.coreBox_area]"
close $fp
exit 0
