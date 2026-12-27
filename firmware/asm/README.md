# Duet assembly

From the repository root, run the assembler with Python 3.9 or later. It uses only the standard library.

```bash
./duet assemble --baud 115200 > relay.hex
./duet assemble --baud 9600 --flash > relay.bin
./duet assemble firmware/asm/tx.duet --bank B --baud 1000000 > tx.hex
```

Use `python3 duet assemble` if the executable bit is missing. Without a filename, the assembler builds [RX on A0](rx.duet) and [TX on B0](tx.duet), enables the relay and starts both banks. A single file clears its bank (A by default), loads page zero and starts it. CLEAR also disables the shared relay. Output is one 32-bit host word per line, or a complete binary boot image with `--flash`. Diagnostics go to stderr.

## Engine instructions

Instructions occupy one line each. Pin numbers are local to the selected engine. A label ends in `:` and a comment starts with `#`.

| Example | Effect |
| --- | --- |
| `SET P0 HIGH` | Drives a pin high. `LOW` drives low and `Z` releases it. |
| `OUT P1 MSB` | Shifts one bit from the output register onto P1. |
| `IN P2 LSB` | Shifts a pin sample into the input register. A trailing `SAVED` selects the captured sample. |
| `PULL` | Loads a byte from TX. An empty queue raises fault E4. |
| `PUSH` | Queues the input byte in RX and clears the shifter. A full queue raises E5. |
| `REPEAT 8 {` | Repeats the lines up to a closing `}`. The engine has one loop counter. |
| `JMP ready IF P0 HIGH` | Jumps on the indicated level. `JMP ready` always jumps. |
| `WAIT TX_DATA` | Waits for a TX byte. Other conditions include `RX_SPACE`, pin levels and edges. |
| `END 0x2A` | Stops with an 8-bit result and leaves the pin state unchanged. |

`WAIT P0 LOW` waits indefinitely. `WAIT P0 LOW_BOUNDED` uses the host timeout. `WAIT P0 RISE` and `WAIT P0 FALL` require the matching edge pin in the host pin mode word. See [host commands](../../docs/info.md).

The [SPI example](spi.duet) expects one TX byte before Start. The [test](../../test/test_nine.py) loads the page once and queues each byte before starting the engine. For a standalone image with a preloaded byte, `python3 firmware/build.py spi0 --flash` builds the mode 0 demo.

## UART timing

```text
.clock 48MHz
.baud 1000000

SET P0 HIGH
ready:
    WAIT TX_DATA
    PULL
    SET P0 LOW
    WAIT BIT - 2
    REPEAT 8 {
        OUT P0 LSB
        WAIT BIT - 2
    }
    SET P0 HIGH
    WAIT BIT - 4
    JMP ready
```

The source directives appear before the first instruction or label. The command line overrides them. The default clock is 48 MHz. A bare clock value is in Hz. The other supported units are kHz and MHz. The clock describes the physical input. No command changes the oscillator or creates a hardware divider.

Each instruction tick takes two system clocks. The assembler rounds `clock / (2 × baud)` to the nearest tick for `BIT`. The receiver can use `BIT/2` for half of that rounded period. A numeric suffix such as `- 2` subtracts instruction ticks after rounding. Half ticks round up.

| Requested baud at 48 MHz | Ticks per bit | WAIT BIT - 2 | WAIT BIT - 4 | Actual baud |
| ---: | ---: | ---: | ---: | ---: |
| 1,000,000 | 24 | 22 | 20 | 1,000,000 |
| 115,200 | 208 | 206 | 204 | 115,384.615 |
| 9,600 | 2,500 | 2,498 | 2,496 | 9,600 |
| 1,200 | 20,000 | 19,998 | 19,996 | 1,200 |

Count the work between pin changes. The start bit includes SET and the loop counter load. Each data bit includes OUT and the loop branch. The stop bit includes SET, JMP, the queue check and PULL. If the queue is empty, the line stays idle until data arrives.

## Fixed delays and safeguards

| Source | At 48 MHz |
| --- | --- |
| `WAIT 22` or `WAIT 22 ticks` | 22 execution ticks |
| `WAIT 125ns` | 3 ticks |
| `WAIT 1.5us` | 36 ticks |
| `WAIT 0.48ms` | 11,520 ticks in three words |
| `WAIT 480us - 1` | 11,519 delay ticks, allowing one tick for the next SET |
| `WAIT P0 LOW`, `WAIT P0 RISE`, `WAIT TX_DATA` | Existing pin and queue operations |

Time values can use ns, us (or µs) and ms. A long wait expands to consecutive delays of at most 4,095 ticks each. Labels resolve after expansion. The page must fit in 64 words, including all expanded delays.

Rounding produces a warning. Use `--exact` to reject it. Missing baud for BIT, invalid rates, delays shorter than one tick after rounding or subtraction, and page overflow are errors. Timing expressions account only for the overhead you explicitly subtract. They do not check all paths through the program or guarantee that a peer can tolerate the resulting baud error. The relay example needs more than four ticks per bit. For the existing specialized 6 Mbaud program, see [rates.py](../uart/rates.py).

The Python interface accepts `compile_page(source, clock="48MHz", baud=115200)`. Use `exact=True` to reject rounding and `report=callback` to collect warnings.
