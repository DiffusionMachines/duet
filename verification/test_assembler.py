"""Timing expressions, legacy encodings and the public CLI."""
import subprocess
import sys
import unittest
from pathlib import Path

root = Path(__file__).resolve().parents[1]
nine = root/'firmware/asm'
sys.path.insert(0, str(nine))
from nine import compile_page, uart_relay
from boot_image import unpack


def cli(*args):
    return subprocess.run([sys.executable, '-B', str(root/'duet'), 'assemble', *args],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class Assembler(unittest.TestCase):
    def test_reference_relay(self):
        self.assertEqual(cli().stdout, (root/'examples/relay.hex').read_bytes())
        self.assertEqual(cli('--flash').stdout, (root/'examples/relay.bin').read_bytes())
        self.assertEqual(uart_relay(), unpack((root/'examples/relay.bin').read_bytes()))

    def test_durations(self):
        words = compile_page('WAIT 0x18\nWAIT 24 ticks\nWAIT 1000ns\nWAIT 1 us\n'
                             'WAIT 1µs\nWAIT 0.001ms\nWAIT 1us - 1', exact=True)
        self.assertEqual(words, [0xb018]*6 + [0xb017])
        self.assertEqual(compile_page('.clock 12.5 MHz\nWAIT 160ns'), [0xb001])

    def test_clock_and_baud(self):
        src = '.clock 48MHz\n.baud 1000000\nWAIT BIT - 2\nWAIT BIT/2-1'
        self.assertEqual(compile_page(src), [0xb016, 0xb00b])
        self.assertEqual(compile_page(src, baud=500000), [0xb02e, 0xb017])
        self.assertEqual(compile_page(src, clock='24000kHz'), [0xb00a, 0xb005])
        self.assertEqual(compile_page(src, clock=24000000, baud=500000), [0xb016, 0xb00b])

    def test_old_waits(self):
        code = compile_page('WAIT P0 HIGH\nWAIT P1 LOW\nWAIT TX_DATA\nWAIT RX_SPACE\n'
                            'WAIT P2 RISE\nWAIT P3 FALL\nWAIT P1 LOW_BOUNDED\nWAIT P0 HIGH_BOUNDED')
        self.assertEqual(code, [0xd004, 0xd001, 0xd008, 0xd00c, 0xa00d, 0xa00e, 0xa002, 0xa001])

    def test_rounding(self):
        notes = []
        self.assertEqual(compile_page('WAIT BIT-2\nWAIT BIT-4\nWAIT 125ns',
                                      baud=115200, report=notes.append),
                         [0xb0ce, 0xb0cc, 0xb003])
        self.assertEqual(len(notes), 1)
        self.assertIn('115384.615 baud', notes[0])
        self.assertEqual(compile_page('.clock 10MHz\nWAIT 500ns',report=notes.append), [0xb003])
        self.assertIn('2.5 to 3 ticks', notes[-1])
        with self.assertRaisesRegex(ValueError, 'rounds'):
            compile_page('WAIT 100ns', exact=True)

    def test_split_and_relocate(self):
        code = compile_page('JMP done\nWAIT 480us\ndone:\nEND')
        self.assertEqual(code, [0xc004, 0xbfff, 0xbfff, 0xbd02, 0])
        self.assertEqual(compile_page('WAIT 262080'), [0xbfff]*64)
        for src in ['WAIT 262080\nEND', 'WAIT 262081']:
            with self.assertRaises(ValueError):
                compile_page(src)
        words = compile_page('WAIT BIT-2', baud=1200)
        self.assertEqual(len(words), 5)
        self.assertEqual(sum(w & 4095 for w in words), 19998)

    def test_invalid_timing(self):
        for src in ['WAIT BIT', '.clock 0', '.baud -1', '.clock 4GHz\nEND',
                    'WAIT 0', 'WAIT 1ns', '.baud 6000000\nWAIT BIT-4',
                    'WAIT 1us-25', 'WAIT BIT/0', 'WAIT 1s', 'WAIT 1us + 2',
                    'WAIT 1\n.clock 8MHz', '.baud 1200\n.baud 9600\nEND']:
            with self.subTest(source=src), self.assertRaisesRegex(ValueError, 'Line'):
                compile_page(src)

    def test_cli_overrides_and_errors(self):
        args = [str(nine/'tx.duet'), '--clock', '48MHz', '--baud', '115200', '--bank', 'B']
        res = cli(*args)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(b'115384.615 baud', res.stderr)
        raw = [int(w,16) for w in res.stdout.splitlines()]
        self.assertEqual((raw[0],raw[-1]), (0x08000000,0x50000002))
        self.assertEqual(unpack(cli(*args,'--flash').stdout), raw)
        for extra in [['--exact'], ['--baud','0'], ['--clock','0']]:
            bad = cli(*args, *extra)
            self.assertNotEqual(bad.returncode, 0)
            self.assertEqual(bad.stdout, b'')
            self.assertNotIn(b'Traceback', bad.stderr)

if __name__ == '__main__':
    unittest.main(verbosity=2)
