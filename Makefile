include verification/targets.mk

# LibreLane discovers plugins in the working directory, including inside Docker.
.PHONY: harden
harden:
	@set -eu; \
	plugin=librelane_plugin_sram_pdn.py; \
	test ! -e "$$plugin" && test ! -L "$$plugin" || exit 1; \
	ln -s "layout/$$plugin" "$$plugin"; \
	trap 'rm -f "$$plugin"' EXIT; \
	$(PYTHON) tt/tt_tool.py --pdk ihp-sg13cmos5l --harden
