"""Single-byte I²C controller pages. P0 is SCL, P1 is SDA, both open drain."""

from ..isa import assemble

SCL, SDA = 0, 1
CLOCK_LOW = ("SET", 1 << SCL, 0)
CLOCK_HIGH = ("SET", 1 << SCL, 1 << SCL)
DATA_LOW = ("SET", 1 << SDA, 0)
RELEASE_DATA = ("SET", 1 << SDA, 1 << SDA)
WAIT_CLOCK = ("WAIT", SCL, 1)  # Respect target clock stretching.
PHASE_TICKS = {400: (34, 26), 100: (124, 116)}
DATA_HOLD = 7


def _drive(bit, low):
    """Change SDA after the hold interval, then release SCL and allow stretching."""
    return [
        CLOCK_LOW,
        ("DELAY", DATA_HOLD),
        bit,
        ("DELAY", low - DATA_HOLD - 2),
        CLOCK_HIGH,
        WAIT_CLOCK,
    ]


def _send(label, low, high):
    """Shift the queued byte MSB first. Sample the ACK halfway through SCL high."""
    return [
        label + ":",
        *_drive(("OUT", SDA, 0), low),
        ("DELAY", high - 3),
        ("NEXT", label),
        *_drive(RELEASE_DATA, low),
        ("DELAY", high // 2 - 2),
        ("IF", SDA, 1, "nack"),
    ]


def _stop(low, high, result):
    return [
        *_drive(DATA_LOW, low),
        ("DELAY", high - 2),
        RELEASE_DATA,
        ("DELAY", low),
        ("END", result),
    ]


def i2c_read(khz=400):
    """TX holds the read address. Return one byte through RX, then send NACK."""
    low, high = PHASE_TICKS[khz]
    sample = high // 2
    released = [CLOCK_LOW, ("DELAY", low - 1), CLOCK_HIGH, WAIT_CLOCK]
    return assemble(
        [
            ("SET", 0b11, 0b11),
            ("PULL",),
            ("COUNT", 8),
            WAIT_CLOCK,
            ("WAIT", SDA, 1),
            ("DELAY", low),
            DATA_LOW,
            ("DELAY", high - 1),
            *_send("address", low, high),
            ("COUNT", 8),
            ("DELAY", high - sample - 2),
            "data:",
            *released,
            ("DELAY", sample - 2),
            ("IN", SDA, 0),
            ("DELAY", high - sample - 2),
            ("NEXT", "data"),
            *released,
            ("DELAY", high - 3),
            ("PUSH",),
            *_stop(low, high, 0),
            "nack:",
            ("DELAY", high - sample - 1),
            *_stop(low, high, 1),
        ]
    )


def i2c_write(khz=400):
    """TX holds the write address followed by one data byte. Both require ACK."""
    low, high = PHASE_TICKS[khz]
    after_sample = high - high // 2
    return assemble(
        [
            WAIT_CLOCK,
            ("WAIT", SDA, 1),
            ("DELAY", low),
            DATA_LOW,
            ("DELAY", high - 3),
            ("PULL",),
            ("COUNT", 8),
            *_send("address", low, high),
            ("DELAY", after_sample - 3),
            ("PULL",),
            ("COUNT", 8),
            *_send("data", low, high),
            ("DELAY", after_sample - 1),
            *_stop(low, high, 0),
            "nack:",
            ("DELAY", after_sample - 1),
            *_stop(low, high, 1),
        ]
    )
