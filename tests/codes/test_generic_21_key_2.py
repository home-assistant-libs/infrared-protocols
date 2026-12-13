"""Tests for the alternative key mapping of the generic 21-key LED remote."""

import pytest

from infrared_protocols.codes.generic.led import Generic21KeyCode, Generic21KeyCode2
from infrared_protocols.commands.nec import NECCommand


def test_generic_21_key_2_uses_the_21_key_remote_codes() -> None:
    """Both mappings come from the same remote board, so they share all 21 codes."""
    assert len(Generic21KeyCode2) == 21
    assert {code.value for code in Generic21KeyCode2} == {
        code.value for code in Generic21KeyCode
    }


# Confirmed on a Mini LEDs RGB submersible light.
@pytest.mark.parametrize(
    ("code", "command"),
    [
        pytest.param(Generic21KeyCode2.ON, 0x45, id="on"),
        pytest.param(Generic21KeyCode2.OFF, 0x46, id="off"),
        pytest.param(Generic21KeyCode2.FLASH, 0x47, id="flash"),
        pytest.param(Generic21KeyCode2.STROBE, 0x44, id="strobe"),
        pytest.param(Generic21KeyCode2.FADE, 0x40, id="fade"),
        pytest.param(Generic21KeyCode2.SMOOTH, 0x43, id="smooth"),
        pytest.param(Generic21KeyCode2.BRIGHTNESS_UP, 0x07, id="brightness_up"),
        pytest.param(Generic21KeyCode2.BRIGHTNESS_DOWN, 0x15, id="brightness_down"),
        pytest.param(Generic21KeyCode2.COLD_WHITE, 0x09, id="cold_white"),
        pytest.param(Generic21KeyCode2.WARM_WHITE, 0x42, id="warm_white"),
        pytest.param(Generic21KeyCode2.RED, 0x16, id="red"),
        pytest.param(Generic21KeyCode2.GREEN, 0x19, id="green"),
        pytest.param(Generic21KeyCode2.BLUE, 0x0D, id="blue"),
    ],
)
def test_generic_21_key_2_code_to_command(
    code: Generic21KeyCode2, command: int
) -> None:
    """Each code builds a NEC command on the 21-key remote address."""
    built = code.to_command()
    assert isinstance(built, NECCommand)
    assert built.address == 0xFF00
    assert built.command == command


def test_generic_21_key_2_round_trips_through_the_decoder() -> None:
    """Every code must decode back to itself from its own timings."""
    for code in Generic21KeyCode2:
        decoded = NECCommand.from_raw_timings(code.to_command().get_raw_timings())
        assert decoded is not None
        assert decoded.address == 0xFF00
        assert decoded.command == code.value
