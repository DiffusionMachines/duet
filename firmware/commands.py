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


OPCODE_SHIFT = 28
BANK_SHIFT = 27
INDEX_SHIFT = 21
PAYLOAD_MASK = 0xFFFF
BYTE_BITS = 8
BYTE_MASK = (1 << BYTE_BITS) - 1

A, B = 0, 1
PRIMARY, ALTERNATE = 0, 1
START_A, START_B = 1 << A, 1 << B
FIFO_DEPTH = 32
MODE_BITS = 10
PAGE_SHIFT = 8
START_BOTH = START_A | START_B
TX_SPACE = 0x1000
FAULT = 0x2000
DONE = 0x4000
RUNNING = 0x8000
RX_VALID = 0x8000


def word(op, payload=0, bank=A, index=0):
    if (
        op not in range(len(Command))
        or bank not in (A, B)
        or not 0 <= index < PAGE_WORDS
        or not 0 <= payload <= PAYLOAD_MASK
    ):
        raise ValueError("invalid command")
    return (op << OPCODE_SHIFT) | (bank << BANK_SHIFT) | (index << INDEX_SHIFT) | payload


def image(words, bank=A, page=PRIMARY):
    if not 1 <= len(words) <= PAGE_WORDS or page not in (PRIMARY, ALTERNATE):
        raise ValueError("invalid code page")
    return [
        word(Command.LOAD_ALT if page else Command.LOAD, x, bank, i) for i, x in enumerate(words)
    ]
