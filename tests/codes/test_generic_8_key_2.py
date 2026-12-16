"""Tests for the second generic 8-key LED candle remote codes."""

import pytest

from infrared_protocols.codes.generic.led import Generic8KeyCode2
from infrared_protocols.commands.nec import NECCommand


def _nec_data_word(timings: list[int]) -> int:
    """Read the 32 NEC data bits (LSB first) from their space lengths."""
    spaces = timings[3:67:2]
    return sum(int(-space > 1000) << bit for bit, space in enumerate(spaces))


# ESPHome NEC command words: the command plus its inversion in the high byte.
@pytest.mark.parametrize(
    ("code", "esphome_command"),
    [
        pytest.param(Generic8KeyCode2.ON, 0xFF00, id="on"),
        pytest.param(Generic8KeyCode2.OFF, 0xFE01, id="off"),
        pytest.param(Generic8KeyCode2.BRIGHTNESS_UP, 0xF807, id="brightness_up"),
        pytest.param(Generic8KeyCode2.BRIGHTNESS_DOWN, 0xF609, id="brightness_down"),
        pytest.param(Generic8KeyCode2.TIMER_4H, 0xFD02, id="timer_4h"),
        pytest.param(Generic8KeyCode2.TIMER_8H, 0xFC03, id="timer_8h"),
        pytest.param(Generic8KeyCode2.CANDLE, 0xFB04, id="candle"),
        pytest.param(Generic8KeyCode2.LIGHT, 0xFA05, id="light"),
    ],
)
def test_generic_8_key_2_matches_esphome(
    code: Generic8KeyCode2, esphome_command: int
) -> None:
    """Every code sends the expected ESPHome address and command words."""
    built = code.to_command()
    assert isinstance(built, NECCommand)
    assert built.address == 0xFF00
    assert built.command == esphome_command & 0xFF
    assert built.subfunction is None
    assert _nec_data_word(built.get_raw_timings()) == 0xFF00 | (esphome_command << 16)


@pytest.mark.parametrize("repeat_count", [0, 1, 2])
def test_generic_8_key_2_forwards_repeat_count(repeat_count: int) -> None:
    """The repeat count is forwarded to the NEC command."""
    built = Generic8KeyCode2.ON.to_command(repeat_count=repeat_count)
    assert isinstance(built, NECCommand)
    assert built.repeat_count == repeat_count


def test_generic_8_key_2_round_trips_through_the_decoder() -> None:
    """Every code must decode back to itself from its own timings."""
    for code in Generic8KeyCode2:
        decoded = NECCommand.from_raw_timings(code.to_command().get_raw_timings())
        assert decoded is not None
        assert decoded.address == 0xFF00
        assert decoded.command == code.value
