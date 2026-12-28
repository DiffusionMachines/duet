"""High-level host operations. exchange(uint32) must await one complete SPI frame
and return the low 16 MISO bits. One owner per bank, service mode off.
"""

from .commands import (
    ALTERNATE,
    BYTE_MASK,
    DONE,
    FAULT,
    PAGE_SHIFT,
    PAYLOAD_MASK,
    PRIMARY,
    RUNNING,
    RX_VALID,
    START_A,
    TX_SPACE,
    A,
    B,
    Command,
    word,
)
from .protocols.base import Engine
from .protocols.i2c import FAST_KHZ, I2C
from .protocols.spi import DEFAULT_MODE, SPI

SPI_PROFILE = "spi"
I2C_PROFILE = "i2c"
I2C_MIN_ADDRESS = 0x08
I2C_MAX_ADDRESS = 0x77
I2C_READ_BIT = 1
STATUS_POLLS = 1024


class Controller:
    def __init__(self, exchange, bank=A):
        if bank not in (A, B):
            raise ValueError("unknown bank")
        self.exchange = exchange
        self.bank = bank
        self.profile = None

    async def command(self, op, data=0):
        return (await self.exchange(word(op, data, self.bank))) & PAYLOAD_MASK

    async def _install(self, profile: str, pins: tuple[int, ...], engine: Engine):
        frames = [word(Command.CLEAR, bank=self.bank), *engine.load(self.bank, pins)]
        self.profile = None
        for frame in frames:
            await self.exchange(frame)
        self.profile = profile

    async def i2c(self, scl=0, sda=1, khz=FAST_KHZ):
        (engine,) = I2C(khz=khz).engines()
        await self._install(I2C_PROFILE, (scl, sda), engine)

    async def spi(self, sck=0, mosi=1, miso=2, cs=3, mode=DEFAULT_MODE):
        (engine,) = SPI(mode=mode).engines()
        await self._install(SPI_PROFILE, (sck, mosi, miso, cs), engine)

    async def _run(self, profile, request, page, read):
        if self.profile != profile:
            raise RuntimeError("install matching controller first")
        # Any interrupted transaction can leave data queued. Require reinstall
        # before reusing it. This includes address NACK in a two-byte write.
        self.profile = None
        for x in request:
            status = await self.command(Command.TX, x)
            if status & (RUNNING | FAULT | TX_SPACE) != TX_SPACE:
                raise IOError("busy, fault or full TX")
        await self.command(Command.START, (START_A | page << PAGE_SHIFT) << self.bank)
        for _ in range(STATUS_POLLS):
            status = await self.command(Command.STATUS)
            if status & DONE:
                if status & (FAULT | BYTE_MASK):
                    raise IOError(f"transaction failed with status {status:04x}")
                value = None
                if read:
                    v = await self.command(Command.RX)
                    if not v & RX_VALID:
                        raise IOError("empty RX")
                    value = v & BYTE_MASK
                self.profile = profile
                return value
        raise TimeoutError("controller did not finish")

    async def transfer(self, value):
        return await self._run(SPI_PROFILE, bytes([value]), PRIMARY, read=True)

    async def send_to_addr(self, addr, value):
        if not I2C_MIN_ADDRESS <= addr <= I2C_MAX_ADDRESS:
            raise ValueError("expected ordinary seven-bit address")
        await self._run(I2C_PROFILE, bytes([addr << 1, value]), ALTERNATE, read=False)

    async def recv_from_addr(self, addr):
        if not I2C_MIN_ADDRESS <= addr <= I2C_MAX_ADDRESS:
            raise ValueError("expected ordinary seven-bit address")
        return await self._run(I2C_PROFILE, bytes([(addr << 1) | I2C_READ_BIT]), PRIMARY, read=True)
