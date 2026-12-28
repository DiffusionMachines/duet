"""One-byte I²C controller. P0 SCL and P1 SDA are both open drain."""

from typing import Literal

from ..assembler import compile_page
from .base import Engine, Page, Protocol

STANDARD_KHZ = 100
FAST_KHZ = 400
OPEN_DRAIN = 0b11
DATA_HOLD = 7
# Low and high intervals in 24 MHz instruction ticks.
PHASE_TICKS = {FAST_KHZ: (34, 26), STANDARD_KHZ: (124, 116)}

# The target may stretch SCL after the controller releases it.
DRIVE_BIT = """
    SET P0 LOW
    WAIT {hold}
    {data}
    WAIT {remaining_low}
    SET P0 HIGH
    WAIT P0 HIGH_BOUNDED
"""
SHIFT_DATA = "OUT P1 MSB"
RELEASE_DATA = "SET P1 HIGH"
PULL_DATA_LOW = "SET P1 LOW"

SEND_BYTE = """
{label}:
    {shift}
    WAIT {high} - 3
    NEXT {label}
    {release}
    WAIT {sample} - 2
    JMP nack IF P1 HIGH
"""
ADDRESS_LABEL = "address"
DATA_LABEL = "data"
ACK = 0
NACK = 1
DRIVE_OVERHEAD = 2

CLOCK_PULSE = """
    SET P0 LOW
    WAIT {low} - 1
    SET P0 HIGH
    WAIT P0 HIGH_BOUNDED
"""

STOP = """
    {pull_low}
    WAIT {high} - 2
    SET P1 HIGH
    WAIT {low}
    END {result}
"""

# TX supplies the read address. Sample a byte and send NACK before STOP.
READ_PROGRAM = """
    SET 0b11 0b11
    PULL
    COUNT 8
    WAIT P0 HIGH_BOUNDED
    WAIT P1 HIGH_BOUNDED
    WAIT {low}
    SET P1 LOW
    WAIT {high} - 1
    {address}
    COUNT 8
    WAIT {remaining} - 2
data:
    {pulse}
    WAIT {sample} - 2
    IN P1 MSB
    WAIT {remaining} - 2
    NEXT data
    {pulse}
    WAIT {high} - 3
    PUSH
    {stop}
nack:
    WAIT {remaining} - 1
    {nack}
"""

# TX supplies the write address and a data byte. Both require ACK.
WRITE_PROGRAM = """
    WAIT P0 HIGH_BOUNDED
    WAIT P1 HIGH_BOUNDED
    WAIT {low}
    SET P1 LOW
    WAIT {high} - 3
    PULL
    COUNT 8
    {address}
    WAIT {remaining} - 3
    PULL
    COUNT 8
    {data}
    WAIT {remaining} - 1
    {stop}
nack:
    WAIT {remaining} - 1
    {nack}
"""


class I2C(Protocol):
    khz: Literal[STANDARD_KHZ, FAST_KHZ] = FAST_KHZ

    def engines(self) -> tuple[Engine]:
        return (Engine(self.read(), self.write(), open_drain=OPEN_DRAIN),)

    def _compile(self, program: str) -> Page:
        low, high = PHASE_TICKS[self.khz]
        sample = high // 2

        def drive(data: str) -> str:
            return DRIVE_BIT.format(
                hold=DATA_HOLD, data=data, remaining_low=low - DATA_HOLD - DRIVE_OVERHEAD
            )

        def send(label: str) -> str:
            return SEND_BYTE.format(
                label=label,
                shift=drive(SHIFT_DATA),
                release=drive(RELEASE_DATA),
                high=high,
                sample=sample,
            )

        def stop(result: int) -> str:
            return STOP.format(pull_low=drive(PULL_DATA_LOW), high=high, low=low, result=result)

        return compile_page(
            program.format(
                low=low,
                high=high,
                sample=sample,
                remaining=high - sample,
                address=send(ADDRESS_LABEL),
                data=send(DATA_LABEL),
                pulse=CLOCK_PULSE.format(low=low),
                stop=stop(ACK),
                nack=stop(NACK),
            )
        )

    def read(self) -> Page:
        return self._compile(READ_PROGRAM)

    def write(self) -> Page:
        return self._compile(WRITE_PROGRAM)


def i2c_read(khz=FAST_KHZ):
    return I2C(khz=khz).read()


def i2c_write(khz=FAST_KHZ):
    return I2C(khz=khz).write()
