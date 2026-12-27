"""External PS/2 peer for Duet. Only top-level pins are accessed."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import Timer, ValueChange, with_timeout
from cocotb.utils import get_sim_time

from firmware.protocols.ps2 import checked_rx, command_page, ps2_rx, tx_words
from test import cmd, load, reset


def host_low(d):
    low = int(d.uio_oe.value)
    assert low & ~3 == 0 and int(d.uio_out.value) == 0, "open drain violation"
    return low


async def receive(d, value, half_ns, error=None):
    """Keyboard updates data during clock high. The DUT samples after each fall."""
    payload = [int(c) for c in f"{value:08b}"[::-1]]
    parity = int(sum(payload) % 2 == 0) ^ int(error == "parity")
    bits = [int(error == "start"), *payload, parity, int(error != "stop")]
    await cmd(d, 5, 1)
    await Timer(55, unit="us")
    for bit in bits:
        assert host_low(d) == 0
        d.uio_in.value = 0xFD | (bit << 1)
        await Timer(17, unit="us")
        d.uio_in.value = 0xFC | (bit << 1)
        await Timer(half_ns, unit="ns")
        assert host_low(d) == 0
        d.uio_in.value = 0xFD | (bit << 1)
        await Timer(half_ns - 17000, unit="ns")
    d.uio_in.value = 255
    status = await cmd(d, 6)
    assert status & 0xE0FF == 0x4000 + int(error in ("start", "stop")), hex(status)
    fifo = []
    for _ in range(3):
        v = await cmd(d, 7)
        if not (v & 0x8000):
            break
        fifo.append(v & 255)
    else:
        raise AssertionError("unexpected trailing byte")
    # Even a bad stop bit leaves two bytes. Consume and discard them on error.
    assert fifo == ([] if error == "start" else [value, parity << 7]), fifo
    try:
        got = checked_rx(status & 255, fifo)
    except ValueError as exc:
        assert error and str(exc) == ("parity" if error == "parity" else "framing")
    else:
        assert not error and got == value
    d._log.info(
        "PASS PS/2 RX %.3f kHz byte=%02x parity=%d %s",
        500000 / half_ns,
        value,
        parity,
        "accepted" if not error else "rejected " + error,
    )


async def keyboard(d, value, ack):
    """Check open-drain request-to-send, then supply an independent 12.5 kHz clock."""

    async def transition(expect):
        await ValueChange(d.uio_oe)
        await Timer(1, unit="ns")
        assert host_low(d) == expect
        d.uio_in.value = 255 & ~expect
        return get_sim_time("ns")

    start = await transition(1)
    data = await transition(3)
    release = await transition(2)
    assert 110000 <= data - start < 111000 and 8000 <= release - data < 9000
    await Timer(100, unit="us")
    assert host_low(d) == 2
    bits = []
    for i in range(10):
        # The device pulls only the clock low. Host changes data during this low.
        d.uio_in.value = 254 & ~host_low(d)
        await Timer(10, unit="us")
        assert host_low(d) == (0 if bits and bits[-1] else 2)
        await Timer(10, unit="us")
        low = host_low(d)
        assert low in (0, 2)
        d.uio_in.value = 254 & ~low
        await Timer(20, unit="us")
        assert host_low(d) == low
        d.uio_in.value = 255 & ~low
        bits.append(1 - (low >> 1))
        await Timer(40, unit="us")
        assert host_low(d) == low
    assert int("".join(map(str, bits[:8][::-1])), 2) == value, bits
    assert sum(bits[:9]) % 2 == 1 and bits[9] == 1
    # Model a device asserting ACK during the last clock, or omitting it.
    d.uio_in.value = 252 if ack else 254
    await Timer(40, unit="us")
    assert host_low(d) == 0
    d.uio_in.value = 255
    await Timer(40, unit="us")


@cocotb.test()
async def ps2_wire(d):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    await reset(d)
    await cmd(d, 2, 3)
    await load(d, ps2_rx())
    await load(d, command_page(), page=1)
    for value, half in ((0x1C, 50000), (0xF0, 33333), (0xA5, 30000)):
        await receive(d, value, half)
    for error in ("start", "stop", "parity"):
        await receive(d, 0x53, 40000, error)
    for value, ack in ((0xEE, True), (0xF4, False)):
        for x in tx_words(value):
            await cmd(d, 4, x)
        peer = cocotb.start_soon(keyboard(d, value, ack))
        await cmd(d, 5, 0x101)
        await with_timeout(peer, 1500, "us")
        status = await cmd(d, 6)
        assert status & 0xE5FF == (0x4100 if ack else 0x4102), hex(status)
        assert host_low(d) == 0
        d._log.info("PASS PS/2 TX 12.5 kHz byte=%02x link ACK=%d", value, ack)
    # Explicitly rearm RX after command and rejected frames.
    await receive(d, 0xEE, 40000)
    await cmd(d, 3, 3600)  # 150 us bounded wait
    await cmd(d, 5, 1)
    await Timer(170, unit="us")
    assert (await cmd(d, 6)) & 0xE0FF == 0x60E8
    assert host_low(d) == 0
    d._log.info("PASS PS/2 missing clock timeout, pins released")
