"""Check the public protocol API against the host command format."""

import unittest

from pydantic import ValidationError

from firmware.assembler import compile_page
from firmware.commands import A, B, START_BOTH, Command, image, word
from firmware.protocols.can import CAN
from firmware.protocols.flash import FlashProgram
from firmware.protocols.i2c import I2C
from firmware.protocols.joybus import Joybus
from firmware.protocols.jtag import JTAG
from firmware.protocols.ps2 import PS2
from firmware.protocols.spi import SPI, FastSPI
from firmware.protocols.swd import SWD
from firmware.protocols.uart import UART


class ProtocolTests(unittest.TestCase):
    def test_setup_only_loads(self):
        profiles = (
            UART(),
            I2C(),
            SPI(),
            FastSPI(mhz=12),
            FlashProgram(),
            JTAG(),
            SWD(),
            PS2(),
            Joybus(),
            CAN(length=8),
        )
        for profile in profiles:
            with self.subTest(protocol=type(profile).__name__):
                commands = profile.setup()
                self.assertEqual(commands[0], word(Command.CLEAR))
                self.assertNotIn(Command.START, [cmd >> 28 for cmd in commands])
                for bank, engine in enumerate(profile.engines()):
                    self.assertIn(word(Command.CLEAR, bank=bank), commands)
                    for slot, page in enumerate((engine.primary, engine.alternate)):
                        if page is not None:
                            self.assertTrue(1 <= len(page) <= 64)
                            self.assertTrue(set(image(page, bank, slot)) <= set(commands))

    def test_uart_boot(self):
        for mode, relay in (("host", 0), ("relay", 1)):
            program = UART(baud=115200, mode=mode)
            self.assertEqual(
                program.boot(),
                [*program.setup(), word(Command.RELAY, relay), word(Command.START, START_BOTH)],
            )

    def test_fast_spi_routes_data(self):
        for mhz, bank, start in ((6, A, 1), (12, B, START_BOTH)):
            self.assertEqual(
                FastSPI(mhz=mhz).start(0x53),
                [word(Command.TX, 0x53, bank), word(Command.START, start)],
            )

    def test_i2c_pin_mapping(self):
        (engine,) = I2C(khz=100).engines()
        self.assertEqual(engine.load(B, (3, 1))[0], word(Command.MODE, 0b1010, B))
        with self.assertRaises(ValueError):
            engine.load(A, (1, 1))

    def test_invalid_settings(self):
        for profile, settings in (
            (UART, {"baud": "115200"}),
            (UART, {"baud": 5500000}),
            (SPI, {"mode": 4}),
            (SPI, {"mdoe": 1}),
            (FastSPI, {"mhz": 10}),
            (I2C, {"khz": 200}),
            (CAN, {"length": 33}),
            (CAN, {"length": 1, "rate": 999999}),
        ):
            with self.subTest(settings=settings), self.assertRaises(ValidationError):
                profile(**settings)

    def test_explicit_counter(self):
        self.assertEqual(
            compile_page("COUNT 8\nbit:\nOUT P0 MSB\nNEXT bit\nEND"),
            compile_page("REPEAT 8 {\nOUT P0 MSB\n}\nEND"),
        )
        for source in ("COUNT 0", "NEXT missing", "REPEAT 8 {\nCOUNT 2\n}"):
            with self.assertRaises(ValueError):
                compile_page(source)
