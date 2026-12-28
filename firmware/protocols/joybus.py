"""Joybus polling on A0. Open drain with an external pull-up."""

from ..assembler import compile_page
from ..commands import B, Command, word
from ..isa import TICK_HZ
from .base import Engine, Page, Protocol

TICKS_PER_US = TICK_HZ // 1_000_000
BIT_TICKS = 4 * TICKS_PER_US
SHORT = TICKS_PER_US - 1
LONG = BIT_TICKS - TICKS_PER_US - 1
TIMEOUT_TICKS = 20 * TICKS_PER_US


class Joybus(Protocol):
    def engines(self) -> tuple[Engine]:
        return (Engine(self.poll(), open_drain=1, timeout=TIMEOUT_TICKS),)

    def poll(self) -> Page:
        """Send seven zeros, one and stop. Sample four reply bytes at mid-bit."""
        read_byte = f"""
            REPEAT 8 {{
                WAIT P0 LOW_BOUNDED
                WAIT {BIT_TICKS // 2 - 1}
                IN P0 MSB
                WAIT P0 HIGH_BOUNDED
            }}
            PUSH
        """
        return compile_page(f"""
            WAIT P0 HIGH_BOUNDED
            REPEAT 7 {{
                SET P0 LOW
                WAIT {LONG}
                SET P0 HIGH
                WAIT {SHORT - 1}
            }}
            SET P0 LOW
            WAIT {SHORT}
            SET P0 HIGH
            WAIT {LONG}
            SET P0 LOW
            WAIT {SHORT}
            SET P0 HIGH
            WAIT P0 HIGH_BOUNDED
            {read_byte * 4}
            WAIT P0 LOW_BOUNDED
            WAIT P0 HIGH_BOUNDED
            END
        """)


def program():
    return Joybus().poll()


def setup():
    # The original standalone demo also clears the unused bank.
    clear, *load = Joybus().setup()
    return [clear, word(Command.CLEAR, bank=B), *load]
