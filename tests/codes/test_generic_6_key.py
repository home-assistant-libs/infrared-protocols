"""Tests for the generic 6-key LED candle remote codes."""

import pytest

from infrared_protocols.codes.generic.led import Generic6KeyCode
from infrared_protocols.commands.nec import NECCommand


def _nec_data_word(timings: list[int]) -> int:
    """Read the 32 NEC data bits (LSB first) from their space lengths."""
    spaces = timings[3:67:2]
    return sum(int(-space > 1000) << bit for bit, space in enumerate(spaces))


# ESPHome decoded words from the original remote of a Sompex candle (issue #117).
@pytest.mark.parametrize(
    ("code", "esphome_command"),
    [
        pytest.param(Generic6KeyCode.ON, 0xFF00, id="on"),
        pytest.param(Generic6KeyCode.OFF, 0xFD02, id="off"),
        pytest.param(Generic6KeyCode.TIMER_4H, 0xFB04, id="timer_4h"),
        pytest.param(Generic6KeyCode.TIMER_6H, 0xF708, id="timer_6h"),
        pytest.param(Generic6KeyCode.TIMER_8H, 0xF30C, id="timer_8h"),
        pytest.param(Generic6KeyCode.TIMER_10H, 0xEF10, id="timer_10h"),
    ],
)
def test_generic_6_key_matches_capture(
    code: Generic6KeyCode, esphome_command: int
) -> None:
    """Every code sends the captured ESPHome address and command words."""
    built = code.to_command()
    assert isinstance(built, NECCommand)
    assert built.address == 0xFE01
    assert built.command == esphome_command & 0xFF
    assert built.subfunction is None
    assert _nec_data_word(built.get_raw_timings()) == 0xFE01 | (esphome_command << 16)


@pytest.mark.parametrize("repeat_count", [0, 1, 2])
def test_generic_6_key_forwards_repeat_count(repeat_count: int) -> None:
    """The repeat count is forwarded to the NEC command."""
    built = Generic6KeyCode.ON.to_command(repeat_count=repeat_count)
    assert isinstance(built, NECCommand)
    assert built.repeat_count == repeat_count


def test_generic_6_key_round_trips_through_the_decoder() -> None:
    """Every code must decode back to itself from its own timings."""
    for code in Generic6KeyCode:
        decoded = NECCommand.from_raw_timings(code.to_command().get_raw_timings())
        assert decoded is not None
        assert decoded.address == 0xFE01
        assert decoded.command == code.value
