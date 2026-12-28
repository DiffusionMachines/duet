# Duet

Duet is a programmable protocol emulator. Two independent engines share a 48 MHz clock. Each controls four pins and has two pages of 64 instructions. A hardware relay can forward received bytes from engine A to engine B without a host round trip.

[Design paper](docs/Duet.pdf) · [Pinout and host commands](docs/info.md) · [Assembly](docs/info.md#programming) · [Verification](verification) · [Layout](docs/build.md) · [GDS](gds/tt_um_duet_proto.gds) · [Tiny Tapeout precheck](https://github.com/danielsarne/duet/actions/workflows/gds.yaml)

![Duet block diagram](docs/chip.svg)

## Assemble a program

The [UART relay](examples/relay.duet) receives on A0 and transmits on B0 at 1 Mbaud, 8N1. Bank A checks the start and stop bits. The hardware relay moves each valid byte to bank B when its transmit queue has space.

```sh
./duet assemble examples/relay.duet                 # 29 SPI commands
./duet assemble examples/relay.duet --flash > relay.bin
./duet assemble examples/relay.duet --baud 115200
```

The [examples](examples) are plain text. The [assembler](firmware/assembler.py) needs only Python 3.10+ and its standard library.

| Source | Operation |
| --- | --- |
| [bringup.duet](examples/bringup.duet) | Drive A0 high and return `0x2A`. |
| [spi.duet](examples/spi.duet) | Transmit `0x53` and capture one byte in SPI mode 0. |
| [target.duet](examples/target.duet) | Respond to an external SPI clock with `0x9B`. |
| [onewire.duet](examples/onewire.duet) | Send Read ROM and sample the first byte from one 1-Wire device. |

## Configure a protocol in Python

Run `uv sync --locked` in the repository root, then open `uv run python`. The [protocols](firmware/protocols) share a [Pydantic base class](firmware/protocols/base.py) and use the same assembly syntax as the examples.

```python
from firmware.protocols.spi import FastSPI
from firmware.protocols.uart import UART

# Load both UART engines, enable the relay and start them together.
relay = UART(baud=115_200, mode="relay").boot()

# Alternatively, load SPI once and start a transfer for each byte.
spi = FastSPI(mhz=12)
configure = spi.setup()
transfer = spi.start(0x53)
```

Each list contains 32-bit host commands in wire order. Send each word as a separate SPI frame, most significant bit first. The [host controller](firmware/host.py) handles pin assignments, status polling, SPI transfers and addressed I²C reads and writes.

## Checks

Run `uv run --locked pytest` for the [software tests](tests), including byte-for-byte assembly of every example. `make check` also verifies layout checksums. [Verification](verification) covers pin-level simulation and FPGA replay.

The [RTL](src) targets IHP SG13CMOS5L in an 8 × 4 tile slot. Board testing and shuttle review of the SRAM power routing remain open.
