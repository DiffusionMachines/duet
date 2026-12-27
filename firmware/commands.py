"""Encode 32-bit host SPI commands. The low 16 bits carry the payload."""

from enum import IntEnum

from .isa import PAGE_WORDS


class Command(IntEnum):
    CLEAR = 0
    LOAD = 1
    MODE = 2
    TIMEOUT = 3
    TX = 4
    START = 5
    STATUS = 6
    RX = 7
    RELAY = 8
    LOAD_ALT = 9


A, B = 0, 1
START_A, START_B = 1 << A, 1 << B
FIFO_DEPTH = 32
MODE_BITS = 10
START_BOTH = START_A | START_B
TX_SPACE = 0x1000
FAULT = 0x2000
DONE = 0x4000
RUNNING = 0x8000
RX_VALID = 0x8000


def word(op, payload=0, bank=0, index=0):
    if (
        op not in range(len(Command))
        or bank not in (0, 1)
        or not 0 <= index < PAGE_WORDS
        or not 0 <= payload < 65536
    ):
        raise ValueError("invalid command")
    return (op << 28) | (bank << 27) | (index << 21) | payload


def image(words, bank=0, page=0):
    if not 1 <= len(words) <= PAGE_WORDS or page not in (0, 1):
        raise ValueError("invalid code page")
    return [
        word(Command.LOAD_ALT if page else Command.LOAD, x, bank, i) for i, x in enumerate(words)
    ]
