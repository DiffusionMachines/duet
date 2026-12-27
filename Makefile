PYTHON ?= python3
MODE ?= rtl
SUITES := $(basename $(notdir $(wildcard test/test*.py)))

.PHONY: check rtl gates fpga replay
check:
	$(PYTHON) -B verification/verify_release.py

rtl gates fpga:
	$(MAKE) --no-print-directory MODE=$@ $(SUITES)

.PHONY: $(SUITES)
$(SUITES):
	+@bash test/run.sh $(MODE) $@

replay:
	bash fpga/run.sh
