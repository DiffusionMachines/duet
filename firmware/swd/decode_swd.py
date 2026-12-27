"""Decode SWDIO, SWCLK and host SPI independently from replay files."""
from pathlib import Path
import sys


def host_fifo(inputs, outputs):
    # Sample MISO at the fifth tick of each host SCK high phase.
    bits = []
    old = 4
    fifo = []
    transfers = []
    for t, pins in enumerate(inputs):
        ui = (pins >> 8) & 15
        if ui & 4:
            if bits:
                assert len(bits) == 32
                op = sum(b << (3-j) for j, (b, _) in enumerate(bits[:4]))
                if op == 7:
                    reply = sum(v << (15-j) for j, (_, v) in enumerate(bits[16:]))
                    if reply & 0x8000:
                        assert reply < 0x8100
                        fifo.append(reply & 255)
                    else:
                        transfers.append(bytes(fifo))
                        fifo = []
                bits = []
        elif ui & 1 and not old & 1:
            bits.append(((ui >> 1) & 1, outputs[t+4] & 1))
        old = ui
    assert not bits and not fifo
    return transfers


def verify(stim, capture):
    inputs = []
    for row in Path(stim).read_text().splitlines():
        w = int(row, 16)
        inputs.extend([w & 0x3fff] * (1 + ((w >> 15) & 65535)))
    events = {int(t): int(v, 16) for t, v in
              (line.split() for line in Path(capture).read_text().splitlines())}
    outputs, rises = [], []
    state = 0
    for t in range(len(inputs)):
        old = state
        state = events.get(t, old)
        outputs.append(state)
        if state & 0x100 and not old & 0x100:
            rises.append(t)
    assert all(outputs[t] >> 16 == 3 for t in rises[:64])
    assert [int(bool(outputs[t] & 0x200)) for t in rises[:64]] == [1]*56 + [0]*8
    fifo = host_fifo(inputs, outputs)
    records = [(0xa5, 1, 0x2ba01477, True), (0xbd, 2, None, None),
               (0xbd, 1, 0x8ba5c300, True), (0xbd, 1, 0x80000000, False),
               (0xbd, 1, 0x80000000, True), (0xbd, 4, None, None)]
    assert len(fifo) == len(records)
    i = 64
    for raw, (header, ack, value, parity_ok) in zip(fifo, records):
        n = 36 if ack == 1 else 3
        ticks = rises[i:i+n+18]
        assert len(ticks) == n+18
        assert all(8 <= b-a <= 18 for a,b in zip(ticks, ticks[1:]))
        assert [outputs[t] >> 16 for t in ticks] == [3]*8+[1]*(n+2)+[3]*8
        assert all(outputs[t] >> 16 == 1 for t in range(ticks[8], ticks[-9]+1))
        assert all(not outputs[t] & 0x200 for t in ticks[-8:])
        assert sum(((outputs[t] >> 9) & 1) << j for j,t in enumerate(ticks[:8])) == header
        # Four system clocks of SWCLK low precede each rising edge.
        # Reconstruct the peer bits during each low phase and compare them
        # with data independently read from host MISO after the transaction.
        response = [(inputs[t-2] >> 1) & 1 for t in ticks[9:9+n]]
        assert sum(bit << j for j,bit in enumerate(response[:3])) == ack
        via_host = []
        for j, byte in enumerate(raw):
            width = min(8, n - j*8)
            assert width > 0 and byte & ((1 << (8-width)) - 1) == 0
            via_host += [(byte >> k) & 1 for k in range(8-width,8)]
        assert via_host == response
        if n == 36:
            assert sum(bit << j for j,bit in enumerate(response[3:-1])) == value
            assert (sum(response[3:]) % 2 == 0) == parity_ok
        i += n+18
    assert i == len(rises)
    print('PASS SWD reset, 6 DP reads, 3 OK, 1 WAIT, 1 parity error, 1 FAULT, '
          'both turnaround windows and host FIFO bytes verified')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Assertions must be enabled')
    verify(sys.argv[1], sys.argv[2])
