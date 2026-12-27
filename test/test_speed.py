"""Exercise unmodified Duet through pins using an independent SPI mode 0 peripheral."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer

from firmware.commands import word
from firmware.protocols.spi import setup, start
from test import frame, reset


async def peripheral(d, mhz, tx, rx, delay):
    dual = mhz == 12
    mosi, miso, enable = (4, 5, 0x19) if dual else (1, 2, 11)
    prev = 8
    edges = []
    bits = 0
    value = 0
    active = False
    # Observe at mid-system-cycle, 10.417 ns after RTL output updates.
    # Add 0..15 ns to the peer's output latency. Invert MISO after the
    # last edge to catch sampling a later, invalid value.
    for i in range(700):
        await FallingEdge(d.clk)
        oe = int(d.uio_oe.value)
        pins = int(d.uio_out.value)
        if not (oe & 8):
            continue
        if pins & 8:
            assert not pins & 1
            if active:
                break
            continue
        select = not active
        active = True
        assert not oe & (1 << miso)
        if select:
            assert not pins & 1
        edge = (pins ^ prev) & 1
        if edge:
            assert oe == enable
            edges.append(i)
            if pins & 1:
                assert not (pins ^ prev) & (1 << mosi)
                value = (value << 1) | ((pins >> mosi) & 1)
                bits += 1
        if select or (edge and not pins & 1):
            b = (rx >> (7 - bits)) & 1 if bits < 8 else 1 - (rx & 1)
            if delay:
                await Timer(delay, unit="ns")
            d.uio_in.value = (255 ^ (1 << miso)) | (b << miso)
        prev = pins
    else:
        raise AssertionError("frame did not end")
    assert bits == 8 and value == tx and len(edges) == 16, (bits, value, tx, edges)
    assert all(b - a == 24 // mhz for a, b in zip(edges, edges[1:])), edges


@cocotb.test()
async def speed(d):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    for mhz in (6, 12):
        await reset(d)
        bank = int(mhz == 12)
        for cmd in setup(mhz):
            await frame(d, cmd)
        pairs = [
            (0x53, 0xA6),
            (0x00, 0xFF),
            (0xFF, 0),
            (0xAA, 0x55),
            (0x55, 0xAA),
            (0x81, 0x81),
            (0x7E, 0x7E),
            (0xF1, 0x0D),
        ]
        for n, (tx, rx) in enumerate(pairs):
            put, go = start(mhz, tx)
            await frame(d, put)
            peer = cocotb.start_soon(peripheral(d, mhz, tx, rx, [0, 5, 15][n % 3]))
            await frame(d, go)
            await peer
            got = await frame(d, word(7, bank=bank))
            assert got == 0x8000 | rx, (mhz, n, hex(got), hex(rx))
            assert int(d.uo_out.value) & 14 == (6 if bank else 2)
        d._log.info(
            "PASS nominal %d MHz, mode 0, %d TX/RX pairs, 16 edges each, %d system clocks per half period",
            mhz,
            len(pairs),
            24 // mhz,
        )
