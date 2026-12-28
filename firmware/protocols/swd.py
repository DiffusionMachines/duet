"""Single-peer SWD reads. P0 SWCLK, P1 SWDIO. Idle clock high."""

from ..assembler import compile_page
from ..commands import BYTE_BITS
from .base import Engine, Page, Protocol

DP_ADDRESSES = (0, 4, 8, 12)
START_AND_PARK = 0x81
READ_BIT = 0b10
REQUEST_PARITY_SHIFT = 5
ACK_BITS = 3
ACK_MASK = (1 << ACK_BITS) - 1
ACK_OK = 0b001
DATA_BITS = 32
DATA_BYTES = DATA_BITS // BYTE_BITS
DATA_MASK = (1 << DATA_BITS) - 1
REPLY_BYTES = DATA_BYTES + 1
TAIL_BITS = ACK_BITS + 1  # ACK and parity add four bits to the data word.
TAIL_SHIFT = BYTE_BITS - TAIL_BITS
PADDING_MASK = (1 << TAIL_SHIFT) - 1
SHORT_REPLIES = {0x40: "WAIT", 0x80: "FAULT"}
OK = "OK"
PROTOCOL_ERROR = "PROTOCOL"
PARITY_ERROR = "PARITY"

RESET_PROGRAM = """
    SET 0b11 0b10
    REPEAT 56 {
        WAIT 1
        SET P0 HIGH
        WAIT 1
        SET P0 LOW
    }
    SET P1 LOW
    REPEAT 8 {
        SET P0 LOW
        WAIT 1
        SET P0 HIGH
    }
    WAIT 1
    END
"""

RECEIVE_GROUP = """
    REPEAT {bits} {{
        SET P0 LOW
        IN P1 LSB
        SET P0 HIGH
    }}
    PUSH
"""
FULL_REPLY = RECEIVE_GROUP.format(bits=BYTE_BITS) * DATA_BYTES + RECEIVE_GROUP.format(
    bits=TAIL_BITS
)
SHORT_REPLY = RECEIVE_GROUP.format(bits=ACK_BITS)

# Only OK has ACK bit zero set. Read ACK + data + parity, or just ACK.
READ_PROGRAM = f"""
    PULL
    REPEAT 8 {{
        SET P0 LOW
        OUT P1 LSB
        SET P0 HIGH
    }}
    SET P1 Z
    SET P0 LOW
    WAIT 1
    SET P0 HIGH
    WAIT 2
    JMP nack IF P1 LOW
    {FULL_REPLY}
    JMP turn
nack:
    {SHORT_REPLY}
turn:
    SET P0 LOW
    WAIT 1
    SET P0 HIGH
    WAIT 1
    REPEAT 8 {{
        SET P0 LOW
        SET P1 LOW
        SET P0 HIGH
    }}
    WAIT 1
    END
"""


class SWD(Protocol):
    def engines(self) -> tuple[Engine]:
        return (Engine(self.reset(), self.read()),)

    def reset(self) -> Page:
        return compile_page(RESET_PROGRAM)

    def read(self) -> Page:
        return compile_page(READ_PROGRAM)


def line_reset():
    return SWD().reset()


def read_page():
    return SWD().read()


def dp_read_request(address):
    """DP read, LSB first, parity over APnDP, RnW and the address bits."""
    if address not in DP_ADDRESSES:
        raise ValueError("Expected a word address within one DP bank")
    bits = READ_BIT | address
    parity = bits.bit_count() & 1
    return START_AND_PARK | (bits << 1) | (parity << REQUEST_PARITY_SHIFT)


def decode_reply(raw):
    """Return (status, value). Never hand corrupt data to an application."""
    if len(raw) == 1:
        return SHORT_REPLIES.get(raw[0], PROTOCOL_ERROR), None
    if len(raw) != REPLY_BYTES or raw[0] & ACK_MASK != ACK_OK or raw[-1] & PADDING_MASK:
        return PROTOCOL_ERROR, None
    packed = int.from_bytes(bytes(raw[:DATA_BYTES]), "little") | (
        (raw[-1] >> TAIL_SHIFT) << DATA_BITS
    )
    value = (packed >> ACK_BITS) & DATA_MASK
    parity = packed >> (ACK_BITS + DATA_BITS)
    if (value.bit_count() + parity) & 1:
        return PARITY_ERROR, None
    return OK, value
