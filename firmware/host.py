"""High-level host operations. exchange(uint32) must await one complete SPI frame
and return the low 16 MISO bits. One owner per bank, service mode off.
"""

from .commands import DONE, FAULT, RUNNING, RX_VALID, TX_SPACE, Command, image, word
from .isa import remap
from .protocols.i2c import i2c_read, i2c_write
from .protocols.spi import controller as spi_page


class Controller:
    def __init__(self, exchange, bank=0):
        if bank not in (0, 1):
            raise ValueError("unknown bank")
        self.exchange = exchange
        self.bank = bank
        self.profile = None

    async def command(self, op, data=0):
        return (await self.exchange(word(op, data, self.bank))) & 65535

    async def _install(self, profile, pins, od, pages):
        if len(set(pins)) != len(pins) or any(p not in range(4) for p in pins):
            raise ValueError("use distinct local pins 0..3")
        frames = [word(Command.CLEAR, bank=self.bank), word(Command.MODE, od, self.bank)]
        for page, code in enumerate(pages):
            frames.extend(image(remap(code, pins), self.bank, page))
        self.profile = None
        for x in frames:
            await self.exchange(x)
        self.profile = profile

    async def i2c(self, scl=0, sda=1, khz=400):
        if scl not in range(4) or sda not in range(4):
            raise ValueError("bad bus pin")
        await self._install(
            "i2c", [scl, sda], (1 << scl) | (1 << sda), [i2c_read(khz), i2c_write(khz)]
        )

    async def spi(self, sck=0, mosi=1, miso=2, cs=3, mode=0):
        await self._install("spi", [sck, mosi, miso, cs], 0, [spi_page(mode)])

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
