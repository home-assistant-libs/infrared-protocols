"""Command codes for generic 21-key LED remote control."""

from enum import unique

from ....commands import Command
from ....commands.nec import NECCommand
from .base import BaseGenericLEDCode


@unique
class Generic21KeyCode2(BaseGenericLEDCode):
    """Generic 21-key LED remote control IR command codes.

    Same key layout as Generic21KeyCode but with a different key mapping, used by e.g.
    Mini LEDs RGB Submersible Light.
    """

    ON = 0x45
    OFF = 0x46
    FLASH = 0x47

    STROBE = 0x44  # Works on each color. The light only catches keys now and then
    # while this runs
    FADE = 0x40  # The light only catches keys now and then while this runs
    SMOOTH = 0x43  # The light only catches keys now and then while this runs

    BRIGHTNESS_UP = 0x07  # Also speeds up a running effect
    BRIGHTNESS_DOWN = 0x15  # Also slows down a running effect
    COLD_WHITE = 0x09

    RED = 0x16
    GREEN = 0x19
    BLUE = 0x0D

    ORANGE = 0x0C
    LIGHT_GREEN = 0x18
    SKY_BLUE = 0x5E

    AMBER = 0x08
    CYAN = 0x1C
    PURPLE = 0x5A

    WARM_WHITE = 0x42
    LIGHT_BLUE = 0x52
    PINK = 0x4A

    def to_command(self, repeat_count: int = 0) -> Command:
        """Build a NEC command."""
        return NECCommand(
            address=0xFF00,
            command=self.value,
            repeat_count=repeat_count,
        )
