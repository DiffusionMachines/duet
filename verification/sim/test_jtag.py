"""External JTAG peer for Duet. Uses only pins and host SPI commands."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, with_timeout

from firmware.protocols.jtag import jtag_pages
from test import cmd, load, reset

# Indexed by sampled TMS, independent of the controller's firmware sequences.
NEXT = {
    "reset": ("idle", "reset"),
    "idle": ("idle", "selectDR"),
    "selectDR": ("captureDR", "selectIR"),
    "selectIR": ("captureIR", "reset"),
}
for suffix in ("IR", "DR"):
    for name, lo, hi in [
        ("capture", "shift", "exit1"),
        ("shift", "shift", "exit1"),
        ("exit1", "pause", "update"),
        ("pause", "pause", "exit2"),
        ("exit2", "shift", "update"),
    ]:
        NEXT[name + suffix] = (lo + suffix, hi + suffix)
    NEXT["update" + suffix] = ("idle", "selectDR")


class Tap:
    IDCODE = 0x53A16295  # synthetic identifier for this simulated device
    READ_ID = 0x2
    BYPASS = 0xF

    def __init__(self):
        self.state = "pauseIR"
        self.ir = self.BYPASS
        self.sr = 0
        self.tdo = 1

    def rise(self, tms, tdi):
        old = self.state
        if old == "captureIR":
            self.sr, self.n = 0x5, 4
        elif old == "captureDR":
            assert self.ir in (self.READ_ID, self.BYPASS)
            self.sr, self.n = (self.IDCODE, 32) if self.ir == self.READ_ID else (0, 1)
        elif old in ("shiftIR", "shiftDR"):
            self.sdi |= tdi << self.shifts
            self.sdo |= self.tdo << self.shifts
            self.shifts += 1
            self.sr = (self.sr >> 1) | (tdi << (self.n - 1))
        self.state = NEXT[old][tms]

    def fall(self):
        if self.state == "reset":
            self.ir = self.READ_ID
        elif self.state == "updateIR":
            self.ir = self.sr
        self.tdo = self.sr & 1 if self.state in ("shiftDR", "shiftIR") else 1

    async def watch(self, d, page):
        self.sdi = self.sdo = self.shifts = 0
        old = 0
        last = None
        rises = 0
        periods = []
        for tick in range(2000):
            await FallingEdge(d.clk)
            oe = int(d.uio_oe.value)
            if not oe:
                assert not rises
                continue
            assert oe == 0x0B, hex(oe)
            pins = int(d.uio_out.value)
            # TMS and TDI must settle before rising TCK and stay fixed while high.
            if pins & 1:
                assert (pins ^ old) & 10 == 0
            if (pins ^ old) & 1:
                if pins & 1:
                    if last is not None:
                        assert tick - last >= 6
                        periods.append(tick - last + 6)
                    self.rise((pins >> 3) & 1, (pins >> 1) & 1)
                    rises += 1
                    if page == 0 and rises == 5:
                        assert self.state == "reset"
                else:
                    assert tick - last == 6
                    self.fall()
                    d.uio_in.value = 0xFB | (self.tdo << 2)
                last = tick
            old = pins
            if rises and int(d.uo_out.value) & 2:
                break
        else:
            raise AssertionError("JTAG scan did not finish")
        assert self.state == "idle" and pins & 9 == 0
        assert rises == (16, 37)[page] and self.shifts == (4, 32)[page]
        assert min(periods) == 12


async def exchange(d, peer, page, value):
    width = (1, 4)[page]
    for byte in value.to_bytes(width, "little"):
        assert await cmd(d, 4, byte) & 0x1000
    monitor = cocotb.start_soon(peer.watch(d, page))
    await cmd(d, 5, 1 | (page << 8))
    await with_timeout(monitor, 50, "us")
    assert (await cmd(d, 6)) & 0xE1FF == 0x4000 | (page << 8)
    result = 0
    for i in range(width):
        word = await cmd(d, 7)
        assert word & 0x8000
        result |= (word & 0xFF) << (8 * i)
    assert not (await cmd(d, 7)) & 0x8000
    assert peer.sdi == value
    if not page:
        # Four successive LSB-first samples occupy the top nibble.
        assert result & 0xF == 0
        result >>= 4
    assert peer.sdo == result
    return result


@cocotb.test()
async def jtag_id_and_bypass(d):
    cocotb.start_soon(Clock(d.clk, 20834, unit="ps").start())
    await reset(d)
    ir, dr = jtag_pages()
    await load(d, ir)
    await load(d, dr, page=1)
    peer = Tap()
    for instruction, data, expected in [
        (0x2, 0xA5D31246, 0x53A16295),
        (0xF, 0x9D42AE07, 0x3A855C0E),
    ]:
        assert await exchange(d, peer, 0, instruction) == 0x5
        assert peer.ir == instruction
        output = await exchange(d, peer, 1, data)
        assert output == expected
        d._log.info(
            "PASS JTAG IR=%x TDI=%08x TDO=%08x, returned to idle", instruction, data, output
        )
    d._log.info(
        "PASS 2 TAP resets, 106 TCK pulses, 4 MHz peak, IR=%d words DR=%d words", len(ir), len(dr)
    )
