#!/usr/bin/env bash
# -----------------------------------------------------------------------------
# run_ppa.sh: batch PPA for one repository on a CMC VCAD Linux VM.
#
#   bash ppa/vcad/run_ppa.sh [tools]        tools: any of vivado quartus (default: both)
#
# Reads
#   ppa/files.txt     RTL files, one per line, relative to the repo root
#   ppa/configs.txt   one run per line:  NAME TOP CLK_NS PARAMS
#                     PARAMS = comma-separated NAME=VALUE (decimal) or "-"
# Writes
#   ppa/runs/<NAME>/<tool>/...   tool logs and reports
#   ppa/results/ppa_<tool>.csv   parsed results (ppa/vcad/parse_reports.py)
#
# Tool launchers are the CMC /CMC/scripts/*.csh files; override with
#   VIVADO_CSH, QUARTUS_CSH.  When a launcher file does not exist, the tool is
#   taken from PATH instead, so the script also runs on a plain installation.
# Device choices:
#   VIVADO_PART  (default xczu7ev-ffvc1156-2-e, the ZCU104 device)
#   QUARTUS_PART (default: picked from the installed Agilex 3 list)
# Other inputs and outputs (all optional):
#   PPA_FILES_LIST  file list to use instead of ppa/files.txt
#   PPA_CONFIGS     config list to use instead of ppa/configs.txt
#   PPA_RUNS        run folder instead of ppa/runs
#   PPA_RESULTS     results folder instead of ppa/results
#   PPA_HIER_DEPTH  hierarchy levels kept in ppa_vivado_hier.csv (default 2)
#   FORCE=1         rerun configurations that already finished
#
# A run that finished leaves a DONE file and is skipped next time, so the
# script can be restarted after an interruption.
# -----------------------------------------------------------------------------
set -u
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
KIT=$ROOT/ppa/vcad
TOOLS=${*:-vivado quartus}

VIVADO_CSH=${VIVADO_CSH:-/CMC/scripts/xilinx.vivado.2025.2.csh}
QUARTUS_CSH=${QUARTUS_CSH:-/CMC/scripts/altera.quartuspro.26.1.csh}
export VIVADO_PART=${VIVADO_PART:-xczu7ev-ffvc1156-2-e}
export OMP_NUM_THREADS=2

FILES_LIST=${PPA_FILES_LIST:-$ROOT/ppa/files.txt}
CONFIGS=${PPA_CONFIGS:-$ROOT/ppa/configs.txt}
RUNS=${PPA_RUNS:-$ROOT/ppa/runs}
RESULTS=${PPA_RESULTS:-$ROOT/ppa/results}

for T in $TOOLS; do
    case $T in
      vivado|quartus) ;;
      *) echo "run_ppa.sh: unknown tool '$T' (use vivado and/or quartus)" >&2; exit 2 ;;
    esac
done
for F in "$FILES_LIST" "$CONFIGS"; do
    [ -f "$F" ] || { echo "run_ppa.sh: missing $F" >&2; exit 2; }
done

# Comments, blank lines and Windows line ends are dropped from both lists.
clean() { tr -d '\r' < "$1" | grep -v '^[[:space:]]*#' | sed '/^[[:space:]]*$/d'; }

mkdir -p "$RUNS" "$RESULTS"
FILES=""
for F in $(clean "$FILES_LIST"); do
    [ -f "$ROOT/$F" ] || { echo "run_ppa.sh: $FILES_LIST lists $F, which does not exist" >&2; exit 2; }
    FILES="$FILES$ROOT/$F "
done
export PPA_FILES="$FILES"

status() { echo "$(date '+%F %T') $*" | tee -a "$RUNS/STATUS"; }

# Check tops, clock ports and parameter names before spending tool time.
if [ -f "$ROOT/scripts/check_configs.py" ]; then
    python3 "$ROOT/scripts/check_configs.py" --root "$ROOT" --files "$FILES_LIST" --configs "$CONFIGS" \
        || status "WARNING: check_configs.py reported problems (see above)"
fi

# Run one tool: through the CMC launcher when it exists, else from PATH.
launch() {  # launch <csh file> <command...>
    local CSH=$1; shift
    if [ -f "$CSH" ]; then
        tcsh -c "source $CSH >& /dev/null; $*"
    else
        "$@"
    fi
}

clean "$CONFIGS" | while read -r NAME TOP CLK PARAMS EXTRA || [ -n "${NAME:-}" ]; do
    if [ -z "${PARAMS:-}" ] || [ -n "${EXTRA:-}" ]; then
        status "skip '$NAME': a config line needs 4 fields (NAME TOP CLK_NS PARAMS)"
        continue
    fi
    [ "$PARAMS" = "-" ] && PARAMS=""
    export PPA_NAME=$NAME PPA_TOP=$TOP PPA_CLK=$CLK PPA_PARAMS=$PARAMS
    for T in $TOOLS; do
        D=$RUNS/$NAME/$T
        if [ -f "$D/DONE" ] && [ "${FORCE:-0}" != "1" ]; then status "skip $NAME $T (done)"; continue; fi
        rm -rf "$D"; mkdir -p "$D"; cd "$D" || exit 1
        status "start $NAME $T"
        case $T in
          vivado)  launch "$VIVADO_CSH" vivado -mode batch -nojournal -nolog -source "$KIT/vivado.tcl" > run.log 2>&1 < /dev/null ;;
          quartus) launch "$QUARTUS_CSH" quartus_sh -t "$KIT/quartus.tcl" > run.log 2>&1 < /dev/null ;;
        esac
        rc=$?
        echo "$rc" > EXIT
        [ $rc -eq 0 ] && touch DONE
        status "end   $NAME $T rc=$rc"
        cd "$ROOT" || exit 1
    done
done

python3 "$KIT/parse_reports.py" "$RUNS" "$RESULTS" --hier --hier-depth "${PPA_HIER_DEPTH:-2}" && status "parsed"
status FINISHED
