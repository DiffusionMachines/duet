"""Build or check a Duet SPI NOR image. Inputs are regular SPI host words."""

import struct
from binascii import crc_hqx

from .commands import FIFO_DEPTH, MODE_BITS, Command

MAGIC = 0xD606
MAX_WORDS = 510


def validate(words):
    """Mirror the loader's structural checks, including the two idle banks."""
    if not 2 <= len(words) <= MAX_WORDS:
        raise ValueError("expected 2 to 510 commands, including START")
    pages = [[0, 0], [0, 0]]
    queued = [0, 0]
    relay = False
    for i, w in enumerate(words):
        op, bank, index, arg = w >> 28, w >> 27 & 1, w >> 21 & 63, w & 65535

        def require(condition, reason):
            if not condition:
                raise ValueError(f"word {i} ({w:08X}): {reason}")

        require(0 <= w < 2**32 and not w & 0x1F0000, "invalid header")
        require((op == Command.START) == (i == len(words) - 1), "only the last word must be START")
        require(
            op in range(len(Command)) and op not in (Command.STATUS, Command.RX),
            "not a setup command",
        )
        if op not in (Command.LOAD, Command.LOAD_ALT):
            require(index == 0, "nonzero index")
        if op == Command.CLEAR:
            require(arg == 0, "invalid CLEAR")
            pages[bank] = [0, 0]
            queued[bank] = 0
            relay = False
        elif op in (Command.LOAD, Command.LOAD_ALT):
            page = int(op == Command.LOAD_ALT)
            require(index == pages[bank][page], "nonsequential load")
            pages[bank][page] += 1
        elif op == Command.MODE:
            require(arg < (1 << MODE_BITS), "invalid pin mode")
        elif op == Command.TX:
            require(arg < 256, "invalid TX byte")
            require(queued[bank] < FIFO_DEPTH and not (bank and relay), "TX full or reserved")
            queued[bank] += 1
        elif op == Command.START:
            require(not bank and arg & 3 and not arg & ~0x303, "invalid START mask")
            for b in range(2):
                if arg & (1 << b):
                    require(pages[b][arg >> (8 + b) & 1], "selected page is empty")
        elif op == Command.RELAY:
            require(not bank and arg <= 1, "invalid relay setting")
            relay = bool(arg)


def pack(words):
    words = list(words)
    validate(words)
    data = struct.pack(f">HH{len(words)}I", MAGIC, len(words), *words)
    return data + struct.pack(">H", crc_hqx(data, 0xFFFF))


def unpack(data):
    if len(data) < 4:
        raise ValueError("missing header")
    magic, n = struct.unpack_from(">HH", data)
    if magic != MAGIC or len(data) != 6 + n * 4:
        raise ValueError("bad header or length")
    if crc_hqx(data, 0xFFFF):
        raise ValueError("CRC mismatch")
    words = list(struct.unpack_from(f">{n}I", data, 4))
    validate(words)
    return words
