"""Command codes for Sony blu-ray players.

Captured from the remote that shipped with the Sony UBP-X700. 
IRDB and Flipper-IRDB shows similar codes being used by other Sony Blu-ray models dating back to 2009.
"""

from enum import IntEnum, unique

from ...commands import Command
from ...commands.sony import SonyCommand

SONY_BLURAY_ADDRESS = 0x1C5A
SONY_BLURAY_ADDRESS_BITS = 13


@unique
class SonyBlurayCode(IntEnum):
    """Sony Blu-ray IR command codes."""

    POWER = 0x15
    EJECT = 0x16

    RED = 0x67
    GREEN = 0x68
    YELLOW = 0x69
    BLUE = 0x66

    TOP_MENU = 0x2C
    POP_UP_MENU = 0x29
    RETURN = 0x43
    OPTIONS = 0x3F

    UP = 0x39
    DOWN = 0x3A
    LEFT = 0x3B
    RIGHT = 0x3C
    OK = 0x3D

    HOME = 0x42

    REWIND = 0x1B
    PLAY = 0x1A
    FAST_FORWARD = 0x1C
    PREVIOUS = 0x57
    PAUSE = 0x19
    STOP = 0x18
    NEXT = 0x56
    
    SUBTITLE = 0x63
    AUDIO = 0x64
    DISPLAY = 0x41

    def to_command(self) -> Command:
        """Build a SONY SIRC command for this Sony Blu-ray code."""
        return SonyCommand(
            address=SONY_BLURAY_ADDRESS,
            address_bits=SONY_BLURAY_ADDRESS_BITS,
            command=self.value,
        )
