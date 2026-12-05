# Makefile
# See https://docs.cocotb.org/en/stable/quickstart.html for more info

# defaults
SIM ?= icarus
FST ?= -fst # Use more efficient FST format
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(PWD)/../src

# RTL sources (relative to src/): the source_files list in info.yaml
PROJECT_SOURCES := $(shell sed -n 's/^ *- *"\(.*\.v\)"$$/\1/p' $(SRC_DIR)/../info.yaml)

# Firmware image loaded into the flash model; HEX paths relative to test/
HEX ?= fw/hello.hex
PLUSARGS += +HEX=$(HEX)

ifneq ($(GATES),yes)

# RTL simulation:
SIM_BUILD				= sim_build/rtl
VERILOG_SOURCES += $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES))

else

# Gate level simulation:
SIM_BUILD				= sim_build/gl
COMPILE_ARGS    += -DGL_TEST
COMPILE_ARGS    += -DFUNCTIONAL
COMPILE_ARGS    += -DUSE_POWER_PINS
COMPILE_ARGS    += -DSIM
COMPILE_ARGS    += -DUNIT_DELAY=\#1
VERILOG_SOURCES += $(PDK_ROOT)/sky130A/libs.ref/sky130_fd_sc_hd/verilog/primitives.v
VERILOG_SOURCES += $(PDK_ROOT)/sky130A/libs.ref/sky130_fd_sc_hd/verilog/sky130_fd_sc_hd.v

# this gets copied in by the GDS action workflow
VERILOG_SOURCES += $(PWD)/gate_level_netlist.v

endif

# Allow sharing configuration between design and testbench via `include`:
COMPILE_ARGS 		+= -I$(SRC_DIR)

# Include the testbench sources:
VERILOG_SOURCES += $(PWD)/tb.v $(PWD)/flash_model.v $(PWD)/psram_model.v
TOPLEVEL = tb

# List test modules to run, separated by commas and without the .py suffix:
COCOTB_TEST_MODULES = test

# include cocotb's make rules to take care of the simulator setup
include $(shell cocotb-config --makefiles)/Makefile.sim

# Run every firmware image through its own sim (each test self-selects by
# +HEX; test.py fails an image no test claims), JOBS at a time, without
# waveforms. Per-image results/logs land in $(SIM_BUILD)/progs/; a failing
# image's log tail is printed.
FW_HEXS := $(sort $(wildcard fw/*.hex))
JOBS ?= $(shell nproc)
test-progs: $(SIM_BUILD)/sim.vvp
	@mkdir -p $(SIM_BUILD)/progs
	@printf '%s\n' $(FW_HEXS) | xargs -P $(JOBS) -I{} sh -c '\
	  n=$$(basename {} .hex); r=$(SIM_BUILD)/progs/$$n.xml; l=$(SIM_BUILD)/progs/$$n.log; \
	  rm -f $$r; \
	  if $(MAKE) --no-print-directory WAVES=0 HEX={} COCOTB_RESULTS_FILE=$$r $$r >$$l 2>&1 && \
	     test -f $$r && ! grep -qE "<(failure|error)" $$r; then echo "PASS {}"; \
	  else echo "FAIL {}"; tail -n 40 $$l; exit 1; fi'
.PHONY: test-progs
