"""Command codes for generic 8-key LED candle remote control."""

from enum import unique

from ....commands import Command
from ....commands.nec import NECCommand
from .base import BaseGenericLEDCode


@unique
class Generic8KeyCode2(BaseGenericLEDCode):
    """Generic 8-key LED candle remote control IR command codes.

    Same key layout as Generic8KeyCode but with a different key mapping, used by
    e.g. LED Lytes, JYSK Kristjan and Simulflame candles.
    """

    ON = 0x00
    OFF = 0x01
    # LED Lytes candles seem to have only two levels, so these act as high and low
    BRIGHTNESS_UP = 0x07
    BRIGHTNESS_DOWN = 0x09

    TIMER_4H = 0x02
    TIMER_8H = 0x03

    CANDLE = 0x04
    LIGHT = 0x05

    def to_command(self, repeat_count: int = 0) -> Command:
        """Build a NEC command."""
        return NECCommand(
            address=0xFF00,
            command=self.value,
            repeat_count=repeat_count,
        )
