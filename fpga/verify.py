"""Check returned F2 results against references and independently decode the pin traces."""

import sys
from bisect import bisect_right
from pathlib import Path

from .stress import decode, stimulus


def events(path):
    return [
        (int(t), int(d, 16)) for t, d in (line.split() for line in path.read_text().splitlines())
    ]


def host_reads(stim, changes, include_empty=False):
    # Host SPI mode 0 on UI[2:0]. MISO is valid by the fifth high clock.
    times, data = zip(*changes)
    prev = 4
    tick = bits = cmd = reply = 0
    for record in stim.read_text().splitlines():
        value = int(record, 16)
        ui = (value >> 8) & 15
        if ui & 4:
            if bits == 32 and cmd >> 28 == 7:
                if reply & 0x8000:
                    assert reply & 0x7F00 == 0
                    yield reply & 255
                else:
                    assert include_empty, "unexpected empty host FIFO"
                    yield None
            bits = cmd = reply = 0
        elif ui & 1 and not prev & 1:
            cmd = (cmd << 1) | ((ui >> 1) & 1)
            reply = (reply << 1) | (data[bisect_right(times, tick + 4) - 1] & 1)
            bits += 1
        prev = ui
        tick += 1 + ((value >> 17) & 16383)


def frames(changes):
    old = 8
    for tick, value in changes:
        oe, pins = value >> 16, (value >> 8) & 255
        if oe not in (11, 25):
            old = 8
            continue
        if old & 8 and not pins & 8:
            data = bytearray()
            bits = n = 0
            edges = []
        if not pins & 8 and (old ^ pins) & 1:
            edges.append(tick)
            if pins & 1:
                bits = bits * 2 + ((pins >> (1 if oe == 11 else 4)) & 1)
                n += 1
                if n == 8:
                    data.append(bits)
                    n = bits = 0
        if pins & 8 and not old & 8:
            assert data and not n and len(edges) == 16 * len(data)
            yield bytes(data), edges
        old = pins


def uart_b(changes):
    """Decode the physical B0 transitions at 1 Mbaud independent of the golden list."""
    times, data = zip(*changes)
    end = 0
    for j, (t, d) in enumerate(changes):
        if t < end or (d >> 16) & 16 == 0 or d & 0x1000:
            continue
        assert j and data[j - 1] & 0x1000
        samples = [data[bisect_right(times, t + 24 + i * 48) - 1] for i in range(10)]
        assert all(x & 0x100000 for x in samples)
        bits = [(x >> 12) & 1 for x in samples]
        assert bits[0] == 0 and bits[9] == 1
        end = t + 480
        yield sum(b << i for i, b in enumerate(bits[1:9]))


def paths(src, dest, suffix):
    changes = events(dest / ("joy0" + suffix))
    words = list(host_reads(src / "joy0.stim", changes, include_empty=True))
    assert len(words) == 20 and words[4::5] == [None] * 4
    replies = bytes(w for w in words if w is not None)
    assert replies == bytes.fromhex("800020f0 00000000 ffffffff 550aaa7e")
    falling = []
    lows = []
    last = 0
    for tick, data in changes:
        enable = (data >> 16) & 1
        if enable and not last:
            falling.append(tick)
        if last and not enable:
            lows.append(tick - falling[-1])
        last = enable
    assert lows == ([144] * 7 + [48, 48]) * 5
    assert all(falling[i] - falling[i - 1] == 192 for i in range(1, len(falling)) if i % 9)
    print("PASS 5 Joybus polls, 4 complete 32-bit replies, 1 absent peer")
    data = bytes(uart_b(events(dest / ("path0" + suffix))))
    assert data[:6] == bytes.fromhex("55d501019d61")
    assert data[6:] == bytes((i * 181 + 19) & 255 for i in range(64))
    print("PASS B0 UART reply 55 d5 01 01 9d 61, then 64 bytes in order after relay stall")
    data = bytes(uart_b(events(dest / ("nine0" + suffix))))
    assert data == bytes((i * 197 + 37) & 255 for i in range(256))
    print("PASS nine-command UART relay, all 256 byte values at nominal 1 Mbaud")


def verify(src, dest, suffix=".capture"):
    rows = [line.split() for line in (src / "index.txt").read_text().splitlines()]
    assert len(rows) == 18
    cycles = events_total = 0
    for case, n, i, o in rows:
        actual = dest / (case + suffix)
        assert actual.read_bytes() == (src / (case + ".expect")).read_bytes(), case
        assert len(events(actual)) == int(o)
        cycles += int(n)
        events_total += int(o)
    if suffix == ".capture":
        log = (dest / "test.log").read_text()
        assert log.count("PASS (0 differences)") == 3 * len(rows) and "DUET_F2_PASS" in log
        for num in range(1, 4):
            assert (
                f"round={num} cases={len(rows)} cycles={cycles} transitions={events_total} failed_so_far=0"
                in log
            )
        print(
            "PASS 3 rounds on F2,",
            3 * cycles,
            "cycles,",
            3 * events_total,
            "timestamped output records",
        )
        print("PASS all first-round capture files match the reference byte-for-byte")
    else:
        print("Local decoder self-test on reference traces only")
    paths(src, dest, suffix)
    from .boot_decode import boot_checks

    boot_checks(src / "boot0.stim", events(dest / ("boot0" + suffix)), uart_b)
    assert (src / "stress.stim").read_text() == stimulus(), "UART stimulus changed"
    decode(dest / ("stress" + suffix))
    changes = events(dest / ("spi0" + suffix))
    rx = bytes(host_reads(src / "spi0.stim", changes))
    pairs = list(frames(changes))
    assert len(pairs) == len(rx) == 16
    for k, mhz in enumerate([6, 12]):
        selection = pairs[k * 8 : k * 8 + 8]
        tx = b"".join(x for x, e in selection)
        assert tx == bytes.fromhex("53 00 ff aa 55 81 7e f1")
        assert rx[k * 8 : k * 8 + 8] == bytes.fromhex("a6 ff 00 55 aa 81 7e 0d")
        for x, e in selection:
            assert len(e) == 16 and all(b - a == 24 // mhz for a, b in zip(e, e[1:]))
        print(
            f"PASS SPI mode 0, {mhz} MHz nominal, MOSI {tx.hex(' ')}, host received {rx[k * 8 : k * 8 + 8].hex(' ')}"
        )
    payload = bytes.fromhex("4455455400ff55aa")
    prog = reads = 0
    for case in ("flash0", "flash1"):
        changes = events(dest / (case + suffix))
        replies = bytes(host_reads(src / (case + ".stim"), changes))
        for tx, e in frames(changes):
            answer, replies = replies[: len(tx)], replies[len(tx) :]
            assert len(answer) == len(tx)
            if tx[0] == 2:
                assert tx == bytes.fromhex("02000100") + payload and case == "flash0"
                prog += 1
            if tx[0] == 3:
                assert tx[:4] == bytes.fromhex("03000100")
                assert answer[4:] == (payload if prog else b"\xff" * 8)
                reads += 1
        assert not replies
    assert prog == 1 and reads == 5
    print(
        f"PASS flash trace, one page program to 0x100, {reads} reads including blank check and post-reset data {payload.hex(' ')}"
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions must be enabled")
    verify(Path(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:])
