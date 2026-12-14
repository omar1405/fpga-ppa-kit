# fpga-ppa-kit: tests, lint, Yosys estimate, figures and the README table.
# Needs python3 (pytest, matplotlib), iverilog/vvp, verilator and yosys.
# On Windows use: make PY=python

PY       ?= python3
SKID     := examples/common/rtl/skid_buffer.v
MULT     := $(SKID) examples/pipelined_multiplier/rtl/mult_pipe.v
FIFO     := examples/sync_fifo/rtl/sync_fifo.v
ADDER    := $(SKID) examples/adder_tree/rtl/adder_tree.v
EXAMPLES := pipelined_multiplier sync_fifo adder_tree
LINT     := verilator --lint-only -Wall
# Test scratch files stay inside the repository, under build/ (ignored by git).
PYTEST   := $(PY) -m pytest tests -q --basetemp=build/pytest

.PHONY: all test quick lint check-configs pytest sim yosys yosys-ppa figures ppa-report clean
all: test

test: lint check-configs pytest sim yosys   ## everything CI runs

quick: lint check-configs        ## under a minute: no Yosys runs, short simulation
	mkdir -p build
	$(PYTEST) -m "not yosys"
	$(PY) scripts/run_tests.py --quick

lint:            ## Verilator -Wall on the example RTL, default and corner parameters
	$(LINT) --top-module skid_buffer $(SKID)
	$(LINT) --top-module mult_pipe $(MULT)
	$(LINT) --top-module mult_pipe -GSTAGES=1 -GSIGNED=0 -GAW=1 -GBW=1 $(MULT)
	$(LINT) --top-module sync_fifo $(FIFO)
	$(LINT) --top-module sync_fifo -GDW=1 -GDEPTH=2 $(FIFO)
	$(LINT) --top-module sync_fifo -GDW=9 -GDEPTH=1000 $(FIFO)
	$(LINT) --top-module adder_tree $(ADDER)
	$(LINT) --top-module adder_tree -GN=2 -GW=1 -GSIGNED=1 $(ADDER)
	$(LINT) --top-module adder_tree -GN=5 -GW=8 -GSIGNED=1 $(ADDER)

check-configs:   ## tops, clock ports and parameter names of every config list
	$(PY) scripts/check_configs.py
	$(PY) scripts/check_configs.py --configs ppa/configs_asic.txt
	for e in $(EXAMPLES); do \
	  $(PY) scripts/check_configs.py --files examples/$$e/files.txt --configs examples/$$e/configs.txt || exit 1; \
	done

pytest:          ## parsers, report generator, Fmax search, Yosys flow on the examples
	mkdir -p build
	$(PYTEST)

sim:             ## Icarus Verilog regression of the examples against the Python model
	$(PY) scripts/run_tests.py

yosys:           ## Yosys flow on ppa/configs.txt, results in build/yosys/
	$(PY) ppa/yosys/run_yosys.py --alm --out build/yosys/ppa_yosys.csv --runs build/yosys/runs

yosys-ppa:       ## refresh the committed ppa/results/ppa_yosys.csv, then the README
	$(PY) ppa/yosys/run_yosys.py
	$(PY) scripts/ppa_report.py

figures:         ## docs/img/flow.png, flow.svg, fmax_search.png
	$(PY) scripts/make_figures.py

ppa-report:      ## README table and plots from ppa/results/*.csv
	$(PY) scripts/ppa_report.py

clean:
	rm -rf build ppa/runs .pytest_cache
