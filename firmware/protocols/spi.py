"""SPI controller modes 0–3 and unrolled mode 0 transfers at 6 or 12 MHz."""

from ..commands import START_A, START_BOTH, Command, image, word
from ..isa import assemble

SCK, MOSI, MISO, CS = 0, 1, 2, 3
OUTPUTS = (1 << SCK) | (1 << MOSI) | (1 << CS)
SELECT = ("SET", 1 << CS, 0)
DESELECT = ("SET", 1 << CS, 1 << CS)
CLOCK_HIGH = ("SET", 1 << SCK, 1 << SCK)
CLOCK_LOW = ("SET", 1 << SCK, 0)


def controller(mode):
    # P0=SCK P1=MOSI P2=MISO P3=CS#. MSB first, 12 ticks per half cycle.
    if mode not in range(4):
        raise ValueError(mode)
    idle = mode >> 1
    lead, trail = (CLOCK_LOW, CLOCK_HIGH) if idle else (CLOCK_HIGH, CLOCK_LOW)
    seq = [("SET", OUTPUTS, (1 << CS) | idle), ("PULL",), ("COUNT", 8), SELECT]
    if mode & 1:
        seq += [
            ("DELAY", 11),
            "bit:",
            lead,
            ("OUT", MOSI, 0),
            ("DELAY", 10),
            trail,
            ("DELAY", 1),
            ("IN", MISO, 0),
            ("DELAY", 8),
            ("NEXT", "bit"),
        ]
    else:
        seq += [
            ("DELAY", 1),
            "bit:",
            ("OUT", MOSI, 0),
            ("DELAY", 9),
            lead,
            ("DELAY", 1),
            ("IN", MISO, 0),
            ("DELAY", 9),
            trail,
            ("NEXT", "bit"),
        ]
    return assemble(seq + [("DELAY", 10), DESELECT, ("PUSH",), ("END", 0)])


def fast_pages(mhz):
    if mhz == 6:
        # SCK A0, MOSI A1, MISO A2, active-low select A3.
        bit = [("OUT", MOSI, 0), CLOCK_HIGH, ("IN", MISO, 0), CLOCK_LOW]
        a = [("SET", OUTPUTS, 1 << CS), ("PULL",), SELECT] + bit * 8
        a += [("PUSH",), DESELECT, ("END", 0)]
        return [assemble(a)]
    if mhz == 12:
        # A0 SCK, A3 select, B0 MOSI, B1 MISO. Both start on the same GO.
        a = [("SET", 9, 8), SELECT, ("DELAY", 2)]
        a += [CLOCK_HIGH, CLOCK_LOW] * 8
        a += [("DELAY", 1), DESELECT, ("END", 0)]
        # Update MOSI on falling edges. The two input flops delay MISO
        # by one instruction tick. Each IN sees the level immediately
        # before the previous falling edge. Discard the leading sample
        # by shifting a ninth time after clock 8 while CS is still low.
        b = [("PULL",), ("DELAY", 2)] + [("OUT", 0, 0), ("IN", 1, 0)] * 8
        b += [("DELAY", 1), ("IN", 1, 0), ("PUSH",), ("END", 0)]
        return [assemble(a), assemble(b)]
    raise ValueError(mhz)


def setup(mhz):
    pages = fast_pages(mhz)
    return [word(Command.CLEAR, bank=b) for b in range(len(pages))] + [
        x for b, p in enumerate(pages) for x in image(p, b)
    ]


def start(mhz, tx):
    bank = int(mhz == 12)
    return [word(Command.TX, tx, bank), word(Command.START, START_BOTH if bank else START_A)]
