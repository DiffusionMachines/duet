# Verification

Run from the repository root. `make check` needs Python 3.10+ and `shasum`. Simulation uses Icarus Verilog and [cocotb](sim/requirements.txt).

| Check | Command | Result |
| --- | --- | --- |
| [Assembler and boot images](software) | `make check` | 12 tests and 18,288 CAN frames passed |
| [Pin-level simulation](sim) | `make -j4 rtl`, `make -j4 fpga`, `make -j4 gates` | 28 cases passed on each model |
| [FPGA wrapper](fpga) | `make replay` | All 256 UART bytes at 6 Mbaud matched the F2 trace |
| [Layout](layout) | [Tiny Tapeout workflow](../.github/workflows/gds.yaml) | 10 checks passed |

The RTL and gate runs need `PDK_ROOT` pointing to the parent of `ihp-sg13cmos5l`. The FPGA model uses inferred memory. Run one suite with `make MODE=fpga test_boot`. Logs go to `verification/run/`.

The [hardware record](https://github.com/danielsarne/duet/tree/9ae5735656bb9cd432882b7c710e7007cc6329c4/fpga) contains the original 18 FPGA traces and three runs per trace. The local replay regenerates the UART stimulus and compares every recorded transition by SHA-256. [Detailed reports](https://github.com/danielsarne/duet/tree/9ae5735656bb9cd432882b7c710e7007cc6329c4/verification) cover the same RTL and layout.
