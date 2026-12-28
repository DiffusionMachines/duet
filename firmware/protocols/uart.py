"""8N1 UART. Engine A receives on A0 and engine B transmits on B0."""

from typing import Literal

from pydantic import Field, field_validator

from ..assembler import compile_page
from ..commands import BYTE_BITS, START_BOTH, Command, word
from ..isa import TICK_HZ
from .base import Engine, Page, Protocol

MIN_BAUD = 1_200
MAX_BAUD = 6_000_000
DEFAULT_BAUD = 1_000_000
MAX_ERROR = 0.01
RELAY = "relay"
HOST = "host"

RX_REARM_TICKS = 3
TX_RESTART_TICKS = 5
FAST_BIT_TICKS = 4
WAIT_TICKS = "WAIT {ticks}"

RX_PROGRAM = """
    WAIT P0 HIGH
ready:
    WAIT P0 LOW
    {settle}
    JMP ready IF P0 HIGH
    COUNT 8
    WAIT {ticks} - 2
data:
    IN P0 LSB
    WAIT {ticks} - 2
    NEXT data
    JMP bad IF P0 LOW
    PUSH
    JMP ready
bad:
    END 1
"""

TX_PROGRAM = """
    SET P0 HIGH
ready:
    WAIT TX_DATA
    PULL
    {frame}
    SET P0 HIGH
    {stop}
    JMP ready
"""

TX_FRAME = """
    COUNT 8
    SET P0 LOW
    WAIT {ticks} - 1
data:
    OUT P0 LSB
    WAIT {ticks} - 2
    NEXT data
"""

# At four ticks per bit, unroll the loop to save the COUNT instruction.
FAST_BIT = """
    OUT P0 LSB
    WAIT 3
"""
FAST_FRAME = f"""
    SET P0 LOW
    WAIT 3
    {FAST_BIT * BYTE_BITS}
"""


def period(baud: int) -> int:
    if not MIN_BAUD <= baud <= MAX_BAUD:
        raise ValueError(f"choose {MIN_BAUD} to {MAX_BAUD} baud")
    ticks = round(TICK_HZ / baud)
    if abs(TICK_HZ / ticks / baud - 1) > MAX_ERROR:
        raise ValueError(
            f"nearest tick count gives {TICK_HZ / ticks:.2f} baud, over {MAX_ERROR:.0%} error"
        )
    return ticks


def _wait(ticks: int) -> str:
    return WAIT_TICKS.format(ticks=ticks) if ticks > 0 else ""


def rx(ticks: int) -> Page:
    phase = min(ticks // 2, ticks - RX_REARM_TICKS)
    return compile_page(RX_PROGRAM.format(ticks=ticks, settle=_wait(phase - 1)))


def tx(ticks: int) -> Page:
    frame = FAST_FRAME if ticks == FAST_BIT_TICKS else TX_FRAME.format(ticks=ticks)
    return compile_page(TX_PROGRAM.format(frame=frame, stop=_wait(ticks - TX_RESTART_TICKS)))


class UART(Protocol):
    baud: int = Field(default=DEFAULT_BAUD, ge=MIN_BAUD, le=MAX_BAUD)
    mode: Literal[RELAY, HOST] = RELAY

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
            word(Command.RELAY, int(self.mode == RELAY)),
            word(Command.START, START_BOTH),
        ]


def boot(baud, mode=RELAY):
    return UART(baud=baud, mode=mode).boot()
