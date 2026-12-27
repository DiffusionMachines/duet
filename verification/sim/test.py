"""External-pin tests. The same transactions run on RTL and the routed netlist."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, with_timeout

from firmware.assembler import EXAMPLES, compile_page, split_source
from firmware.commands import image, word
from firmware.isa import assemble
from firmware.protocols.spi import controller as spi_page


def spi_target():
    pages, *_ = split_source((EXAMPLES / "target.duet").read_text())
    return compile_page(pages[0])


async def cycles(d, n):
    await ClockCycles(d.clk, n, rising=False)


async def frame(d, x, n=32):
    d.ui_in.value = 0
    await cycles(d, 5)
    ans = 0
    for i in range(31, 31 - n, -1):
        v = ((x >> i) & 1) << 1
        d.ui_in.value = v
        await cycles(d, 3)
        d.ui_in.value = v | 1
        await cycles(d, 5)
        ans = (ans << 1) | int(d.uo_out.value[0])
        d.ui_in.value = v
        await cycles(d, 4)
    d.ui_in.value = 4
    await cycles(d, 6)
    return ans & 65535


async def cmd(d, *args):
    return await frame(d, word(*args))


async def load(d, code, b=0, page=0):
    for x in image(code, b, page):
        await frame(d, x)


async def reset(d):
    d.ui_in.value = 4
    d.uio_in.value = 255
    d.rst_n.value = 0
    d.ena.value = 1
    await cycles(d, 8)
    assert int(d.uio_oe.value) == 0
    d.rst_n.value = 1
    await cycles(d, 6)


async def check_spi(d, mode):
    await cmd(d, 0)
    await load(d, spi_page(mode))
    await cmd(d, 4, 0x53)
    cpha = mode & 1
    idle = mode >> 1

    async def device():
        edges = []
        val = 0
        prev = idle
        sampled = 0
        d.uio_in.value = 0xFF
        for t in range(900):
            await FallingEdge(d.clk)
            oe = int(d.uio_oe.value)
            pins = int(d.uio_out.value)
            if not oe:
                continue
            assert oe == 11
            if pins & 8:
                if edges:
                    break
                continue
            sck = pins & 1
            if prev != sck:
                edges.append(t)
                if (sck != idle) != bool(cpha):
                    val = (val << 1) | ((pins >> 1) & 1)
                    sampled += 1
                elif sampled < 8:
                    d.uio_in.value = (0xA6 >> (7 - sampled) & 1) << 2
            prev = sck
        assert len(edges) == 16 and val == 0x53, (mode, edges, val)
        assert all(b - a == 24 for a, b in zip(edges, edges[1:]))

    m = cocotb.start_soon(device())
    await cmd(d, 5, 1)
    await m
    assert await cmd(d, 7) == 0x80A6
    assert (await cmd(d, 6)) & 0xE0FF == 0x4000
    assert await cmd(d, 7) == 0
    d._log.info("SPI mode %d: 16 edges, exact half periods, simultaneous TX/RX", mode)


async def check_i2c(d):
    from firmware.host import Controller

    host = Controller(lambda x: frame(d, x))
    await host.i2c()
    for read, nack in [(True, False), (False, False), (True, True)]:

        async def peer():
            d.uio_in.value = 255
            prev = 3
            fall = -100
            n = 0
            held = 0
            low = False
            samples = []
            changes = []
            tf = []
            tr = []
            for t in range(6000):
                await FallingEdge(d.clk)
                oe = int(d.uio_oe.value)
                assert oe & ~3 == 0 and int(d.uio_out.value) == 0
                if oe & 1 and prev & 1:
                    fall = t
                    tf.append(t)
                    n += 1
                if t - fall == 18:
                    low = (n == 9 or (n == 18 and not read)) and not nack
                    if read and 10 <= n <= 17 and not nack:
                        low = not bool(0xB3 & (128 >> (n - 10)))
                stretch = n == 4 and not oe & 1 and held < 60
                held += int(stretch)
                wire = 3 & ~(oe | int(stretch) | (int(low) << 1))
                if wire & prev & 1 and (wire ^ prev) & 2:
                    changes.append(wire)
                if wire & 1 and not prev & 1:
                    samples.append(wire >> 1)
                    tr.append(t)
                d.uio_in.value = wire | 252
                prev = wire
                if len(changes) == 2:
                    break
            expected = list(map(int, f"{0x54 + read:08b}")) + [int(nack)]
            if not nack:
                expected += list(map(int, "10110011" if read else "01101101")) + [int(read)]
            assert samples == expected + [0] and changes == [1, 3], (samples, changes, expected)
            assert held == 60 and tr[3] - tf[3] == 128
            assert all(y - x >= 52 for x, y in zip(tr, tf[1:]))

        p = cocotb.start_soon(peer())
        try:
            if read:
                assert await host.recv_from_addr(0x2A) == 0xB3
            else:
                await host.send_to_addr(0x2A, 0x6D)
        except IOError as exc:
            assert nack and "status" in str(exc), exc
        else:
            assert not nack
        await p
        assert (await cmd(d, 6)) & 0xE0FF == 0x4000 + int(nack)
    d._log.info("I2C: two resident pages, read, write, NACK, stretch, START/STOP and open drain")


async def target(d):
    await cmd(d, 0)
    d.uio_in.value = 8
    await cmd(d, 2, 0x3C0)
    await load(d, spi_target())
    await cmd(d, 4, 0x9B)
    await cmd(d, 5, 1)
    assert int(d.uio_oe.value) == 0
    d.uio_in.value = 0
    await cycles(d, 30)
    got = 0
    for i in range(8):
        data = (0x6E >> (7 - i) & 1) << 1
        d.uio_in.value = data
        await cycles(d, 12)
        assert int(d.uio_oe.value) == 4
        got = got * 2 + int(d.uio_out.value[2])
        d.uio_in.value = data | 1
        await cycles(d, 4)
        d.uio_in.value = (data ^ 2) | 1
        await cycles(d, 20 + i * 2)
        d.uio_in.value = data
        await cycles(d, 12)
    await cycles(d, 20)
    d.uio_in.value = 255
    assert got == 0x9B and await cmd(d, 7) == 0x806E
    d._log.info("External SPI clock: sampled edge snapshots, 0x6e in / 0x9b out")


@cocotb.test()
async def spi_controller(d):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    await reset(d)
    for mode in range(4):
        await check_spi(d, mode)


@cocotb.test()
async def i2c_controller(d):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    await reset(d)
    await check_i2c(d)


@cocotb.test()
async def target_and_abort(d):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    await reset(d)
    await target(d)
    d.ui_in.value = 12
    await cycles(d, 5)
    assert int(d.uio_oe.value) == 0
    await reset(d)
    await frame(d, word(1, 0x1101), 20)
    await cmd(d, 5, 1)
    assert (await cmd(d, 6)) & 0x20FF == 0x20E2
    await cmd(d, 0)
    await load(d, assemble([("SET", 3, 3), ("WAIT", 0, 0), ("END", 0)]))
    await cmd(d, 3, 12)
    await cmd(d, 5, 1)
    await cycles(d, 60)
    assert int(d.uio_oe.value) == 0 and (await cmd(d, 6)) & 0x20FF == 0x20E8
    d._log.info("Abort, reset, truncated host command, timeout and output release OK")


@cocotb.test()
async def onewire_slots(d):
    """Model a pulled-up bus with a target that sends presence and a byte."""
    from demos import boot

    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    await reset(d)
    sequence = boot("onewire")
    for frame_word in sequence[:-1]:
        await frame(d, frame_word)

    async def bus():
        n = -1
        previous = 0
        starts = []
        widths = []
        for t in range(110000):
            await FallingEdge(d.clk)
            oe = int(d.uio_oe.value)
            assert oe in (0, 1) and int(d.uio_out.value) == 0
            if oe and not previous:
                n += 1
                starts.append(t)
            if not oe and previous:
                widths.append(t - starts[-1])
            elapsed = t - starts[-1] if starts else 0
            peer = (n == 0 and 510 * 48 <= elapsed < 630 * 48) or (
                9 <= n <= 16 and 6 * 48 <= elapsed < 45 * 48 and not (0xA7 >> (n - 9) & 1)
            )
            d.uio_in.value = 254 if oe or peer else 255
            previous = oe
            if n == 16 and elapsed >= 70 * 48:
                break
        assert (
            len(starts) == 17
            and widths
            == [480 * 48] + [48 * (6 if 0x33 >> i & 1 else 60) for i in range(8)] + [6 * 48] * 8
        ), widths
        assert all(
            y - x == 70 * 48 for i, (x, y) in enumerate(zip(starts, starts[1:])) if i not in (0, 8)
        )

    peer = cocotb.start_soon(bus())
    await frame(d, sequence[-1])
    await peer
    assert await cmd(d, 7) == 0x80A7
    assert (await cmd(d, 6)) & 0xE0FF == 0x4000
    d._log.info("1-Wire presence, reset, drive widths, 0x33 out and 0xa7 in OK")


@cocotb.test()
async def guard_and_host(d):
    from firmware.host import Controller

    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    await reset(d)
    # Exchange data using the asynchronous driver with the pins reversed
    # and the engine moved to bank B. Loop MOSI back to MISO.
    host = Controller(lambda x: frame(d, x), bank=1)
    await host.spi(sck=3, mosi=2, miso=1, cs=0, mode=3)

    async def loopback():
        while True:
            await FallingEdge(d.clk)
            if int(d.uio_oe.value):
                assert int(d.uio_oe.value) == 0xD0
                d.uio_in.value = ((int(d.uio_out.value) >> 1) & 0x20) | 0xDF

    loop = cocotb.start_soon(loopback())
    for x in [0x00, 0xFF, 0x39, 0x8B, 0xC2]:
        assert await host.transfer(x) == x
    loop.cancel()
    await reset(d)
    await cmd(d, 2, 0x3C0)
    await load(d, spi_target())
    await cmd(d, 4, 0xEE)
    await cmd(d, 4, 0x55)
    await cmd(d, 5, 1)
    d.uio_in.value = 0
    await cycles(d, 50)
    assert int(d.uio_oe.value) == 4
    d.uio_in.value = 1
    await cycles(d, 20)
    d.uio_in.value = 8
    await cycles(d, 6)
    assert int(d.uio_oe.value) == 0
    assert await cmd(d, 7) == 0
    assert (await cmd(d, 6)) & 0xE400 == 0x8400
    # Deliberately stall the consumer long enough to fill the edge latch.
    await cmd(d, 0)
    await cmd(d, 2, 0x40)
    d.uio_in.value = 0
    await load(d, assemble([("SET", 4, 4), ("DELAY", 100), ("EDGE", 0, 1), ("END", 0)]))
    await cmd(d, 5, 1)
    await cycles(d, 12)
    d.uio_in.value = 1
    await cycles(d, 6)
    d.uio_in.value = 0
    await cycles(d, 8)
    assert int(d.uio_oe.value) == 0
    assert (await cmd(d, 6)) & 0xE0FF == 0x60E9
    d._log.info("Remapped bank B loopback, partial target deselect and overrun OK")


@cocotb.test()
async def bringup_and_relay(d):
    import re
    from pathlib import Path

    from demos import boot

    # Replay the actual words printed in the quick-start guide.
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    await reset(d)
    docs = (Path(__file__).resolve().parents[2] / "docs/info.md").read_text()
    words = re.findall(r"^\| ([A-Fa-f0-9]{8}) \|", docs, re.M)
    assert len(words) == 5
    for x in words:
        result = await frame(d, int(x, 16))
    assert result == 0x522A and int(d.uio_out.value) == 1 and int(d.uio_oe.value) == 1
    for x in boot("relay"):
        await frame(d, x)
    await cycles(d, 12)
    assert int(d.uio_oe.value) == 16 and int(d.uio_out.value) == 16
    assert int(d.uo_out.value) & 0x90 == 0

    async def echo():
        for value in [0, 255, 0x43, 0x5A, 0xB2, 0xD3]:
            for bit in [0] + [(value >> i) & 1 for i in range(8)] + [1]:
                d.uio_in.value = 254 | bit
                await cycles(d, 48)
            while int(d.uio_out.value[4]):
                await FallingEdge(d.clk)
            await cycles(d, 24)
            for bit in [0] + [(value >> i) & 1 for i in range(8)] + [1]:
                assert int(d.uio_out.value[4]) == bit
                await cycles(d, 48)

    await with_timeout(echo(), 300, "us")
    d.ena.value = 0
    await cycles(d, 4)
    assert int(d.uio_oe.value) == 0
    d.ena.value = 1
    await cycles(d, 6)
    assert (await cmd(d, 6)) == 0x1200
    d._log.info("Quick-start words, autonomous UART relay and enable reset OK")
