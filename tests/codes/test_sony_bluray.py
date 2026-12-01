"""Tests for the Sony blu-ray command codes."""

import pytest

from infrared_protocols.codes.sony.bluray import (
    SONY_BLURAY_ADDRESS,
    SONY_BLURAY_ADDRESS_BITS,
    SonyBlurayCode,
)
from infrared_protocols.commands.sony import SonyCommand

# Leader, then two entries per bit for 12 bits, then the trailer.
SIRC12_ENTRIES = 42
SIRC_FRAME_PERIOD_US = 45000


def test_sony_bluray_code_get_raw_timings_power() -> None:
    """Test the encoded frame for a Sony Blu-ray power press."""
    expected_raw_timings = [
        2400, -600, 1200, -600, 600, -600, 1200, -600, 600, 
        -600, 1200, -600, 600, -600, 600, -600, 600, -600, 
        1200, -600, 600, -600, 1200, -600, 1200, -600, 600, 
        -600, 1200, -600, 600, -600, 600, -600, 600, -600, 
        1200, -600, 1200, -600, 1200, -12600
    ]  # fmt: skip
    command = SonyBlurayCode.POWER.to_command()
    assert command.get_raw_timings() == expected_raw_timings
    assert command.modulation == 40000


@pytest.mark.parametrize(
    ("code", "command"),
    [
        pytest.param(SonyBlurayCode.POWER, 0x15, id="power"),
        pytest.param(SonyBlurayCode.EJECT, 0x16, id="eject"),
        pytest.param(SonyBlurayCode.TOP_MENU, 0x2C, id="top_menu"),
        pytest.param(SonyBlurayCode.OK, 0x3D, id="ok"),
    ],
)
def test_sony_tv_code_to_command(code: SonyTVCode, command: int) -> None:
    """Each code builds a 12-bit SIRC command on the television address."""
    built = code.to_command()
    assert isinstance(built, SonyCommand)
    assert built.address == SONY_BLURAY_ADDRESS
    assert built.address_bits == SONY_BLURAY_ADDRESS_BITS
    assert built.command == command


def test_sony_bluray_codes_all_encode_to_a_sirc12_frame() -> None:
    """Every code must produce a full 12-bit frame padded to the SIRC period."""
    for code in SonyBlurayCode:
        timings = code.to_command().get_raw_timings()
        assert len(timings) == SIRC12_ENTRIES
        assert sum(abs(timing) for timing in timings) == SIRC_FRAME_PERIOD_US
