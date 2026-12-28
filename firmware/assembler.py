"""Assemble a single engine page or a complete two-bank program."""

import re
from pathlib import Path

from .commands import FIFO_DEPTH, MODE_BITS, A, B, Command, image, word
from .isa import assemble
from .timing import Timing

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
LEVEL = {"LOW": 0, "HIGH": 1}
BIT_ORDER = {"MSB": 0, "LSB": 1}
QUEUE = {"TX_DATA": 2, "RX_SPACE": 3}


def pin(s):
    if not re.fullmatch("P[0-3]", s):
        raise ValueError("Use a bank-local pin P0 through P3")
    return int(s[1])


def compile_page(source, *, clock=None, baud=None, exact=False, report=None):
    """Compile a single source page into 16-bit engine instructions."""
    timing = Timing(clock, baud, exact, report)
    code = []
    loop = None
    for line, text in enumerate(source.splitlines(), 1):
        text = text.partition("#")[0].strip().upper().replace("Μ", "U")
        if not text:
            continue
        parts = text.split()
        try:
            if parts[0].startswith("."):
                if code:
                    raise ValueError("place timing directives before labels and instructions")
                timing.directive(parts[0], text[len(parts[0]) :].strip())
            elif re.fullmatch("[A-Z][A-Z_0-9]*:", text):
                code.append(text)
            elif parts[0] == "SET" and len(parts) == 3:
                if parts[1].startswith("P"):
                    mask = 1 << pin(parts[1])
                    code.append(
                        ("Z", mask) if parts[2] == "Z" else ("SET", mask, LEVEL[parts[2]] * mask)
                    )
                else:
                    mask = int(parts[1], 0)
                    code.append(("Z", mask) if parts[2] == "Z" else ("SET", mask, int(parts[2], 0)))
            elif parts[0] in ("IN", "OUT") and len(parts) in (3, 4):
                op = parts[0]
                if len(parts) == 4:
                    if op != "IN" or parts[3] != "SAVED":
                        raise ValueError("IN only accepts SAVED")
                    op = "CAP"
                code.append((op, pin(parts[1]), BIT_ORDER[parts[2]]))
            elif text in ("PULL", "PUSH"):
                code.append((text,))
            elif parts[0] == "WAIT" and len(parts) == 2 and parts[1] in QUEUE:
                code.append(("PARK", QUEUE[parts[1]], 0))
            elif parts[0] == "WAIT" and len(parts) == 3 and parts[1].startswith("P"):
                n = pin(parts[1])
                if parts[2] in ("RISE", "FALL"):
                    code.append(("EDGE", n, int(parts[2] == "RISE")))
                elif parts[2] in ("HIGH", "LOW"):
                    code.append(("PARK", LEVEL[parts[2]], n))
                else:
                    code.append(("WAIT", n, {"HIGH_BOUNDED": 1, "LOW_BOUNDED": 0}[parts[2]]))
            elif parts[0] == "WAIT":
                code.extend(timing.delay(text[4:].strip(), line))
            # A timed loop can preload its counter several ticks before the first bit.
            elif parts[0] in ("COUNT", "NEXT") and len(parts) == 2:
                if loop is not None:
                    raise ValueError("Only one hardware counter")
                value = int(parts[1], 0) if parts[0] == "COUNT" else parts[1]
                code.append((parts[0], value))
            elif parts[0] == "REPEAT" and len(parts) == 3 and parts[2] == "{":
                if loop is not None:
                    raise ValueError("Only one hardware counter")
                loop = f"_L{line}"
                code.extend([("COUNT", int(parts[1], 0)), loop + ":"])
            elif text == "}" and loop is not None:
                if code[-1] == loop + ":":
                    raise ValueError("Empty repeat")
                code.append(("NEXT", loop))
                loop = None
            elif parts[0] == "JMP" and len(parts) == 2:
                code.append(("JUMP", parts[1]))
            elif parts[0] == "JMP" and len(parts) == 5 and parts[2] == "IF":
                code.append(("IF", pin(parts[3]), LEVEL[parts[4]], parts[1]))
            elif parts[0] == "END" and len(parts) <= 2:
                code.append(("END", int(parts[1], 0) if len(parts) == 2 else 0))
            else:
                raise ValueError("Unknown syntax")
        except (ValueError, KeyError) as exc:
            raise ValueError(f"Line {line} {text} ({exc})") from exc
    if loop is not None:
        raise ValueError("Missing closing brace")
    try:
        return assemble(code)
    except KeyError as exc:
        raise ValueError(f"Unknown label {exc}") from exc


def split_source(source, bank=None):
    """Separate host directives from page text while preserving line numbers."""
    if bank not in (None, A, B):
        raise ValueError("unknown bank")
    pages = {}
    modes = {}
    queues = {A: [], B: []}
    header = []
    current = None
    relay = False
    for line, raw in enumerate(source.splitlines(), 1):
        text = raw.partition("#")[0].strip().upper()
        fields = text.split()
        if not fields:
            continue
        try:
            if fields == [".RELAY"]:
                if current is not None or relay:
                    raise ValueError("put .relay once before the banks")
                relay = True
                continue
            if fields[0] == ".BANK":
                if bank is not None or fields not in ([".BANK", "A"], [".BANK", "B"]):
                    raise ValueError("use .bank A or .bank B without --bank")
                current = A if fields[1] == "A" else B
                if current in pages:
                    raise ValueError("duplicate bank")
                pages[current] = []
                continue
            if current is None and fields[0] in (".CLOCK", ".BAUD"):
                header.append((line, raw))
                continue
            if current is None:
                current = A if bank is None else bank
                pages[current] = []
            if fields[0] in (".MODE", ".TX"):
                if pages[current] or len(fields) != 2:
                    raise ValueError("put .mode and .tx before page instructions")
                value = int(fields[1], 0)
                if fields[0] == ".MODE":
                    if current in modes or not 0 <= value < (1 << MODE_BITS):
                        raise ValueError("expected one 10-bit pin mode")
                    modes[current] = value
                else:
                    if not 0 <= value <= 255 or len(queues[current]) >= FIFO_DEPTH:
                        raise ValueError("expected at most 32 TX bytes")
                    queues[current].append(value)
            else:
                pages[current].append((line, raw))
        except ValueError as exc:
            raise ValueError(f"Line {line}: {exc}") from exc
    if not pages or not all(pages.values()):
        raise ValueError("empty program or bank")
    if relay and (set(pages) != {A, B} or queues[B]):
        raise ValueError("relay needs both banks and an empty B transmit queue")
    for key, body in pages.items():
        lines = [""] * body[-1][0]
        for n, raw in header + body:
            lines[n - 1] = raw
        pages[key] = "\n".join(lines)
    return pages, modes, queues, relay


def compile_program(source, *, bank=None, **options):
    """Clear the selected engines, load code and data, then start them together."""
    pages, modes, queues, relay = split_source(source, bank)
    commands = [word(Command.CLEAR, bank=b) for b in pages]
    for b, text in pages.items():
        if b in modes:
            commands.append(word(Command.MODE, modes[b], b))
        commands.extend(image(compile_page(text, **options), b))
        commands.extend(word(Command.TX, value, b) for value in queues[b])
    if relay:
        commands.append(word(Command.RELAY, 1))
    commands.append(word(Command.START, sum(1 << b for b in pages)))
    return commands


def example(name, **options):
    return compile_program((EXAMPLES / f"{name}.duet").read_text(), **options)
