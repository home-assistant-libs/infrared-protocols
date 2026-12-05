"""RCA infrared remote protocol."""

from typing import Self, override

from . import Command
from ._timing import PulseTiming, Reader, bits, number

HEADER = (4000, -4000)
TIMING = PulseTiming(500, 1000, 2000)
FOOTER = (500,)
MODULATION_HZ = 56000


class RCACommand(Command):
    """RCA command with a 4-bit address and an 8-bit command.

    Frame structure (MSB first):
    - Leader: 4000µs mark, 4000µs space
    - 4 address bits, 8 command bits, then both fields inverted
    - Each bit is a 500µs mark and a 1000µs (0) or 2000µs (1) space
    - Stop: 500µs mark

    Some brands, such as TCL, send the same frame on a 38 kHz carrier.
    """

    address: int
    command: int

    def __init__(
        self, *, address: int, command: int, modulation: int = MODULATION_HZ
    ) -> None:
        """Initialize the RCA command."""
        if not 0 <= address <= 0xF:
            raise ValueError(f"address must be 0-15, got {address}")
        if not 0 <= command <= 0xFF:
            raise ValueError(f"command must be 0-255, got {command}")
        super().__init__(modulation=modulation)
        self.address = address
        self.command = command

    @override
    def get_raw_timings(self) -> list[int]:
        """Get raw timings for the RCA command."""
        fields = bits(self.address, 4) + bits(self.command, 8)
        return [
            *HEADER,
            *TIMING.encode(fields + [1 - bit for bit in fields]),
            *FOOTER,
        ]

    @classmethod
    def from_raw_timings(cls, timings: list[int]) -> Self | None:
        """Decode one complete RCA frame, or None if the timings do not match."""
        reader = Reader(timings=timings)
        try:
            reader.expect(*HEADER)
            word = number(reader.read_bits(TIMING, 24))
            reader.expect(*FOOTER)
            reader.end()
        except ValueError:
            return None
        if (word >> 12) ^ (word & 0xFFF) != 0xFFF:
            return None
        return cls(address=word >> 20, command=(word >> 12) & 0xFF)
