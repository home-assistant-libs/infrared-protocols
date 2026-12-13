"""Tests for the generic 8-key LED candle remote codes."""

import pytest

from infrared_protocols.codes.generic.led import Generic8KeyCode
from infrared_protocols.commands.nec import NECCommand


def _nec_data_word(timings: list[int]) -> int:
    """Read the 32 NEC data bits (LSB first) from their space lengths."""
    spaces = timings[3:67:2]
    return sum(int(-space > 1000) << bit for bit, space in enumerate(spaces))


# ESPHome NEC command words: the command plus its inversion in the high byte.
@pytest.mark.parametrize(
    ("code", "esphome_command"),
    [
        pytest.param(Generic8KeyCode.ON, 0xBA45, id="on"),
        pytest.param(Generic8KeyCode.OFF, 0xB847, id="off"),
        pytest.param(Generic8KeyCode.TIMER_4H, 0xBB44, id="timer_4h"),
        pytest.param(Generic8KeyCode.TIMER_8H, 0xBC43, id="timer_8h"),
        pytest.param(Generic8KeyCode.CANDLE, 0xF807, id="candle"),
        pytest.param(Generic8KeyCode.LIGHT, 0xF609, id="light"),
        pytest.param(Generic8KeyCode.BRIGHTNESS_DOWN, 0xE916, id="brightness_down"),
        pytest.param(Generic8KeyCode.BRIGHTNESS_UP, 0xF20D, id="brightness_up"),
    ],
)
def test_generic_8_key_matches_esphome(
    code: Generic8KeyCode, esphome_command: int
) -> None:
    """Every code sends the expected ESPHome address and command words."""
    built = code.to_command()
    assert isinstance(built, NECCommand)
    assert built.address == 0xFF00
    assert built.command == esphome_command & 0xFF
    assert built.subfunction is None
    assert _nec_data_word(built.get_raw_timings()) == 0xFF00 | (esphome_command << 16)


@pytest.mark.parametrize("repeat_count", [0, 1, 2])
def test_generic_8_key_forwards_repeat_count(repeat_count: int) -> None:
    """The repeat count is forwarded to the NEC command."""
    built = Generic8KeyCode.ON.to_command(repeat_count=repeat_count)
    assert isinstance(built, NECCommand)
    assert built.repeat_count == repeat_count


def test_generic_8_key_round_trips_through_the_decoder() -> None:
    """Every code must decode back to itself from its own timings."""
    for code in Generic8KeyCode:
        decoded = NECCommand.from_raw_timings(code.to_command().get_raw_timings())
        assert decoded is not None
        assert decoded.address == 0xFF00
        assert decoded.command == code.value
