"""Independent pulse-width peer. Sample pins every falling system clock."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge

from firmware.commands import word
from firmware.protocols.joybus import program, setup
from test import frame, reset


async def pad(d, response, gap, delta):
    previous = 0
    falls, widths = [], []
    for t in range(2600):
        await FallingEdge(d.clk)
        oe = int(d.uio_oe.value)
        assert oe in (0, 1) and int(d.uio_out.value) == 0
        d.uio_in.value = 255 - oe
        if oe and not previous:
            falls.append(t)
        if previous and not oe:
            widths.append(t - falls[-1])
            if len(widths) == 9:
                break
        previous = oe
    assert widths == [144] * 7 + [48, 48], widths
    assert [b - a for a, b in zip(falls, falls[1:])] == [192] * 8
    if response is None:
        return

    async def drive(bit, cycles):
        for _ in range(cycles):
            await FallingEdge(d.clk)
            assert int(d.uio_oe.value) == 0, "Duet is still driving the bus"
            d.uio_in.value = 254 + bit

    await drive(1, gap - 1)
    for value in response:
        for j in reversed(range(8)):
            lo = (48 if value & (1 << j) else 144) + delta
            await drive(0, lo)
            await drive(1, 192 - lo)
    await drive(0, 96)
    await drive(1, 60)


@cocotb.test()
async def joybus(d):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    await reset(d)
    for x in setup():
        await frame(d, x)
    d._log.info("Duet poll program %d of 64 instructions", len(program()))
    for response, gap, delta in [
        (bytes.fromhex("800020f0"), 96, 0),
        (bytes(4), 145, 12),
        (bytes([255] * 4), 191, -12),
        (bytes.fromhex("550aaa7e"), 240, 0),
        (None, 0, 0),
    ]:
        task = cocotb.start_soon(pad(d, response, gap, delta))
        await frame(d, word(5, 1))
        await task
        if response is None:
            for _ in range(1200):
                await FallingEdge(d.clk)
            status = await frame(d, word(6))
            assert status & 0xE0FF == 0x60E8, hex(status)
            assert int(d.uio_oe.value) == 0
            d._log.info("PASS no reply timed out and released wire")
        else:
            status = await frame(d, word(6))
            assert status & 0xE0FF == 0x4000, hex(status)
            replies = [await frame(d, word(7)) for _ in range(4)]
            assert replies == [0x8000 | x for x in response], replies
            assert (await frame(d, word(7))) & 0x8000 == 0
            d._log.info(
                "PASS host poll 01, reply %s, turnaround %d clocks, low width offset %+d clocks",
                response.hex(" "),
                gap,
                delta,
            )
