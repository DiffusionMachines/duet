"""Exercise the timing syntax on the protocol pins of the existing chip."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import Timer, ValueChange, with_timeout
from cocotb.utils import get_sim_time
from test_uart import check, send

from firmware.assembler import compile_page, example
from firmware.commands import image, word
from test import frame, reset


@cocotb.test()
async def timed_relay(d):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    for baud, period in [(1_000_000, 24), (115200, 208), (9600, 2500)]:
        await reset(d)
        for w in example("relay", baud=baud, report=d._log.info):
            await frame(d, w)
        await Timer(1, unit="us")
        data = bytes.fromhex("55 00 ff a6")
        bit_ps = round(1e12 / baud)
        task = cocotb.start_soon(check(d, bit_ps, data, period))
        await send(d, bit_ps, data)
        await with_timeout(task, bit_ps * 24, "ps")
        await Timer(2 * bit_ps, unit="ps")
        d._log.info("PASS relay %d baud, %d ticks per bit", baud, period)


@cocotb.test()
async def split_delay(d):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    await reset(d)
    code = compile_page(".clock 48MHz\nSET P0 HIGH\nWAIT 480us - 1\nSET P0 LOW\nEND")
    for w in image(code):
        await frame(d, w)

    async def measure():
        await ValueChange(d.uio_out)
        assert int(d.uio_out.value) == 1
        start = get_sim_time("ps")
        await ValueChange(d.uio_out)
        assert int(d.uio_out.value) == 0
        assert get_sim_time("ps") - start == 11520 * 41668

    task = cocotb.start_soon(measure())
    await frame(d, word(5, 1))
    await with_timeout(task, 500, "us")
