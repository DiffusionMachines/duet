PYTHON ?= python3
UV ?= uv
MODE ?= rtl
SUITES := $(basename $(notdir $(wildcard verification/sim/test*.py)))

.PHONY: check rtl gates fpga replay $(SUITES)
check:
	$(UV) run --locked pytest -q
	shasum -a 256 -c verification/layout/inputs.sha256

rtl gates fpga:
	$(MAKE) --no-print-directory MODE=$@ $(SUITES)

$(SUITES):
	+@bash verification/sim/run.sh $(MODE) $@

replay:
	$(UV) run --locked python -m verification.fpga.stress
