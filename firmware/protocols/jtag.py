"""Four-wire TAP controller. P0 TCK, P1 TDI, P2 TDO, P3 TMS."""

from ..assembler import compile_page
from ..commands import BYTE_BITS
from .base import Engine, Protocol

OUTPUTS = 0b1011
TMS_HIGH = 0b1000
TMS_LOW = 0
SELECT_IR = (0, 1, 1, 0, 0)  # Reset to Shift-IR
SELECT_DR = (1, 0, 0)  # Idle to Shift-DR
IR_BITS = 4
DR_BITS = 32

RESET = f"""
    SET {OUTPUTS} {TMS_HIGH}
    REPEAT 5 {{
        WAIT 1
        SET P0 HIGH
        WAIT 2
        SET P0 LOW
    }}
"""

TAP_STEP = """
    SET {outputs} {tms}
    WAIT 2
    SET P0 HIGH
    WAIT 2
"""
CLOCK_LOW = "SET P0 LOW"
SHIFT_BIT = """
    OUT P1 LSB
    SET P0 HIGH
    IN P2 LSB
    WAIT 1
    SET P0 LOW
"""
SHIFT_GROUP = """
    PULL
    REPEAT {count} {{
        {shift}
    }}
    {exit_bit}
    PUSH
"""
# The last rising edge must sample TMS high to leave the shift state.
EXIT_BIT = f"""
    SET P3 HIGH
    {SHIFT_BIT}
"""

UPDATE_AND_IDLE = f"""
    WAIT 1
    SET P0 HIGH
    WAIT 2
    SET {OUTPUTS} 0
    WAIT 2
    SET P0 HIGH
    WAIT 2
    SET P0 LOW
    END
"""

ENTER_IR = "".join(
    TAP_STEP.format(outputs=OUTPUTS, tms=TMS_HIGH if bit else TMS_LOW) for bit in SELECT_IR
)
ENTER_DR = "".join(
    TAP_STEP.format(outputs=OUTPUTS, tms=TMS_HIGH if bit else TMS_LOW) for bit in SELECT_DR
)

# One group per FIFO byte. Reserve the final bit for the TAP exit.
IR_SHIFT = SHIFT_GROUP.format(count=IR_BITS - 1, shift=SHIFT_BIT, exit_bit=EXIT_BIT)
DR_BYTE = SHIFT_GROUP.format(count=BYTE_BITS, shift=SHIFT_BIT, exit_bit="")
DR_LAST = SHIFT_GROUP.format(count=BYTE_BITS - 1, shift=SHIFT_BIT, exit_bit=EXIT_BIT)

INSTRUCTION_PROGRAM = f"""
    {RESET}
    {ENTER_IR}
    {CLOCK_LOW}
    {IR_SHIFT}
    {UPDATE_AND_IDLE}
"""
DATA_PROGRAM = f"""
    {ENTER_DR}
    {CLOCK_LOW}
    {DR_BYTE * (DR_BITS // BYTE_BITS - 1)}
    {DR_LAST}
    {UPDATE_AND_IDLE}
"""


class JTAG(Protocol):
    def engines(self) -> tuple[Engine]:
        return (Engine(compile_page(INSTRUCTION_PROGRAM), compile_page(DATA_PROGRAM)),)


def jtag_pages():
    (engine,) = JTAG().engines()
    return engine.primary, engine.alternate
