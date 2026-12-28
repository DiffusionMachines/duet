"""PS/2 host. A0 clock and A1 data are both open drain."""

from ..assembler import compile_page
from ..commands import BYTE_MASK
from ..isa import TICK_HZ
from .base import Engine, Page, Protocol

TICKS_PER_US = TICK_HZ // 1_000_000
SAMPLE_TICKS = 15 * TICKS_PER_US
TIMEOUT_TICKS = 150 * TICKS_PER_US
OPEN_DRAIN = 0b11
PARITY_BIT = 0x80
RX_BYTES = 2

FALLING_EDGE = """
    WAIT P0 HIGH_BOUNDED
    WAIT P0 LOW_BOUNDED
"""
SAMPLE_BIT = f"""
    {FALLING_EDGE}
    IN P1 LSB
"""
RECEIVE_PROGRAM = f"""
    {FALLING_EDGE}
    JMP bad IF P1 HIGH
    REPEAT 8 {{
        {SAMPLE_BIT}
    }}
    PUSH
    {SAMPLE_BIT}
    PUSH
    {FALLING_EDGE}
    JMP bad IF P1 LOW
    END
bad:
    END 1
"""

SEND_BIT = f"""
    WAIT P0 LOW_BOUNDED
    WAIT {SAMPLE_TICKS}
    OUT P1 LSB
    WAIT P0 HIGH_BOUNDED
"""
# Request to send, shift eight bits and parity, then check the link ACK.
COMMAND_PROGRAM = f"""
    PULL
    COUNT 8
    SET 0b11 0b10
    WAIT 110us
    SET P1 LOW
    WAIT 8us
    SET P0 HIGH
    WAIT P0 HIGH_BOUNDED
byte:
    {SEND_BIT}
    NEXT byte
    PULL
    {SEND_BIT}
    WAIT P0 LOW_BOUNDED
    WAIT {SAMPLE_TICKS}
    SET P1 HIGH
    WAIT P0 HIGH_BOUNDED
    WAIT P0 LOW_BOUNDED
    WAIT {SAMPLE_TICKS}
    JMP no_ack IF P1 HIGH
    WAIT P0 HIGH_BOUNDED
    WAIT P1 HIGH_BOUNDED
    END
no_ack:
    WAIT P0 HIGH_BOUNDED
    END 2
"""


class PS2(Protocol):
    def engines(self) -> tuple[Engine]:
        return (
            Engine(self.receive(), self.command(), open_drain=OPEN_DRAIN, timeout=TIMEOUT_TICKS),
        )

    def receive(self) -> Page:
        return compile_page(RECEIVE_PROGRAM)

    def command(self) -> Page:
        return compile_page(COMMAND_PROGRAM)


def tx_words(value):
    """Queue data followed by the odd parity bit."""
    if not 0 <= value <= BYTE_MASK:
        raise ValueError("PS/2 sends one byte per frame")
    return value, (value.bit_count() + 1) & 1


def checked_rx(result, fifo):
    """Validate the data byte and the left-aligned parity sample."""
    if result or len(fifo) != RX_BYTES or fifo[1] not in (0, PARITY_BIT):
        raise ValueError("framing")
    data, parity = fifo
    if (data.bit_count() + int(bool(parity))) % 2 != 1:
        raise ValueError("parity")
    return data


def command_page():
    return PS2().command()


def ps2_rx():
    return PS2().receive()
