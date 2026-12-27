"""SWD controller read for one Duet engine, SWCLK=P0 and SWDIO=P1.

The host supplies a read header and checks the captured response. The firmware
handles the direction changes, both turnaround cycles and the ACK fork in real
time. SWCLK rests high. One instruction slot is two 48 MHz clocks.
"""

from ..isa import assemble

LOW = ("SET", 1, 0)
HIGH = ("SET", 1, 1)
PAD = ("DELAY", 1)


def line_reset():
    """For a single peer already in SWD mode, followed by eight idle cycles."""
    return assemble(
        [
            ("SET", 3, 2),
            ("COUNT", 56),
            "ones:",
            PAD,
            HIGH,
            PAD,
            LOW,
            ("NEXT", "ones"),
            ("SET", 2, 0),
            ("COUNT", 8),
            "zeros:",
            LOW,
            PAD,
            HIGH,
            ("NEXT", "zeros"),
            PAD,
            ("END", 0),
        ]
    )


def read_page():
    # Reuse the shifter for eight-bit groups spanning ACK and data. PUSH
    # clears the shifter. A short final group is left-aligned in the FIFO.
    def receive(label, width):
        return [("COUNT", width), label + ":", LOW, ("IN", 1, 1), HIGH, ("NEXT", label), ("PUSH",)]

    code = [
        ("PULL",),
        ("COUNT", 8),
        "header:",
        LOW,
        ("OUT", 1, 1),
        HIGH,
        ("NEXT", "header"),
        ("Z", 2),
        LOW,
        PAD,
        HIGH,
        ("DELAY", 2),
        # For legal ACKs, only OK has LSB=1. Wait and Fault have no data
        # phase with overrun reporting off. The host checks all three bits.
        ("IF", 1, 0, "nack"),
    ]
    for i, width in enumerate([8, 8, 8, 8, 4]):
        code += receive("group" + str(i), width)
    code += [("JUMP", "turn")]
    code += ["nack:"] + receive("short", 3)
    code += [
        "turn:",
        LOW,
        PAD,
        HIGH,
        PAD,
        ("COUNT", 8),
        "idle:",
        LOW,
        ("SET", 2, 0),
        HIGH,
        ("NEXT", "idle"),
        PAD,
        ("END", 0),
    ]
    return assemble(code)


def dp_read_request(address):
    """DP read, LSB first, parity over APnDP, RnW and the address bits."""
    if address not in (0, 4, 8, 12):
        raise ValueError("Expected a word address within one DP bank")
    bits = 2 | address
    return 0x81 | (bits << 1) | ((bin(bits).count("1") & 1) << 5)


def decode_reply(raw):
    """Return (status, value). Never hand corrupt data to an application."""
    if len(raw) == 1:
        return {0x40: ("WAIT", None), 0x80: ("FAULT", None)}.get(raw[0], ("PROTOCOL", None))
    if len(raw) != 5 or raw[0] & 7 != 1 or raw[4] & 15:
        return "PROTOCOL", None
    packed = int.from_bytes(bytes(raw[:4]), "little") | ((raw[4] >> 4) << 32)
    value = (packed >> 3) & 0xFFFFFFFF
    if (bin(value).count("1") + (packed >> 35)) & 1:
        return "PARITY", None
    return "OK", value
