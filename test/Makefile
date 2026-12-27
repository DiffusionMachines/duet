SIM = icarus
TOPLEVEL_LANG = verilog
PKG = $(abspath ..)
PDK_ROOT ?= $(HOME)/.ciel
LIBS = $(PDK_ROOT)/ihp-sg13cmos5l/libs.ref
MODEL = $(LIBS)/sg13cmos5l_sram/verilog
STD = $(LIBS)/sg13cmos5l_stdcell/verilog
MODE ?= rtl
SUITE ?= test
OUT = $(abspath ../run/$(MODE)/$(SUITE))
SIM_BUILD = $(OUT)/sim
COCOTB_RESULTS_FILE = $(OUT)/results.xml
COMPILE_ARGS += -DSIM -DFUNCTIONAL
ifeq ($(MODE),gates)
COMPILE_ARGS += -DGL_TEST
VERILOG_SOURCES = $(STD)/sg13cmos5l_udp.v $(STD)/sg13cmos5l_stdcell.v $(PKG)/gds/tt_um_duet_proto.v
else
VERILOG_SOURCES = $(PKG)/src/engine.v $(PKG)/src/service.v $(PKG)/src/host.v $(PKG)/src/boot.v $(PKG)/src/project.v
endif
ifeq ($(MODE),fpga)
COMPILE_ARGS += -DDUET_FPGA
else
VERILOG_SOURCES += $(MODEL)/RM_IHPSG13_1P_core_behavioral_bm_bist.v $(MODEL)/RM_IHPSG13_1P_256x16_c2_bm_bist.v
endif
VERILOG_SOURCES += $(PKG)/test/tb.v
TOPLEVEL = tb
FW = $(PKG)/firmware
export PYTHONPATH := $(CURDIR):$(FW):$(FW)/asm:$(FW)/can:$(FW)/flash:$(FW)/joybus:$(FW)/jtag:$(FW)/ps2:$(FW)/spi:$(FW)/swd:$(FW)/uart:$(PYTHONPATH)
COCOTB_TEST_MODULES = $(SUITE)
ifeq ($(TRACE),1)
COMPILE_ARGS += -DWAVES
FST = -fst
endif
include $(shell cocotb-config --makefiles)/Makefile.sim
