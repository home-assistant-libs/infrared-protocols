"""Tests for the Edifier S1000W command codes."""

import pytest

from infrared_protocols.codes.edifier.s1000w import EdifierS1000WCode
from infrared_protocols.commands.nec import NECCommand


@pytest.mark.parametrize(
    ("code", "command"),
    [
        pytest.param(EdifierS1000WCode.POWER, 0x43, id="power"),
        pytest.param(EdifierS1000WCode.VOLUME_UP, 0x4C, id="volume_up"),
        pytest.param(EdifierS1000WCode.VOLUME_DOWN, 0x17, id="volume_down"),
        pytest.param(EdifierS1000WCode.MUTE, 0x40, id="mute"),
        pytest.param(EdifierS1000WCode.PLAY_PAUSE, 0x50, id="play_pause"),
        pytest.param(EdifierS1000WCode.NEXT, 0x13, id="next"),
        pytest.param(EdifierS1000WCode.PREVIOUS, 0x54, id="previous"),
        pytest.param(EdifierS1000WCode.LINE_1, 0x12, id="line_1"),
        pytest.param(EdifierS1000WCode.LINE_2, 0x51, id="line_2"),
        pytest.param(EdifierS1000WCode.OPTICAL, 0x8D, id="optical"),
        pytest.param(EdifierS1000WCode.COAX, 0x0C, id="coax"),
        pytest.param(EdifierS1000WCode.BLUETOOTH, 0x55, id="bluetooth"),
        pytest.param(EdifierS1000WCode.WIFI, 0x16, id="wifi"),
    ],
)
def test_edifier_s1000w_code_to_command(code: EdifierS1000WCode, command: int) -> None:
    """Each code builds an NEC command on the Edifier address."""
    built = code.to_command()
    assert isinstance(built, NECCommand)
    assert built.address == 0xE710
    assert built.command == command
