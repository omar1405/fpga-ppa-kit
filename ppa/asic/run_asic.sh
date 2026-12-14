#!/usr/bin/env bash
# -----------------------------------------------------------------------------
# run_asic.sh: synthesis, place and route on the open SKY130 130 nm process.
#
#   bash ppa/asic/run_asic.sh [NAME ...]     default: every configuration
#
# Reads
#   ppa/files.txt          RTL files, as for the FPGA flow
#   ppa/configs_asic.txt   NAME TOP CLK_NS PARAMS
#   $SKY130_DIR            lef/sky130_fd_sc_hd.tlef, lef/sky130_fd_sc_hd_merged.lef
#                          and lib/sky130_fd_sc_hd__tt_025C_1v80.lib
# Writes
#   ppa/runs/<NAME>/asic/   logs, reports, netlists
#   ppa/results/ppa_sky130.csv
#
# Steps per configuration: Genus synthesis, Innovus place and route, a gate-level
# simulation with the routed cell delays and random inputs (Icarus Verilog), and
# a power report with the toggle counts of that simulation.
#
# Genus and Innovus come from the CMC launcher DDI_CSH when that file exists,
# else from PATH. python3 (3.7 or later), iverilog and vvp must be on PATH.
# Optional: PPA_CONFIGS, PPA_FILES_LIST, PPA_RUNS, PPA_RESULTS, FORCE=1,
#   ASIC_UTIL            core utilisation, default 0.65
#   ASIC_SETUP_MARGIN    setup slack the optimizer aims for in ns, default 0.05
#   ASIC_CLOCK_GATING    default 1
#   ASIC_RETIME          default 0
#   ASIC_KEEP_HIERARCHY  default 0. 1 also writes ppa_sky130_blocks.csv
#   ASIC_CYCLES          simulated clocks, default 1000
#   ASIC_TB              your own testbench instead of random inputs: module
#                        tb_power, instance dut of `TOP, $dumpfile("activity.vcd").
#                        Gets `CLK_NS and one `PARAM_<name> per entry of PARAMS.
#   ASIC_TB_ARGS         plusargs for ASIC_TB
#   ASIC_MACROS          folder with .lef, .lib and .v of hard macros
#   ASIC_DEFINES         Verilog macros for synthesis, separated by spaces
# -----------------------------------------------------------------------------
set -u
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
KIT=$ROOT/ppa/asic
DDI_CSH=${DDI_CSH:-/CMC/scripts/cadence.ddi23.14.000.csh}
export SKY130_DIR=${SKY130_DIR:-$HOME/sky130hd}
export ASIC_SETUP_MARGIN=${ASIC_SETUP_MARGIN:-0.05}
export ASIC_UTIL=${ASIC_UTIL:-0.65} ASIC_CLOCK_GATING=${ASIC_CLOCK_GATING:-1}
export ASIC_MACROS=${ASIC_MACROS:-} ASIC_DEFINES=${ASIC_DEFINES:-}
export ASIC_RETIME=${ASIC_RETIME:-0} ASIC_KEEP_HIERARCHY=${ASIC_KEEP_HIERARCHY:-0}
FILES_LIST=${PPA_FILES_LIST:-$ROOT/ppa/files.txt}
CONFIGS=${PPA_CONFIGS:-$ROOT/ppa/configs_asic.txt}
RUNS=${PPA_RUNS:-$ROOT/ppa/runs}
RESULTS=${PPA_RESULTS:-$ROOT/ppa/results}

for F in "$FILES_LIST" "$CONFIGS" "$SKY130_DIR/lef/sky130_fd_sc_hd.tlef" \
         "$SKY130_DIR/lef/sky130_fd_sc_hd_merged.lef" "$SKY130_DIR/lib/sky130_fd_sc_hd__tt_025C_1v80.lib"; do
    [ -f "$F" ] || { echo "run_asic.sh: missing $F" >&2; exit 2; }
done
clean() { tr -d '\r' < "$1" | grep -v '^[[:space:]]*#' | sed '/^[[:space:]]*$/d'; }
mkdir -p "$RUNS" "$RESULTS"
FILES=""
for F in $(clean "$FILES_LIST"); do
    [ -f "$ROOT/$F" ] || { echo "run_asic.sh: $FILES_LIST lists $F, which does not exist" >&2; exit 2; }
    FILES="$FILES$ROOT/$F "
done
export PPA_FILES="$FILES"
status() { echo "$(date '+%F %T') $*" | tee -a "$RUNS/STATUS_ASIC"; }
launch() {
    if [ -f "$DDI_CSH" ]; then tcsh -c "source $DDI_CSH >& /dev/null; $*"; else "$@"; fi
}

# One simulation model file for all runs.
CELLS=$RUNS/sky130_cells.v
[ -s "$CELLS" ] || python3 "$KIT/lib2v.py" "$SKY130_DIR/lib/sky130_fd_sc_hd__tt_025C_1v80.lib" "$CELLS" || exit 1
MACRO_MODELS=""
[ -n "$ASIC_MACROS" ] && MACRO_MODELS=$(ls "$ASIC_MACROS"/*.v)
# Icarus cannot read the SDF of a macro, so a macro keeps the delay of its model.
drop_macro_delays() {
    awk 'function flush() { if (block !~ /RETAIN/) printf "%s", block; block = "" }
         /^ *\(CELL *$/ { flush() } { block = block $0 "\n" } END { flush() }' "$1" > "$1.tmp" &&
    [ -s "$1.tmp" ] && tail -n 1 "$1.tmp" | grep -q ')' && mv "$1.tmp" "$1"
}
simulate() {
    local TB=${ASIC_TB:-} DEFINES="-DTOP=$TOP -DCLK_NS=$CLK" KV
    for KV in $(echo "$PARAMS" | tr ',' ' '); do DEFINES="$DEFINES -DPARAM_$KV"; done
    if [ -z "$TB" ]; then
        TB=tb_power.v
        python3 "$KIT/random_tb.py" route.v "$TOP" "$CLK" --cycles "${ASIC_CYCLES:-1000}" > $TB || return 1
    fi
    if [ -n "$ASIC_MACROS" ]; then drop_macro_delays route.sdf || return 1; fi
    iverilog -g2005 -gspecify $DEFINES -o sim.vvp "$CELLS" $MACRO_MODELS route.v "$TB" &&
    vvp -n sim.vvp ${ASIC_TB_ARGS:-} && [ -s activity.vcd ]
}

FAILED=0
while read -r NAME TOP CLK PARAMS <&3; do
    if [ $# -gt 0 ] && ! printf '%s\n' "$@" | grep -qx "$NAME"; then continue; fi
    [ "$PARAMS" = "-" ] && PARAMS=""
    D=$RUNS/$NAME/asic
    if [ -f "$D/DONE" ] && [ "${FORCE:-0}" != 1 ]; then status "skip $NAME (done)"; continue; fi
    rm -rf "$D"; mkdir -p "$D"; cd "$D" || exit 1
    export PPA_TOP=$TOP PPA_CLK=$CLK PPA_PARAMS=$PARAMS
    # Innovus wants a cut layer between the wells and li1. The open technology
    # file leaves it out, so add an empty one to a private copy.
    tr -d '\r' < "$SKY130_DIR/lef/sky130_fd_sc_hd.tlef" |
        sed 's/^LAYER li1$/LAYER licon1\n  TYPE CUT ;\nEND licon1\n\nLAYER li1/' > tech.lef
    status "start $NAME"
    launch genus -batch -overwrite -files "$KIT/genus.tcl" -log genus > genus.out 2>&1 < /dev/null
    RC=$?
    # Genus exits with 0 after a Tcl error, so look for its netlist as well.
    [ -s synth.v ] || RC=1
    if [ $RC -eq 0 ]; then
        launch innovus -no_gui -overwrite -files "$KIT/innovus.tcl" -log innovus > innovus.out 2>&1 < /dev/null
        RC=$?
    fi
    [ -s summary.txt ] || RC=1
    if [ $RC -eq 0 ]; then
        simulate > sim.out 2>&1 || RC=1
    fi
    if [ $RC -eq 0 ]; then
        launch innovus -no_gui -overwrite -files "$KIT/power.tcl" -log power > power.out 2>&1 < /dev/null
        RC=$?
        [ -s power.rpt ] || RC=1
        rm -f activity.vcd
    fi
    if [ $RC -eq 0 ]; then touch DONE; else FAILED=1; fi
    status "end   $NAME rc=$RC"
    cd "$ROOT" || exit 1
done 3< <(clean "$CONFIGS")

BLOCKS=""
[ "$ASIC_KEEP_HIERARCHY" = 1 ] && BLOCKS=$RESULTS/ppa_sky130_blocks.csv
python3 "$KIT/parse_asic.py" "$RUNS" "$RESULTS/ppa_sky130.csv" $BLOCKS && status "parsed"
status FINISHED
exit $FAILED
