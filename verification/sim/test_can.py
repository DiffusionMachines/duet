"""Closed-loop digital CAN transceiver and bus peer for Duet."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, with_timeout

from firmware.protocols.can import encode, listen, pack, parse, tx
from test import cmd, cycles, load, reset


async def receive(d):
    for _ in range(1800):
        if int(d.uo_out.value) & 4:
            break
        await cycles(d, 32)
    assert (await cmd(d, 6, 0, 1)) & 0xE0FF == 0x4000
    assert int(d.uio_oe.value) & 0xF0 == 0
    vals = [await cmd(d, 7, 0, 1) for _ in range(17)]
    assert all(0x8000 <= v <= 0x80FF for v in vals)
    assert not (await cmd(d, 7, 0, 1)) & 0x8000
    return "".join(f"{x & 255:08b}" for x in vals)


async def interact(d, rate, address, data, mode):
    period = 48_000_000 // rate
    wire = encode(address, data)
    rival = encode(address & (address - 1), data) if mode == "loss" else wire
    at = next((j for j, (sent, seen) in enumerate(zip(wire, rival)) if sent != seen), None)
    if mode == "loss":
        assert at is not None and at <= 12 and wire[at] == "1" and rival[at] == "0"
    else:
        assert at is None
    if mode != "busy":
        for x in pack(wire):
            await cmd(d, 4, x)
    if mode == "busy":
        d.uio_in.value = 0xED
    await cmd(d, 5, 1 if mode == "busy" else 3)
    if mode == "busy":
        await cycles(d, period)
        assert int(d.uio_out.value) & 1
        d.uio_in.value = 255
    else:
        seen = []
        start = None
        count = 0
        # The peer samples the actual TXD pad. Feedback reaches RXD after half
        # a core cycle, followed by Duet's two-register input synchronizer.
        while start is None or count - start < (len(rival) + 12) * period:
            await FallingEdge(d.clk)
            count += 1
            assert count < 170 * period
            oe = int(d.uio_oe.value)
            assert oe == 1, hex(oe)
            pin = int(d.uio_out.value) & 1
            if start is None and pin == 0:
                start = count
                assert count >= 10 * period
            if start is None:
                continue
            bit, phase = divmod(count - start, period)
            if at is not None and bit >= at:
                assert pin == 1, (bit, "did not withdraw")
            else:
                assert pin == (int(wire[bit]) if bit < len(wire) else 1), (rate, bit, phase, pin)
            peer = int(rival[bit]) if at is not None and bit < len(rival) else 1
            if bit == len(rival):
                if phase == 0:
                    # Check the observed frame, including de-stuffing and CRC,
                    # before the simulated receiver drives its ACK.
                    assert parse("".join(seen) + "1" * 9) == (
                        address if at is None else address & (address - 1),
                        data,
                        False,
                    )
                peer = int(mode == "noack")
            bus = peer & pin
            d.uio_in.value = 0xEC | pin | (bus << 1) | (bus << 4)
            if phase == period // 2:
                seen.append(str(bus))
        assert "".join(seen) == rival + str(int(mode == "noack")) + "1" * 11
        d.uio_in.value = 255
        captured = await receive(d)
        assert captured == "".join(seen).ljust(136, "1")
        assert parse(captured) == (
            address if at is None else address & (address - 1),
            data,
            mode != "noack",
        )
    result = await cmd(d, 6)
    assert result & 0xE0FF == 0x4000 + {"ok": 0, "noack": 1, "loss": 2, "busy": 3}[mode], hex(
        result
    )
    d._log.info("PASS CAN %d ID=%03x DLC=%d %s status=%04x", rate, address, len(data), mode, result)


async def external(d, rate, wire, error):
    # Only B listens. Send solely from the external peer.
    await cmd(d, 5, 2)
    await cycles(d, 15)
    bits = wire + "0" + "1" * 11
    for b in bits:
        d.uio_in.value = 255 if b == "1" else 0xED
        await cycles(d, 48_000_000 // rate)
    raw = await receive(d)
    assert raw == bits.ljust(136, "1")
    if error:
        try:
            parse(raw)
        except ValueError as e:
            assert str(e) == error, str(e)
        else:
            raise AssertionError("bad CAN frame accepted")
    else:
        assert parse(raw) == (0x401, bytes(8), True)
    d._log.info("PASS passive CAN %d %s", rate, error or "valid independent peer")


@cocotb.test()
async def classical_can(d):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    for rate, address, payload in [
        (1_000_000, 0x321, b"DUET\x00\xff\x55\xaa"),
        (500_000, 0x120, b""),
        (125_000, 0x555, b"\xaa\xbb"),
    ]:
        await reset(d)
        wire = encode(address, payload)
        await load(d, tx(rate, len(pack(wire))))
        await load(d, listen(rate), 1)
        for mode in ["busy", "ok", "noack", "loss"]:
            # Loss leaves unconsumed bytes, so it runs last before the next reset.
            await with_timeout(interact(d, rate, address, payload, mode), 3, "ms")
        if rate == 1_000_000:
            independent = encode(0x401, bytes(8))
            await external(d, rate, independent, None)
            await external(d, rate, independent[:-2] + "01", "crc")
            j = independent.index("000001") + 5
            await external(d, rate, independent[:j] + "0" + independent[j + 1 :], "stuff")
