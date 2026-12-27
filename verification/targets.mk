PYTHON ?= python3
MODE ?= rtl
SUITES := $(basename $(notdir $(wildcard verification/sim/test*.py)))

.PHONY: check rtl gates fpga replay $(SUITES)
check:
	$(PYTHON) -B -m unittest discover -s verification/software
	$(PYTHON) -B -m verification.software.check_frames
	shasum -a 256 -c verification/layout/inputs.sha256

rtl gates fpga:
	$(MAKE) --no-print-directory MODE=$@ $(SUITES)

$(SUITES):
	+@bash verification/sim/run.sh $(MODE) $@

replay:
	$(PYTHON) -B -m verification.fpga.stress
