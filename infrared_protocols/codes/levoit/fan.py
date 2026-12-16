"""Command codes for Levoit tower fans."""

from enum import IntEnum, unique

from ...commands import Command
from ...commands.nec import NECCommand


@unique
class LevoitFanCode(IntEnum):
    """IR command codes for Levoit Classic Tower Fans.

    Captured from and tested with the UK model LTF-F362-WUK. The manuals of
    LTF-F362-WEU, LTF-F362-WCA, LTF-F362-AEUR, LTF-F361-WUS and LTF-F422-WUS
    show a remote with the same keys, but those models are untested.

    The remote sends NEC frames using address byte 0x05, which is the standard
    NEC address 0x05 plus its inversion 0xFA. Power is a single toggle key, so
    there are no separate on and off codes.
    """

    POWER = 0x01
    OSCILLATE = 0x02
    TIMER = 0x03
    SPEED_UP = 0x04
    MODE = 0x05
    SPEED_DOWN = 0x06
    MUTE = 0x07
    SLEEP = 0x08

    def to_command(self, repeat_count: int = 0) -> Command:
        """Build a NEC command."""
        return NECCommand(
            address=0xFA05,
            command=self.value,
            repeat_count=repeat_count,
        )
