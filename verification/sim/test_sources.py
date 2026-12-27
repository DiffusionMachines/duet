"""Same command stream, same post-START behavior on all eight firmware demos."""

import cocotb
from demos import boot
from test_boot import FITTED, FORCE, begin, read_flash, restart

from firmware.boot_image import pack
from test import cmd, cycles, frame


async def observe(d, words, use_flash, target):
    await restart(d, FITTED if use_flash else FITTED | FORCE)
    if use_flash:
        await read_flash(d, pack(words))
    else:
        await cycles(d, 12)
        for w in words:
            await frame(d, w)
        # Host CS high for 6 cycles, including 2 synchronizers and 1 commit.
        # The NOR peer checks the pins 16 clocks after START.
        await cycles(d, 13)
    waveform = []
    for t in range(1200):
        if target:
            if 40 <= t < 440:
                bit = (t - 40) // 50
                d.uio_in.value = ((0x35 >> (7 - bit)) & 1) * 2 + int((t - 40) % 50 >= 25)
            else:
                d.uio_in.value = 0 if 440 <= t < 470 else 8
        await cycles(d, 1)
        waveform.append((int(d.uio_oe.value), int(d.uio_out.value), int(d.uo_out.value)))
    assert all((pins & 0x88) == 0x80 for _, _, pins in waveform)
    return waveform, [await cmd(d, op, 0, b) for op, b in [(6, 0), (6, 1), (7, 0), (7, 1)]]


@cocotb.test()
async def same_program_on_both_ports(d):
    begin(d)
    for name in ["spi0", "spi1", "spi2", "spi3", "target", "i2c", "onewire", "relay"]:
        words = boot(name)
        host = await observe(d, words, False, name == "target")
        flash = await observe(d, words, True, name == "target")
        for i, (x, y) in enumerate(zip(host[0], flash[0])):
            assert x == y, (name, i, x, y)
        assert host[1] == flash[1], name
        if name.startswith("spi"):
            assert host[1][2] == 0x80FF
        if name == "target":
            assert host[1][2] == 0x8035
        d._log.info("PASS %s, 1200 cycles plus status and queue reads", name)
