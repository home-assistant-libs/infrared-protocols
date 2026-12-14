"""Command codes for generic 8-key LED candle remote control."""

from enum import unique

from ....commands import Command
from ....commands.nec import NECCommand
from .base import BaseGenericLEDCode


@unique
class Generic8KeyCode(BaseGenericLEDCode):
    """Generic 8-key LED candle remote control IR command codes.

    Used by e.g. Action Rechargeable LED Tea Lights.
    """

    ON = 0x45
    OFF = 0x47
    BRIGHTNESS_UP = 0x0D
    BRIGHTNESS_DOWN = 0x16

    TIMER_4H = 0x44
    TIMER_8H = 0x43

    CANDLE = 0x07
    LIGHT = 0x09

    def to_command(self, repeat_count: int = 0) -> Command:
        """Build a NEC command."""
        return NECCommand(
            address=0xFF00,
            command=self.value,
            repeat_count=repeat_count,
        )
