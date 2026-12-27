"""Joybus polling on A0 at 48 MHz. The pin needs an external pull-up."""

from ..commands import Command, image, word
from ..isa import TICK_HZ, assemble

TICKS_PER_US = TICK_HZ // 1_000_000
BIT_TICKS = 4 * TICKS_PER_US
SHORT = TICKS_PER_US - 1
LONG = BIT_TICKS - TICKS_PER_US - 1
REPLY_BYTES = 4
TIMEOUT_TICKS = 20 * TICKS_PER_US


def program():
    # One instruction tick = 1/24 microsecond. Open-drain SET high releases.
    low, release = ("SET", 1, 0), ("SET", 1, 1)
    code = [
        ("WAIT", 0, 1),
        ("COUNT", 7),
        "zero:",
        low,
        ("DELAY", LONG),
        release,
        ("DELAY", SHORT - 1),
        ("NEXT", "zero"),
        low,
        ("DELAY", SHORT),
        release,
        ("DELAY", LONG),  # final bit of poll 0x01
        low,
        ("DELAY", SHORT),
        release,  # host stop
        ("WAIT", 0, 1),
    ]
    for i in range(REPLY_BYTES):
        label = f"byte{i}"
        code += [
            ("COUNT", 8),
            label + ":",
            ("WAIT", 0, 0),
            ("DELAY", BIT_TICKS // 2 - 1),
            ("IN", 0, 0),
            ("WAIT", 0, 1),
            ("NEXT", label),
            ("PUSH",),
        ]
    # Require a final low pulse and return to idle, without validating its width.
    return assemble(code + [("WAIT", 0, 0), ("WAIT", 0, 1), ("END", 0)])


def setup():
    return [
        word(Command.CLEAR),
        word(Command.CLEAR, bank=1),
        word(Command.MODE, 1),
        word(Command.TIMEOUT, TIMEOUT_TICKS),
    ] + image(program())
