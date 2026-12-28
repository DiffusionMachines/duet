"""8N1 UART. Engine A receives on A0 and engine B transmits on B0."""

from typing import Literal

from pydantic import Field, field_validator

from ..assembler import compile_page
from ..commands import START_BOTH, Command, word
from ..isa import TICK_HZ
from .base import Engine, Page, Protocol

MAX_ERROR = 0.01


def period(baud: int) -> int:
    if not 1_200 <= baud <= 6_000_000:
        raise ValueError("choose 1200 to 6000000 baud")
    ticks = round(TICK_HZ / baud)
    if abs(TICK_HZ / ticks / baud - 1) > MAX_ERROR:
        raise ValueError(f"nearest tick count gives {TICK_HZ / ticks:.2f} baud, over 1% error")
    return ticks


class UART(Protocol):
    baud: int = Field(default=1_000_000, ge=1_200, le=6_000_000)
    mode: Literal["relay", "host"] = "relay"

    @field_validator("baud")
    @classmethod
    def check_timing(cls, baud: int) -> int:
        period(baud)
        return baud

    def engines(self) -> tuple[Engine, Engine]:
        ticks = period(self.baud)
        return Engine(rx(ticks)), Engine(tx(ticks))

    def boot(self) -> list[int]:
        return [
            *self.setup(),
            word(Command.RELAY, int(self.mode == "relay")),
            word(Command.START, START_BOTH),
        ]


def rx(ticks: int) -> Page:
    # Leave three ticks between the stop sample and the next start edge.
    phase = min(ticks // 2, ticks - 3)
    settle = f"WAIT {phase - 1}" if phase > 1 else ""
    return compile_page(f"""
        WAIT P0 HIGH
    ready:
        WAIT P0 LOW
        {settle}
        JMP ready IF P0 HIGH
        COUNT 8
        WAIT {ticks - 2}
    data:
        IN P0 LSB
        WAIT {ticks - 2}
        NEXT data
        JMP bad IF P0 LOW
        PUSH
        JMP ready
    bad:
        END 1
    """)


def tx(ticks: int) -> Page:
    # At four ticks per bit, unroll the loop to save the COUNT instruction.
    if ticks == 4:
        bit = "OUT P0 LSB\nWAIT 3\n"
        data = f"""
            SET P0 LOW
            WAIT 3
            {bit * 8}
        """
    else:
        data = f"""
            COUNT 8
            SET P0 LOW
            WAIT {ticks - 1}
        data:
            OUT P0 LSB
            WAIT {ticks - 2}
            NEXT data
        """
    stop = f"WAIT {ticks - 5}" if ticks > 5 else ""
    return compile_page(f"""
        SET P0 HIGH
    ready:
        WAIT TX_DATA
        PULL
        {data}
        SET P0 HIGH
        {stop}
        JMP ready
    """)


def boot(baud, mode="relay"):
    return UART(baud=baud, mode=mode).boot()
