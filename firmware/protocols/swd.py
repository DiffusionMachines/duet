"""Single-peer SWD reads. P0 SWCLK, P1 SWDIO. Idle clock high."""

from ..assembler import compile_page
from .base import Engine, Page, Protocol


class SWD(Protocol):
    def engines(self) -> tuple[Engine]:
        return (Engine(self.reset(), self.read()),)

    def reset(self) -> Page:
        """56 ones followed by eight idle cycles."""
        return compile_page("""
            SET 0b11 0b10
            REPEAT 56 {
                WAIT 1
                SET P0 HIGH
                WAIT 1
                SET P0 LOW
            }
            SET P1 LOW
            REPEAT 8 {
                SET P0 LOW
                WAIT 1
                SET P0 HIGH
            }
            WAIT 1
            END
        """)

    @staticmethod
    def _receive(bits: int) -> str:
        return f"""
            REPEAT {bits} {{
                SET P0 LOW
                IN P1 LSB
                SET P0 HIGH
            }}
            PUSH
        """

    def read(self) -> Page:
        # Only OK has ACK bit zero set. Read ACK + data + parity, or just ACK.
        response = self._receive(8) * 4 + self._receive(4)
        return compile_page(f"""
            PULL
            REPEAT 8 {{
                SET P0 LOW
                OUT P1 LSB
                SET P0 HIGH
            }}
            SET P1 Z
            SET P0 LOW
            WAIT 1
            SET P0 HIGH
            WAIT 2
            JMP nack IF P1 LOW
            {response}
            JMP turn
        nack:
            {self._receive(3)}
        turn:
            SET P0 LOW
            WAIT 1
            SET P0 HIGH
            WAIT 1
            REPEAT 8 {{
                SET P0 LOW
                SET P1 LOW
                SET P0 HIGH
            }}
            WAIT 1
            END
        """)


def line_reset():
    return SWD().reset()


def read_page():
    return SWD().read()


def dp_read_request(address):
    """DP read, LSB first, parity over APnDP, RnW and the address bits."""
    if address not in (0, 4, 8, 12):
        raise ValueError("Expected a word address within one DP bank")
    bits = 2 | address
    return 0x81 | (bits << 1) | ((bin(bits).count("1") & 1) << 5)


def decode_reply(raw):
    """Return (status, value). Never hand corrupt data to an application."""
    if len(raw) == 1:
        return {0x40: ("WAIT", None), 0x80: ("FAULT", None)}.get(raw[0], ("PROTOCOL", None))
    if len(raw) != 5 or raw[0] & 7 != 1 or raw[4] & 15:
        return "PROTOCOL", None
    packed = int.from_bytes(bytes(raw[:4]), "little") | ((raw[4] >> 4) << 32)
    value = (packed >> 3) & 0xFFFFFFFF
    if (bin(value).count("1") + (packed >> 35)) & 1:
        return "PARITY", None
    return "OK", value
