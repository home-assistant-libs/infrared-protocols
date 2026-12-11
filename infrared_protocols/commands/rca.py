"""RCA infrared remote protocol."""

from typing import Self, override

from . import Command
from ._decode import frames, validate_pulse_prefix
from ._timing import PulseTiming, Reader, bits, number

HEADER = (4000, -4000)
TIMING = PulseTiming(500, 1000, 2000)
FOOTER = (500,)
MODULATION_HZ = 56000
# Start to start, while a key is held.
REPEAT_PERIOD_US = 64000
# Longer than the 4000µs leader space, shorter than the 7500µs gap between frames.
FRAME_GAP_US = 6000
FRAME_LENGTH = 51


class RCACommand(Command):
    """RCA command with a 4-bit address and an 8-bit command.

    Frame structure (MSB first):
    - Leader: 4000µs mark, 4000µs space
    - 4 address bits, 8 command bits, then both fields inverted
    - Each bit is a 500µs mark and a 1000µs (0) or 2000µs (1) space
    - Stop: 500µs mark

    While a key is held, the full frame repeats every 64ms. Every frame is
    56.5ms long, so the gap between frames is only 7.5ms. A receiver idle
    longer than that, such as ESPHome's default 10ms, keeps all frames of a
    press in one capture; a shorter idle splits them into one capture each.

    Some brands, such as TCL, send the same frame on a 38 kHz carrier.
    """

    address: int
    command: int

    def __init__(
        self,
        *,
        address: int,
        command: int,
        modulation: int = MODULATION_HZ,
        repeat_count: int = 0,
    ) -> None:
        """Initialize the RCA command."""
        if not 0 <= address <= 0xF:
            raise ValueError(f"address must be 0-15, got {address}")
        if not 0 <= command <= 0xFF:
            raise ValueError(f"command must be 0-255, got {command}")
        super().__init__(modulation=modulation, repeat_count=repeat_count)
        self.address = address
        self.command = command

    def _frame(self) -> list[int]:
        fields = bits(self.address, 4) + bits(self.command, 8)
        return [
            *HEADER,
            *TIMING.encode(fields + [1 - bit for bit in fields]),
            *FOOTER,
        ]

    @override
    def get_raw_timings(self) -> list[int]:
        """Get raw timings for the RCA command."""
        frame = self._frame()
        gap = REPEAT_PERIOD_US - sum(abs(t) for t in frame)
        timings = list(frame)
        for _ in range(self.repeat_count):
            timings.append(-gap)
            timings.extend(frame)
        return timings

    @classmethod
    def from_raw_timings(cls, timings: list[int]) -> Self | None:
        """Decode an RCA press, with its held-key repeats, or None if invalid.

        All complete frames must be the same. A clipped final frame is
        accepted when its available prefix matches the first frame.
        """
        words: list[int] = []
        try:
            packets = frames(timings, min_gap=FRAME_GAP_US, period=REPEAT_PERIOD_US)
            for index, frame in enumerate(packets):
                if words and len(frame) < FRAME_LENGTH and index == len(packets) - 1:
                    first = cls(address=words[0] >> 20, command=(words[0] >> 12) & 0xFF)
                    validate_pulse_prefix(frame, first._frame())
                    break
                reader = Reader(timings=frame)
                reader.expect(*HEADER)
                word = number(reader.read_bits(TIMING, 24))
                reader.expect(*FOOTER)
                reader.end()
                if (word >> 12) ^ (word & 0xFFF) != 0xFFF:
                    return None
                words.append(word)
        except ValueError:
            return None
        if any(word != words[0] for word in words[1:]):
            return None
        return cls(
            address=words[0] >> 20,
            command=(words[0] >> 12) & 0xFF,
            repeat_count=len(words) - 1,
        )
