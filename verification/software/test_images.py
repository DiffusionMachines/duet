"""Validate every assembly example and exercise corruption and size limits."""

import struct
import subprocess
import sys
import unittest
from binascii import crc_hqx
from hashlib import sha256

from firmware.assembler import EXAMPLES, compile_program
from firmware.boot_image import pack, unpack

# SHA-256 of the two original images used in the captured hardware boot test.
REFERENCE = {
    "bringup": "2f705cc7f1554d78ed7bea8cf18a70a4443b3221b0bdcaaa22bc5eba1ed14ed5",
    "relay": "b2cd68040af37107abed4847bc9864695a822d377cea0da4846079afce11636b",
}


def cli(*args):
    return subprocess.check_output(
        [sys.executable, "-B", str(EXAMPLES.parent / "duet"), "assemble", *args]
    )


class Images(unittest.TestCase):
    def test_examples(self):
        for source in sorted(EXAMPLES.glob("*.duet")):
            with self.subTest(source=source):
                words = compile_program(source.read_text())
                self.assertEqual(cli(source), "".join(f"{w:08X}\n" for w in words).encode())
                data = cli(source, "--flash")
                self.assertEqual(unpack(data), words)
                self.assertEqual(cli(source, "--binary"), data[4:-2])

    def test_boot_images(self):
        self.assertEqual(crc_hqx(b"123456789", 65535), 0x29B1)
        for stem, digest in REFERENCE.items():
            data = cli(EXAMPLES / f"{stem}.duet", "--flash")
            self.assertEqual(sha256(data).hexdigest(), digest)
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
