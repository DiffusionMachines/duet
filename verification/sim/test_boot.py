"""Pin-only boot tests. Both ports have separate clocks. No DUT state is inspected."""

import struct
from binascii import crc_hqx

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import with_timeout
from test_uart import check, send

from firmware.assembler import example
from firmware.boot_image import pack, unpack
from test import cmd, cycles, frame, image, word

BASIC = pack(example("bringup"))
RELAY = pack(example("relay"))
CS, CLK, MOSI, FAULT = 128, 64, 32, 8
IDLE, FITTED, FORCE = 4, 16, 64


def begin(d):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())


async def restart(d, straps=FITTED, use_enable=False):
    d.ui_in.value = IDLE | straps
    d.uio_in.value = 255
    d.rst_n.value = int(use_enable)
    d.ena.value = int(not use_enable)
    await cycles(d, 8)
    assert int(d.uio_oe.value) == 0
    if straps & FITTED:
        assert int(d.uo_out.value) & CS
    d.ena.value = d.rst_n.value = 1


async def read_flash(d, data, *, bad=False, collide=False, interrupt=None):
    # Observe CS and all clock edges. Drive SO on falling edges like a mode-0 NOR.
    await cycles(d, 24)
    assert int(d.uo_out.value) & (CS | CLK) == 0
    tx = 0
    raw = bytes(4) + data
    for pos in range(len(raw) * 8):
        if pos == interrupt:
            return
        bit = (raw[pos // 8] >> (7 - pos % 8)) & 1
        # In collision mode hold CS low through handoff, with activity during boot.
        host = (pos & 1) if collide else IDLE
        d.ui_in.value = FITTED | bit << 5 | host
        await cycles(d, 24)
        pins = int(d.uo_out.value)
        if pins & CS:
            assert bad
            break
        assert pins & CLK and int(d.uio_oe.value) == 0
        if pos < 32:
            tx = (tx << 1) | int(bool(pins & MOSI))
        await cycles(d, 24)
        assert int(d.uo_out.value) & (CLK | CS) == 0
        assert int(d.uio_oe.value) == 0
    assert tx == 0x03000000, hex(tx)
    await cycles(d, 24)
    assert int(d.uo_out.value) & CS
    await cycles(d, 16)
    assert bool(int(d.uo_out.value) & FAULT) == bad
    if bad:
        assert int(d.uio_oe.value) == 0
    if not collide:
        d.ui_in.value = FITTED | IDLE


def malformed(words):
    # Intentionally bypass software validation. Recompute CRC to exercise the RTL parser.
    body = struct.pack(f">HH{len(words)}I", 0xD606, len(words), *words)
    return body + struct.pack(">H", crc_hqx(body, 0xFFFF))


async def load_host(d):
    for w in unpack(BASIC):
        await frame(d, w)
    await cycles(d, 12)
    assert await cmd(d, 6) == 0x522A and int(d.uio_oe.value) == 1


@cocotb.test()
async def host_and_bypass(d):
    begin(d)
    for straps in (0, FITTED | FORCE):
        await restart(d, straps)
        # Changing strap levels after reset has no effect.
        d.ui_in.value = IDLE | FITTED
        await cycles(d, 90)
        assert int(d.uo_out.value) & CS
        await load_host(d)
        await cmd(d, 8, 1)  # B TX space is masked in relay mode
        assert bool(int(d.uo_out.value) & CS) == bool(straps & FITTED)
        assert not (await cmd(d, 6, 0, 1) & 0x1000)


@cocotb.test()
async def boot_and_host_takeover(d):
    begin(d)
    await restart(d)
    await read_flash(d, BASIC, collide=True)
    assert int(d.uio_oe.value) == 1 and int(d.uio_out.value) == 1
    # A whole CLEAR frame with CS asserted before release must be discarded.
    await cmd(d, 0)
    assert await cmd(d, 6) == 0x522A
    await cmd(d, 0)
    assert await cmd(d, 6) == 0x1200 and int(d.uio_oe.value) == 0
    await load_host(d)
    await restart(d, use_enable=True)
    await read_flash(d, BASIC)
    assert await cmd(d, 6) == 0x522A


@cocotb.test()
async def bad_images_and_recovery(d):
    begin(d)
    ok = unpack(BASIC)
    page = ok[1]
    start = ok[-1]
    cases = {
        "absent": b"\xff" * 4,
        "stuck-low": bytes(4),
        "short": bytes.fromhex("d6060001"),
        "long": bytes.fromhex("d60601ff"),
        "crc": BASIC[:-1] + bytes([BASIC[-1] ^ 1]),
        "premature start": malformed([page, start, start]),
        "missing start": malformed([page, word(0)]),
        "reserved bits": malformed([page | 65536, start]),
        "read command": malformed([word(7), page, start]),
        "empty page B": malformed([page, word(5, 3)]),
        "skipped address": malformed([ok[2], start]),
        "invalid relay": malformed([word(8, 2), page, start]),
        "relay owned TX": malformed([word(8, 1), word(4, 42, 1), page, start]),
        "full FIFO": malformed([word(4, 1)] * 33 + [page, start]),
        "truncated payload": BASIC[:10] + b"\xff" * 12,
    }
    for name, data in cases.items():
        d._log.info("Reject %s", name)
        await restart(d)
        await read_flash(d, data, bad=True)
        for bank in (0, 1):
            assert await cmd(d, 6, 0, bank) == 0x1200, name
        assert await cmd(d, 8) == 0
        assert int(d.uo_out.value) & FAULT
        await load_host(d)
        assert not int(d.uo_out.value) & FAULT


@cocotb.test()
async def interrupted_boot(d):
    begin(d)
    for bit in (4, 50, 145, 207):
        await restart(d)
        await read_flash(d, BASIC, interrupt=bit)
        d.ui_in.value = IDLE | FITTED | 8
        await cycles(d, 8)
        assert int(d.uo_out.value) & CS and int(d.uio_oe.value) == 0
        d.ui_in.value = IDLE | FITTED
        await cycles(d, 8)
        await load_host(d)
    await restart(d)
    await read_flash(d, BASIC, interrupt=160)
    await restart(d)
    await read_flash(d, BASIC)
    assert await cmd(d, 6) == 0x522A


@cocotb.test()
async def boot_both_banks(d):
    begin(d)
    await restart(d)
    stream = [
        word(2, 1),
        word(3, 100),
        *image([0x0011]),
        *image([0x0022], page=1),
        *image([0x0033], 1),
        *image([0x0044], 1, 1),
        word(4, 0x81, 1),
        word(5, 0x303),
    ]
    await read_flash(d, pack(stream))
    assert await cmd(d, 6) == 0x5322 and await cmd(d, 6, 0, 1) == 0x5744
    await cmd(d, 5, 3)
    assert await cmd(d, 6) == 0x5211 and await cmd(d, 6, 0, 1) == 0x5633


@cocotb.test()
async def flash_uart_relay(d):
    begin(d)
    await restart(d)
    await read_flash(d, RELAY)
    payload = bytes.fromhex("00 55 a5 ff 13 80")
    rx = cocotb.start_soon(check(d, 1000000, payload, 24))
    await send(d, 1000000, payload)
    await with_timeout(rx, 50, "us")
    assert await cmd(d, 8) == 0x40  # relay state occupies bit 6
    assert int(d.uo_out.value) & CS
