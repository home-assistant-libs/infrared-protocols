"""Command codes for Edifier S1000W speakers (RC1000W remote)."""

from enum import IntEnum, unique

from ...commands import Command
from ...commands.nec import NECCommand


@unique
class EdifierS1000WCode(IntEnum):
    """Edifier S1000W speaker IR command codes."""

    POWER = 0x43
    VOLUME_UP = 0x4C
    VOLUME_DOWN = 0x17
    MUTE = 0x40
    PLAY_PAUSE = 0x50
    NEXT = 0x13
    PREVIOUS = 0x54
    LINE_1 = 0x12
    LINE_2 = 0x51
    OPTICAL = 0x8D
    COAX = 0x0C
    BLUETOOTH = 0x55
    WIFI = 0x16

    def to_command(self, repeat_count: int = 0) -> Command:
        """Build an NECCommand."""
        return NECCommand(address=0xE710, command=self.value, repeat_count=repeat_count)
