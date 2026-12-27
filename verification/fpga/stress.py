"""Generate fresh 8N1 traffic independently of saved simulations and decode pin captures."""

import subprocess
from bisect import bisect_right
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from firmware.protocols.uart import boot

# Digest of the 1,563 timestamped pin changes captured on the F2.
F2_CAPTURE = "860bb8bd9b60dbdf0a8431b21f495b2892d153308c250b6a5310066b875e759b"


# Permutation of every byte. A full-rate, gapless stream at 6 Mbaud.
payload = bytes((x * 197 + 37) % 256 for x in range(256))


def stimulus():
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


def replay():
    if not __debug__:
        raise SystemExit("Enable assertions for verification")
    wrapper = Path(__file__).resolve().parent
    rtl = wrapper.parents[1] / "src"
    with TemporaryDirectory() as tmp:
        run = Path(tmp)
        (run / "uart.stim").write_text(stimulus())
        subprocess.run(
            [
                "iverilog",
                "-g2012",
                "-DDUET_FPGA",
                "-s",
                "tb",
                "-o",
                "tb.vvp",
                *sorted(rtl.glob("*.v")),
                *sorted(wrapper.glob("*.sv")),
            ],
            cwd=run,
            check=True,
        )
        subprocess.run(["vvp", "tb.vvp"], cwd=run, check=True, timeout=60)
        trace = run / "uart.capture"
        decode(trace)
        if sha256(trace.read_bytes()).hexdigest() != F2_CAPTURE:
            raise SystemExit("Pin transitions differ from the F2 capture")
        print("PASS F2 trace digest")


if __name__ == "__main__":
    replay()
