"""Command streams used to compare flash boot with host SPI loading."""

from firmware.assembler import example
from firmware.commands import START_A, B, Command, image, word
from firmware.protocols.i2c import i2c_read, i2c_write
from firmware.protocols.spi import controller as spi_page


def boot(name):
    if name in ("relay", "onewire", "target"):
        return example(name)
    commands = [word(Command.CLEAR), word(Command.CLEAR, bank=B)]
    if name == "i2c":
        commands += [word(Command.MODE, 0b11), *image(i2c_read()), *image(i2c_write(), page=1)]
        data = (0x2A << 1) | 1
    elif name in ("spi0", "spi1", "spi2", "spi3"):
        commands += image(spi_page(int(name[-1])))
        data = 0x53
    else:
        raise ValueError(name)
    return [*commands, word(Command.TX, data), word(Command.START, START_A)]
