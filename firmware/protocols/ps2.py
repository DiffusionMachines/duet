"""PS/2 host helpers for Duet. A0=clock, A1=data, both open drain."""

from ..assembler import compile_page
from .base import Engine, Page, Protocol

SAMPLE_TICKS = 360  # 15 us at 48 MHz


def tx_words(value):
    """Queue these two bytes in order, then start the command page."""
    if not 0 <= value < 256:
        raise ValueError("PS/2 sends one byte per frame")
    return value, (bin(value).count("1") + 1) & 1


def checked_rx(result, fifo):
    """Call after END, passing the result byte and all bytes drained from A RX."""
    if result or len(fifo) != 2 or fifo[1] not in (0, 128):
        raise ValueError("framing")
    if (bin(fifo[0]).count("1") + (fifo[1] >> 7)) % 2 != 1:
        raise ValueError("parity")
    return fifo[0]


class PS2(Protocol):
    """Device-clocked frames. The host computes and checks the parity byte."""

    def engines(self) -> tuple[Engine]:
        return (Engine(self.receive(), self.command(), open_drain=0b11, timeout=3600),)

    def receive(self) -> Page:
        falling = "WAIT P0 HIGH_BOUNDED\nWAIT P0 LOW_BOUNDED"
        sample = f"{falling}\nIN P1 LSB"
        return compile_page(f"""
            {falling}
            JMP bad IF P1 HIGH
            REPEAT 8 {{
                {sample}
            }}
            PUSH
            {sample}
            PUSH
            {falling}
            JMP bad IF P1 LOW
            END
        bad:
            END 1
        """)

    def command(self) -> Page:
        """Request to send, shift eight bits and parity, then check the link ACK."""
        send_bit = f"""
            WAIT P0 LOW_BOUNDED
            WAIT {SAMPLE_TICKS}
            OUT P1 LSB
            WAIT P0 HIGH_BOUNDED
        """
        return compile_page(f"""
            PULL
            COUNT 8
            SET 0b11 0b10
            WAIT 110us
            SET P1 LOW
            WAIT 8us
            SET P0 HIGH
            WAIT P0 HIGH_BOUNDED
        byte:
            {send_bit}
            NEXT byte
            PULL
            {send_bit}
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
        """)


def command_page():
    return PS2().command()


def ps2_rx():
    return PS2().receive()
