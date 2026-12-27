"""PS/2 host helpers for Duet. A0=clock, A1=data, both open drain."""

from ..isa import assemble

CLOCK, DATA = 0, 1
SAMPLE_TICKS = 360  # 15 us at 48 MHz


def tx_words(value):
    """Queue these two bytes in order, then start the command page."""
    if not 0 <= value < 256:
        raise ValueError("PS/2 sends one byte per frame")
    return value, (bin(value).count("1") + 1) & 1


def checked_rx(result, fifo):
    """Call after END, passing the result byte and all bytes drained from A RX."""
    if result or len(fifo) != 2 or fifo[1] not in (0, 128):
        raise ValueError("framing")
    if (bin(fifo[0]).count("1") + (fifo[1] >> 7)) % 2 != 1:
        raise ValueError("parity")
    return fifo[0]


def command_page():
    """Drive request-to-send, then follow device clock through link ACK."""
    send_bit = [("WAIT", CLOCK, 0), ("DELAY", SAMPLE_TICKS), ("OUT", DATA, 1), ("WAIT", CLOCK, 1)]
    return assemble(
        [
            ("PULL",),
            ("COUNT", 8),
            ("SET", 3, 2),
            ("DELAY", 2640),  # Clock low for 110 us before data
            ("SET", 2, 0),
            ("DELAY", 192),  # Start low 8 us before clock release
            ("SET", 1, 1),
            ("WAIT", CLOCK, 1),
            "byte:",
            *send_bit,
            ("NEXT", "byte"),
            ("PULL",),
            *send_bit,  # Host-computed odd parity in bit zero
            ("WAIT", CLOCK, 0),
            ("DELAY", SAMPLE_TICKS),
            ("SET", 2, 2),
            ("WAIT", CLOCK, 1),  # Stop
            ("WAIT", CLOCK, 0),
            ("DELAY", SAMPLE_TICKS),
            ("IF", DATA, 1, "no_ack"),
            ("WAIT", CLOCK, 1),
            ("WAIT", 1, 1),
            ("END", 0),
            "no_ack:",
            ("WAIT", CLOCK, 1),
            ("END", 2),
        ]
    )


def ps2_rx():
    # Device to host. Push data and parity separately. Host checks odd parity.
    sample = [("WAIT", CLOCK, 1), ("WAIT", CLOCK, 0), ("IN", DATA, 1)]
    return assemble(
        [
            ("WAIT", CLOCK, 1),
            ("WAIT", CLOCK, 0),
            ("IF", DATA, 1, "bad"),
            ("COUNT", 8),
            "bit:",
            *sample,
            ("NEXT", "bit"),
            ("PUSH",),
            *sample,
            ("PUSH",),
            ("WAIT", CLOCK, 1),
            ("WAIT", CLOCK, 0),
            ("IF", DATA, 0, "bad"),
            ("END", 0),
            "bad:",
            ("END", 1),
        ]
    )
