"""Command codes for generic 21-key LED remote control."""

from enum import unique

from ....commands import Command
from ....commands.nec import NECCommand
from .base import BaseGenericLEDCode


@unique
class Generic21KeyCode2(BaseGenericLEDCode):
    """Generic 21-key LED remote control IR command codes.

    Same key layout as Generic21KeyCode but with a different key mapping, used by
    Submersible LED Light.

    The remote buttons don't always match the actual light behaviour. The names
    follow the labels on the remote.

    Some modes lock the light in that mode. To reset the light reverse the battery
    polarity.
    """

    ON = 0x45
    OFF = 0x46
    FLASH = 0x47  # Transitions from one color to the next
    SMOOTH = 0x43  # Switches between red, green and blue

    # When these run the light locks and can't be changed
    STROBE = 0x44  # Breathing effect on the selected color
    FADE = 0x40  # Fades from one color to the next

    # Brightness up/down changes the speed when in flash and smooth mode
    # Locks the light when in brightness mode, works fine when in speed mode for
    # flash and smooth
    BRIGHTNESS_UP = 0x07
    BRIGHTNESS_DOWN = 0x15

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
    YELLOW = 0x42  # Warm white
    LIGHT_BLUE = 0x52
    PINK = 0x4A

    def to_command(self, repeat_count: int = 0) -> Command:
        """Build a NEC command."""
        return NECCommand(
            address=0xFF00,
            command=self.value,
            repeat_count=repeat_count,
        )
