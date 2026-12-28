## How it works

Duet runs two independent protocol engines on a 48 MHz clock. Each instruction tick takes two clocks (41.67 ns). Bank A controls UIO0–3 and bank B controls UIO4–7. Both address their own pins as P0–P3.

Each engine has two 64-word pages of 16-bit instructions, separate 32-byte transmit and receive queues, two shift registers, a loop counter and a timer. It can generate a clock or follow an external one. Inputs pass through two synchronizing registers. A selected edge captures all four local pins.

In **host mode**, the host writes TX and reads RX for each engine. In **relay mode**, hardware transfers A RX bytes to B TX as space becomes available. The host retains A TX and B RX. A sustained stall can fill both relay queues.

## External hardware

| Connection | Pins | Function |
| --- | --- | --- |
| System | clk, ena, rst_n | 48 MHz clock, active-high enable, active-low reset |
| Host SPI | UI0, UI1, UI2, UO0 | SCK, MOSI, active-low select, MISO |
| Boot | UI3, UI4, UI6 | Abort, flash fitted, force host boot |
| Flash SPI | UO7, UO6, UO5, UI5 | Active-low select, SCK, MOSI, MISO |
| Status | UO1–3 | A done, B done, fault |
| Queue status | UO4–7 | A RX ready, B RX ready, A TX space, B TX space |

UI7 is unused. Protocol pins support input, push-pull and open-drain operation. Voltage and drive strength depend on the carrier and pads. Open-drain buses need external pull-ups.

### Reset and boot

Reset releases the pins, invalidates both programs and clears the queues and relay. SRAM contents are not erased. With ena high, hold rst_n low for at least eight clocks and until any flash is ready. Keep UI2 high and UI3 low. The last clock edge during reset or disable samples the boot pins.

| UI4 | UI6 | Startup |
| --- | --- | --- |
| 0 | Either | Host only, no flash attached |
| 1 | 0 | Load flash, then accept host commands |
| 1 | 1 | Bypass the fitted flash and wait for the host |

With SPI NOR fitted, tie UI4 high, pull select high and keep WP# and HOLD# inactive. The reader issues mode 0 command `0x03` at 1 MHz with a three-byte address of zero. The big-endian image contains magic `0xD606`, a 16-bit word count, 2–510 host commands ending in START, then CRC-16/CCITT-FALSE over all preceding bytes.

Protocol outputs stay disabled until validation passes. An invalid image clears both banks, raises UO3 and returns control to the host. CLEAR resets the fault. Holding UI3 high for eight clocks aborts boot.

When flash select rises after a read, UO5 and UO6 resume queue status. UO7 stays high whenever flash is fitted. B TX space remains available in status bit 12. Allow eight clocks before the first host frame.

## Host control

Host SPI uses mode 0, MSB first. Each 32-bit frame has its own select pulse. Allow at least eight system clocks each for setup, hold and separation.

| Bits | 31–28 | 27 | 26–21 | 20–16 | 15–0 |
| --- | --- | --- | --- | --- | --- |
| Field | Opcode | A = 0, B = 1 | Index | Zero | Payload |

| Opcode | Command | Effect |
| --- | --- | --- |
| 0 | CLEAR | Reset one bank and disable the relay |
| 1, 9 | LOAD | Append an instruction to page 0 or 1 in order from index 0 |
| 2 | MODE | Select open-drain pins, edge source and select guard |
| 3 | TIMEOUT | Set the bounded wait limit in ticks |
| 4 | TX | Queue one byte if space is available |
| 5 | START | Bits 0–1 start A and B, bits 8–9 select their pages |
| 6 | STATUS | Read bank state |
| 7 | RX | Consume a byte only if reply bit 15 is set |
| 8 | RELAY | With both banks idle, set index 0 to host (0) or relay (1) |

The low 16 reply bits reflect state at the end of the header. Writes take effect when select rises. Status bits 15–8 report running, done, fault, TX space, RX available, TX data, RX space and active page. Bits 7–0 hold the result.

## Programming

The assembler converts a `.duet` source into host commands ending in START. A single section defaults to A. Each `.bank` section has its own labels and 64-word limit. The optional `.relay` header connects the engines. Bank directives `.mode` and `.tx` configure pins and preload bytes before execution.

| Instructions | Function |
| --- | --- |
| SET | Drive high, drive low or release a pin |
| IN, OUT | Shift one bit in either bit order. IN can read a captured sample |
| PULL, PUSH | Load the output shifter from TX or transfer the input byte to RX |
| WAIT | Delay or wait for a pin level, selected edge or queue condition |
| JMP, COUNT, NEXT | Branch or repeat using the single loop counter shared with REPEAT |
| END | Stop with an 8-bit result and retain pin state |

An empty PULL or full PUSH faults. WAIT can guard either operation. The assembler converts times and bit periods to ticks using `.clock` and `.baud`. Command-line rates take precedence. Long delays expand before labels are resolved. `--exact` rejects rounding.

## How to test

### Host bring-up

With no flash attached, set UI to `0x04`, reset the chip and send these frames at 1 MHz. The first four come from [bringup.duet](../examples/bringup.duet).

| Word | Operation |
| --- | --- |
| 00000000 | Clear A |
| 10001011 | Load SET P0 HIGH |
| 1020002A | Load END 0x2A |
| 50000001 | Start A |
| 60000000 | Read status |

The reply should end in `0x522A`. UIO0 and UO1 should be high. Clear A to release UIO0.

### UART relay

[relay.duet](../examples/relay.duet) receives 8N1 on UIO0 and retransmits valid bytes on UIO4. At 1 Mbaud each bit spans 24 ticks. The transmit loop uses 22 for the delay and one each for output and branching.

```sh
uv run --locked ./duet assemble examples/relay.duet
uv run --locked ./duet assemble examples/relay.duet --flash > relay.bin
```

The first command prints one SPI word per line. The second produces the flash image. With either boot path, send a byte on UIO0 and compare the decoded byte on UIO4.
