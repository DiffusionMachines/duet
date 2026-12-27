"""Read TCK, TMS, TDI, and host MISO from Duet capture records."""
from bisect import bisect_right
from pathlib import Path
import sys

def decode(stim, capture):
    times, ports = zip(*((int(t), int(val,16))
                         for t,val in (row.split() for row in capture.read_text().splitlines())))
    old = 0
    last = None
    scans = []
    for tick,value in zip(times,ports):
        oe = value >> 16
        pins = value >> 8 & 255
        assert oe in (0,11)
        if not oe:
            continue
        if pins & 1 and not old & 1:
            if last is None or tick-last > 100:
                scans.append([])
            else:
                assert tick-last >= 12
            scans[-1].append(((pins >> 3) & 1, (pins >> 1) & 1))
            last = tick
        elif old & 1 and not pins & 1:
            assert tick-last == 6
        old = pins
    assert len(scans)==4
    for symbols, width, expected in zip(scans, [4,32,4,32], [2,0xA5D31246,15,0x9D42AE07]):
        control = '1111101100' if width==4 else '100'
        path = ''.join(str(tms) for tms,_ in symbols)
        assert path == control + '0'*(width-1) + '110'
        assert sum(bit << n for n,(_,bit) in enumerate(symbols[len(control):-2])) == expected

    # Each host RX word returns a valid flag and a low byte.
    prev = 4
    tick = bits = command = response = 0
    reads = []
    for line in stim.read_text().splitlines():
        item = int(line,16)
        ui = item >> 8 & 15
        if ui & 4:
            if bits == 32 and command >> 28 == 7:
                reads.append(response & 255 if response & 0x8000 else None)
            bits = command = response = 0
        elif ui & 1 and not prev & 1:
            bits += 1
            command = command << 1 | (ui >> 1 & 1)
            response = response << 1 | (ports[bisect_right(times,tick+4)-1] & 1)
        prev = ui
        tick += 1 + ((item >> 15) & 65535)
    assert reads == [0x50,None,0x95,0x62,0xA1,0x53,None,
                     0x50,None,0x0E,0x5C,0x85,0x3A,None]
    print('PASS JTAG 106 TCK pulses, reset and IR/DR paths, TDI patterns and host IDCODE 53a16295 / BYPASS 3a855c0e')

if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Enable assertions')
    decode(Path(sys.argv[1]), Path(sys.argv[2]))
