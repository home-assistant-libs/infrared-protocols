"""Verify physical D-LET KF-25GW/HB captures against Tcl112DletCommand."""

import json
from pathlib import Path
from typing import TypedDict

import pytest

from infrared_protocols.commands.tcl112 import (
    Tcl112Command,
    Tcl112DletCommand,
    Tcl112DletFanSpeed,
    Tcl112DletMode,
    Tcl112DletVerticalSwing,
)

_FIXTURE = Path(__file__).parents[1] / "fixtures" / "tcl112_dlet_captures.json"


class _CompleteCapture(TypedDict):
    id: str
    timings: list[int]
    expected_bytes: str


class _UnimplementedVariantCapture(TypedDict):
    id: str
    timings: list[int]
    expected_bytes: str
    note: str


_DATA = json.loads(_FIXTURE.read_text(encoding="utf-8"))
_COMPLETE: list[_CompleteCapture] = _DATA["complete"]
_UNIMPLEMENTED: list[_UnimplementedVariantCapture] = _DATA["unimplemented_variants"]
_BY_ID: dict[str, _CompleteCapture] = {row["id"]: row for row in _COMPLETE}


@pytest.mark.parametrize("row", _COMPLETE, ids=lambda row: row["id"])
def test_complete_capture_decodes_and_rebuilds_exact_bytes(
    row: _CompleteCapture,
) -> None:
    """Every non-timer capture decodes, rejects standard Tcl112, and rebuilds bytes."""
    decoded = Tcl112DletCommand.from_raw_timings(row["timings"])
    assert decoded is not None
    assert decoded.data == bytes.fromhex(row["expected_bytes"])
    assert Tcl112Command.from_raw_timings(row["timings"]) is None

    state = decoded.state
    rebuilt = Tcl112DletCommand(
        power=state.power,
        mode=state.mode,
        temperature=state.temperature,
        fan=state.fan,
        swing_v=state.swing_v,
    )
    assert rebuilt.data == decoded.data

    via_captures = Tcl112DletCommand.from_raw_captures([row["timings"]])
    assert via_captures is not None
    assert via_captures.data == decoded.data


@pytest.mark.parametrize(
    ("capture_id", "power", "mode", "temperature", "fan", "swing_v"),
    [
        pytest.param(
            "capture_001",
            True,
            Tcl112DletMode.AUTO,
            24,
            Tcl112DletFanSpeed.AUTO,
            Tcl112DletVerticalSwing.DEFAULT,
            id="auto_24",
        ),
        pytest.param(
            "capture_003",
            True,
            Tcl112DletMode.DRY,
            24,
            Tcl112DletFanSpeed.AUTO,
            Tcl112DletVerticalSwing.DEFAULT,
            id="dry_24",
        ),
        pytest.param(
            "capture_004",
            True,
            Tcl112DletMode.FAN_ONLY,
            24,
            Tcl112DletFanSpeed.AUTO,
            Tcl112DletVerticalSwing.DEFAULT,
            id="fan_only_mode_01",
        ),
        pytest.param(
            "capture_014",
            True,
            Tcl112DletMode.COOL,
            31,
            Tcl112DletFanSpeed.AUTO,
            Tcl112DletVerticalSwing.DEFAULT,
            id="cool_31_max",
        ),
        pytest.param(
            "capture_019",
            True,
            Tcl112DletMode.COOL,
            16,
            Tcl112DletFanSpeed.AUTO,
            Tcl112DletVerticalSwing.DEFAULT,
            id="cool_16_min",
        ),
        pytest.param(
            "capture_025",
            True,
            Tcl112DletMode.COOL,
            16,
            Tcl112DletFanSpeed.AUTO,
            Tcl112DletVerticalSwing.SWING,
            id="cool_16_full_swing",
        ),
        pytest.param(
            "capture_027",
            True,
            Tcl112DletMode.COOL,
            16,
            Tcl112DletFanSpeed.MEDIUM,
            Tcl112DletVerticalSwing.POSITION_1,
            id="cool_16_med_pos1",
        ),
        pytest.param(
            "capture_029",
            False,
            Tcl112DletMode.COOL,
            16,
            Tcl112DletFanSpeed.AUTO,
            Tcl112DletVerticalSwing.SWING,
            id="power_off_retains_state",
        ),
        pytest.param(
            "capture_032",
            True,
            Tcl112DletMode.FAN_ONLY,
            24,
            Tcl112DletFanSpeed.HIGH,
            Tcl112DletVerticalSwing.DEFAULT,
            id="fan_only_high",
        ),
        pytest.param(
            "capture_033",
            False,
            Tcl112DletMode.FAN_ONLY,
            24,
            Tcl112DletFanSpeed.LOW,
            Tcl112DletVerticalSwing.DEFAULT,
            id="power_off_fan_only_low",
        ),
    ],
)
def test_labeled_captures_match_expected_state(
    capture_id: str,
    power: bool,
    mode: Tcl112DletMode,
    temperature: int,
    fan: Tcl112DletFanSpeed,
    swing_v: Tcl112DletVerticalSwing,
) -> None:
    """Representative captures match the physical remote's settings."""
    decoded = Tcl112DletCommand.from_raw_timings(_BY_ID[capture_id]["timings"])
    assert decoded is not None
    state = decoded.state
    assert state.power is power
    assert state.mode is mode
    assert state.temperature == temperature
    assert state.fan is fan
    assert state.swing_v is swing_v


@pytest.mark.parametrize("row", _UNIMPLEMENTED, ids=lambda row: row["id"])
def test_timer_and_flag_frames_are_rejected(
    row: _UnimplementedVariantCapture,
) -> None:
    """Timer/flag frames have valid TCL112 checksums but are outside scope."""
    raw = bytes.fromhex(row["expected_bytes"])
    assert len(raw) == 14
    assert raw[:5] == b"\x23\xcb\x26\x01\x00"
    assert sum(raw[:13]) & 0xFF == raw[13]
    assert Tcl112DletCommand.from_raw_timings(row["timings"]) is None
    assert Tcl112Command.from_raw_timings(row["timings"]) is None
