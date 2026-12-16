"""Tests for the Levoit fan command codes."""

import pytest

from infrared_protocols.codes.levoit.fan import LevoitFanCode
from infrared_protocols.commands.nec import NECCommand


def _nec_data_word(timings: list[int]) -> int:
    """Read the 32 NEC data bits (LSB first) from their space lengths."""
    spaces = timings[3:67:2]
    return sum(int(-space > 1000) << bit for bit, space in enumerate(spaces))


# ESPHome NEC command words: the command plus its inversion in the high byte.
@pytest.mark.parametrize(
    ("code", "esphome_command"),
    [
        pytest.param(LevoitFanCode.POWER, 0xFE01, id="power"),
        pytest.param(LevoitFanCode.OSCILLATE, 0xFD02, id="oscillate"),
        pytest.param(LevoitFanCode.TIMER, 0xFC03, id="timer"),
        pytest.param(LevoitFanCode.SPEED_UP, 0xFB04, id="speed_up"),
        pytest.param(LevoitFanCode.MODE, 0xFA05, id="mode"),
        pytest.param(LevoitFanCode.SPEED_DOWN, 0xF906, id="speed_down"),
        pytest.param(LevoitFanCode.MUTE, 0xF807, id="mute"),
        pytest.param(LevoitFanCode.SLEEP, 0xF708, id="sleep"),
    ],
)
def test_levoit_fan_matches_esphome(code: LevoitFanCode, esphome_command: int) -> None:
    """Every code sends the expected ESPHome address and command words."""
    built = code.to_command()
    assert isinstance(built, NECCommand)
    assert built.address == 0xFA05
    assert built.command == esphome_command & 0xFF
    assert built.subfunction is None
    assert _nec_data_word(built.get_raw_timings()) == 0xFA05 | (esphome_command << 16)


@pytest.mark.parametrize("repeat_count", [0, 1, 2])
def test_levoit_fan_forwards_repeat_count(repeat_count: int) -> None:
    """The repeat count is forwarded to the NEC command."""
    built = LevoitFanCode.POWER.to_command(repeat_count=repeat_count)
    assert isinstance(built, NECCommand)
    assert built.repeat_count == repeat_count
