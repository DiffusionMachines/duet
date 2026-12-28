"""Host framing and Duet firmware for a single Classical CAN base data frame."""

from pydantic import Field, field_validator

from ..assembler import compile_page
from ..isa import TICK_HZ
from .base import Engine, Page, Protocol

CRC_POLY = 0x4599
CRC_MASK = 0x7FFF
CAPTURE_BYTES = 17


def encode(identifier, payload):
    if not 0 <= identifier <= 0x7FF or identifier >> 4 == 0x7F or len(payload) > 8:
        raise ValueError("Use a standard identifier and 0..8 data bytes")
    fields = f"0{identifier:011b}000{len(payload):04b}" + "".join(f"{x:08b}" for x in payload)
    crc = 0
    for b in fields:
        feedback = (crc >> 14) ^ int(b)
        crc = ((crc << 1) & CRC_MASK) ^ (CRC_POLY if feedback else 0)
    wire = ""
    for bit in fields + f"{crc:015b}":
        wire += bit
        if wire.endswith(bit * 5):
            wire += str(1 - int(bit))
    return wire + "1"  # recessive CRC delimiter, ACK sampled separately


def pack(wire):
    padded = "1" * (-len(wire) % 8) + wire
    return bytes(int(padded[k : k + 8], 2) for k in range(0, len(padded), 8))


class CAN(Protocol):
    """A0 TXD, A1 RXD for arbitration. B0 listens to the same or a separate RXD."""

    rate: int = Field(default=1_000_000, gt=0, le=1_000_000)
    length: int = Field(ge=1, le=32, description="Packed frame length in bytes")

    @field_validator("rate")
    @classmethod
    def whole_ticks(cls, rate: int) -> int:
        if TICK_HZ % rate:
            raise ValueError("bit rate must divide the instruction clock")
        return rate

    def engines(self) -> tuple[Engine, Engine]:
        return Engine(self.transmit()), Engine(listen(self.rate))

    def transmit(self) -> Page:
        """Check bus idle, arbitrate every bit at 75% and then sample ACK."""
        ticks = TICK_HZ // self.rate
        sample = 3 * ticks // 4
        bits = []
        for bit in range(8):
            # NEXT and PULL use two ticks between bytes.
            tail = ticks - sample - 1 - (2 if bit == 7 else 0)
            bits.append(f"""
                OUT P0 MSB
                WAIT {sample - 2}
                JMP check{bit} IF P0 HIGH
                JMP rest{bit}
            check{bit}:
                JMP overridden IF P1 LOW
            rest{bit}:
                WAIT {tail}
            """)
        return compile_page(f"""
            SET P0 HIGH
            REPEAT 11 {{
                JMP busy IF P1 LOW
                WAIT {ticks - 2}
            }}
            REPEAT {self.length} {{
                PULL
                {"".join(bits)}
            }}
            WAIT {sample + 1}
            JMP noack IF P1 HIGH
            WAIT {ticks * 12 - sample - 1}
            END
        noack:
            END 1
        overridden:
            END 2
        busy:
            END 3
        """)


def tx(rate, length):
    return CAN(rate=rate, length=length).transmit()


def listen(rate: int) -> Page:
    """Capture 136 bits from the first falling edge. PUSH and NEXT cost two ticks."""
    if not 0 < rate <= 1_000_000 or TICK_HZ % rate:
        raise ValueError("invalid CAN bit rate")
    ticks = TICK_HZ // rate
    sample = f"IN P0 MSB\nWAIT {ticks - 1}\n"
    return compile_page(f"""
        COUNT {CAPTURE_BYTES}
        WAIT P0 HIGH_BOUNDED
        WAIT P0 LOW_BOUNDED
        WAIT {ticks // 2 - 1}
    byte:
        {sample * 7}
        IN P0 MSB
        WAIT {ticks - 3}
        PUSH
        NEXT byte
        END
    """)


def parse(bits):
    """Parse a fixed CAN capture. Verify a zero CRC remainder by polynomial division."""
    clear = ""
    n = run = 0
    previous = ""
    size = 19
    while len(clear) < size:
        bit = bits[n]
        n += 1
        clear += bit
        run = run + 1 if bit == previous else 1
        previous = bit
        if run == 5:
            if bits[n] == bit:
                raise ValueError("stuff")
            previous = bits[n]
            run = 1
            n += 1
        if len(clear) == 19:
            dlc = int(clear[15:19], 2)
            if clear[0] != "0" or clear[12:15] != "000" or dlc > 8:
                raise ValueError("format")
            size = 19 + 8 * dlc + 15
    v = int(clear, 2)
    while v.bit_length() > 15:
        v ^= (0x8000 | CRC_POLY) << (v.bit_length() - 16)
    if v:
        raise ValueError("crc")
    if bits[n] != "1" or bits[n + 2 : n + 10] != "1" * 8:
        raise ValueError("delimiter or EOF")
    return (
        int(clear[1:12], 2),
        bytes(int(clear[i : i + 8], 2) for i in range(19, size - 15, 8)),
        bits[n + 1] == "0",
    )
