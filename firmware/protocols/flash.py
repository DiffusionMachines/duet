"""Host routines. Supply an async exchange(u32) returning the response low 16 bits."""

from ..assembler import compile_page
from ..commands import DONE, FAULT, RUNNING, RX_VALID, TX_SPACE, Command, word
from .base import Engine, Protocol
from .spi import CS_HIGH, OUTPUTS


# Page 0 leaves CS low. Page 1 terminates a frame and restores idle.
SHIFT = compile_page(f"""
    PULL
    COUNT 8
    SET {OUTPUTS} 0
    WAIT 1
bit:
    OUT P1 MSB
    WAIT 9
    SET P0 HIGH
    WAIT 1
    IN P2 MSB
    WAIT 9
    SET P0 LOW
    NEXT bit
    WAIT 10
    PUSH
    END
""")
IDLE = compile_page(f"""
    SET {OUTPUTS} {CS_HIGH}
    END
""")


class FlashProgram(Protocol):
    """SPI NOR, mode 0, two pages on engine A."""

    def engines(self) -> tuple[Engine]:
        return (Engine(SHIFT, IDLE),)


READ_STATUS = 0x05
READ_DATA = 0x03
WRITE_ENABLE = 0x06
PAGE_PROGRAM = 0x02
PAGE_SIZE = 256


class Flash:
    def __init__(self, exchange):
        self.exchange = exchange

    async def install(self):
        for cmd in FlashProgram().setup():
            await self.exchange(cmd)
        await self.run(1)

    async def run(self, page):
        await self.exchange(word(Command.START, 1 | (page << 8)))
        for _ in range(32):
            status = await self.exchange(word(Command.STATUS))
            if status & FAULT:
                raise IOError(f"engine fault {status:04x}")
            if status & DONE and not status & RUNNING:
                if ((status >> 8) & 1) != page or status & 255:
                    raise IOError(f"unexpected completion {status:04x}")
                return
        raise TimeoutError("Duet")

    async def frame(self, tx):
        rx = bytearray()
        for b in tx:
            status = await self.exchange(word(Command.TX, b))
            if status & (RUNNING | FAULT | TX_SPACE) != TX_SPACE:
                raise IOError(f"cannot queue {status:04x}")
            await self.run(0)
            r = await self.exchange(word(Command.RX))
            if not r & RX_VALID:
                raise IOError("empty response")
            rx.append(r & 255)
        await self.run(1)
        return bytes(rx)

    async def ready(self):
        for _ in range(100):
            s = (await self.frame(bytes([READ_STATUS, 0])))[1]
            if not s & 1:
                return s
        raise TimeoutError("flash busy")

    async def read(self, addr, n):
        return (await self.frame(bytes([READ_DATA]) + addr.to_bytes(3, "big") + bytes(n)))[4:]

    async def program_blank(self, addr, data):
        if (
            not data
            or addr < 0
            or addr + len(data) > 2**24
            or (addr % PAGE_SIZE) + len(data) > PAGE_SIZE
        ):
            raise ValueError("one page only")
        await self.ready()
        if await self.read(addr, len(data)) != b"\xff" * len(data):
            raise ValueError("test region is not blank")
        await self.frame(bytes([WRITE_ENABLE]))
        if not (await self.ready()) & 2:
            raise IOError("write enable failed")
        await self.frame(bytes([PAGE_PROGRAM]) + addr.to_bytes(3, "big") + data)
        await self.ready()
        if await self.read(addr, len(data)) != data:
            raise IOError("readback mismatch")
