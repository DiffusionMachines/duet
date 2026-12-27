"""Host CPU turnaround and stalled A→B relay tests, exclusively via external pins."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import Timer, with_timeout
from test_uart import check, send

from firmware.assembler import EXAMPLES, compile_page, split_source
from test import cycles, frame, image, reset, word


async def boot(d, relay):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    await reset(d)
    if relay:
        d.uio_in.value = 127
    pages, *_ = split_source((EXAMPLES / "relay.duet").read_text())
    for bank, source in pages.items():
        if bank and relay:
            source = source.replace("ready:", "WAIT P3 HIGH\nready:")
        for w in image(compile_page(source), bank):
            await frame(d, w)
    await frame(d, word(8, int(relay)))
    await frame(d, word(5, 3))
    await cycles(d, 30)


@cocotb.test()
async def host_reply(d):
    await boot(d, False)
    request = bytes.fromhex("55 d5 2a 02 52 03 7f")
    await send(d, 1000000, request)
    await cycles(d, 30)
    got = bytearray()
    while int(d.uo_out.value) & 16:
        v = await frame(d, word(7))
        assert v & 0x8000 and len(got) < len(request)
        got.append(v & 255)
    assert bytes(got) == request and sum(got[2:]) % 256 == 0
    # This lookup and frame construction are done on the host.
    answer = {3: 0x9D}[got[5]]
    response = bytes([0x55, 0xD5, 1, 1, answer, (-2 - answer) & 255])
    receiver = cocotb.start_soon(check(d, 1000000, response, 24))
    for x in response:
        assert int(d.uo_out.value) & 128
        await frame(d, word(4, x, bank=1))
    await with_timeout(receiver, 120, "us")
    await Timer(1, unit="us")  # finish the stop bit before the next test resets
    d._log.info("PASS UART to host %s, host to UART %s", got.hex(), response.hex())


@cocotb.test()
async def stalled_relay(d):
    await boot(d, True)
    data = bytes((j * 181 + 19) & 255 for j in range(64))
    for v in data:
        for bit in [0] + [(v >> i) & 1 for i in range(8)] + [1]:
            d.uio_in.value = 126 | bit
            await Timer(1000000, unit="ps")
    await cycles(d, 30)
    assert (await frame(d, word(6))) & 0x0A00 == 0
    assert (await frame(d, word(6, bank=1))) & 0x1000 == 0
    assert ((await frame(d, word(7))) & 0x8000) == 0  # data bits undefined when valid is low
    assert int(d.uo_out.value) & 0x98 == 0
    receiver = cocotb.start_soon(check(d, 1000000, data, 24))
    d.uio_in.value = 255
    await with_timeout(receiver, 800, "us")
    assert (await frame(d, word(6))) & 0x0200
    d._log.info("PASS 64 bytes queued while B gated, then recovered in order")
