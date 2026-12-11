"""Verify YAP1F remote captures against the GreeYap1fCommand encoder and decoder."""

import json
from pathlib import Path
from typing import NotRequired, TypedDict

import pytest

from infrared_protocols.commands.gree_ac import (
    GreeAcFanSpeed,
    GreeAcMode,
    GreeYap1fCommand,
)

_FIXTURE = Path(__file__).parents[1] / "fixtures" / "gree_yap1f_captures.json"

_LEADER_MARK = 8796
_LEADER_SPACE = 4365
_BIT_MARK = 673
_BIT_ONE_SPACE = 1580
_BIT_ZERO_SPACE = 516
_BIT_TOLERANCE = 350
_BURST_GAP = 10000
_FRAME_A_BITS = 35
_FRAME_B_BITS = 32
_FIXED_A = "000000a0"
_FIXED_B = "000000a0"


class _CompleteCapture(TypedDict):
    id: str
    timings: list[int]
    expected_bytes: str
    vertical_position: NotRequired[int]


class _FragmentCapture(TypedDict):
    id: str
    timings: list[int]
    burst_lengths: list[int]


class _IntactPrimaryCapture(TypedDict):
    id: str
    primary_timings: list[int]
    expected_bytes: str
    vertical_position: int


_DATA = json.loads(_FIXTURE.read_text(encoding="utf-8"))
_COMPLETE: list[_CompleteCapture] = _DATA["complete"]
_FRAGMENTS: list[_FragmentCapture] = _DATA["fragments"]
_INTACT_PRIMARY: list[_IntactPrimaryCapture] = _DATA["intact_primary"]
_TIMINGS_BY_ID: dict[str, list[int]] = {
    item["id"]: item["timings"] for item in (*_COMPLETE, *_FRAGMENTS)
}


def _split_bursts(timings: list[int]) -> list[list[int]]:
    """Split raw timings into bursts at inter-burst spaces."""
    bursts = [[timings[0]]]
    for timing in timings[1:]:
        if timing < 0 and abs(timing) >= _BURST_GAP:
            bursts[-1].append(timing)
            bursts.append([])
        else:
            bursts[-1].append(timing)
    return [burst for burst in bursts if burst]


def _decode_frame(burst: list[int], *, leader: bool, bits: int) -> str | None:
    """Strictly decode one burst to a bitstring, or None on any bad timing."""
    if leader and (
        abs(burst[0] - _LEADER_MARK) > _BIT_TOLERANCE
        or abs(abs(burst[1]) - _LEADER_SPACE) > _BIT_TOLERANCE
    ):
        return None
    offset = 2 if leader else 0
    out: list[str] = []
    for index in range(bits):
        mark = burst[offset + 2 * index]
        space = abs(burst[offset + 2 * index + 1])
        if abs(mark - _BIT_MARK) > _BIT_TOLERANCE:
            return None
        if abs(space - _BIT_ZERO_SPACE) <= _BIT_TOLERANCE:
            out.append("0")
        elif abs(space - _BIT_ONE_SPACE) <= _BIT_TOLERANCE:
            out.append("1")
        else:
            return None
    return "".join(out)


def _frame_bytes(bits: str) -> bytes:
    """Pack a bitstring (transmission order) into bytes, LSB-first."""
    return bytes(
        sum((1 if bits[i + j] == "1" else 0) << j for j in range(8))
        for i in range(0, len(bits) - len(bits) % 8, 8)
    )


def _companion_tag(state_a: bytes) -> bytes:
    """Return the expected companion block A for a state block A."""
    tagged = bytearray(state_a)
    tagged[3] = (tagged[3] & ~0x10) | 0x20
    return bytes(tagged)


def _encoder_pair(command: GreeYap1fCommand) -> bytes:
    """Return the encoder's first-pair bytes for a command."""
    timings = command.get_raw_timings()
    assert len(timings) in (279, 419)
    frame_a = _decode_frame(timings[:74], leader=True, bits=_FRAME_A_BITS)
    frame_b = _decode_frame(timings[74 : 74 + 66], leader=False, bits=_FRAME_B_BITS)
    assert frame_a is not None and frame_b is not None
    return _frame_bytes(frame_a) + _frame_bytes(frame_b)


def _timings_for(capture_id: str) -> list[int]:
    return _TIMINGS_BY_ID[capture_id]


def _command_cool16(**overrides: object) -> GreeYap1fCommand:
    params: dict[str, object] = {
        "power": True,
        "mode": GreeAcMode.COOL,
        "temperature": 16,
        "fan": GreeAcFanSpeed.AUTO,
        "timer_hours": 9.0,
        "display": True,
        "anion": True,
        "blow": True,
        "display_temp": 0,
        "econo": True,
    }
    params.update(overrides)
    return GreeYap1fCommand(**params)  # type: ignore[arg-type]


_SWING_H_ACTIVE: dict[str, object] = {
    "swing_v": False,
    "swing_v_position": 0,
    "swing_h": True,
    "swing_h_position": 1,
}


_MAPPED_WITH_COMPANION = [
    pytest.param(
        "capture_002",
        "0980e95005c00084",
        _command_cool16(swing_v=False, swing_v_position=5),
        "000a00c2",
        id="econo_pos5",
    ),
    pytest.param(
        "capture_004",
        "0980e95005c00084",
        _command_cool16(swing_v=False, swing_v_position=5),
        "000a00c2",
        id="econo_pos5_repeat",
    ),
    pytest.param(
        "capture_005",
        "1980e95005c00080",
        _command_cool16(
            fan=GreeAcFanSpeed.LOW, econo=False, swing_v=False, swing_v_position=5
        ),
        "000a00c2",
        id="fan_low_pos5",
    ),
    pytest.param(
        "capture_006",
        "0980e95005c00084",
        _command_cool16(swing_v=False, swing_v_position=5),
        "000a00c2",
        id="econo_pos5_reapply",
    ),
    pytest.param(
        "capture_008",
        "4980e95001c00084",
        _command_cool16(swing_v=True, swing_v_position=1),
        "000a00c2",
        id="swing_v_sweep",
    ),
    pytest.param(
        "capture_009",
        "0980e95000c00084",
        _command_cool16(swing_v=False, swing_v_position=0),
        "ff0900b2",
        id="swing_v_off",
    ),
    pytest.param(
        "capture_010",
        "4980e95001c00084",
        _command_cool16(swing_v=True, swing_v_position=1),
        "ff0900b2",
        id="swing_v_sweep_on",
    ),
    pytest.param(
        "capture_017",
        "4980e95001c00084",
        _command_cool16(swing_v=True, swing_v_position=1),
        "ff0900b2",
        id="swing_v_wrap_sweep",
    ),
    pytest.param(
        "capture_018",
        "0980e95000c00084",
        _command_cool16(swing_v=False, swing_v_position=0),
        "ff0900b2",
        id="swing_v_park",
    ),
    pytest.param(
        "capture_019",
        "1980e95000c10080",
        _command_cool16(
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            swing_v=False,
            swing_v_position=0,
            display_temp=1,
        ),
        "ff0900b2",
        id="display_temp_1",
    ),
    pytest.param(
        "capture_020",
        "5980e95010c10090",
        _command_cool16(
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            **_SWING_H_ACTIVE,
            display_temp=1,
        ),
        "ff0900b2",
        id="swing_h_on",
    ),
    pytest.param(
        "capture_022",
        "5990e85010c20080",
        _command_cool16(
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            timer_hours=8.5,
            **_SWING_H_ACTIVE,
            display_temp=2,
        ),
        "fe0900a2",
        id="timer_8_5h_display_2",
    ),
    pytest.param(
        "capture_023",
        "5990e85010c00080",
        _command_cool16(
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            timer_hours=8.5,
            **_SWING_H_ACTIVE,
            display_temp=0,
        ),
        "fe0900a2",
        id="display_temp_0",
    ),
    pytest.param(
        "capture_024",
        "5990e85010c10080",
        _command_cool16(
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            timer_hours=8.5,
            **_SWING_H_ACTIVE,
            display_temp=1,
        ),
        "fe0900a2",
        id="display_temp_1_timer",
    ),
    pytest.param(
        "capture_025",
        "5990e85010c20080",
        _command_cool16(
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            timer_hours=8.5,
            **_SWING_H_ACTIVE,
            display_temp=2,
        ),
        "fe0900a2",
        id="display_temp_2_timer",
    ),
    pytest.param(
        "capture_027",
        "5990e85010c20080",
        _command_cool16(
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            timer_hours=8.5,
            **_SWING_H_ACTIVE,
            display_temp=2,
        ),
        "fe0900a2",
        id="ifeel_off",
    ),
    pytest.param(
        "capture_028",
        "5990685010c20080",
        _command_cool16(
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            timer_hours=8.5,
            **_SWING_H_ACTIVE,
            blow=False,
            display_temp=2,
        ),
        "fe0900a2",
        id="xfan_off",
    ),
    pytest.param(
        "capture_029",
        "5990e85010c20080",
        _command_cool16(
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            timer_hours=8.5,
            **_SWING_H_ACTIVE,
            display_temp=2,
        ),
        "fe0900a2",
        id="xfan_on",
    ),
    pytest.param(
        "capture_030",
        "5990c85010c20080",
        _command_cool16(
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            timer_hours=8.5,
            **_SWING_H_ACTIVE,
            display=False,
            display_temp=2,
        ),
        "fd0900a2",
        id="light_off",
    ),
    pytest.param(
        "capture_031",
        "5990e85010c20080",
        _command_cool16(
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            timer_hours=8.5,
            **_SWING_H_ACTIVE,
            display_temp=2,
        ),
        "fd0900a2",
        id="light_on",
    ),
    pytest.param(
        "capture_032",
        "5190a85010c20000",
        _command_cool16(
            power=False,
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            timer_hours=8.5,
            **_SWING_H_ACTIVE,
            anion=False,
            display_temp=2,
        ),
        "fd090022",
        id="power_off",
    ),
    pytest.param(
        "capture_035",
        "5990c85810c20000",
        _command_cool16(
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            timer_hours=8.5,
            temperature=60,
            is_fahrenheit=True,
            **_SWING_H_ACTIVE,
            display=False,
            display_temp=2,
        ),
        "fd090022",
        id="fahrenheit_60_light_off",
    ),
    pytest.param(
        "capture_038",
        "5190a85010c20000",
        _command_cool16(
            power=False,
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            timer_hours=8.5,
            **_SWING_H_ACTIVE,
            anion=False,
            display_temp=2,
        ),
        "fa090022",
        id="power_off_later",
    ),
]

_MAPPED_FOUR_BURST = [
    pytest.param(
        "capture_040",
        "5900e05010c20000",
        _command_cool16(
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            timer_hours=None,
            **_SWING_H_ACTIVE,
            display_temp=2,
        ),
        id="power_on_no_timer",
    ),
    pytest.param(
        "capture_041",
        "5900e05010c20000",
        _command_cool16(
            fan=GreeAcFanSpeed.LOW,
            econo=False,
            timer_hours=None,
            **_SWING_H_ACTIVE,
            display_temp=2,
        ),
        id="repress_no_timer",
    ),
    pytest.param(
        "capture_042",
        "1a09e05000c20090",
        GreeYap1fCommand(
            power=True,
            mode=GreeAcMode.DRY,
            temperature=25,
            fan=GreeAcFanSpeed.LOW,
            swing_v=False,
            swing_v_position=0,
            swing_h=False,
            swing_h_position=0,
            timer_hours=None,
            display=True,
            anion=True,
            blow=True,
            display_temp=2,
            econo=False,
        ),
        id="mode_dry_25",
    ),
]


@pytest.mark.parametrize(
    ("capture_id", "pair", "command", "companion_b"), _MAPPED_WITH_COMPANION
)
def test_mapped_timer_capture_matches_encoder(
    capture_id: str,
    pair: str,
    command: GreeYap1fCommand,
    companion_b: str,
) -> None:
    """Mapped 6-burst timer captures match state, companion tag, and fixed tail."""
    bursts = _split_bursts(_timings_for(capture_id))
    assert len(bursts) == 6
    state_a = _decode_frame(bursts[0], leader=True, bits=_FRAME_A_BITS)
    state_b = _decode_frame(bursts[1], leader=False, bits=_FRAME_B_BITS)
    companion_a = _decode_frame(bursts[2], leader=True, bits=_FRAME_A_BITS)
    companion_b_bits = _decode_frame(bursts[3], leader=False, bits=_FRAME_B_BITS)
    fixed_a = _decode_frame(bursts[4], leader=True, bits=_FRAME_A_BITS)
    fixed_b = _decode_frame(bursts[5], leader=False, bits=_FRAME_B_BITS)
    assert state_a is not None and state_b is not None
    assert companion_a is not None and companion_b_bits is not None
    assert fixed_a is not None and fixed_b is not None
    assert _frame_bytes(state_a) + _frame_bytes(state_b) == bytes.fromhex(pair)
    assert _frame_bytes(companion_a) == _companion_tag(bytes.fromhex(pair[:8]))
    assert _frame_bytes(companion_b_bits) == bytes.fromhex(companion_b)
    assert _frame_bytes(fixed_a) == bytes.fromhex(_FIXED_A)
    assert _frame_bytes(fixed_b) == bytes.fromhex(_FIXED_B)
    assert _encoder_pair(command) == bytes.fromhex(pair)


@pytest.mark.parametrize(("capture_id", "pair", "command"), _MAPPED_FOUR_BURST)
def test_mapped_four_burst_capture_matches_encoder(
    capture_id: str, pair: str, command: GreeYap1fCommand
) -> None:
    """Mapped 4-burst captures match encoder state and fixed tail."""
    bursts = _split_bursts(_timings_for(capture_id))
    assert len(bursts) == 4
    state_a = _decode_frame(bursts[0], leader=True, bits=_FRAME_A_BITS)
    state_b = _decode_frame(bursts[1], leader=False, bits=_FRAME_B_BITS)
    fixed_a = _decode_frame(bursts[2], leader=True, bits=_FRAME_A_BITS)
    fixed_b = _decode_frame(bursts[3], leader=False, bits=_FRAME_B_BITS)
    assert state_a is not None and state_b is not None
    assert fixed_a is not None and fixed_b is not None
    assert _frame_bytes(state_a) + _frame_bytes(state_b) == bytes.fromhex(pair)
    assert _frame_bytes(fixed_a) == bytes.fromhex(_FIXED_A)
    assert _frame_bytes(fixed_b) == bytes.fromhex(_FIXED_B)
    assert _encoder_pair(command) == bytes.fromhex(pair)


@pytest.mark.parametrize("row", _COMPLETE, ids=lambda row: row["id"])
def test_complete_capture_roundtrips_and_preserves_every_frame(
    row: _CompleteCapture,
) -> None:
    """Complete 4- and 6-burst captures decode and re-encode every burst."""
    timings = row["timings"]
    original = _split_bursts(timings)
    command = GreeYap1fCommand.from_raw_timings(timings)
    assert command is not None
    assert _encoder_pair(command) == bytes.fromhex(row["expected_bytes"])
    encoded = _split_bursts(command.get_raw_timings())
    assert len(encoded) == len(original)
    for index, (before, after) in enumerate(zip(original, encoded, strict=True)):
        leader = index % 2 == 0
        width = _FRAME_A_BITS if leader else _FRAME_B_BITS
        assert _decode_frame(before, leader=leader, bits=width) == _decode_frame(
            after, leader=leader, bits=width
        )


@pytest.mark.parametrize(
    "row",
    [row for row in _COMPLETE if "vertical_position" in row],
    ids=lambda row: row["id"],
)
def test_complete_capture_vertical_position(row: _CompleteCapture) -> None:
    """Decoded vertical vane position matches the labeled capture."""
    command = GreeYap1fCommand.from_raw_timings(row["timings"])
    assert command is not None
    assert command.swing_v_position == row.get("vertical_position")


@pytest.mark.parametrize("row", _FRAGMENTS, ids=lambda row: row["id"])
def test_damaged_capture_is_rejected(row: _FragmentCapture) -> None:
    """Damaged, clipped, or multi-press captures are rejected."""
    timings = row["timings"]
    assert [len(burst) for burst in _split_bursts(timings)] == row["burst_lengths"]
    assert GreeYap1fCommand.from_raw_timings(timings) is None


@pytest.mark.parametrize("row", _INTACT_PRIMARY, ids=lambda row: row["id"])
def test_intact_primary_pair_proves_position(row: _IntactPrimaryCapture) -> None:
    """Intact primary pairs decode and re-encode with a valid fixed continuation."""
    fixed = GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=22).get_raw_timings()[
        140:
    ]
    command = GreeYap1fCommand.from_raw_timings(row["primary_timings"] + fixed)
    assert command is not None
    assert command.swing_v_position == row.get("vertical_position")
    assert _encoder_pair(command) == bytes.fromhex(row["expected_bytes"])


@pytest.mark.parametrize(
    "row",
    [row for row in _COMPLETE if len(_split_bursts(row["timings"])) == 6],
    ids=lambda row: row["id"],
)
def test_companion_tag_rule_holds_for_clean_timer_captures(
    row: _CompleteCapture,
) -> None:
    """Clean 6-burst timer captures set bit 29 and clear bit 28 in companion A."""
    bursts = _split_bursts(row["timings"])
    state_a = _decode_frame(bursts[0], leader=True, bits=_FRAME_A_BITS)
    companion_a = _decode_frame(bursts[2], leader=True, bits=_FRAME_A_BITS)
    assert state_a is not None and companion_a is not None
    assert _frame_bytes(companion_a) == _companion_tag(_frame_bytes(state_a))


@pytest.mark.parametrize(
    ("capture_id", "expected_pair"),
    [
        pytest.param("capture_074", "4908a05011c20080", id="both_v1_h1"),
        pytest.param("capture_075", "0908a05013c20080", id="latched_off_v3_h1"),
        pytest.param("capture_150", "1906f050c9c20010", id="latched_off_v9_h12"),
        pytest.param("capture_154", "1906f050c9c20010", id="latched_off_v9_h12_repeat"),
        pytest.param("capture_158", "5906f050d9c20020", id="both_v9_h13"),
    ],
)
def test_captured_mixed_axis_and_latched_swing_states(
    capture_id: str, expected_pair: str
) -> None:
    """Real mixed-axis and latched horizontal captures decode and round-trip."""
    timings = _timings_for(capture_id)
    command = GreeYap1fCommand.from_raw_timings(timings)
    assert command is not None
    assert _encoder_pair(command) == bytes.fromhex(expected_pair)
    roundtrip = GreeYap1fCommand.from_raw_timings(command.get_raw_timings())
    assert roundtrip is not None
    assert (
        roundtrip.swing_v,
        roundtrip.swing_v_position,
        roundtrip.swing_h,
        roundtrip.swing_h_position,
    ) == (
        command.swing_v,
        command.swing_v_position,
        command.swing_h,
        command.swing_h_position,
    )


def test_negative_control_changes_encoded_bytes() -> None:
    """Changing a captured state changes its encoded primary-pair bytes."""
    timings = _timings_for("capture_051")
    command = GreeYap1fCommand.from_raw_timings(timings)
    assert command is not None
    assert _encoder_pair(command) == bytes.fromhex("4908f05010c20080")
    changed = GreeYap1fCommand(
        power=command.power,
        mode=command.mode,
        temperature=command.temperature,
        fan=command.fan,
        turbo=False,
        swing_v=command.swing_v,
        swing_v_position=command.swing_v_position,
        swing_h=command.swing_h,
        swing_h_position=command.swing_h_position,
    )
    assert _encoder_pair(changed) != bytes.fromhex("4908f05010c20080")
