"""Back-to-back UART at nominal peer rate with independently timed serial signals."""

import os

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import Timer, ValueChange, with_timeout
from cocotb.utils import get_sim_time

from firmware.protocols.uart import boot, period
from test import frame, reset


async def send(d, bit_ps, data):
    for b in data:
        for bit in [0] + [(b >> j) & 1 for j in range(8)] + [1]:
            d.uio_in.value = 254 | bit
            await Timer(bit_ps, unit="ps")


async def check(d, bit_ps, data, p):
    prev = None
    for b in data:
        while int(d.uio_out.value) & 16:
            await ValueChange(d.uio_out)
        t = int(get_sim_time("ps"))
        if prev is not None:
            # Enough for 1 tick of PARK jitter. A slow peer can leave extra idle.
            gap = t - prev
            assert 10 * p * 41668 <= gap <= 10 * max(bit_ps, p * 41668) + 3 * 41668, (p, gap)
        prev = t
        await Timer(bit_ps // 2, unit="ps")
        for j, v in enumerate([0] + [(b >> i) & 1 for i in range(8)] + [1]):
            if j:
                await Timer(bit_ps, unit="ps")
            assert int(d.uio_oe.value) == 16 and ((int(d.uio_out.value) >> 4) & 1) == v, (p, b, j)
        assert int(d.uo_out.value) & 14 == 0


@cocotb.test()
async def uart(d):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    rates = os.getenv(
        "BAUDS",
        "6000000 4000000 3000000 2000000 1500000 1000000 921600 460800 230400 115200 57600 38400 19200 9600 4800 2400 1200",
    )
    for baud in map(int, rates.split()):
        await reset(d)
        for cmd in boot(baud):
            await frame(d, cmd)
        raw = bytes.fromhex("55 aa 00 ff 81 7e 53 a6")
        data = raw * 2 if baud >= 115200 else raw[:3]
        for off in [1, 7, 11, 19] if baud >= 3000000 else [7]:
            await Timer(off, unit="ns")
            bt = round(1e12 / baud)
            task = cocotb.start_soon(check(d, bt, data, period(baud)))
            await send(d, bt, data)
            await with_timeout(task, bt * 24, "ps")
            await Timer(bt * 2, unit="ps")
        d._log.info(
            "PASS 8N1 relay %d baud, %d ticks, %d back-to-back bytes per burst",
            baud,
            period(baud),
            len(data),
        )
