"""Tests for tcl112 protocol behavior."""

import pytest

from infrared_protocols.commands.tcl112 import (
    Tcl112Command,
    Tcl112DletCommand,
    Tcl112DletFanSpeed,
    Tcl112DletMode,
    Tcl112DletVerticalSwing,
    Tcl112FanSpeed,
    Tcl112Mode,
)


@pytest.mark.parametrize("temperature", [16, 16.5, 24.5, 30.5, 31])
def test_tcl_half_degree(temperature: float) -> None:
    """The half-degree bit and quiet fan code are independent fields."""
    sent = Tcl112Command(
        mode=Tcl112Mode.COOL, temperature=temperature, fan=Tcl112FanSpeed.QUIET
    )
    received = Tcl112Command.from_raw_timings(sent.get_raw_timings())
    assert received is not None
    assert received.state.temperature == temperature
    assert received.state.fan == Tcl112FanSpeed.QUIET


@pytest.mark.parametrize(
    "temperature",
    [
        pytest.param(15.5, id="too-low"),
        pytest.param(31.5, id="too-high"),
        pytest.param(24.25, id="quarter-degree"),
    ],
)
def test_fractional_temperature_limits(temperature: float) -> None:
    """Reject half-degree inputs outside the range and unsupported quarter degrees."""
    with pytest.raises(ValueError, match="temperature"):
        Tcl112Command(mode=Tcl112Mode.COOL, temperature=temperature)


def test_half_degree_quiet_wire_bytes() -> None:
    """Independent bytes pin the half-degree position and native quiet fan code."""
    command = Tcl112Command(
        mode=Tcl112Mode.COOL, temperature=24.5, fan=Tcl112FanSpeed.QUIET
    )
    assert command.data == bytes.fromhex("23cb2601002403074100000020a4")


def test_recorded_quiet_packet() -> None:
    """The remote capture's quiet code is accepted without requiring the fixed tail."""
    command = Tcl112Command(mode=Tcl112Mode.COOL, temperature=24)
    command.data = bytes.fromhex("23cb260100240307410000000084")
    received = Tcl112Command.from_raw_timings(command.get_raw_timings())
    assert received is not None
    assert received.state.temperature == 24
    assert received.state.fan is Tcl112FanSpeed.QUIET


def _dlet_sample() -> Tcl112DletCommand:
    return Tcl112DletCommand(
        mode=Tcl112DletMode.COOL,
        temperature=24,
        fan=Tcl112DletFanSpeed.LOW,
        swing_v=Tcl112DletVerticalSwing.SWING,
    )


def _bias_timings(timings: list[int], mark_delta: int, space_delta: int) -> list[int]:
    return [t + mark_delta if t > 0 else -(abs(t) + space_delta) for t in timings]


def test_dlet_mode_does_not_equal_tcl112_heat() -> None:
    """Plain Enum prevents wire value 0x01 from comparing equal to Tcl112Mode.HEAT."""
    assert Tcl112DletMode.FAN_ONLY != Tcl112Mode.HEAT


def test_dlet_and_standard_tcl112_reject_each_other() -> None:
    """The 3100 us and 4175 us TCL112 headers are mutually exclusive."""
    standard = Tcl112Command(mode=Tcl112Mode.COOL, temperature=24)
    dlet = _dlet_sample()
    assert Tcl112DletCommand.from_raw_timings(standard.get_raw_timings()) is None
    assert Tcl112Command.from_raw_timings(dlet.get_raw_timings()) is None


@pytest.mark.parametrize(
    ("mode", "temperature", "power", "fan", "swing_v", "expected_hex"),
    [
        pytest.param(
            Tcl112DletMode.AUTO,
            24,
            True,
            Tcl112DletFanSpeed.AUTO,
            Tcl112DletVerticalSwing.DEFAULT,
            "23cb260100240807000000000048",
            id="auto_24",
        ),
        pytest.param(
            Tcl112DletMode.COOL,
            21,
            True,
            Tcl112DletFanSpeed.AUTO,
            Tcl112DletVerticalSwing.DEFAULT,
            "23cb26010024030a000000000046",
            id="cool_21",
        ),
        pytest.param(
            Tcl112DletMode.DRY,
            24,
            True,
            Tcl112DletFanSpeed.AUTO,
            Tcl112DletVerticalSwing.DEFAULT,
            "23cb260100240207000000000042",
            id="dry_24",
        ),
        pytest.param(
            Tcl112DletMode.FAN_ONLY,
            24,
            True,
            Tcl112DletFanSpeed.HIGH,
            Tcl112DletVerticalSwing.DEFAULT,
            "23cb260100240107050000000046",
            id="fan_only_24_high",
        ),
        pytest.param(
            Tcl112DletMode.COOL,
            16,
            True,
            Tcl112DletFanSpeed.MEDIUM,
            Tcl112DletVerticalSwing.POSITION_1,
            "23cb26010024030f0b0000000056",
            id="cool_16_med_pos1",
        ),
        pytest.param(
            Tcl112DletMode.COOL,
            16,
            False,
            Tcl112DletFanSpeed.AUTO,
            Tcl112DletVerticalSwing.SWING,
            "23cb26010020030f38000000007f",
            id="power_off_retains_state",
        ),
        pytest.param(
            Tcl112DletMode.FAN_ONLY,
            24,
            False,
            Tcl112DletFanSpeed.LOW,
            Tcl112DletVerticalSwing.DEFAULT,
            "23cb26010020010702000000003f",
            id="power_off_fan_only_low",
        ),
        pytest.param(
            Tcl112DletMode.COOL,
            31,
            True,
            Tcl112DletFanSpeed.AUTO,
            Tcl112DletVerticalSwing.POSITION_5,
            "23cb260100240300280000000064",
            id="cool_31_pos5",
        ),
        pytest.param(
            Tcl112DletMode.COOL,
            16,
            True,
            Tcl112DletFanSpeed.AUTO,
            Tcl112DletVerticalSwing.POSITION_2,
            "23cb26010024030f10000000005b",
            id="cool_16_pos2",
        ),
        pytest.param(
            Tcl112DletMode.COOL,
            16,
            True,
            Tcl112DletFanSpeed.AUTO,
            Tcl112DletVerticalSwing.POSITION_3,
            "23cb26010024030f180000000063",
            id="cool_16_pos3",
        ),
        pytest.param(
            Tcl112DletMode.COOL,
            16,
            True,
            Tcl112DletFanSpeed.AUTO,
            Tcl112DletVerticalSwing.POSITION_4,
            "23cb26010024030f20000000006b",
            id="cool_16_pos4",
        ),
    ],
)
def test_dlet_encode_and_decode_known_bytes(
    mode: Tcl112DletMode,
    temperature: int,
    power: bool,
    fan: Tcl112DletFanSpeed,
    swing_v: Tcl112DletVerticalSwing,
    expected_hex: str,
) -> None:
    """Known D-LET payloads match independent expected bytes and round-trip."""
    command = Tcl112DletCommand(
        mode=mode,
        temperature=temperature,
        power=power,
        fan=fan,
        swing_v=swing_v,
    )
    assert command.data == bytes.fromhex(expected_hex)
    timings = command.get_raw_timings()
    assert timings[:2] == [4175, -1632]
    assert timings[-1] == -1632
    decoded = Tcl112DletCommand.from_raw_timings(timings)
    assert decoded is not None
    assert decoded.data == command.data
    state = decoded.state
    assert state.power is power
    assert state.mode is mode
    assert state.temperature == temperature
    assert type(state.temperature) is int
    assert state.fan is fan
    assert state.swing_v is swing_v


@pytest.mark.parametrize("scale", [0.85, 1.15])
def test_dlet_timing_scaling_accepted(scale: float) -> None:
    """Decode scaled D-LET frames within tolerance with exact state fields."""
    command = _dlet_sample()
    scaled = [round(t * scale) for t in command.get_raw_timings()]
    decoded = Tcl112DletCommand.from_raw_timings(scaled)
    assert decoded is not None
    assert decoded.data == command.data
    assert decoded.state == command.state


@pytest.mark.parametrize("scale", [0.7, 1.3])
def test_dlet_timing_scaling_rejected(scale: float) -> None:
    """Reject D-LET frames scaled outside receiver tolerance."""
    scaled = [round(t * scale) for t in _dlet_sample().get_raw_timings()]
    assert Tcl112DletCommand.from_raw_timings(scaled) is None


@pytest.mark.parametrize(("mark_delta", "space_delta"), [(120, -120), (-120, 120)])
def test_dlet_fixed_mark_space_bias_accepted(mark_delta: int, space_delta: int) -> None:
    """Accept typical IR receiver pulse-width bias in both directions."""
    command = _dlet_sample()
    biased = _bias_timings(command.get_raw_timings(), mark_delta, space_delta)
    decoded = Tcl112DletCommand.from_raw_timings(biased)
    assert decoded is not None
    assert decoded.data == command.data


@pytest.mark.parametrize(
    "temperature",
    [
        pytest.param(15, id="below-min"),
        pytest.param(32, id="above-max"),
    ],
)
def test_dlet_rejects_invalid_temperatures(temperature: int) -> None:
    """Reject out-of-range temperatures."""
    with pytest.raises(ValueError, match="temperature"):
        Tcl112DletCommand(mode=Tcl112DletMode.COOL, temperature=temperature)


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param("23cb260100240307000000000044", id="bad_checksum"),
        pytest.param("23cb260101240307000000000044", id="bad_signature"),
        pytest.param("23cb26010000030700000000001f", id="b5_base_bit_cleared"),
        pytest.param("23cb2601002c030700000000004b", id="off_timer_flag"),
        pytest.param("23cb260100241307000000000053", id="b6_upper_nibble"),
        pytest.param("23cb2601002408970000000000d8", id="b7_upper_nibble"),
        pytest.param("23cb260100240307400000000083", id="b8_bit6_set"),
        pytest.param("23cb260100240707000000000047", id="invalid_mode_7"),
        pytest.param("23cb260100240307040000000047", id="invalid_fan_4"),
        pytest.param("23cb260100240307300000000073", id="invalid_swing_30"),
        pytest.param("23cb260100240307000600000049", id="b9_timer_nonzero"),
        pytest.param("23cb260100240307000000002063", id="b12_half_degree_set"),
    ],
)
def test_dlet_parse_rejects_invalid_payloads(payload: str) -> None:
    """Reject bad checksums, signatures, timer/flag bits, and invalid enums."""
    with pytest.raises(ValueError):
        Tcl112DletCommand.parse(bytes.fromhex(payload))


@pytest.mark.parametrize(
    "case",
    [
        pytest.param("truncate_final_mark", id="truncate_final_mark"),
        pytest.param("truncate_mid_frame", id="truncate_mid_frame"),
        pytest.param("inverted_polarity", id="inverted_polarity"),
        pytest.param("extra_pulses", id="extra_pulses"),
        pytest.param("short_trailing_idle", id="short_trailing_idle"),
        pytest.param("bit_space_at_midpoint", id="bit_space_at_midpoint"),
    ],
)
def test_dlet_from_raw_timings_rejects_invalid_frames(case: str) -> None:
    """Reject truncation, inverted polarity, extra pulses, and ambiguous bit spaces."""
    timings = _dlet_sample().get_raw_timings()
    midpoint_bit = timings.copy()
    midpoint_bit[3] = -820
    cases = {
        "truncate_final_mark": timings[:-2],
        "truncate_mid_frame": timings[:80],
        "inverted_polarity": [-t for t in timings],
        "extra_pulses": [*timings, 593, -396],
        "short_trailing_idle": [*timings[:-1], -500],
        "bit_space_at_midpoint": midpoint_bit,
    }
    assert Tcl112DletCommand.from_raw_timings(cases[case]) is None


@pytest.mark.parametrize(
    "tail",
    [
        pytest.param([], id="no_trailing_idle"),
        pytest.param([-10000], id="default_idle_10ms"),
        pytest.param([-65500], id="long_idle_65ms"),
    ],
)
def test_dlet_trailing_idle_variants_accepted(tail: list[int]) -> None:
    """Accept captures ending on the stop mark or any receiver idle space."""
    command = _dlet_sample()
    timings = [*command.get_raw_timings()[:-1], *tail]
    decoded = Tcl112DletCommand.from_raw_timings(timings)
    assert decoded is not None
    assert decoded.data == command.data


@pytest.mark.parametrize("idle", [3000, 10000, 65500])
def test_dlet_from_raw_captures_single_burst(idle: int) -> None:
    """Accept a single-burst press across custom receiver idle timeouts."""
    command = _dlet_sample()
    decoded = Tcl112DletCommand.from_raw_captures(
        [command.get_raw_timings()], idle=idle
    )
    assert decoded is not None
    assert decoded.data == command.data


def test_dlet_from_raw_captures_rejects_empty_split_and_short_idle() -> None:
    """Reject empty captures, unexpectedly split single-frame presses, and tiny idle."""
    timings = _dlet_sample().get_raw_timings()
    assert Tcl112DletCommand.from_raw_captures([]) is None
    assert Tcl112DletCommand.from_raw_captures([timings[:10], timings[10:]]) is None
    with pytest.raises(ValueError, match="idle"):
        Tcl112DletCommand.from_raw_captures([timings], idle=2999)


def test_dlet_state_reflects_mutated_payload() -> None:
    """Mutating data updates the decoded state dynamically."""
    command = _dlet_sample()
    command.data = bytes.fromhex("23cb26010020010702000000003f")
    state = command.state
    assert state.power is False
    assert state.mode is Tcl112DletMode.FAN_ONLY
    assert state.fan is Tcl112DletFanSpeed.LOW
