"""External-pin simulation of Duet SWD reads. The peer responds to real edges."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, with_timeout

from firmware.protocols.swd import decode_reply, dp_read_request, line_reset, read_page
from test import cmd, cycles, load, reset


def pins(d):
    oe = int(d.uio_oe.value)
    out = int(d.uio_out.value)
    assert not oe & ~3, "Only A0 and A1 may be driven"
    return oe, out & 1, (out >> 1) & 1


async def watch_reset(d):
    previous = 0
    bits = []
    while True:
        await FallingEdge(d.clk)
        oe, clk, data = pins(d)
        if oe:
            assert oe == 3
            if clk and not previous:
                bits.append(data)
            previous = clk
        if int(d.uo_out.value) & 2:
            assert bits == [1] * 56 + [0] * 8 and clk
            return


async def peer(d, expected_header, ack, value, corrupt, lag):
    # Host data is checked on rising edges. The target updates SWDIO after
    # those edges. It drives the first ACK bit on the rising edge completing
    # the first turnaround, and releases as the final received bit ends.
    response = [(ack >> k) & 1 for k in range(3)]
    if ack == 1:
        bits = [(value >> k) & 1 for k in range(32)]
        response += bits + [sum(bits) % 2 ^ int(corrupt)]
    header = []
    target = None
    pending = None
    release_at = 8 + len(response)
    n = 0
    previous = 1
    started = False
    last_edge = None
    setup = 0
    prior_drive = (3, 0)
    observed = []
    for tick in range(1600):
        await FallingEdge(d.clk)
        oe, clk, data = pins(d)
        assert oe & 1, "Clock must remain driven"
        drive = (oe, data)
        if prior_drive != drive:
            setup = 0
        else:
            setup += 1
        prior_drive = drive
        if pending and pending[0] == tick:
            target = pending[1]
            pending = None
        if target is not None:
            assert oe == 1, "Host and target contention"
        if clk != previous:
            if last_edge is not None:
                span = tick - last_edge
                assert 4 <= span <= 14, (n, clk, span)
                if clk:
                    assert span == 4, (n, span)
            last_edge = tick
            if not clk:
                started = True
                if 8 <= n <= release_at + 1:
                    assert oe == 1, ("Host must be tri-stated", n)
                if n == 8 or n == release_at + 1:
                    assert target is None, ("Bad turnaround", n)
                if 9 <= n <= release_at:
                    assert target == response[n - 9]
                    observed.append(target)
            else:
                if n < 8:
                    assert oe == 3 and setup >= 2
                    header.append(data)
                    if n == 7:
                        assert header[0:3] == [1, 0, 1]
                        assert sum(header[1:6]) % 2 == 0
                        assert header[6:] == [0, 1]
                        assert sum(v << i for i, v in enumerate(header)) == expected_header
                elif n <= release_at + 1:
                    assert oe == 1
                    if n < release_at:
                        pending = tick + lag, response[n - 8]
                    elif n == release_at:
                        target = None
                    else:
                        assert target is None
                else:
                    assert oe == 3 and data == 0 and setup >= 2, (tick, n, ack, oe, data, setup)
                n += 1
            previous = clk
        level = data if oe & 2 else (1 if target is None else target)
        d.uio_in.value = 0xFC | clk | (level << 1)
        if started and int(d.uo_out.value) & 2:
            assert n == 8 + 1 + len(response) + 1 + 8, (n, response)
            assert (oe, clk, data) == (3, 1, 0)
            assert observed == response
            return n
    raise AssertionError("SWD transaction timed out")


@cocotb.test()
async def swd_reads(d):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start(start_high=False))
    await reset(d)
    await load(d, line_reset(), page=0)
    await load(d, read_page(), page=1)
    monitor = cocotb.start_soon(watch_reset(d))
    await cmd(d, 5, 1)
    await with_timeout(monitor, 60, "us")
    assert (await cmd(d, 6)) & 0xEDFF == 0x4000
    d._log.info("PASS line reset, 56 ones followed by 8 idle clocks")
    # The peer is already selected in SWD mode. The synthetic RDBUFF can
    # respond WAIT/FAULT. Retry is a new host transaction, without a reset.
    cases = [
        (0x0, 0xA5, 1, 0x2BA01477, False, 1, "OK"),
        (0xC, 0xBD, 2, None, False, 2, "WAIT"),
        (0xC, 0xBD, 1, 0x8BA5C300, False, 2, "OK"),
        (0xC, 0xBD, 1, 0x80000000, True, 1, "PARITY"),
        (0xC, 0xBD, 1, 0x80000000, False, 2, "OK"),
        (0xC, 0xBD, 4, None, False, 1, "FAULT"),
    ]
    for address, header, ack, value, corrupt, lag, expected in cases:
        await cmd(d, 4, dp_read_request(address))
        monitor = cocotb.start_soon(peer(d, header, ack, value, corrupt, lag))
        await cmd(d, 5, 0x101)
        clocks = await with_timeout(monitor, 60, "us")
        status = await cmd(d, 6)
        assert status == 0x5B00, hex(status)
        raw = []
        for _ in range(6):
            v = await cmd(d, 7)
            if not v & 0x8000:
                break
            raw.append(v & 255)
        assert len(raw) == (5 if ack == 1 else 1)
        decoded = decode_reply(raw)
        assert decoded == (expected, value if expected == "OK" else None), (decoded, raw)
        assert (await cmd(d, 6)) == 0x5300
        d._log.info(
            "PASS SWD header=%02x clocks=%d fifo=%s result=%s value=%s",
            header,
            clocks,
            bytes(raw).hex(),
            *decoded,
        )
    await cycles(d, 8)
