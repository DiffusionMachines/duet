"""8N1 receive and transmit programs, including the four-tick fast path."""

from ..commands import START_BOTH, B, Command, image, word
from ..isa import MAX_DELAY, TICK_HZ, assemble

DATA_BITS = 8
MIN_BAUD = 1_200
MAX_BAUD = 6_000_000
MAX_ERROR = 0.01
IDLE = ("SET", 1, 1)
START_BIT = ("SET", 1, 0)
WAIT_TX = ("PARK", 2, 0)
SEND_BIT = ("OUT", 0, 1)
SAMPLE_BIT = ("IN", 0, 1)


def period(baud):
    if not MIN_BAUD <= baud <= MAX_BAUD:
        raise ValueError("choose 1200 to 6000000 baud for this profile")
    ticks = round(TICK_HZ / baud)
    if abs(TICK_HZ / ticks / baud - 1) > MAX_ERROR:
        raise ValueError(f"nearest tick count gives {TICK_HZ / ticks:.2f} baud, over 1% error")
    return ticks


def delay(n):
    assert n >= 0
    return [("DELAY", min(MAX_DELAY, n - i)) for i in range(0, n, MAX_DELAY)]


def rx(ticks):
    # Verify high on entry. A valid stop already proves high for the next frame.
    # Reserve three ticks between the stop sample and the next PARK low.
    phase = min(ticks // 2, ticks - 3)
    return assemble(
        [
            ("PARK", 1, 0),
            "ready:",
            ("PARK", 0, 0),
            *delay(phase - 1),
            ("IF", 0, 1, "ready"),
            ("COUNT", DATA_BITS),
            *delay(ticks - 2),
            "data:",
            SAMPLE_BIT,
            *delay(ticks - 2),
            ("NEXT", "data"),
            ("IF", 0, 0, "bad"),
            ("PUSH",),
            ("JUMP", "ready"),
            "bad:",
            ("END", 1),
        ]
    )


def tx(ticks):
    # Include the restart instructions in stop time. At ticks=4, unroll to save COUNT.
    code = [IDLE, "ready:", WAIT_TX, ("PULL",)]
    if ticks == 4:
        code += [START_BIT, *delay(3)] + [SEND_BIT, *delay(3)] * DATA_BITS
    else:
        code += [
            ("COUNT", DATA_BITS),
            START_BIT,
            *delay(ticks - 1),
            "data:",
            SEND_BIT,
            *delay(ticks - 2),
            ("NEXT", "data"),
        ]
    return assemble([*code, IDLE, *delay(max(ticks - 5, 0)), ("JUMP", "ready")])


def boot(baud, mode="relay"):
    ticks = period(baud)
    return [
        word(Command.CLEAR),
        word(Command.CLEAR, bank=B),
        *image(rx(ticks)),
        *image(tx(ticks), bank=B),
        word(Command.RELAY, {"host": 0, "relay": 1}[mode]),
        word(Command.START, START_BOTH),
    ]
