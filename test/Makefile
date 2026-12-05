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

# flashtimeout needs a flash that never finishes (poll limit lives in tb.v)
ifeq ($(HEX),fw/flashtimeout.hex)
PLUSARGS += +STUCK_BUSY
endif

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
# +HEX; test.py fails an image no test claims). The last image's sim output
# is in test-progs.log; on failure its tail is printed.
FW_HEXS := $(sort $(wildcard fw/*.hex))
test-progs:
	@set -e; for h in $(FW_HEXS); do \
	  rm -f results.xml; \
	  if $(MAKE) HEX=$$h results.xml >test-progs.log 2>&1 && test -f results.xml && \
	     ! grep -qE '<(failure|error)' results.xml; then \
	    echo "PASS $$h"; \
	  else \
	    echo "FAIL $$h"; tail -n 40 test-progs.log; exit 1; \
	  fi; \
	done
.PHONY: test-progs
