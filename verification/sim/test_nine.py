"""Send every possible byte through A0 to B0 and sample the output on each bit."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer, with_timeout
from test_uart import check, send

from firmware.assembler import EXAMPLES, example
from test import frame, reset


@cocotb.test()
async def relay(d):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    await reset(d)
    for x in example("relay"):
        await frame(d, x)
    await Timer(1, unit="us")
    data = bytes((197 * i + 37) & 255 for i in range(256))
    t = cocotb.start_soon(check(d, 1000000, data, 24))
    await send(d, 1000000, data)
    await with_timeout(t, 30, "us")
    await Timer(1, unit="us")  # finish the stop bit before the next test resets
    # Leave the relay in reset before the next test restarts the clock.
    # This avoids changing reset on the same edge as the first clock.
    await FallingEdge(d.clk)
    d.rst_n.value = 0
    await ClockCycles(d.clk, 3)
    d._log.info("PASS A0 to B0 at nominal 1 Mbaud, 256 consecutive bytes, all byte values")


@cocotb.test()
async def spi(d):
    from test_speed import peripheral

    from firmware.assembler import compile_page, split_source
    from firmware.commands import image, word

    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    await reset(d)
    pages, *_ = split_source((EXAMPLES / "spi.duet").read_text())
    code = compile_page(pages[0])
    for x in image(code):
        await frame(d, x)
    for i, (outgoing, incoming) in enumerate(
        [
            (0x53, 0xA6),
            (0, 255),
            (255, 0),
            (0xAA, 0x55),
            (0x55, 0xAA),
            (0x81, 0x81),
            (0x7E, 0x7E),
            (0xF1, 0x0D),
        ]
    ):
        await frame(d, word(4, outgoing))
        peer = cocotb.start_soon(peripheral(d, 4, outgoing, incoming, [0, 5, 15][i % 3]))
        await frame(d, word(5, 1))
        await peer
        assert await frame(d, word(7)) == 0x8000 | incoming
        assert int(d.uo_out.value) & 14 == 2
    d._log.info(
        "PASS SPI mode 0 nominal 4 MHz, eight simultaneous TX/RX pairs, 6 system clocks per half period"
    )
