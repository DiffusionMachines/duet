"""Four-wire TAP controller. P0 TCK, P1 TDI, P2 TDO, P3 TMS."""

from ..assembler import compile_page
from .base import Engine, Page, Protocol

OUTPUTS = 0b1011
TMS_HIGH = 0b1000
SELECT_IR = "01100"  # Reset to Shift-IR
SELECT_DR = "100"  # Idle to Shift-DR

RESET = f"""
    SET {OUTPUTS} {TMS_HIGH}
    REPEAT 5 {{
        WAIT 1
        SET P0 HIGH
        WAIT 2
        SET P0 LOW
    }}
"""

SHIFT_BIT = """
    OUT P1 LSB
    SET P0 HIGH
    IN P2 LSB
    WAIT 1
    SET P0 LOW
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


class JTAG(Protocol):
    def engines(self) -> tuple[Engine]:
        instruction = self._scan(SELECT_IR, 4, reset=True)
        data = self._scan(SELECT_DR, 32, reset=False)
        return (Engine(instruction, data),)

    def _scan(self, path: str, width: int, *, reset: bool) -> Page:
        stages = [RESET] if reset else []
        for bit in path:
            tms = TMS_HIGH if bit == "1" else 0
            stages.append(f"""
                SET {OUTPUTS} {tms}
                WAIT 2
                SET P0 HIGH
                WAIT 2
            """)
        stages.append("SET P0 LOW")
        for offset in range(0, width, 8):
            last = offset + 8 >= width
            # Raise TMS before the final clock to leave Shift-IR or Shift-DR.
            count = min(8, width - offset) - int(last)
            stages.append(f"""
                PULL
                REPEAT {count} {{
                    {SHIFT_BIT}
                }}
            """)
            if last:
                stages.extend(["SET P3 HIGH", SHIFT_BIT])
            stages.append("PUSH")
        stages.append(UPDATE_AND_IDLE)
        return compile_page("\n".join(stages))


def jtag_pages():
    (engine,) = JTAG().engines()
    return engine.primary, engine.alternate
