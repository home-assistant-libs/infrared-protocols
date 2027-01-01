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
    Tcl112DletState,
    Tcl112DletVerticalSwing,
)

_FIXTURE = Path(__file__).parents[1] / "fixtures" / "tcl112_dlet_captures.json"


class _StateData(TypedDict):
    power: bool
    mode: str
    temperature: int
    fan: str
    swing_v: str


class _CompleteCapture(TypedDict):
    id: str
    expected_bytes: str
    state: _StateData
    timings: list[int]


class _UnimplementedCapture(TypedDict):
    id: str
    expected_bytes: str
    note: str
    timings: list[int]


_DATA = json.loads(_FIXTURE.read_text(encoding="utf-8"))
_COMPLETE: list[_CompleteCapture] = _DATA["complete"]
_UNIMPLEMENTED: list[_UnimplementedCapture] = _DATA["unimplemented_variants"]


@pytest.mark.parametrize("row", _COMPLETE, ids=lambda row: row["id"])
def test_complete_capture_decodes_and_rebuilds_exact_bytes(
    row: _CompleteCapture,
) -> None:
    """Every capture decodes to its expected state, rejects Tcl112, and rebuilds."""
    decoded = Tcl112DletCommand.from_raw_timings(row["timings"])
    assert decoded is not None
    assert decoded.data == bytes.fromhex(row["expected_bytes"])
    assert Tcl112Command.from_raw_timings(row["timings"]) is None

    expected = row["state"]
    state = decoded.state
    assert state == Tcl112DletState(
        power=expected["power"],
        mode=Tcl112DletMode[expected["mode"]],
        temperature=expected["temperature"],
        fan=Tcl112DletFanSpeed[expected["fan"]],
        swing_v=Tcl112DletVerticalSwing[expected["swing_v"]],
    )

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


@pytest.mark.parametrize("row", _UNIMPLEMENTED, ids=lambda row: row["id"])
def test_timer_and_flag_frames_are_rejected(row: _UnimplementedCapture) -> None:
    """Timer/flag frames have valid TCL112 checksums but are outside scope."""
    raw = bytes.fromhex(row["expected_bytes"])
    assert len(raw) == 14
    assert raw[:5] == b"\x23\xcb\x26\x01\x00"
    assert sum(raw[:13]) & 0xFF == raw[13]
    assert Tcl112DletCommand.from_raw_timings(row["timings"]) is None
    assert Tcl112Command.from_raw_timings(row["timings"]) is None
