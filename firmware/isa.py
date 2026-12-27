"""Instruction encoding for one engine page."""

PAGE_WORDS = 64
MAX_DELAY = 4095
TICK_HZ = 24_000_000

# Operand widths, most significant operand first. Operands packed against bit 0.
OPS = {
    "END": (8,),
    "SET": (4, 4),
    "Z": (4,),
    "OUT": (2, 1),
    "IN": (2, 1),
    "PULL": (),
    "PUSH": (),
    "COUNT": (8,),
    "NEXT": (6,),
    "IF": (2, 1, 6),
    "WAIT": (2, 1),
    "DELAY": (12,),
    "JUMP": (6,),
    "PARK": (2, 2),
}

OPCODE = {op: index for index, op in enumerate(OPS)}


def assemble(source):
    """Labels are strings ending with ':'. Each tuple becomes a 16-bit word."""
    labels, code = {}, []
    for item in source:
        if isinstance(item, str):
            if not item.endswith(":") or item[:-1] in labels:
                raise ValueError(item)
            labels[item[:-1]] = len(code)
        else:
            code.append(item)
    if not 1 <= len(code) <= PAGE_WORDS:
        raise ValueError("image must contain 1..64 words")
    words = []
    for op, *args in code:
        # A captured input or edge wait sets bit 3 of the base instruction.
        flag = 0
        if op in ("CAP", "EDGE"):
            op = "IN" if op == "CAP" else "WAIT"
            flag = 8
        if len(args) != len(OPS[op]):
            raise ValueError(op)
        data = 0
        for arg, width in zip(args, OPS[op]):
            x = labels[arg] if isinstance(arg, str) else arg
            if not 0 <= x < 1 << width:
                raise ValueError((op, x))
            data = (data << width) | x
        if op in ("DELAY", "COUNT") and data == 0:
            raise ValueError("zero length")
        if op in ("NEXT", "IF", "JUMP") and data & 63 >= len(code):
            raise ValueError("branch out of image")
        words.append((OPCODE[op] << 12) | data | flag)
    return words


def decode(word):
    if not 0 <= word <= 65535 or word >> 12 >= len(OPS):
        raise ValueError("opcode")
    op = list(OPS)[word >> 12]
    data = word & 4095
    if op in ("IN", "WAIT") and data & 8:
        data ^= 8
        variant = "CAP" if op == "IN" else "EDGE"
    else:
        variant = op
    args = []
    for w in reversed(OPS[op]):
        args.insert(0, data & ((1 << w) - 1))
        data >>= w
    if data or (op in ("COUNT", "DELAY") and not args[0]):
        raise ValueError("operand")
    return (variant, *args)


def remap(code, local):
    """Rewrite operands once on load. Keep loop targets and cycle counts intact."""

    def mask(x):
        return sum(((x >> i) & 1) << p for i, p in enumerate(local))

    result = []
    for word in code:
        op, *a = decode(word)
        if op in ("SET", "Z"):
            a = [mask(x) for x in a]
        elif op in ("OUT", "IN", "WAIT", "IF", "CAP", "EDGE"):
            a[0] = local[a[0]]
        elif op == "PARK" and a[0] < 2:
            a[1] = local[a[1]]
        result.append((op, *a))
    return assemble(result)
