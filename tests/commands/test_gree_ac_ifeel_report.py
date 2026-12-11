"""Tests for the Gree YAP1F I-Feel temperature report."""

import json
from pathlib import Path

import pytest

from infrared_protocols.commands.gree_ac import GreeAcIFeelReport, GreeYap1fCommand

_FIXTURE = Path(__file__).parents[1] / "fixtures" / "gree_yap1f_captures.json"
_IFEEL_CAPTURES = json.loads(_FIXTURE.read_text(encoding="utf-8"))["ifeel_reports"]


def _bits(value: int) -> list[int]:
    return [(value >> i) & 1 for i in range(8)]


def _raw_with_temp(value: int) -> list[int]:
    timings = [5854, -2900]
    for bit in _bits(value) + _bits(0xA5):
        timings += [673, -1580 if bit else -516]
    timings.append(673)
    return timings


def test_golden_timings_for_27() -> None:
    """27 = 0x1B sent LSB-first, then 0xA5 LSB-first, then a bit mark."""
    expected = [5854, -2900]
    for bit in _bits(0x1B) + _bits(0xA5):
        expected += [673, -1580 if bit else -516]
    expected.append(673)
    command = GreeAcIFeelReport(temperature=27)
    assert command.get_raw_timings() == expected
    assert len(expected) == 35
    assert command.modulation == 38000


@pytest.mark.parametrize("temperature", [0, 27, 50])
def test_round_trip(temperature: int) -> None:
    """Encoding then decoding returns the same temperature."""
    timings = GreeAcIFeelReport(temperature=temperature).get_raw_timings()
    decoded = GreeAcIFeelReport.from_raw_timings(timings)
    assert decoded is not None
    assert decoded.temperature == temperature


@pytest.mark.parametrize("temperature", [-1, 51])
def test_invalid_temperature(temperature: int) -> None:
    """Out-of-range temperatures are rejected."""
    with pytest.raises(ValueError):
        GreeAcIFeelReport(temperature=temperature)


def test_decoder_rejects_malformed_bursts() -> None:
    """The decoder is strict about shape, leader, tag and range."""
    good = GreeAcIFeelReport(temperature=27).get_raw_timings()
    assert GreeAcIFeelReport.from_raw_timings(good[:-1]) is None
    assert GreeAcIFeelReport.from_raw_timings([*good, -20000]) is None
    wrong_leader = [8796, -4365, *good[2:]]
    assert GreeAcIFeelReport.from_raw_timings(wrong_leader) is None
    bad_tag = GreeAcIFeelReport(temperature=27).get_raw_timings()
    bad_tag[2 + 2 * 8 + 1] = -516  # byte1 bit0: 1 -> 0, tag 0xA4
    assert GreeAcIFeelReport.from_raw_timings(bad_tag) is None
    flipped = GreeAcIFeelReport(temperature=27).get_raw_timings()
    flipped[3] = -flipped[3]
    assert GreeAcIFeelReport.from_raw_timings(flipped) is None
    assert GreeAcIFeelReport.from_raw_timings(_raw_with_temp(0xFF)) is None
    assert GreeAcIFeelReport.from_raw_timings(_raw_with_temp(51)) is None
    assert GreeAcIFeelReport.from_raw_timings(_raw_with_temp(50)) is not None


@pytest.mark.parametrize(
    ("shift", "expected"),
    [pytest.param(300, 27, id="within-tolerance"), pytest.param(400, None, id="out")],
)
def test_uniform_mark_offset_is_consistent(shift: int, expected: int | None) -> None:
    """Data and trailing marks share one tolerance around the YAP1F mark."""
    timings = GreeAcIFeelReport(temperature=27).get_raw_timings()
    shifted = [t + shift if i % 2 == 0 and i >= 2 else t for i, t in enumerate(timings)]
    report = GreeAcIFeelReport.from_raw_timings(shifted)
    assert (report and report.temperature) == expected


@pytest.mark.parametrize("row", _IFEEL_CAPTURES, ids=lambda row: row["id"])
def test_captured_report_decodes_to_27(row: dict) -> None:
    """The captured report burst decodes to 27 deg C."""
    report = GreeAcIFeelReport.from_raw_timings(row["report_timings"])
    assert report is not None
    assert report.temperature == row["temperature"] == 27


@pytest.mark.parametrize("row", _IFEEL_CAPTURES, ids=lambda row: row["id"])
def test_captured_state_bursts_are_not_reports(row: dict) -> None:
    """Negative control: state frames are not reports."""
    assert GreeAcIFeelReport.from_raw_timings(row["state_timings"][:73]) is None


@pytest.mark.parametrize("row", _IFEEL_CAPTURES, ids=lambda row: row["id"])
def test_captured_state_frame_has_ifeel_set(row: dict) -> None:
    """Captured state frames preceding the report decode with ifeel=True."""
    command = GreeYap1fCommand.from_raw_timings(row["state_timings"])
    assert command is not None
    assert command.ifeel is True
