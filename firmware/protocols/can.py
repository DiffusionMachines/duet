"""Host framing and Duet firmware for a single Classical CAN base data frame."""

from pydantic import Field, field_validator

from ..assembler import compile_page
from ..commands import BYTE_BITS, FIFO_DEPTH
from ..isa import TICK_HZ
from .base import Engine, Page, Protocol

MAX_RATE = 1_000_000
CAPTURE_BYTES = 17
ID_BITS = 11
ID_LIMIT = 0x7F0  # Standard identifiers exclude the reserved all-ones prefix.
MAX_PAYLOAD = 8
DOMINANT, RECESSIVE = "0", "1"
CONTROL_BITS = "000"
DLC_BITS = 4
DLC_START = 1 + ID_BITS + len(CONTROL_BITS)
HEADER_BITS = DLC_START + DLC_BITS
CRC_BITS = 15
CRC_POLY = 0x4599
CRC_MASK = (1 << CRC_BITS) - 1
CRC_DIVISOR = (1 << CRC_BITS) | CRC_POLY
STUFF_RUN = 5
END_FIELD = RECESSIVE * 8  # ACK delimiter and seven EOF bits.
FRAME_TAIL_BITS = 12  # ACK, delimiter, EOF, intermission
BYTE_LOOP_TICKS = 2  # NEXT and PULL
SAMPLE_FRACTION = (3, 4)

# TXD feedback on A0, transceiver RXD on A1. Check arbitration on recessive bits.
TX_BIT = """
    OUT P0 MSB
    WAIT {sample} - 2
    JMP check{bit} IF P0 HIGH
    JMP rest{bit}
check{bit}:
    JMP overridden IF P1 LOW
rest{bit}:
    WAIT {tail}
"""
TX_PROGRAM = """
    SET P0 HIGH
    REPEAT 11 {{
        JMP busy IF P1 LOW
        WAIT {ticks} - 2
    }}
    REPEAT {length} {{
        PULL
        {bits}
    }}
    WAIT {ack_sample}
    JMP noack IF P1 HIGH
    WAIT {frame_tail}
    END
noack:
    END 1
overridden:
    END 2
busy:
    END 3
"""

# B0 receives RXD. The final bit reserves two ticks for PUSH and NEXT.
RX_BIT = """
    IN P0 MSB
    WAIT {ticks} - 1
"""
LISTEN_PROGRAM = """
    COUNT {length}
    WAIT P0 HIGH_BOUNDED
    WAIT P0 LOW_BOUNDED
    WAIT {half_bit} - 1
byte:
    {bits}
    IN P0 MSB
    WAIT {ticks} - 3
    PUSH
    NEXT byte
    END
"""


class CAN(Protocol):
    """A0 TXD, A1 RXD for arbitration. B0 listens to the same or a separate RXD."""

    rate: int = Field(default=MAX_RATE, gt=0, le=MAX_RATE)
    length: int = Field(ge=1, le=FIFO_DEPTH, description="Packed frame length in bytes")

    @field_validator("rate")
    @classmethod
    def whole_ticks(cls, rate: int) -> int:
        if TICK_HZ % rate:
            raise ValueError("bit rate must divide the instruction clock")
        return rate

    def engines(self) -> tuple[Engine, Engine]:
        return Engine(self.transmit()), Engine(listen(self.rate))

    def transmit(self) -> Page:
        ticks = TICK_HZ // self.rate
        numerator, denominator = SAMPLE_FRACTION
        sample = numerator * ticks // denominator
        bits = []
        for bit in range(BYTE_BITS):
            overhead = BYTE_LOOP_TICKS if bit == BYTE_BITS - 1 else 0
            tail = ticks - sample - 1 - overhead
            bits.append(TX_BIT.format(bit=bit, sample=sample, tail=tail))
        return compile_page(
            TX_PROGRAM.format(
                ticks=ticks,
                length=self.length,
                bits="".join(bits),
                ack_sample=sample + 1,
                frame_tail=ticks * FRAME_TAIL_BITS - sample - 1,
            )
        )


def tx(rate, length):
    return CAN(rate=rate, length=length).transmit()


def listen(rate: int) -> Page:
    if not 0 < rate <= MAX_RATE or TICK_HZ % rate:
        raise ValueError("invalid CAN bit rate")
    ticks = TICK_HZ // rate
    return compile_page(
        LISTEN_PROGRAM.format(
            length=CAPTURE_BYTES,
            ticks=ticks,
            half_bit=ticks // 2,
            bits=RX_BIT.format(ticks=ticks) * (BYTE_BITS - 1),
        )
    )


def encode(identifier, payload):
    if not 0 <= identifier < ID_LIMIT or len(payload) > MAX_PAYLOAD:
        raise ValueError("Use a standard identifier and 0..8 data bytes")
    header = f"{DOMINANT}{identifier:0{ID_BITS}b}{CONTROL_BITS}{len(payload):0{DLC_BITS}b}"
    fields = header + "".join(f"{x:0{BYTE_BITS}b}" for x in payload)
    crc = 0
    for bit in fields:
        feedback = (crc >> (CRC_BITS - 1)) ^ int(bit)
        crc = ((crc << 1) & CRC_MASK) ^ (CRC_POLY if feedback else 0)
    wire = ""
    for bit in fields + f"{crc:0{CRC_BITS}b}":
        wire += bit
        if wire.endswith(bit * STUFF_RUN):
            wire += str(1 - int(bit))
    return wire + RECESSIVE


def pack(wire):
    padded = RECESSIVE * (-len(wire) % BYTE_BITS) + wire
    return bytes(int(padded[k : k + BYTE_BITS], 2) for k in range(0, len(padded), BYTE_BITS))


def parse(bits):
    """Remove stuffing, read the data length and check the CRC remainder."""
    clear = ""
    n = run = 0
    previous = ""
    size = HEADER_BITS
    while len(clear) < size:
        bit = bits[n]
        n += 1
        clear += bit
        run = run + 1 if bit == previous else 1
        previous = bit
        if run == STUFF_RUN:
            if bits[n] == bit:
                raise ValueError("stuff")
            previous = bits[n]
            run = 1
            n += 1
        if len(clear) == HEADER_BITS:
            dlc = int(clear[DLC_START:HEADER_BITS], 2)
            if (
                clear[0] != DOMINANT
                or clear[1 + ID_BITS : DLC_START] != CONTROL_BITS
                or dlc > MAX_PAYLOAD
            ):
                raise ValueError("format")
            size = HEADER_BITS + BYTE_BITS * dlc + CRC_BITS
    remainder = int(clear, 2)
    while remainder.bit_length() > CRC_BITS:
        remainder ^= CRC_DIVISOR << (remainder.bit_length() - CRC_BITS - 1)
    if remainder:
        raise ValueError("crc")
    if bits[n] != RECESSIVE or bits[n + 2 : n + 2 + len(END_FIELD)] != END_FIELD:
        raise ValueError("delimiter or EOF")
    return (
        int(clear[1 : 1 + ID_BITS], 2),
        bytes(
            int(clear[i : i + BYTE_BITS], 2) for i in range(HEADER_BITS, size - CRC_BITS, BYTE_BITS)
        ),
        bits[n + 1] == DOMINANT,
    )
