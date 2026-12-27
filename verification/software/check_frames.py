"""Deterministic host-only coverage for frame packing, lengths and CRC."""

from random import Random

from firmware.protocols.can import encode, pack, parse

if not __debug__:
    raise SystemExit("Enable assertions")
rng = Random(0xD0E7)
total = largest = 0
for identifier in range(0x7F0):
    for dlc in range(9):
        fill = [0x00, 0xFF, 0x55, 0xAA, None][identifier % 5]
        data = bytes(rng.getrandbits(8) if fill is None else fill for _ in range(dlc))
        frame = encode(identifier, data)
        assert not any(d * 6 in frame[:-1] for d in "01")
        buf = pack(frame)
        assert len(buf) <= 32 and len(frame) + 12 <= 136
        assert "".join(f"{x:08b}" for x in buf).lstrip("1") == frame
        for ack in [True, False]:
            bits = (frame + str(int(not ack))).ljust(136, "1")
            assert parse(bits) == (identifier, data, ack)
        total += 1
        largest = max(largest, len(frame) + 12)
print(
    "PASS",
    total,
    "host frames with both ACK values, DLC 0 through 8, longest sampled frame including intermission",
    largest,
    "bits",
)
