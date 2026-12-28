"""One-byte I²C controller. P0 SCL and P1 SDA are both open drain."""

from typing import Literal

from ..assembler import compile_page
from .base import Engine, Page, Protocol

# Low and high intervals in 24 MHz instruction ticks.
PHASE_TICKS = {400: (34, 26), 100: (124, 116)}
DATA_HOLD = 7


class I2C(Protocol):
    khz: Literal[100, 400] = 400

    def engines(self) -> tuple[Engine]:
        return (Engine(self.read(), self.write(), open_drain=0b11),)

    def _drive(self, data: str) -> str:
        # Release SCL and wait for the peer to finish stretching it.
        low, _ = PHASE_TICKS[self.khz]
        return f"""
            SET P0 LOW
            WAIT {DATA_HOLD}
            {data}
            WAIT {low - DATA_HOLD - 2}
            SET P0 HIGH
            WAIT P0 HIGH_BOUNDED
        """

    def _send(self, label: str) -> str:
        """Shift the queued byte and sample ACK halfway through SCL high."""
        _, high = PHASE_TICKS[self.khz]
        return f"""
        {label}:
            {self._drive("OUT P1 MSB")}
            WAIT {high - 3}
            NEXT {label}
            {self._drive("SET P1 HIGH")}
            WAIT {high // 2 - 2}
            JMP nack IF P1 HIGH
        """

    def _stop(self, result: int) -> str:
        low, high = PHASE_TICKS[self.khz]
        return f"""
            {self._drive("SET P1 LOW")}
            WAIT {high - 2}
            SET P1 HIGH
            WAIT {low}
            END {result}
        """

    def read(self) -> Page:
        """TX holds a read address. Receive one byte and finish with NACK."""
        low, high = PHASE_TICKS[self.khz]
        sample = high // 2
        pulse = f"""
            SET P0 LOW
            WAIT {low - 1}
            SET P0 HIGH
            WAIT P0 HIGH_BOUNDED
        """
        return compile_page(f"""
            SET 0b11 0b11
            PULL
            COUNT 8
            WAIT P0 HIGH_BOUNDED
            WAIT P1 HIGH_BOUNDED
            WAIT {low}
            SET P1 LOW
            WAIT {high - 1}
            {self._send("address")}
            COUNT 8
            WAIT {high - sample - 2}
        data:
            {pulse}
            WAIT {sample - 2}
            IN P1 MSB
            WAIT {high - sample - 2}
            NEXT data
            {pulse}
            WAIT {high - 3}
            PUSH
            {self._stop(0)}
        nack:
            WAIT {high - sample - 1}
            {self._stop(1)}
        """)

    def write(self) -> Page:
        """TX holds a write address and a data byte. Both require ACK."""
        low, high = PHASE_TICKS[self.khz]
        remaining = high - high // 2
        return compile_page(f"""
            WAIT P0 HIGH_BOUNDED
            WAIT P1 HIGH_BOUNDED
            WAIT {low}
            SET P1 LOW
            WAIT {high - 3}
            PULL
            COUNT 8
            {self._send("address")}
            WAIT {remaining - 3}
            PULL
            COUNT 8
            {self._send("data")}
            WAIT {remaining - 1}
            {self._stop(0)}
        nack:
            WAIT {remaining - 1}
            {self._stop(1)}
        """)


def i2c_read(khz=400):
    return I2C(khz=khz).read()


def i2c_write(khz=400):
    return I2C(khz=khz).write()
