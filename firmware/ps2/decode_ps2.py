"""Decode PS/2 frame traffic from the Duet FPGA replay files, without using a golden trace."""
import sys
from bisect import bisect_right
from pathlib import Path


def decode(stim, capture):
    rows = [line.split() for line in Path(capture).read_text().splitlines()]
    t = [int(a) for a, _ in rows]
    samples = [int(b, 16) for _, b in rows]
    assert t and t[0] == 0 and all(b > a for a, b in zip(t, t[1:]))
    assert all(v & 0xfcff00 == 0 for v in samples), 'only clock/data may pull low'

    def at(tick):
        return samples[bisect_right(t, tick) - 1]

    # Reconstruct host SPI and enumerate the peer-supplied PS/2 rising edges.
    old = 0x4ff
    tick = bits = tx = rx = 0
    reads, states, clocks = [], [], []
    for line in Path(stim).read_text().splitlines():
        r = int(line,16)
        if r & 1 and not old & 1:
            clocks.append(tick)
        if r & 0x400:
            if bits:
                assert bits == 32
                if tx >> 28 == 6:
                    states.append(rx & 0xe1ff)
                elif tx >> 28 == 7:
                    reads.append((rx & 255) if rx & 0x8000 else None)
            bits = tx = rx = 0
        elif r & 0x100 and not old & 0x100:
            bits += 1
            tx = (tx << 1) | ((r >> 9) & 1)
            rx = (rx << 1) | (at(tick+4) & 1)
        old = r
        tick += ((r >> 15) & 65535) + 1
    assert states == [0x4000,0x4000,0x4000,0x4001,0x4001,0x4000,0x4100,0x4102,0x4000,0x60e8], states
    assert reads == [0x1c,0,None, 0xf0,128,None, 0xa5,128,None,
                     None, 0x53,128,None, 0x53,0,None, 0xee,128,None], reads
    # Find each host inhibit interval from the clock pin's output enable.
    starts = [x for i,x in enumerate(t) if samples[i] >> 16 == 1]
    assert len(starts) == 2
    for start, cmd in zip(starts, [0xee,0xf4]):
        pos = bisect_right(clocks,start)
        release = clocks[pos]
        assert release-start >= 4800 and at(release) >> 16 == 2
        rising = clocks[pos+1:pos+11]
        assert len(rising) == 10 and all(3839 <= b-a <= 3841 for a,b in zip(rising,rising[1:]))
        wire = [1 - ((at(edge-1) >> 17) & 1) for edge in rising]
        byte = sum(b << i for i,b in enumerate(wire[:8]))
        assert byte == cmd and sum(wire[:9])%2 == 1 and wire[9] == 1
    print('PASS PS/2 decoded host RX data and raw parity, framing and timeout results, TX ee/f4 odd parity and ACK/missing ACK')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Enable assertions')
    decode(*sys.argv[1:])
