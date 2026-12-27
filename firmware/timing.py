"""Convert source timing to existing two-clock Duet delay ticks."""

import re
import warnings
from fractions import Fraction

from .isa import MAX_DELAY, PAGE_WORDS, TICK_HZ

FREQUENCY = {"": 1, "HZ": 1, "KHZ": 1000, "MHZ": 1_000_000}
DURATION = {"NS": 1_000_000_000, "US": 1_000_000, "MS": 1000}
DECIMAL = r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"


def rate(name, value):
    text = str(value).strip().upper()
    if name == ".CLOCK":
        match = re.fullmatch(rf"({DECIMAL})\s*(MHZ|KHZ|HZ)?", text)
        if match:
            hz = Fraction(match[1]) * FREQUENCY[match[2] or ""]
            if hz > 0 and hz.denominator == 1:
                return int(hz)
        raise ValueError("clock must be positive whole Hz, e.g. 48MHz")
    if not re.fullmatch("[0-9]+", text) or int(text) <= 0:
        raise ValueError("baud must be a positive integer")
    return int(text)


class Timing:
    def __init__(self, clock=None, baud=None, exact=False, report=None):
        self.overrides = {
            key: rate(key, val)
            for key, val in [(".CLOCK", clock), (".BAUD", baud)]
            if val is not None
        }
        self.settings = {".CLOCK": 2 * TICK_HZ, **self.overrides}
        self.seen = set()
        self.exact = exact
        self.report = report or warnings.warn
        self.bit_ticks = None

    def directive(self, name, value):
        if name not in (".CLOCK", ".BAUD"):
            raise ValueError(f"unknown directive {name}")
        if name in self.seen:
            raise ValueError(f"duplicate {name}")
        self.seen.add(name)
        number = rate(name, value)
        if name not in self.overrides:
            self.settings[name] = number

    def rounded(self, ticks, line, what, baud=False):
        # Exact decimal arithmetic with ties rounded up to the next tick.
        n = int(ticks + Fraction(1, 2))
        if n < 1:
            raise ValueError(f"{what} rounds to zero ticks")
        if ticks != n:
            message = f"{what} rounds from {float(ticks):.8g} to {n} ticks"
            if baud:
                actual = self.settings[".CLOCK"] / (2 * n)
                message += f" ({actual:.3f} baud, {float(ticks / n - 1):+.3%})"
            if self.exact:
                raise ValueError(message)
            self.report(f"line {line}: {message}")
        return n

    def delay(self, expr, line):
        # A fixed grammar keeps all expressions local to the WAIT instruction.
        match = re.fullmatch(r"(.+?)(?:\s*-\s*([0-9]+))?", expr)
        if not match:
            raise ValueError("missing delay")
        base, offset = match.groups()
        clock = self.settings[".CLOCK"]
        if re.fullmatch(r"BIT(?:\s*/\s*2)?", base):
            if ".BAUD" not in self.settings:
                raise ValueError("BIT needs .baud or --baud")
            if self.bit_ticks is None:
                period = Fraction(clock, 2 * self.settings[".BAUD"])
                self.bit_ticks = self.rounded(period, line, "BIT", baud=True)
            ticks = self.bit_ticks
            if "/" in base:
                ticks = self.rounded(Fraction(ticks, 2), line, "BIT/2")
        elif duration := re.fullmatch(rf"({DECIMAL})\s*(NS|US|MS)", base):
            seconds = Fraction(duration[1]) / DURATION[duration[2]]
            ticks = self.rounded(seconds * clock / 2, line, base)
        else:
            ticks = int(re.sub(r"\s*TICKS?$", "", base), 0)
        ticks -= int(offset or 0)
        if ticks < 1:
            raise ValueError("WAIT needs at least one tick after subtracting overhead")
        if ticks > PAGE_WORDS * MAX_DELAY:
            raise ValueError("delay exceeds a 64-word page")
        return [("DELAY", min(MAX_DELAY, ticks - i)) for i in range(0, ticks, MAX_DELAY)]
