## How it works

Duet runs two small programs in parallel. Bank A owns UIO 0–3 and bank B owns UIO 4–7. Each bank has two volatile pages of 64 instructions, separate 32-byte transmit and receive queues, two shifters, a counter, a timer and one edge capture slot. A program can generate a clock or wait for a peer. Both use the same 48 MHz clock. One instruction tick takes two clocks, about 41.67 ns.

A four-wire SPI host or an external SPI NOR flash loads the same command words through one decoder. Programs remain in place between transfers. Pin numbers are instruction operands. Each pin can be an input, a push-pull output or an open-drain output. Both banks sample their inputs through two registers. A selected edge stores a snapshot of all four local pins for later use.

In host mode, software fills and drains the queues. In relay mode, A forwards received bytes to B. Reset disables the relay. Either source can enable it before starting the engines.

## Boot selection

Keep a running 48 MHz clock and hold reset low for at least eight clocks. Hold host select high (UI2) and abort low (UI3). Leave reset asserted until the flash is ready to read. The last rising clock with reset asserted or ena low samples the straps.

| UI4 | UI6 | Startup | UO7 after startup |
| --- | --- | --- | --- |
| 0 | Either | SPI host, no flash connected | B transmit space |
| 1 | 0 | Read SPI NOR, then accept host commands | Flash select high |
| 1 | 1 | Skip the fitted flash and accept host commands | Flash select high |

With flash fitted, wire UO7 to CS#, UO6 to SCK, UO5 to SI and UI5 to SO. Use mode 0 and three-byte addressing. Provide a pull-up on CS# and a defined level on SO when disconnected. Keep WP# and HOLD# inactive. UI7 is unused. Strap UI4 high whenever the flash is wired, even for a host-only session.

The chip sends 03 00 00 00 at 1 MHz and reads a big-endian image. Its fields are magic D606, a 16-bit count, 2 to 510 host words including a final START, and a 16-bit CRC-16/CCITT-FALSE over the preceding bytes (initial FFFF, polynomial 1021). Use setup commands 0 through 4, 8 or 9 before START. Each page must load sequentially from zero. The checks cover image integrity and setup structure. Instruction legality is checked during execution.

All eight protocol outputs remain disabled until the CRC passes. After CS# rises, UO5 and UO6 resume normal status. UO7 stays high with a fitted flash. Read B transmit space in bit 12 of command 68000000. Wait for flash select to go low and then high again, leave host select high for eight clocks and send a fresh host frame. On an invalid image the chip invalidates both banks, clears queues and relay, raises UO3 and accepts host commands. CLEAR either bank to clear the boot fault. Hold UI3 high for eight clocks to abort into host mode. A hardware reset or re-enable retries the strapped boot.

## How to test

Supply 48 MHz on clk and keep ena high. Set ui_in to 0x04, hold rst_n low for eight clocks, then release it. Keep UI3 low during normal operation. Use mode 0 SPI, most significant bit first, with SCK on UI0, MOSI on UI1, active-low select on UI2 and MISO on UO0. Start at 1 MHz. Give each 32-bit word its own select pulse with at least eight system clock cycles of setup, hold and separation. Read the low 16 response bits.

For a first check, send the following five hexadecimal words in order.

| Word | Effect |
| --- | --- |
| 00000000 | Clear bank A and reset the shared service |
| 10001011 | Drive local pin 0 high when executed |
| 1020002A | Finish with result 0x2A |
| 50000001 | Run bank A on page zero |
| 60000000 | Expect status 0x522A |

UIO0 should remain high and UO1 should indicate completion. Clear bank A to release it. UO2 reports completion of B and UO3 reports an engine or boot fault. UO4 and UO5 indicate available receive bytes, UO6 and UO7 indicate transmit space when no flash is fitted. The service masks the host flags for the queues it owns.

## External hardware

A clock source, an SPI host and a logic analyzer or protocol peer suffice. The I²C and 1-Wire examples require external pull-ups. Match the board I/O domain and use a suitable external level adapter for other voltages. Drive strength and voltage are fixed by the carrier and pads. Allow for synchronization delay before another device drives a shared pin.

## Host and relay data paths

On the wire, each word has a 4-bit command, a 1-bit bank number, a 6-bit index, five zero bits and a 16-bit payload, in that order. The status snapshot is taken at the end of the header. A valid frame commits on chip-select rising. A response to a write describes state **before** the write. Use a subsequent status word to see its effect.

| Command | Bank A example | Meaning |
| --- | --- | --- |
| 0 | `00000000` | Clear one engine and disable the shared relay |
| 1 or 9 | `10001011` | Append one 16-bit instruction to page 0 or 1, starting with index 0 |
| 2 | `20000003` | Configure open-drain mask, edge source and optional chip-select guard |
| 3 | `300003E8` | Set timeout to 1000 execution ticks for bounded waits |
| 4 | `40000055` | Queue byte 55 hex for the engine to pull, if there is space |
| 5 | `50000003` | Start A and B together. Bits 0 and 1 enable starts. Bits 8 and 9 select their pages |
| 6 | `60000000` | Read status without consuming data |
| 7 | `70000000` | Read and consume one host-visible receive byte if bit 15 of the reply is set |
| 8 | `80000001` | While both engines are idle, set index 0 to relay (1) or host (0) |

For bank B add `08000000` to a bank-specific word. Command 5 uses its own start mask and command 8 is shared. The status bits from 15 down to 8 are running, done, fault, TX space, RX available, TX data available, RX space and active page. The low byte is the result. A receive reply with bit 15 clear has **no valid byte**. Ignore its low bits.

In host mode the host can read a received packet, make a decision and queue a response. The turnaround test sends `55 d5 2a 02 52 03 7f` to A0. The host reads it with command 7, checks the checksum, looks up key 03 and queues `55 d5 01 01 9d 61` for B with six command 4 words. B emits the response on B0. The first write is `48000055`. Application state lives in host software.

In relay mode a byte moves from A RX to B TX whenever A has data and B has space. Only the relay owns these two queues. Host reads of A RX return invalid and writes to B TX have no effect. The host still controls A TX and B RX. The two 32-byte queues allow a finite stall. An unthrottled sender can eventually overrun this capacity.

## Programming

The assembler translates one `.duet` file into a sequence of 32-bit SPI commands. Each Load carries a 16-bit instruction. The last command starts all selected engines together. The same commands form the payload of a flash image.

```sh
./duet assemble examples/bringup.duet --bank B
./duet assemble examples/relay.duet --baud 9600 --flash > relay.bin
```

By default the output is one hexadecimal word per line. `--binary` emits raw big-endian words. `--flash` adds a boot header and CRC. With no filename the assembler uses [relay.duet](../examples/relay.duet).

A single page defaults to A. A file with explicit `.bank A` and `.bank B` sections gives each engine its own labels and 64-word limit. The optional `.relay` header reserves B TX for A RX. Each section may set its pin mode with `.mode` and preload bytes with `.tx` before its first instruction. Pin numbers are local to a bank.

| Example | Effect |
| --- | --- |
| `SET P0 HIGH` | Drives a pin high. `LOW` drives low and `Z` releases it. |
| `OUT P1 MSB` | Shifts one bit from the output register onto P1. |
| `IN P2 LSB` | Shifts a pin sample into the input register. A trailing `SAVED` selects the captured sample. |
| `PULL` | Loads a byte from TX. An empty queue raises fault E4. |
| `PUSH` | Queues the input byte in RX and clears the shifter. A full queue raises E5. |
| `REPEAT 8 {` | Repeats the lines up to a closing `}`. The engine has one loop counter. |
| `COUNT 8` and `NEXT bit` | Load the loop counter early and branch to `bit:` while iterations remain. These use the same counter as `REPEAT`. |
| `JMP ready IF P0 HIGH` | Jumps on the indicated level. `JMP ready` always jumps. |
| `WAIT TX_DATA` | Waits for a TX byte. Other conditions include `RX_SPACE`, pin levels and edges. |
| `END 0x2A` | Stops with an 8-bit result and leaves the pin state unchanged. |

`WAIT P0 LOW` waits indefinitely. `WAIT P0 LOW_BOUNDED` uses the host timeout. `WAIT P0 RISE` and `WAIT P0 FALL` require the matching edge pin in the host pin mode word.

At 48 MHz one tick takes two system clocks. `.clock 48MHz` and `.baud 1000000` give 24 ticks per bit. `WAIT BIT - 2` delays 22 ticks, leaving one tick each for the output and loop branch. `WAIT BIT/2` delays half a bit before the next instruction. `WAIT 480us` expands to three delay words. The assembler resolves labels after expansion and rejects pages longer than 64 words. Command-line rates override source directives. `--exact` rejects rounding.

Each bank addresses 128 words of a 256 × 16 single-port SRAM. Reset invalidates the page lengths, resets queue pointers and releases the pins. It does not erase the SRAM. The selected boot source must reload the programs after reset. The FPGA variant infers a synchronous 128 × 16 memory per bank. The four byte queues are separate from program storage.
