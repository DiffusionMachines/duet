"""Generate fresh 8N1 traffic independently of saved simulations and decode pin captures."""

from bisect import bisect_right

# Permutation of every byte. A full-rate, gapless stream at 6 Mbaud.
payload = bytes((x * 197 + 37) % 256 for x in range(256))


def stimulus():
    from firmware.protocols.uart import boot

    records = []

    def pins(cycles, host=4, rx=1, reset=False):
        value = (0x2000 if reset else 0x3000) | host << 8 | 0xFE | rx
        records.append(value | (cycles - 1) << 17)

    pins(16, reset=True)
    pins(12)
    for cmd in boot(6000000):
        pins(5, 0)
        for shift in reversed(range(32)):
            v = ((cmd >> shift) & 1) << 1
            pins(3, v)
            pins(5, v | 1)
            pins(4, v)
        pins(6)
    pins(120)
    for byte in payload:
        for bit in [0] + [(byte >> i) & 1 for i in range(8)] + [1]:
            pins(8, rx=bit)
    pins(240)
    records[-1] |= 1 << 31
    assert len(records) <= 32768
    return "".join(f"{value:08x}\n" for value in records)


def decode(path):
    changes = [
        (int(t), int(d, 16)) for t, d in (line.split() for line in path.read_text().splitlines())
    ]
    times, data = zip(*changes)
    starts = []
    for j, (t, d) in enumerate(changes):
        if d >> 16 != 16 or d & 0x1000:
            continue
        if not starts or t >= starts[-1] + 80:
            assert j > 0 and data[j - 1] & 0x1000, ("start bit missing falling edge", t)
            starts.append(t)
    result = bytearray()
    for t in starts:
        bits = []
        for i in range(10):
            sample = data[bisect_right(times, t + 4 + i * 8) - 1]
            assert sample >> 16 == 16 and not sample & 14, ("OE or status", hex(sample), t)
            bits.append((sample >> 12) & 1)
        assert bits[0] == 0 and bits[9] == 1, ("framing error", t)
        result.append(sum(b << i for i, b in enumerate(bits[1:9])))
    assert bytes(result) == payload, ("payload mismatch", len(result))
    assert starts[-1] - starts[0] == 80 * 255
    print("PASS 6 Mbaud 8N1 on B0, 256 consecutive frames, all byte values, 80 clocks per frame")
    return len(changes)
