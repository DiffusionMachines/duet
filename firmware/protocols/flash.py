"""SPI NOR host routines. The exchange callback returns the low 16 MISO bits."""

from ..assembler import compile_page
from ..commands import (
    BYTE_BITS,
    BYTE_MASK,
    DONE,
    FAULT,
    PAGE_SHIFT,
    RUNNING,
    RX_VALID,
    START_A,
    TX_SPACE,
    Command,
    word,
)
from .base import Engine, Protocol
from .spi import CS_HIGH, OUTPUTS

READ_STATUS = 0x05
READ_DATA = 0x03
WRITE_ENABLE = 0x06
PAGE_PROGRAM = 0x02
STATUS_BUSY = 0x01
STATUS_WRITE_ENABLED = 0x02
ADDRESS_BYTES = 3
ADDRESS_LIMIT = 1 << (ADDRESS_BYTES * BYTE_BITS)
BYTE_ORDER = "big"
PAGE_SIZE = 256
ERASED_BYTE = b"\xff"
SHIFT_PAGE = 0
IDLE_PAGE = 1
ENGINE_POLLS = 32
FLASH_POLLS = 100
STATUS_REQUEST = bytes([READ_STATUS, 0])
ENABLE_REQUEST = bytes([WRITE_ENABLE])

# Page 0 leaves CS low. Page 1 terminates a frame and restores idle.
SHIFT_PROGRAM = f"""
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
"""
IDLE_PROGRAM = f"""
    SET {OUTPUTS} {CS_HIGH}
    END
"""
SHIFT = compile_page(SHIFT_PROGRAM)
IDLE = compile_page(IDLE_PROGRAM)


class FlashProgram(Protocol):
    """SPI NOR, mode 0, two pages on engine A."""

    def engines(self) -> tuple[Engine]:
        return (Engine(SHIFT.copy(), IDLE.copy()),)


class Flash:
    def __init__(self, exchange):
        self.exchange = exchange

    async def install(self):
        for cmd in FlashProgram().setup():
            await self.exchange(cmd)
        await self.run(IDLE_PAGE)

    async def run(self, page):
        await self.exchange(word(Command.START, START_A | (page << PAGE_SHIFT)))
        for _ in range(ENGINE_POLLS):
            status = await self.exchange(word(Command.STATUS))
            if status & FAULT:
                raise IOError(f"engine fault {status:04x}")
            if status & DONE and not status & RUNNING:
                if ((status >> PAGE_SHIFT) & 1) != page or status & BYTE_MASK:
                    raise IOError(f"unexpected completion {status:04x}")
                return
        raise TimeoutError("Duet")

    async def frame(self, tx):
        rx = bytearray()
        for b in tx:
            status = await self.exchange(word(Command.TX, b))
            if status & (RUNNING | FAULT | TX_SPACE) != TX_SPACE:
                raise IOError(f"cannot queue {status:04x}")
            await self.run(SHIFT_PAGE)
            r = await self.exchange(word(Command.RX))
            if not r & RX_VALID:
                raise IOError("empty response")
            rx.append(r & BYTE_MASK)
        await self.run(IDLE_PAGE)
        return bytes(rx)

    async def ready(self):
        for _ in range(FLASH_POLLS):
            status = (await self.frame(STATUS_REQUEST))[1]
            if not status & STATUS_BUSY:
                return status
        raise TimeoutError("flash busy")

    async def read(self, addr, n):
        header = bytes([READ_DATA]) + addr.to_bytes(ADDRESS_BYTES, BYTE_ORDER)
        return (await self.frame(header + bytes(n)))[len(header) :]

    async def program_blank(self, addr, data):
        if (
            not data
            or addr < 0
            or addr + len(data) > ADDRESS_LIMIT
            or (addr % PAGE_SIZE) + len(data) > PAGE_SIZE
        ):
            raise ValueError("one page only")
        await self.ready()
        if await self.read(addr, len(data)) != ERASED_BYTE * len(data):
            raise ValueError("test region is not blank")
        await self.frame(ENABLE_REQUEST)
        if not (await self.ready()) & STATUS_WRITE_ENABLED:
            raise IOError("write enable failed")
        header = bytes([PAGE_PROGRAM]) + addr.to_bytes(ADDRESS_BYTES, BYTE_ORDER)
        await self.frame(header + data)
        await self.ready()
        if await self.read(addr, len(data)) != data:
            raise IOError("readback mismatch")
