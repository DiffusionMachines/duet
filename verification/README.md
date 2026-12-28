# Verification

The testbench checked pins and host replies across [28 tests](sim) on RTL with IHP SRAM, RTL with FPGA memory and the routed gate netlist. A 48 MHz FPGA replayed recorded inputs from on-chip memory without external peripherals.

## Protocol coverage

| Protocol | What was tested | Pass |
| --- | --- | --- |
| UART | 17 rates up to 6 Mbaud, full duplex at 1 and 3 Mbaud | ✓ |
| SPI | Modes 0 to 3, target mode, 6 and 12 MHz full duplex | ✓ |
| I²C | Reads, writes, clock stretching and NACKs at 100 and 400 kHz | ✓ |
| 1-Wire | 480 µs reset, presence detection, read and write slots | ✓ |
| PS/2 | Variable device clock, parity and stop bits | ✓ |
| JTAG | TAP reset, IDCODE and BYPASS scans, return to idle | ✓ |
| SWD | Register reads, WAIT and FAULT responses, parity checking | ✓ |
| Classical CAN | Acknowledgment, arbitration, CRC and bit stuffing | ✓ |

## System and FPGA tests

| Test | Method | Pass |
| --- | --- | --- |
| Host and flash | Compare eight programs for 1,200 cycles per boot source | ✓ |
| Recovery | Test host reload after 15 invalid or missing flash images | ✓ |
| Loopback | Send `A5` and `96` from A0 to A1 and check host readback | ✓ |
| Relay | Transfer 96 bytes from 1 Mbaud UART to 2 MHz SPI | ✓ |
| Memory | Verify 256 program words and 1,280 SRAM readbacks | ✓ |
| [FPGA replay](https://github.com/danielsarne/duet/tree/9ae5735656bb9cd432882b7c710e7007cc6329c4/fpga) | Compare pin changes by cycle for 18 traces, three runs each | ✓ |

## ASIC verification

| Check | Method | Pass |
| --- | --- | --- |
| Gate simulation | Compare RTL and routed gates across seven additional suites | ✓ |
| [Tiny Tapeout](../.github/workflows/gds.yaml) | Run 10 prechecks on the layout, pins and Verilog | ✓ |
| Design rules (DRC) | Check GDS geometry with KLayout and the IHP rule deck | ✓ |
| Connectivity (LVS) | Match layout to netlist with cells and SRAMs as black boxes | ✓ |
| [Routing](layout) | Check antenna rules, opens, shorts and SRAM supply rails | ✓ |
| Static timing (STA) | Check setup and hold at 20.8 ns across all three corners | ✓ |
| Electrical limits | Check slew, capacitance and fanout at all three corners | ✓ |
| Full-chip SPICE | Trace a fixed-phase 24 MHz SPI write to the TX FIFO | ✓ |

## Process, voltage and temperature corners

Xyce ran 38 simulations per corner on selected clock, memory, reset and output circuits. The full-chip SPICE simulation used only the typical corner.

| Corner | Supply | Logic | SRAM | Circuit checks | Pass |
| --- | --- | --- | --- | --- | --- |
| Typical (TT) | 1.20 V | 25 °C | 25 °C | 2,092 | ✓ |
| Slow (SS) | 1.08 V | 125 °C | 125 °C | 2,092 | ✓ |
| Fast (FF) | 1.32 V | −40 °C | −55 °C | 2,092 | ✓ |

## Reproduce the repository checks

Run from the repository root with [uv](https://docs.astral.sh/uv/). The [locked environment](../uv.lock) separates the [software tests](../tests) from the optional cocotb simulator dependencies. Simulation and replay require Icarus Verilog. For cocotb, use a standalone installation so that `vvp` uses the project's Python environment. For RTL and gates, set `PDK_ROOT` to the parent of `ihp-sg13cmos5l` for the [recorded PDK](../gds/pdk.json).

| Command | Coverage |
| --- | --- |
| `uv run --locked pytest` | Assembly, flash images, protocol models and 18,288 CAN frames |
| `make check` | Software tests and layout input checksums with `shasum` |
| `uv run --locked --group sim make -j4 rtl` | RTL with IHP SRAM |
| `uv run --locked --group sim make -j4 fpga` | RTL with inferred memory |
| `uv run --locked --group sim make -j4 gates` | Routed netlist |
| `make replay` | [UART trace comparison](fpga) |

The extended simulations and SPICE waveforms are in the separate validation archive.
