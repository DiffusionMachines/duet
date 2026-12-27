"""Timing expressions, legacy encodings and the public CLI."""

import subprocess
import sys
import unittest
from pathlib import Path

from firmware.assembler import compile_page, compile_program, example
from firmware.boot_image import unpack

root = Path(__file__).resolve().parents[2]


def cli(*args):
    return subprocess.run(
        [sys.executable, "-B", str(root / "duet"), "assemble", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


class Assembler(unittest.TestCase):
    def test_reference_relay(self):
        self.assertEqual(cli().stdout, cli(root / "examples/relay.duet").stdout)
        self.assertEqual(unpack(cli("--flash").stdout), example("relay"))

    def test_loader(self):
        self.assertEqual(
            compile_program("SET P0 HIGH\nEND 0x2A"),
            [0x00000000, 0x10001011, 0x1020002A, 0x50000001],
        )
        self.assertEqual(
            compile_program(".mode 1\n.tx 0x53\nPULL\nEND", bank=1),
            [0x08000000, 0x28000001, 0x18005000, 0x18200000, 0x48000053, 0x50000002],
        )
        self.assertEqual(compile_program(".bank B\nEND"), [0x08000000, 0x18000000, 0x50000002])
        for src in [
            "",
            ".relay\nEND",
            ".bank A\nEND\n.bank A\nEND",
            ".bank A\n.bank B\nEND",
            ".bank C\nEND",
            ".tx 256\nEND",
            ".mode 1024\nEND",
            "END\n.tx 3",
            ".relay\n.bank A\nEND\n.bank B\n.tx 1\nEND",
            ".tx 0\n" * 33 + "END",
        ]:
            with self.subTest(source=src), self.assertRaises(ValueError):
                compile_program(src)
        with self.assertRaises(ValueError):
            compile_program(".bank A\nEND", bank=1)

    def test_durations(self):
        words = compile_page(
            "WAIT 0x18\nWAIT 24 ticks\nWAIT 1000ns\nWAIT 1 us\n"
            "WAIT 1µs\nWAIT 0.001ms\nWAIT 1us - 1",
            exact=True,
        )
        self.assertEqual(words, [0xB018] * 6 + [0xB017])
        self.assertEqual(compile_page(".clock 12.5 MHz\nWAIT 160ns"), [0xB001])

    def test_clock_and_baud(self):
        src = ".clock 48MHz\n.baud 1000000\nWAIT BIT - 2\nWAIT BIT/2-1"
        self.assertEqual(compile_page(src), [0xB016, 0xB00B])
        self.assertEqual(compile_page(src, baud=500000), [0xB02E, 0xB017])
        self.assertEqual(compile_page(src, clock="24000kHz"), [0xB00A, 0xB005])
        self.assertEqual(compile_page(src, clock=24000000, baud=500000), [0xB016, 0xB00B])

    def test_old_waits(self):
        code = compile_page(
            "WAIT P0 HIGH\nWAIT P1 LOW\nWAIT TX_DATA\nWAIT RX_SPACE\n"
            "WAIT P2 RISE\nWAIT P3 FALL\nWAIT P1 LOW_BOUNDED\nWAIT P0 HIGH_BOUNDED"
        )
        self.assertEqual(code, [0xD004, 0xD001, 0xD008, 0xD00C, 0xA00D, 0xA00E, 0xA002, 0xA001])

    def test_rounding(self):
        notes = []
        self.assertEqual(
            compile_page("WAIT BIT-2\nWAIT BIT-4\nWAIT 125ns", baud=115200, report=notes.append),
            [0xB0CE, 0xB0CC, 0xB003],
        )
        self.assertEqual(len(notes), 1)
        self.assertIn("115384.615 baud", notes[0])
        self.assertEqual(compile_page(".clock 10MHz\nWAIT 500ns", report=notes.append), [0xB003])
        self.assertIn("2.5 to 3 ticks", notes[-1])
        with self.assertRaisesRegex(ValueError, "rounds"):
            compile_page("WAIT 100ns", exact=True)

    def test_split_and_relocate(self):
        code = compile_page("JMP done\nWAIT 480us\ndone:\nEND")
        self.assertEqual(code, [0xC004, 0xBFFF, 0xBFFF, 0xBD02, 0])
        self.assertEqual(compile_page("WAIT 262080"), [0xBFFF] * 64)
        for src in ["WAIT 262080\nEND", "WAIT 262081"]:
            with self.assertRaises(ValueError):
                compile_page(src)
        words = compile_page("WAIT BIT-2", baud=1200)
        self.assertEqual(len(words), 5)
        self.assertEqual(sum(w & 4095 for w in words), 19998)

    def test_invalid_timing(self):
        for src in [
            "WAIT BIT",
            ".clock 0",
            ".baud -1",
            ".clock 4GHz\nEND",
            "WAIT 0",
            "WAIT 1ns",
            ".baud 6000000\nWAIT BIT-4",
            "WAIT 1us-25",
            "WAIT BIT/0",
            "WAIT 1s",
            "WAIT 1us + 2",
            "WAIT 1\n.clock 8MHz",
            ".baud 1200\n.baud 9600\nEND",
        ]:
            with self.subTest(source=src), self.assertRaisesRegex(ValueError, "Line"):
                compile_page(src)

    def test_cli_overrides_and_errors(self):
        args = [
            str(root / "examples/bringup.duet"),
            "--clock",
            "48MHz",
            "--baud",
            "115200",
            "--bank",
            "B",
        ]
        res = cli(*args)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(b"115384.615 baud", cli("--baud", "115200").stderr)
        raw = [int(w, 16) for w in res.stdout.splitlines()]
        self.assertEqual((raw[0], raw[-1]), (0x08000000, 0x50000002))
        self.assertEqual(unpack(cli(*args, "--flash").stdout), raw)
        self.assertNotEqual(cli("--baud", "115200", "--exact").returncode, 0)
        for extra in [["--baud", "0"], ["--clock", "0"]]:
            bad = cli(*args, *extra)
            self.assertNotEqual(bad.returncode, 0)
            self.assertEqual(bad.stdout, b"")
            self.assertNotIn(b"Traceback", bad.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
