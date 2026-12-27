"""Decode the NOR master's control pins independently of the .expect comparison."""

from bisect import bisect_right

from firmware.assembler import example
from firmware.boot_image import pack


def boot_checks(src, changes, uart_b):
    starts, levels = [], []
    tick = 0
    for raw in src.read_text().splitlines():
        v = int(raw, 16)
        starts.append(tick)
        levels.append(v & 0x1FFFF)
        tick += 1 + ((v >> 17) & 0x3FFF)
    transactions = []
    active = False
    prev = 0x80
    for t, value in changes:
        if prev & 128 and not value & 128:
            active = bool(levels[bisect_right(starts, t) - 1] & (1 << 14))
            if active:
                begin = t
                edges, tx, rx = [], 0, 0
        if active and value & 128:
            transactions.append((begin, t, len(edges), tx, rx, value))
            active = False
        if active:
            assert not (value >> 16), "boot drove a protocol pin early"
            if value & 64 and not prev & 64:
                assert t == begin + 24 + 48 * len(edges)
                edges.append(t)
                tx = tx * 2 + ((value >> 5) & 1)
                rx = rx * 2 + ((levels[bisect_right(starts, t) - 1] >> 15) & 1)
        prev = value
    assert not active and len(transactions) == 25, len(transactions)
    assert sum(bool(o & 8) for *_, o in transactions) == 15
    for begin, end, n, tx, rx, o in transactions:
        if n >= 32:
            assert tx == 0x03000000 << (n - 32)
    valid = [(n, rx) for begin, end, n, tx, rx, o in transactions if end - begin == 48 * n + 24]
    assert [n for n, _ in valid] == [208, 208, 208, 336, 1008]
    for n, rx in valid:
        raw = (rx & ((1 << (n - 32)) - 1)).to_bytes((n - 32) // 8, "big")
        if n == 208:
            assert raw == pack(example("bringup"))
        if n == 1008:
            assert raw == pack(example("relay"))
    data = bytes(uart_b([(t, d) for t, d in changes if t >= transactions[-1][0]]))
    assert data == bytes.fromhex("00 55 a5 ff 13 80"), data
    print(
        "PASS NOR boot, 5 complete reads, 15 rejects, 5 interruptions and UART relay", data.hex(" ")
    )
