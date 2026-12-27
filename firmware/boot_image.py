"""Build or check a Duet SPI NOR image. Inputs are regular SPI host words."""
import argparse
from binascii import crc_hqx
from pathlib import Path
import struct

MAGIC = 0xD606
MAX_WORDS = 510

def validate(words):
    """Mirror the loader's structural checks, including the two idle banks."""
    if not 2 <= len(words) <= MAX_WORDS:
        raise ValueError('expected 2 to 510 commands, including START')
    pages = [[0, 0], [0, 0]]
    queued = [0, 0]
    relay = False
    for i, w in enumerate(words):
        op, bank, index, arg = w >> 28, w >> 27 & 1, w >> 21 & 63, w & 65535
        def require(condition, reason):
            if not condition:
                raise ValueError(f'word {i} ({w:08X}): {reason}')
        require(0 <= w < 2**32 and not w & 0x1F0000, 'invalid header')
        require((op == 5) == (i == len(words)-1), 'only the last word must be START')
        require(op in (0, 1, 2, 3, 4, 5, 8, 9), 'not a setup command')
        if op not in (1, 9):
            require(index == 0, 'nonzero index')
        if op == 0:
            require(arg == 0, 'invalid CLEAR')
            pages[bank] = [0, 0]
            queued[bank] = 0
            relay = False
        elif op in (1, 9):
            page = int(op == 9)
            require(index == pages[bank][page], 'nonsequential load')
            pages[bank][page] += 1
        elif op == 2:
            require(arg < 1024, 'invalid pin mode')
        elif op == 4:
            require(arg < 256, 'invalid TX byte')
            require(queued[bank] < 32 and not (bank and relay), 'TX full or reserved')
            queued[bank] += 1
        elif op == 5:
            require(not bank and arg & 3 and not arg & ~0x303, 'invalid START mask')
            for b in range(2):
                if arg & (1 << b):
                    require(pages[b][arg >> (8 + b) & 1], 'selected page is empty')
        elif op == 8:
            require(not bank and arg <= 1, 'invalid relay setting')
            relay = bool(arg)

def pack(words):
    words = list(words)
    validate(words)
    data = struct.pack(f'>HH{len(words)}I', MAGIC, len(words), *words)
    return data + struct.pack('>H', crc_hqx(data, 0xFFFF))

def unpack(data):
    if len(data) < 4:
        raise ValueError('missing header')
    magic, n = struct.unpack_from('>HH', data)
    if magic != MAGIC or len(data) != 6 + n * 4:
        raise ValueError('bad header or length')
    if crc_hqx(data, 0xFFFF):
        raise ValueError('CRC mismatch')
    words = list(struct.unpack_from(f'>{n}I', data, 4))
    validate(words)
    return words

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path, help='one 32-bit hex command per line, or .bin with --check')
    p.add_argument('-o','--output', type=Path)
    p.add_argument('--check', action='store_true', help='validate a standalone binary image')
    args = p.parse_args()
    try:
        if args.check:
            if args.output:
                p.error('--check takes no output file')
            data = args.source.read_bytes()
            words = unpack(data)
        else:
            if not args.output or args.output.resolve() == args.source.resolve():
                p.error('use -o and a separate output file')
            lines = [line.partition('#')[0].strip() for line in args.source.read_text().splitlines()]
            words = [int(line, 16) for line in lines if line]
            data = pack(words)
            if unpack(data) != words:
                raise ValueError('round trip failed')
            args.output.write_bytes(data)
        print(f'{len(words)} commands, {len(data)} bytes, CRC {data[-2:].hex().upper()}')
    except (OSError, ValueError) as e:
        p.error(str(e))

if __name__ == '__main__':
    main()
