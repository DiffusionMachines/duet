"""High-level host operations. exchange(uint32) must await one complete SPI frame
and return the low 16 MISO bits. One owner per bank, service mode off.
"""

from .commands import DONE, FAULT, RUNNING, RX_VALID, TX_SPACE, Command, word
from .protocols.base import Engine
from .protocols.i2c import I2C
from .protocols.spi import SPI


class Controller:
    def __init__(self, exchange, bank=0):
        if bank not in (0, 1):
            raise ValueError("unknown bank")
        self.exchange = exchange
        self.bank = bank
        self.profile = None

    async def command(self, op, data=0):
        return (await self.exchange(word(op, data, self.bank))) & 65535

    async def _install(self, profile: str, pins: tuple[int, ...], engine: Engine):
        frames = [word(Command.CLEAR, bank=self.bank), *engine.load(self.bank, pins)]
        self.profile = None
        for frame in frames:
            await self.exchange(frame)
        self.profile = profile

    async def i2c(self, scl=0, sda=1, khz=400):
        (engine,) = I2C(khz=khz).engines()
        await self._install("i2c", (scl, sda), engine)

    async def spi(self, sck=0, mosi=1, miso=2, cs=3, mode=0):
        (engine,) = SPI(mode=mode).engines()
        await self._install("spi", (sck, mosi, miso, cs), engine)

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
        await self.command(Command.START, (1 | page << 8) << self.bank)
        for _ in range(1024):
            status = await self.command(Command.STATUS)
            if status & DONE:
                if status & (FAULT | 0xFF):
                    raise IOError(f"transaction failed with status {status:04x}")
                value = None
                if read:
                    v = await self.command(Command.RX)
                    if not v & RX_VALID:
                        raise IOError("empty RX")
                    value = v & 255
                self.profile = profile
                return value
        raise TimeoutError("controller did not finish")

    async def transfer(self, value):
        return await self._run("spi", bytes([value]), 0, True)

    async def send_to_addr(self, addr, value):
        if not 8 <= addr <= 0x77:
            raise ValueError("expected ordinary seven-bit address")
        await self._run("i2c", bytes([addr << 1, value]), 1, False)

    async def recv_from_addr(self, addr):
        if not 8 <= addr <= 0x77:
            raise ValueError("expected ordinary seven-bit address")
        return await self._run("i2c", bytes([(addr << 1) | 1]), 0, True)
