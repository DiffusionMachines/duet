"""Exercise every supported standard identifier with DLC 0 through 8."""

from random import Random

from firmware.protocols.can import encode, pack, parse

SEED = 0xD0E7
PATTERNS = (0x00, 0xFF, 0x55, 0xAA, None)
CAPTURE_BITS = 136
TRAILER_BITS = 12


def test_can_frames():
    rng = Random(SEED)
    for identifier in range(0x7F0):
        fill = PATTERNS[identifier % len(PATTERNS)]
        for dlc in range(9):
            data = bytes(rng.getrandbits(8) if fill is None else fill for _ in range(dlc))
            frame = encode(identifier, data)
            assert not any(bit * 6 in frame[:-1] for bit in "01")
            buf = pack(frame)
            assert len(buf) <= 32
            assert len(frame) + TRAILER_BITS <= CAPTURE_BITS
            assert "".join(f"{x:08b}" for x in buf).lstrip("1") == frame
            for ack in (True, False):
                bits = (frame + str(int(not ack))).ljust(CAPTURE_BITS, "1")
                assert parse(bits) == (identifier, data, ack)
