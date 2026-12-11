"""Command codes for generic 6-key LED candle remote control."""

from enum import unique

from ....commands import Command
from ....commands.nec import NECCommand
from .base import BaseGenericLEDCode


@unique
class Generic6KeyCode(BaseGenericLEDCode):
    """Generic 6-key LED candle remote control IR command codes.

    Used by e.g. Sompex candles. The remote sends NEC frames using the standard
    NEC address 0x01 plus its inversion 0xFE.
    """

    ON = 0x00
    OFF = 0x02

    TIMER_4H = 0x04
    TIMER_6H = 0x08
    TIMER_8H = 0x0C
    TIMER_10H = 0x10

    def to_command(self, repeat_count: int = 0) -> Command:
        """Build a NEC command."""
        return NECCommand(
            address=0xFE01,
            command=self.value,
            repeat_count=repeat_count,
        )
