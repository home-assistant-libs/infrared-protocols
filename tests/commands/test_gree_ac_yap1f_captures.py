"""Verify YAP1F remote captures against the GreeYap1fCommand encoder and decoder."""

import json
from pathlib import Path
from typing import NotRequired, TypedDict

import pytest

from infrared_protocols.commands.gree_ac import (
    GreeAcFanSpeed,
    GreeAcMode,
    GreeYap1fCommand,
    GreeYap1fHorizontalSwing,
    GreeYap1fVerticalSwing,
)

_FIXTURE = Path(__file__).parents[1] / "fixtures" / "gree_yap1f_captures.json"

_LEADER_MARK = 9000
_LEADER_SPACE = 4500
_BIT_MARK = 620
_BIT_ONE_SPACE = 1600
_BIT_ZERO_SPACE = 540
_TOLERANCE = 0.35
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


class _UnimplementedVariantCapture(TypedDict):
    id: str
    timings: list[int]
    state_bytes: str
    continuation_bytes: str
    note: str


class _FragmentCapture(TypedDict):
    id: str
    timings: list[int]
    burst_lengths: list[int]


_DATA = json.loads(_FIXTURE.read_text(encoding="utf-8"))
_COMPLETE: list[_CompleteCapture] = _DATA["complete"]
_UNIMPLEMENTED: list[_UnimplementedVariantCapture] = _DATA["unimplemented_variants"]
_FRAGMENTS: list[_FragmentCapture] = _DATA["fragments"]
_TIMINGS_BY_ID: dict[str, list[int]] = {
    item["id"]: item["timings"] for item in (*_COMPLETE, *_UNIMPLEMENTED, *_FRAGMENTS)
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


def _split_receiver_captures(
    timings: list[int], *, idle: int = 10000
) -> list[list[int]]:
    """Synthetically split a recorded complete press at a receiver idle timeout."""
    captures: list[list[int]] = []
    start = 0
    for index, duration in enumerate(timings):
        if duration <= -idle:
            captures.append([*timings[start:index], -idle])
            start = index + 1
    if start < len(timings):
        body = timings[start:]
        if body[-1] < 0:
            body = body[:-1]
        captures.append([*body, -idle])
    return captures


def _is_close(actual: int, expected: int) -> bool:
    margin = expected * _TOLERANCE
    return expected - margin <= actual <= expected + margin


def _decode_frame(burst: list[int], *, leader: bool, bits: int) -> str | None:
    """Strictly decode one burst to a bitstring, or None on any bad timing."""
    if leader and (
        burst[1] >= 0
        or not _is_close(burst[0], _LEADER_MARK)
        or not _is_close(-burst[1], _LEADER_SPACE)
    ):
        return None
    offset = 2 if leader else 0
    out: list[str] = []
    for index in range(bits):
        mark = burst[offset + 2 * index]
        raw_space = burst[offset + 2 * index + 1]
        if raw_space >= 0 or abs(mark - _BIT_MARK) > _BIT_TOLERANCE:
            return None
        space = -raw_space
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


def _pair_checksum(pair: bytes) -> int:
    """Compute the 4-bit Gree checksum nibble over an 8-byte pair."""
    total = (
        10
        + sum(value & 0xF for value in pair[:4])
        + sum(value >> 4 for value in pair[4:7])
    )
    return total & 0xF


def _encoder_pair(command: GreeYap1fCommand) -> bytes:
    """Return the encoder's first-pair bytes for a command."""
    timings = command.get_raw_timings()
    assert len(timings) == 279
    frame_a = _decode_frame(timings[:74], leader=True, bits=_FRAME_A_BITS)
    frame_b = _decode_frame(timings[74 : 74 + 66], leader=False, bits=_FRAME_B_BITS)
    assert frame_a is not None and frame_b is not None
    return _frame_bytes(frame_a) + _frame_bytes(frame_b)


def _timings_for(capture_id: str) -> list[int]:
    return _TIMINGS_BY_ID[capture_id]


_MAPPED_FOUR_BURST = [
    pytest.param(
        "capture_040",
        "5900e05010c20000",
        GreeYap1fCommand(
            power=True,
            mode=GreeAcMode.COOL,
            temperature=16,
            fan=GreeAcFanSpeed.LOW,
            swing_v=False,
            swing_v_position=GreeYap1fVerticalSwing.STOP,
            swing_h=True,
            swing_h_position=GreeYap1fHorizontalSwing.FULL_SWING,
            display=True,
            anion=True,
            blow=True,
        ),
        id="power_on_cool_16_swing_h",
    ),
    pytest.param(
        "capture_041",
        "5900e05010c20000",
        GreeYap1fCommand(
            power=True,
            mode=GreeAcMode.COOL,
            temperature=16,
            fan=GreeAcFanSpeed.LOW,
            swing_v=False,
            swing_v_position=GreeYap1fVerticalSwing.STOP,
            swing_h=True,
            swing_h_position=GreeYap1fHorizontalSwing.FULL_SWING,
            display=True,
            anion=True,
            blow=True,
        ),
        id="repress_cool_16_swing_h",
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
            swing_v_position=GreeYap1fVerticalSwing.STOP,
            swing_h=False,
            swing_h_position=GreeYap1fHorizontalSwing.STOP,
            display=True,
            anion=True,
            blow=True,
        ),
        id="mode_dry_25",
    ),
    pytest.param(
        "capture_102",
        "0108a05000c200f0",
        GreeYap1fCommand(
            power=False,
            mode=GreeAcMode.COOL,
            temperature=24,
            fan=GreeAcFanSpeed.AUTO,
            display=True,
            blow=True,
        ),
        id="power_off_retains_mode",
    ),
    pytest.param(
        "capture_108",
        "0107a05800c20060",
        GreeYap1fCommand(
            power=False,
            mode=GreeAcMode.COOL,
            temperature=73,
            is_fahrenheit=True,
            fan=GreeAcFanSpeed.AUTO,
            display=True,
            blow=True,
        ),
        id="fahrenheit_73_power_off",
    ),
    pytest.param(
        "capture_114",
        "0106b05000c200d0",
        GreeYap1fCommand(
            power=False,
            mode=GreeAcMode.COOL,
            temperature=22,
            fan=GreeAcFanSpeed.AUTO,
            turbo=True,
            display=True,
            blow=True,
        ),
        id="power_off_turbo_22",
    ),
    pytest.param(
        "capture_139",
        "1906f05006c20050",
        GreeYap1fCommand(
            power=True,
            mode=GreeAcMode.COOL,
            temperature=22,
            fan=GreeAcFanSpeed.LOW,
            swing_v=False,
            swing_v_position=GreeYap1fVerticalSwing.POSITION_5,
            turbo=True,
            display=True,
            blow=True,
            anion=True,
        ),
        id="fixed_vertical_position_5",
    ),
]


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
    decoded = GreeYap1fCommand.from_raw_timings(_timings_for(capture_id))
    assert decoded is not None
    assert (
        decoded.power,
        decoded.mode,
        decoded.temperature,
        decoded.is_fahrenheit,
        decoded.fan,
        decoded.swing_v,
        decoded.swing_v_position,
        decoded.swing_h,
        decoded.swing_h_position,
        decoded.turbo,
        decoded.display,
        decoded.blow,
        decoded.sleep,
        decoded.anion,
        decoded.fresh_air,
    ) == (
        command.power,
        command.mode,
        command.temperature,
        command.is_fahrenheit,
        command.fan,
        command.swing_v,
        command.swing_v_position,
        command.swing_h,
        command.swing_h_position,
        command.turbo,
        command.display,
        command.blow,
        command.sleep,
        command.anion,
        command.fresh_air,
    )


@pytest.mark.parametrize("row", _COMPLETE, ids=lambda row: row["id"])
def test_complete_capture_roundtrips_and_preserves_every_frame(
    row: _CompleteCapture,
) -> None:
    """Complete 4-burst captures decode and re-encode every burst."""
    timings = row["timings"]
    original = _split_bursts(timings)
    assert len(original) == 4
    command = GreeYap1fCommand.from_raw_timings(timings)
    assert command is not None
    assert _encoder_pair(command) == bytes.fromhex(row["expected_bytes"])
    encoded = _split_bursts(command.get_raw_timings())
    assert len(encoded) == 4
    frame_shapes = (
        (True, _FRAME_A_BITS),
        (False, _FRAME_B_BITS),
        (True, _FRAME_A_BITS),
        (False, _FRAME_B_BITS),
    )
    for before, after, (leader, width) in zip(
        original, encoded, frame_shapes, strict=True
    ):
        assert _decode_frame(before, leader=leader, bits=width) == _decode_frame(
            after, leader=leader, bits=width
        )


@pytest.mark.parametrize("row", _COMPLETE, ids=lambda row: row["id"])
def test_complete_captures_decode_when_split_at_default_idle(
    row: _CompleteCapture,
) -> None:
    """Real captures split at ESPHome's 10 ms default idle reassemble cleanly."""
    captures = _split_receiver_captures(row["timings"], idle=10000)
    assert len(captures) == 4
    command = GreeYap1fCommand.from_raw_captures(captures, idle=10000)
    assert command is not None
    assert _encoder_pair(command) == bytes.fromhex(row["expected_bytes"])


@pytest.mark.parametrize(
    "row",
    [row for row in _COMPLETE if "vertical_position" in row],
    ids=lambda row: row["id"],
)
def test_complete_capture_vertical_position(row: _CompleteCapture) -> None:
    """Decoded vertical vane position matches the labeled capture."""
    command = GreeYap1fCommand.from_raw_timings(row["timings"])
    vertical_position = row.get("vertical_position")
    assert command is not None
    assert vertical_position is not None
    assert command.swing_v_position is GreeYap1fVerticalSwing(vertical_position)


@pytest.mark.parametrize("row", _UNIMPLEMENTED, ids=lambda row: row["id"])
def test_unimplemented_variant_is_rejected(row: _UnimplementedVariantCapture) -> None:
    """Variant captures with unimplemented tails decode checksums but return None."""
    bursts = _split_bursts(row["timings"])
    assert len(bursts) == 4
    state_a = _decode_frame(bursts[0], leader=True, bits=_FRAME_A_BITS)
    state_b = _decode_frame(bursts[1], leader=False, bits=_FRAME_B_BITS)
    cont_a = _decode_frame(bursts[2], leader=True, bits=_FRAME_A_BITS)
    cont_b = _decode_frame(bursts[3], leader=False, bits=_FRAME_B_BITS)
    assert state_a is not None and state_b is not None
    assert cont_a is not None and cont_b is not None
    state_pair = _frame_bytes(state_a) + _frame_bytes(state_b)
    cont_pair = _frame_bytes(cont_a) + _frame_bytes(cont_b)
    assert state_pair == bytes.fromhex(row["state_bytes"])
    assert cont_pair == bytes.fromhex(row["continuation_bytes"])
    assert state_pair[7] >> 4 == _pair_checksum(state_pair)
    assert cont_pair[7] >> 4 == _pair_checksum(cont_pair)
    assert GreeYap1fCommand.from_raw_timings(row["timings"]) is None
    assert (
        GreeYap1fCommand.from_raw_captures(
            _split_receiver_captures(row["timings"], idle=10000), idle=10000
        )
        is None
    )


@pytest.mark.parametrize("row", _FRAGMENTS, ids=lambda row: row["id"])
def test_damaged_capture_is_rejected(row: _FragmentCapture) -> None:
    """Damaged, clipped, or multi-press captures are rejected."""
    timings = row["timings"]
    assert [len(burst) for burst in _split_bursts(timings)] == row["burst_lengths"]
    assert GreeYap1fCommand.from_raw_timings(timings) is None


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
    """Changing a single captured field changes only the expected bytes."""
    timings = _timings_for("capture_051")
    command = GreeYap1fCommand.from_raw_timings(timings)
    assert command is not None
    assert _encoder_pair(command) == bytes.fromhex("4908f05010c20080")
    changed = GreeYap1fCommand(
        power=command.power,
        mode=command.mode,
        temperature=command.temperature,
        is_fahrenheit=command.is_fahrenheit,
        fan=command.fan,
        swing_v=command.swing_v,
        swing_v_position=command.swing_v_position,
        swing_h=command.swing_h,
        swing_h_position=command.swing_h_position,
        turbo=False,
        display=command.display,
        blow=command.blow,
        sleep=command.sleep,
        anion=command.anion,
        fresh_air=command.fresh_air,
    )
    assert _encoder_pair(changed) == bytes.fromhex("4908e05010c20080")
