"""External-pin test with a small behavioral SPI NOR peer."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ValueChange

from firmware.protocols.flash import Flash
from test import frame, reset

PATTERN = b"DUET" + bytes.fromhex("00 ff 55 aa")
ADDRESS = 0x100


async def check(chip, write=False):
    await chip.install()
    await chip.ready()
    ident = (await chip.frame(b"\x9f\0\0\0"))[1:]
    print("JEDEC ID", ident.hex(" "))
    if ident not in (bytes.fromhex("ef4018"), bytes.fromhex("ef7018")):
        raise IOError("unexpected flash ID")
    if write:
        await chip.program_blank(ADDRESS, PATTERN)
    data = await chip.read(ADDRESS, len(PATTERN))
    print("000100", data.hex(" "), "MATCH" if data == PATTERN else "different from test pattern")
    if write and data != PATTERN:
        raise IOError("verification failed")
    return data


class Peer:
    def __init__(self):
        self.mem = bytearray([255]) * 4096
        self.power_on()
        self.log = []

    def power_on(self):
        self.wel = False
        self.busy = 0

    def response(self, data):
        if not data:
            return 255
        if data[0] == 0x9F and len(data) < 4:
            return bytes.fromhex("00 ef 40 18")[len(data)]
        if data[0] == 5:
            return 2 * int(self.wel) + int(self.busy > 0)
        if data[0] == 3 and len(data) >= 4:
            return self.mem[int.from_bytes(data[1:4], "big") + len(data) - 4]
        return 255

    def finish(self, data):
        self.log.append(bytes(data))
        if self.busy:
            assert data[0] == 5
        if data[0] == 6:
            assert len(data) == 1
            self.wel = True
        elif data[0] == 2:
            assert self.wel and len(data) >= 5
            addr = int.from_bytes(data[1:4], "big")
            assert (addr % 256) + len(data) - 4 <= 256
            for i, b in enumerate(data[4:]):
                self.mem[addr + i] &= b
            self.wel = False
            self.busy = 2
        elif data[0] == 5:
            self.busy = max(0, self.busy - 1)
        else:
            assert data[0] in (3, 0x9F)

    async def serve(self, d):
        # A3 initially pulled high. Ignore changes until outputs enabled.
        old = 8
        while True:
            await ValueChange(d.uio_out)
            if int(d.uio_oe.value) != 11:
                old = 8
                continue
            p = int(d.uio_out.value)
            if old & 8 and not p & 8:
                assert not p & 1
                data = bytearray()
                value = n = 0
                d.uio_in.value = 255
            if not p & 8 and p & 1 and not old & 1:
                value = (value << 1) | ((p >> 1) & 1)
                n += 1
                if n == 8:
                    data.append(value)
                    value = n = 0
            if not p & 8 and not p & 1 and old & 1:
                b = self.response(data)
                d.uio_in.value = 251 | (((b >> (7 - n)) & 1) << 2)
            if p & 8 and not old & 8:
                assert not p & 1 and n == 0 and data
                self.finish(data)
                d.uio_in.value = 255
            old = p


@cocotb.test()
async def program_read(d):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    await reset(d)
    peer = Peer()
    task = cocotb.start_soon(peer.serve(d))
    chip = Flash(lambda x: frame(d, x))
    payload = PATTERN
    assert await check(chip, write=True) == payload
    assert bytes.fromhex("02 00 01 00") + payload in peer.log
    assert peer.mem[256:264] == payload
    assert not peer.busy and not peer.wel
    await reset(d)
    peer.power_on()
    actual = await check(chip)
    assert actual == payload
    try:
        await chip.program_blank(0x100, payload)
    except ValueError as exc:
        assert "blank" in str(exc)
    else:
        raise AssertionError("overwrite guard")
    assert sum(x[0] == 2 for x in peer.log) == 1
    d._log.info("Frames on A0-A3: %s", " | ".join(x.hex() for x in peer.log))
    d._log.info("Read after simulated restart: %s", actual.hex(" "))
    task.cancel()
