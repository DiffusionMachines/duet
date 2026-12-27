# Duet

Duet is a programmable protocol emulator for the [Jane Street ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/). Two independent engines share a 48 MHz clock. Each controls four pins and has two pages of 64 instructions. A hardware relay can forward received bytes from engine A to engine B without a host round trip.

[Design paper](docs/Duet.pdf) · [Pinout and host commands](docs/info.md) · [Assembler](firmware/asm) · [Test results](verification) · [GDS](gds/tt_um_duet_proto.gds) · [Precheck](verification/precheck/results.md)

![Duet block diagram](docs/chip.svg)

## One byte through Duet

The default program receives UART on A0 and transmits on B0 at 1 Mbaud, 8N1. Engine A checks the start and stop bits before pushing each byte. The relay moves it to B's transmit queue when space is available. Engine B waits for a byte and sends it least significant bit first.

The assembler emits either 29 host SPI commands or a 122-byte flash image containing the same commands. Both examples run with Python 3.10 or later and the standard library.

```sh
./duet assemble > relay.hex
./duet assemble --flash > relay.bin
cmp relay.hex examples/relay.hex
cmp relay.bin examples/relay.bin
```

The [receiver](firmware/asm/rx.duet) and [transmitter](firmware/asm/tx.duet) share one timing convention. At 48 MHz a bit lasts 24 execution ticks. The output instruction and loop branch consume two, leaving 22 for the delay. The assembler resolves the expression when the baud rate changes.

The [SPI](firmware/asm/spi.duet), [I²C and 1-Wire](firmware/programs.py) examples use the same engine instructions. The [firmware builder](firmware/build.py) emits complete command streams for all three.

## Verification

```sh
make check
```

This runs the software tests, checks the recorded simulation and layout results, and decodes the saved FPGA captures. It needs no PDK or cloud account. [Reproduction notes](docs/build.md) cover fresh simulations, physical checks and the Tiny Tapeout flow.

The [RTL](src) targets IHP SG13CMOS5L in an 8 × 4 tile slot. The routed design passed all ten Tiny Tapeout prechecks. Board-level testing and shuttle review of SRAM power routing remain open.
