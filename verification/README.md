# Verification record

Run `python3 -B verification/verify_release.py` from the repository root to check hashes, run the host-side tests, inspect simulator and physical reports and decode the saved FPGA captures offline.

## Startup and protocol behavior

The testbench observes the external pins. The same 28 cases run on [RTL with IHP SRAM models](rtl), [RTL with FPGA memory](fpga) and the [functional routed netlist](gates). UART is split over three processes for gates, giving 30 executions of the same 28 cases. The gate simulations use functional cell models. Static timing is a separate check.

| Test | Coverage |
| --- | --- |
| [Boot](rtl/test_boot.log) | Host-only, flash bypass, successful automatic start, host takeover, overlapping select, reset and enable, both banks and pages, and a six-byte UART relay |
| [Failure recovery](rtl/test_boot.log) | 15 malformed or missing images, four abort positions and a reset during read. Verify idle pins, cleared queues and successful host reload. |
| [Limits](rtl/test_limit.log) | 510 commands, 2,046 bytes and all four 64-word pages. Each page branches to its last instruction. |
| [Boot equivalence](rtl/test_sources.log) | Compare 1,200 clock cycles of outputs, status and queue reads for each of eight demos loaded separately by the host and flash. |
| [Assembler timing](rtl/test_timing.log) | Relay at 9,600, 115,200 and 1,000,000 baud, and a 480 µs pulse with a three-word delay. These two cases ran in simulation after the hardware tests. |
| [Assembler CLI](test_assembler.py) | Directive overrides, delay encoding, label relocation, strict timing, errors, and byte-for-byte default image compatibility. |
| [Software](test_images.py) | Compare raw host bytes with each flash payload. Flip each individual bit and try every truncation of both supplied examples. |
| [SPI](rtl/test_speed.log) and [core](rtl/test.log) | Four controller modes, full-duplex mode 0 at 6 and 12 MHz, peer-clocked target, I²C stretching and NACK, 1-Wire slots, remapping, timeouts and fault handling |
| [UART](rtl/test_uart.log) and [message path](rtl/test_path.log) | 17 nominal rates from 1,200 baud to 6 Mbaud, host response and queue backpressure |
| [Flash peripheral](rtl/test_flash.log) | Program and read a simulated NOR using protocol pins, including restart. This test is separate from the dedicated read-only boot loader. |
| [Joybus](rtl/test_joybus.log), [JTAG](rtl/test_jtag.log), [SWD](rtl/test_swd.log), [PS/2](rtl/test_ps2.log), [CAN](rtl/test_can.log) | Selected digital transactions with modeled peers. A [software sweep](can.log) covers 18,288 CAN frames. |

## ASIC implementation

The routed IHP SG13CMOS5L macro occupies 1,724.16 × 710.64 µm (8 × 4 tiles). Its [CDL count](count.txt) includes 122,924 MOS devices in logic and routing cells plus 62,000 in two SRAMs. Filler and decoupling cells account for a further 144,062 devices. This excludes the shared shuttle circuitry, pads and external flash.

[Extracted timing](timing/summary.rpt) uses a 20.8 ns constraint and nominal wire parasitics. No setup, hold, slew, capacitance or fanout violations remain at the three checked corners. The first layout had one slow-corner transition violation on SRAM A data bit 13. The delivered run tightened post-route repair targets without relaxing the timing checks.

| Corner | Worst setup slack | Worst hold slack |
| --- | ---: | ---: |
| Slow, 1.08 V, 125 °C | +7.3299 ns | +0.5520 ns |
| Typical, 1.20 V, 25 °C | +9.1748 ns | +0.2550 ns |
| Fast, 1.32 V, −40 °C cells and −55 °C SRAM | +10.2479 ns | +0.0804 ns |

[Routing](physical-metrics.json) reports zero final antenna and routing violations. [Netgen](lvs.rpt) matches the hierarchical circuits with library and memory internals treated as black boxes. The [independent metal comparison](wires.txt) traces Metal1–4 and Via1–3 to the routed DEF, including 13,058 signal nets and 184,788 cell supply terminals. [All 112 SRAM supply pin shapes](rail-coverage.txt) reach the correct external rails.

The [flow warnings](flow-warnings.log) include early supply gaps before the stripe extension step. The [final power check](power.rpt) verifies connectivity. The project uses the experimental [Tiny Tapeout SRAM power scheme](https://github.com/TinyTapeout/ttihp-cmos5l-sram-example/tree/15ac9bc8560384d1ca7b24e5df0b7b82357d98db). A [local LEF adjustment](check_sram.py) opens 16 verified empty Metal4 obstruction gaps. The installed PDK and memory GDS remain unchanged. This integration needs shuttle review before fabrication.

The configured flow skips in-flow Magic and KLayout DRC. The separate [Tiny Tapeout precheck](precheck/results.md) runs KLayout on the delivered GDS. These checks do not cover board timing, supply sequencing, analog signal quality, metastability or foundry signoff.

## Live FPGA results

An AWS F2.6xlarge ran the 48 MHz core using inferred synchronous program memories. The [host log](../fpga/results/test.log) records three runs of 18 traces, 17,805,087 clocks and 103,890 timestamped output records. There were zero differences. Each saved first-round capture matched its reference byte for byte. The [offline decoder](../fpga/results/verified.txt) also recovered the flash reads and UART relay payload independently.

The PCIe wrapper drives the input levels from block RAM and records changes in the output and enable pins. Expected values stay on the host. Seventeen traces reuse earlier digital protocol tests. The new boot trace covers host-only startup, fitted flash bypass, automatic startup, malformed images, interruptions and relay traffic. The 510-command limit and eight-demo equivalence tests ran in simulation. The live test used a real FPGA and recorded digital inputs. No physical flash, level shifter, transceiver or other external peripheral was connected.

The [AWS timing report](f2-timing.rpt) shows +0.582 ns worst setup and +0.010 ns worst hold across the whole image. The 48 MHz domain has +12.709 ns setup and +0.023 ns hold. [Implementation warnings](f2-build-warnings.txt) include unused AWS debug and memory constraints, shell placement and transceiver constraints, and absent optional clock generators. The core uses its own MMCM. [Post-route timing](f2-build.txt) and AWS image generation both passed.

The [build hashes](build01-inputs.sha256) cover the RTL, FPGA wrapper and build script. The [runtime hashes](runtime01-inputs.sha256) cover the recorded inputs, expected outputs and host runner. The integration script uses this repository’s source paths.


## Earlier transistor study

The SPICE result in the paper concerns the preceding core, before the flash loader was added. Xyce 7.10 simulated a 1.2 V ramp, reset release and idle operation at 48 MHz and 25 °C. All three KLU runs reached 100 ns with 941 matching idle samples per run. The three AztecOO runs timed out. The [clock crossings and sample counts](spice/checks.json) and [solver timings](spice/performance.csv) are the retained results.

This experiment used simplified antenna protection models and omitted routed wire parasitics, pads and board loads. No program ran during the measurement.
