"""Tests for Whirlpool WLP (112-bit) protocol behavior."""

import pytest

from infrared_protocols.commands.whirlpool_wlp import (
    WhirlpoolWlpCommand,
    WhirlpoolWlpConvert,
    WhirlpoolWlpFanSpeed,
    WhirlpoolWlpMode,
    WhirlpoolWlpSwingV,
)


@pytest.mark.parametrize(
    "expected_hex,kwargs",
    [
        pytest.param(
            "574c500000242307000000000041",
            {"mode": WhirlpoolWlpMode.COOL, "temperature": 24},
            id="cool-24-auto-display-on",
        ),
        pytest.param(
            "574c500000242306000000000040",
            {"mode": WhirlpoolWlpMode.COOL, "temperature": 25},
            id="cool-25",
        ),
        pytest.param(
            "574c50000020230700000000003d",
            {"power": False, "mode": None, "temperature": 24},
            id="off",
        ),
        pytest.param(
            "574c500000242207020000000042",
            {
                "mode": WhirlpoolWlpMode.DRY,
                "temperature": 24,
                "fan": WhirlpoolWlpFanSpeed.LOW,
            },
            id="dry-low",
        ),
        pytest.param(
            "574c500000242707020000000047",
            {
                "mode": WhirlpoolWlpMode.FAN_ONLY,
                "temperature": 24,
                "fan": WhirlpoolWlpFanSpeed.LOW,
            },
            id="fan-only-low",
        ),
        pytest.param(
            "574c500000242806000000000045",
            {"mode": WhirlpoolWlpMode.AUTO, "temperature": 25},
            id="6th-sense-25",
        ),
        pytest.param(
            "574c5000006423074000000000c1",
            {"mode": WhirlpoolWlpMode.COOL, "temperature": 24, "turbo": True},
            id="turbo",
        ),
        pytest.param(
            "574c5000002423078000000000c1",
            {"mode": WhirlpoolWlpMode.COOL, "temperature": 24, "sleep": True},
            id="sleep",
        ),
        pytest.param(
            "574c500040242307020000000083",
            {
                "mode": WhirlpoolWlpMode.COOL,
                "temperature": 24,
                "fan": WhirlpoolWlpFanSpeed.LOW,
                "eco": True,
            },
            id="eco-low",
        ),
        pytest.param(
            "574c5000802423070000000000c1",
            {"mode": WhirlpoolWlpMode.COOL, "temperature": 24, "silent": True},
            id="silent",
        ),
        pytest.param(
            "574c500000240307000000000021",
            {"mode": WhirlpoolWlpMode.COOL, "temperature": 24, "display": False},
            id="display-dimmed",
        ),
        pytest.param(
            "574c50001d24630700000000009e",
            {
                "mode": WhirlpoolWlpMode.COOL,
                "temperature": 24,
                "around_u_temperature": 29,
            },
            id="around-u-29c",
        ),
    ],
)
def test_captured_frames_round_trip(expected_hex: str, kwargs: dict) -> None:
    """Captured Whirlpool SAI12B33SED0 frames round-trip byte-for-byte."""
    sent = WhirlpoolWlpCommand(**kwargs)
    assert sent.data == bytes.fromhex(expected_hex)

    received = WhirlpoolWlpCommand.from_raw_timings(sent.get_raw_timings())
    assert received is not None
    rebuilt = WhirlpoolWlpCommand(**vars(received.state))
    assert rebuilt.data == sent.data


@pytest.mark.parametrize(
    "convert,expected_b5",
    [
        (WhirlpoolWlpConvert.OFF, 0x24),
        (WhirlpoolWlpConvert.C1, 0xA4),
        (WhirlpoolWlpConvert.C2, 0x26),
        (WhirlpoolWlpConvert.C3, 0x25),
        (WhirlpoolWlpConvert.C4, 0xA6),
    ],
)
def test_convert_levels(convert: WhirlpoolWlpConvert, expected_b5: int) -> None:
    """Convert levels round-trip cleanly."""
    cmd = WhirlpoolWlpCommand(
        mode=WhirlpoolWlpMode.COOL, temperature=24, convert=convert
    )
    assert cmd.data[5] == expected_b5
    received = WhirlpoolWlpCommand.from_raw_timings(cmd.get_raw_timings())
    assert received is not None
    assert received.state.convert is convert


@pytest.mark.parametrize("swing_v", list(WhirlpoolWlpSwingV))
def test_swing_positions(swing_v: WhirlpoolWlpSwingV) -> None:
    """All vertical swing/fixed louver positions round-trip."""
    cmd = WhirlpoolWlpCommand(
        mode=WhirlpoolWlpMode.COOL, temperature=24, swing_v=swing_v
    )
    received = WhirlpoolWlpCommand.from_raw_timings(cmd.get_raw_timings())
    assert received is not None
    assert received.state.swing_v is swing_v


@pytest.mark.parametrize("temperature", [15, 31])
def test_temperature_bounds_rejected(temperature: int) -> None:
    """Temperatures outside 16..30 °C raise ValueError."""
    with pytest.raises(ValueError, match="temperature"):
        WhirlpoolWlpCommand(mode=WhirlpoolWlpMode.COOL, temperature=temperature)
