"""Validate every assembly example and exercise corruption and size limits."""

import os
import re
import struct
import subprocess
import sys
import unittest
from binascii import crc_hqx
from hashlib import sha256

import pytest

from firmware.assembler import EXAMPLES, compile_program
from firmware.boot_image import pack, unpack

EXAMPLE_FILES = sorted(EXAMPLES.glob("*.duet"))

# Reference flash images, including the bringup and relay images used on hardware.
REFERENCE = {
    "bringup": "2f705cc7f1554d78ed7bea8cf18a70a4443b3221b0bdcaaa22bc5eba1ed14ed5",
    "onewire": "829ad88b6d4342225327ffa71394fc6051d9273bea59411b3aba568b14942be4",
    "spi": "a9ea7ce63a4dbd934e28dd53d5d77e127e7e031135f5d65a38eb70395cf77d95",
    "target": "7580f84a7b8e207536d0d54af9d4d2e335eaac915f47441d1e940ed7e57fe0a0",
    "relay": "b2cd68040af37107abed4847bc9864695a822d377cea0da4846079afce11636b",
}


def cli(source, *args, seed="0", cwd=None):
    return subprocess.check_output(
        [sys.executable, "-B", str(EXAMPLES.parent / "duet"), "assemble", source, *args],
        env={**os.environ, "PYTHONHASHSEED": seed},
        cwd=cwd,
    )


@pytest.mark.parametrize("source", EXAMPLE_FILES, ids=lambda path: path.stem)
def test_deterministic_assembly(source, tmp_path):
    words = compile_program(source.read_text())
    flash = pack(words)
    outputs = {
        (): "".join(f"{word:08X}\n" for word in words).encode(),
        ("--binary",): struct.pack(f">{len(words)}I", *words),
        ("--flash",): flash,
    }
    for flags, expected in outputs.items():
        assert cli(source, *flags) == expected
        assert cli(source, *flags, seed="42", cwd=tmp_path) == expected
    assert unpack(flash) == words
    assert sha256(flash).hexdigest() == REFERENCE[source.stem]


def test_documented_bringup():
    guide = (EXAMPLES.parent / "docs/info.md").read_text()
    frames = re.findall(r"^\| ([0-9A-F]{8}) \|", guide, re.MULTILINE)
    commands = cli(EXAMPLES / "bringup.duet").decode().splitlines()
    assert frames == [*commands, "60000000"]


class Images(unittest.TestCase):
    def test_boot_images(self):
        self.assertEqual(crc_hqx(b"123456789", 65535), 0x29B1)
        for stem in REFERENCE:
            data = cli(EXAMPLES / f"{stem}.duet", "--flash")
            self.assertEqual(pack(unpack(data)), data)
            for i in range(len(data) * 8):
                corrupt = bytearray(data)
                corrupt[i // 8] ^= 1 << (i % 8)
                with self.assertRaises(ValueError):
                    unpack(corrupt)
            for n in range(len(data)):
                with self.assertRaises(ValueError):
                    unpack(data[:n])
            with self.assertRaises(ValueError):
                unpack(data + b"\xff")

    def test_limits(self):
        page, start = 0x10000000, 0x50000001
        for n in [2, 510]:
            commands = [0] * (n - 2) + [page, start]
            self.assertEqual(unpack(pack(commands)), commands)
        for words in (
            [],
            [start],
            [0] * 509 + [page, start],
            [page, 0],
            [start, page, start],
            [0x60000000, page, start],
            [page, 0x50000003],
            [page | 1 << 16, start],
            [page | 1 << 21, start],
            [0x80000001, 0x48000001, page, start],
            [0x40000001] * 33 + [page, start],
            [0x20000400, page, start],
            [0x80000002, page, start],
            [0x40000100, page, start],
            [page, page, start],
        ):
            with self.assertRaises(ValueError):
                pack(words)
            raw = struct.pack(">HH" + "I" * len(words), 0xD606, len(words), *words)
            with self.assertRaises(ValueError):
                unpack(raw + struct.pack(">H", crc_hqx(raw, 65535)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
