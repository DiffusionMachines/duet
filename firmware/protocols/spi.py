"""SPI controller. P0 SCK, P1 MOSI, P2 MISO, P3 active-low select."""

from typing import Literal

from pydantic import Field

from ..assembler import compile_page
from ..commands import BYTE_BITS, BYTE_MASK, START_A, START_BOTH, A, B, Command, word
from .base import Engine, Page, Protocol

DEFAULT_MODE = 0
MAX_MODE = 3
CPHA = 0b01
CPOL = 0b10
OUTPUTS = 0b1011
CLOCK_OUTPUTS = 0b1001
CS_HIGH = 0b1000
PUSH_PULL = 0
SINGLE_MHZ = 6
SPLIT_MHZ = 12
LOW, HIGH = "LOW", "HIGH"

TRANSFER_PROGRAM = """
    SET {outputs} {idle}
    PULL
    COUNT 8
    SET P3 LOW
    {shift}
    WAIT 10
    SET P3 HIGH
    PUSH
    END
"""

# Twelve instruction ticks per half-cycle, including the clock transition.
SAMPLE_LEADING = """
    WAIT 1
bit:
    OUT P1 MSB
    WAIT 9
    SET P0 {leading}
    WAIT 1
    IN P2 MSB
    WAIT 9
    SET P0 {trailing}
    NEXT bit
"""

SAMPLE_TRAILING = """
    WAIT 11
bit:
    SET P0 {leading}
    OUT P1 MSB
    WAIT 10
    SET P0 {trailing}
    WAIT 1
    IN P2 MSB
    WAIT 8
    NEXT bit
"""

FAST_BIT = """
    OUT P1 MSB
    SET P0 HIGH
    IN P2 MSB
    SET P0 LOW
"""
FAST_PROGRAM = f"""
    SET {OUTPUTS} {CS_HIGH}
    PULL
    SET P3 LOW
    {FAST_BIT * BYTE_BITS}
    PUSH
    SET P3 HIGH
    END
"""

# At 12 MHz engine A clocks the bus while B shifts both data lines.
CLOCK_PULSE = """
    SET P0 HIGH
    SET P0 LOW
"""
CLOCK_PROGRAM = f"""
    SET {CLOCK_OUTPUTS} {CS_HIGH}
    SET P3 LOW
    WAIT 2
    {CLOCK_PULSE * BYTE_BITS}
    WAIT 1
    SET P3 HIGH
    END
"""

# B0 MOSI, B1 MISO. The ninth sample compensates for input synchronization.
DATA_BIT = """
    OUT P0 MSB
    IN P1 MSB
"""
DATA_PROGRAM = f"""
    PULL
    WAIT 2
    {DATA_BIT * BYTE_BITS}
    WAIT 1
    IN P1 MSB
    PUSH
    END
"""


class SPI(Protocol):
    mode: int = Field(default=DEFAULT_MODE, ge=DEFAULT_MODE, le=MAX_MODE)

    def engines(self) -> tuple[Engine]:
        return (Engine(self.transfer(), open_drain=PUSH_PULL),)

    def transfer(self) -> Page:
        idle_high = bool(self.mode & CPOL)
        leading, trailing = (LOW, HIGH) if idle_high else (HIGH, LOW)
        phase = SAMPLE_TRAILING if self.mode & CPHA else SAMPLE_LEADING
        return compile_page(
            TRANSFER_PROGRAM.format(
                outputs=OUTPUTS,
                idle=CS_HIGH | int(idle_high),
                shift=phase.format(leading=leading, trailing=trailing),
            )
        )


class FastSPI(Protocol):
    """Mode 0 with unrolled transfers."""

    mhz: Literal[SINGLE_MHZ, SPLIT_MHZ] = SINGLE_MHZ

    def engines(self) -> tuple[Engine] | tuple[Engine, Engine]:
        if self.mhz == SINGLE_MHZ:
            return (Engine(compile_page(FAST_PROGRAM)),)
        return Engine(compile_page(CLOCK_PROGRAM)), Engine(compile_page(DATA_PROGRAM))

    def start(self, value: int) -> list[int]:
        if not 0 <= value <= BYTE_MASK:
            raise ValueError("SPI sends one byte per transfer")
        split = self.mhz == SPLIT_MHZ
        return [
            word(Command.TX, value, B if split else A),
            word(Command.START, START_BOTH if split else START_A),
        ]


def controller(mode):
    return SPI(mode=mode).transfer()


def fast_pages(mhz):
    return [engine.primary for engine in FastSPI(mhz=mhz).engines()]


def setup(mhz):
    return FastSPI(mhz=mhz).setup()


def start(mhz, tx):
    return FastSPI(mhz=mhz).start(tx)
