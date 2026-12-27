"""Host framing and Duet firmware for a single Classical CAN base data frame."""

from ..isa import TICK_HZ, assemble

CRC_POLY = 0x4599
CRC_MASK = 0x7FFF
CAPTURE_BYTES = 17


def encode(identifier, payload):
    if not 0 <= identifier <= 0x7FF or identifier >> 4 == 0x7F or len(payload) > 8:
        raise ValueError("Use a standard identifier and 0..8 data bytes")
    fields = f"0{identifier:011b}000{len(payload):04b}" + "".join(f"{x:08b}" for x in payload)
    crc = 0
    for b in fields:
        feedback = (crc >> 14) ^ int(b)
        crc = ((crc << 1) & CRC_MASK) ^ (CRC_POLY if feedback else 0)
    wire = ""
    for bit in fields + f"{crc:015b}":
        wire += bit
        if wire.endswith(bit * 5):
            wire += str(1 - int(bit))
    return wire + "1"  # recessive CRC delimiter, ACK sampled separately


def pack(wire):
    padded = "1" * (-len(wire) % 8) + wire
    return bytes(int(padded[k : k + 8], 2) for k in range(0, len(padded), 8))


def tx(rate, length):
    # A0 drives the transceiver's TXD. Read A0 pad feedback and A1 RXD.
    # Sample RXD at 75%. Exit on a recessive bit overridden by a dominant one.
    period = TICK_HZ // rate
    if period * rate != TICK_HZ or period < 24 or not 1 <= length <= 32:
        raise ValueError("invalid rate or length")
    sample = 3 * period // 4
    code = [
        ("SET", 1, 1),
        ("COUNT", 11),
        "idle:",
        ("IF", 1, 0, "busy"),
        ("DELAY", period - 2),
        ("NEXT", "idle"),
        ("COUNT", length),
        "byte:",
        ("PULL",),
    ]
    for n in range(8):
        code += [
            ("OUT", 0, 0),
            ("DELAY", sample - 2),
            ("IF", 0, 1, f"check{n}"),
            ("JUMP", f"rest{n}"),
            f"check{n}:",
            ("IF", 1, 0, "overridden"),
            f"rest{n}:",
            ("DELAY", period - sample - 1 - (2 if n == 7 else 0)),
        ]
    code += [
        ("NEXT", "byte"),
        ("DELAY", sample + 1),
        ("IF", 1, 1, "noack"),
        ("DELAY", period * 12 - sample - 1),
        ("END", 0),
        "noack:",
        ("END", 1),
        "overridden:",
        ("END", 2),
        "busy:",
        ("END", 3),
    ]
    return assemble(code)


def listen(rate):
    # B0 receives the same RXD, or an independent peer. Capture 136 bits.
    period = TICK_HZ // rate
    code = [
        ("COUNT", CAPTURE_BYTES),
        ("WAIT", 0, 1),
        ("WAIT", 0, 0),
        ("DELAY", period // 2 - 1),
        "byte:",
    ]
    for n in range(8):
        code += [("IN", 0, 0), ("DELAY", period - 1 - (2 if n == 7 else 0))]
    return assemble(code + [("PUSH",), ("NEXT", "byte"), ("END", 0)])


def parse(bits):
    """Parse a fixed CAN capture. Verify a zero CRC remainder by polynomial division."""
    clear = ""
    n = run = 0
    previous = ""
    size = 19
    while len(clear) < size:
        bit = bits[n]
        n += 1
        clear += bit
        run = run + 1 if bit == previous else 1
        previous = bit
        if run == 5:
            if bits[n] == bit:
                raise ValueError("stuff")
            previous = bits[n]
            run = 1
            n += 1
        if len(clear) == 19:
            dlc = int(clear[15:19], 2)
            if clear[0] != "0" or clear[12:15] != "000" or dlc > 8:
                raise ValueError("format")
            size = 19 + 8 * dlc + 15
    v = int(clear, 2)
    while v.bit_length() > 15:
        v ^= (0x8000 | CRC_POLY) << (v.bit_length() - 16)
    if v:
        raise ValueError("crc")
    if bits[n] != "1" or bits[n + 2 : n + 10] != "1" * 8:
        raise ValueError("delimiter or EOF")
    return (
        int(clear[1:12], 2),
        bytes(int(clear[i : i + 8], 2) for i in range(19, size - 15, 8)),
        bits[n + 1] == "0",
    )
