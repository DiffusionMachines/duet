"""SPI controller. P0 SCK, P1 MOSI, P2 MISO, P3 active-low select."""

from typing import Literal

from pydantic import Field

from ..assembler import compile_page
from ..commands import A, B, START_A, START_BOTH, Command, word
from .base import Engine, Page, Protocol

OUTPUTS = 0b1011
CS_HIGH = 0b1000


class SPI(Protocol):
    mode: int = Field(default=0, ge=0, le=3)

    def engines(self) -> tuple[Engine]:
        return (Engine(self.transfer(), open_drain=0),)

    def transfer(self) -> Page:
        """One byte, MSB first. Each half-cycle lasts twelve ticks."""
        idle = self.mode >> 1
        leading, trailing = ("LOW", "HIGH") if idle else ("HIGH", "LOW")
        if self.mode & 1:
            shift = f"""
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
        else:
            shift = f"""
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
        return compile_page(f"""
            SET {OUTPUTS} {CS_HIGH | idle}
            PULL
            COUNT 8
            SET P3 LOW
            {shift}
            WAIT 10
            SET P3 HIGH
            PUSH
            END
        """)


class FastSPI(Protocol):
    """Mode 0. At 12 MHz, A supplies the clock and B shifts both data lines."""

    mhz: Literal[6, 12] = 6

    def engines(self) -> tuple[Engine] | tuple[Engine, Engine]:
        if self.mhz == 6:
            bit = """
                OUT P1 MSB
                SET P0 HIGH
                IN P2 MSB
                SET P0 LOW
            """
            transfer = compile_page(f"""
                SET {OUTPUTS} {CS_HIGH}
                PULL
                SET P3 LOW
                {bit * 8}
                PUSH
                SET P3 HIGH
                END
            """)
            return (Engine(transfer),)

        pulse = "SET P0 HIGH\nSET P0 LOW\n"
        clock = compile_page(f"""
            SET 0b1001 {CS_HIGH}
            SET P3 LOW
            WAIT 2
            {pulse * 8}
            WAIT 1
            SET P3 HIGH
            END
        """)
        # B0 MOSI, B1 MISO. The ninth sample compensates for input synchronization.
        shift = "OUT P0 MSB\nIN P1 MSB\n"
        data = compile_page(f"""
            PULL
            WAIT 2
            {shift * 8}
            WAIT 1
            IN P1 MSB
            PUSH
            END
        """)
        return Engine(clock), Engine(data)

    def start(self, value: int) -> list[int]:
        if not 0 <= value <= 255:
            raise ValueError("SPI sends one byte per transfer")
        split = self.mhz == 12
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
