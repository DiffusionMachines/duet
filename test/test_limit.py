"""Longest supported image and all 256 usable instruction slots."""
import cocotb
from test_boot import begin, restart, read_flash
from test import cmd, image, word
from boot_image import pack

@cocotb.test()
async def maximum_image(d):
    begin(d)
    await restart(d)
    words = [word(3, i) for i in range(253)]
    for bank in range(2):
        for page in range(2):
            # Branch to the final instruction of each page.
            result = 0xa0 + 2*bank + page
            words += image([0xc03f]+[0]*62+[result], bank, page)
    words.append(word(5, 0x303))
    assert len(words)==510
    await read_flash(d,pack(words))
    assert await cmd(d,6)==0x53a1 and await cmd(d,6,0,1)==0x53a3
    await cmd(d,5,3)
    assert await cmd(d,6)==0x52a0 and await cmd(d,6,0,1)==0x52a2
