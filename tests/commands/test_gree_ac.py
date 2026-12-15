"""Tests for the Gree air-conditioner IR command."""

import pytest

from infrared_protocols.commands.gree_ac import (
    MAX_TEMP_F,
    MIN_TEMP_F,
    GreeAcCommand,
    GreeAcFanSpeed,
    GreeAcFreshAir,
    GreeAcMode,
    GreeYap1fCommand,
    GreeYap1fHorizontalSwing,
    GreeYap1fVerticalSwing,
)

# Physical-layer constants are duplicated here rather than imported
# so the tests are independent
_FRAME_A_BITS = 35
_FRAME_B_BITS = 32
_LEADER_MARK = 9000
_LEADER_SPACE = 4500
_BIT_MARK = 620
_BIT_ONE_SPACE = 1600
_BIT_ZERO_SPACE = 540
_FRAME_GAP = 19980
_CHECKSUM_BASE = 10

_ONE_THRESHOLD = (_BIT_ONE_SPACE + _BIT_ZERO_SPACE) // 2

# Leader (2) + block A bit pairs + block A end mark.
_MID_GAP_INDEX = 2 + 2 * _FRAME_A_BITS + 1
_FRAME_B_START = _MID_GAP_INDEX + 1
_FRAME_B_END_MARK_INDEX = _FRAME_B_START + 2 * _FRAME_B_BITS

# Each entry is the (block A, block B) bitstrings in transmission order:
# index 0 is the first bit on the wire, exactly as the remote sends them.
_CAPTURED = {
    "cool_24_baseline": (
        "10010000000100000000010000001010010",
        "00000000000001000000000000001011",
    ),
    "cool_16_swing_both": (
        "10010010000000000000010000001010010",
        "10001000000001000000000000000110",
    ),
    "cool_30_swing_both": (
        "10010010011100000000010000001010010",
        "10001000000001000000000000000010",
    ),
    "dry_24": (
        "01011000000100000000010000001010010",
        "00000000000001000000000000000111",
    ),
    "heat_25": (
        "00110000100100000000010000001010010",
        "00000000000001000000000000001000",
    ),
    "auto_25": (
        "00010000100100000000010000001010010",
        "00000000000001000000000000001011",
    ),
    "power_off_swing_both": (
        "10000010000100000000010000001010010",
        "10001000000001000000000000000110",
    ),
    "cool_25_hswing": (
        "10010010100100000000010000001010010",
        "00001000000001000000000000001111",
    ),
    "cool_25_vswing": (
        "10010010100100000000010000001010010",
        "10000000000001000000000000000111",
    ),
    "cool_24_fan_low": (
        "10011000000100000000010000001010010",
        "00000000000001000000000000001011",
    ),
    "cool_24_fan_medium_swing_both": (
        "10010110000100000000010000001010010",
        "10001000000001000000000000000111",
    ),
    "cool_24_fan_high_swing_both": (
        "10011110000100000000010000001010010",
        "10001000000001000000000000000111",
    ),
}


def _bits_to_int_lsb(bits: str, start: int, width: int) -> int:
    return sum((1 if bits[start + i] == "1" else 0) << i for i in range(width))


def _extract_frames(timings: list[int]) -> tuple[str, str]:
    """Pull the block A and block B bitstrings back out of raw timings."""
    frame_a = "".join(
        "1" if abs(timings[3 + 2 * i]) > _ONE_THRESHOLD else "0"
        for i in range(_FRAME_A_BITS)
    )
    frame_b = "".join(
        "1" if abs(timings[_FRAME_B_START + 1 + 2 * i]) > _ONE_THRESHOLD else "0"
        for i in range(_FRAME_B_BITS)
    )
    return frame_a, frame_b


def _build_timings(frame_a: str, frame_b: str) -> list[int]:
    """Build raw timings from two bitstrings without going through the encoder."""
    timings = [_LEADER_MARK, -_LEADER_SPACE]
    for bit in frame_a:
        timings += [_BIT_MARK, -(_BIT_ONE_SPACE if bit == "1" else _BIT_ZERO_SPACE)]
    timings += [_BIT_MARK, -_FRAME_GAP]
    for bit in frame_b:
        timings += [_BIT_MARK, -(_BIT_ONE_SPACE if bit == "1" else _BIT_ZERO_SPACE)]
    timings += [_BIT_MARK, -_FRAME_GAP]
    return timings


def _frame_a_space(index: int) -> int:
    """Return the timing index of the space for block A data bit ``index``."""
    return 3 + 2 * index


def _frame_b_space(index: int) -> int:
    """Return the timing index of the space for block B data bit ``index``."""
    return _FRAME_B_START + 1 + 2 * index


def _command_for(label: str) -> GreeAcCommand:
    """Build the command whose state matches a captured frame."""
    a, b = _CAPTURED[label]
    return GreeAcCommand(
        power=a[3] == "1",
        mode=GreeAcMode(_bits_to_int_lsb(a, 0, 3)),
        temperature=_bits_to_int_lsb(a, 8, 4) + 16,
        fan=GreeAcFanSpeed(_bits_to_int_lsb(a, 4, 2)),
        swing_v=b[0] == "1",
        swing_h=b[4] == "1",
        turbo=a[20] == "1",
        display=a[21] == "1",
        blow=a[23] == "1",
    )


def test_encode_timing_values() -> None:
    """Pin the physical layer: leader, bit mark, and the two bit spaces."""
    timings = GreeAcCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()

    assert timings[:2] == [9000, -4500]
    assert timings[2::2].count(620) > 0
    marks = [t for t in timings if t > 0]
    assert set(marks) == {9000, 620}
    spaces = {abs(t) for t in timings if t < 0}
    assert spaces == {4500, 1600, 540, 19980}


def _retime_to_variant(timings: list[int]) -> list[int]:
    """Re-render these timings at the other pulse lengths Gree remotes emit."""
    marks = {620: 562}
    spaces = {1600: 1687, 540: 562, 19980: 20100}
    return [
        marks.get(value, value) if value > 0 else -spaces.get(-value, -value)
        for value in timings
    ]


@pytest.mark.parametrize("label", list(_CAPTURED))
def test_decode_accepts_variant_pulse_lengths(label: str) -> None:
    """Decode a frame whose pulses sit at the far end of the bit window."""
    expected = _command_for(label)
    timings = _retime_to_variant(expected.get_raw_timings())

    result = GreeAcCommand.from_raw_timings(timings)

    assert result is not None
    assert result.mode == expected.mode
    assert result.temperature == expected.temperature
    assert result.power == expected.power
    assert result.fan == expected.fan


# Heat 24 °C, fan auto, vertical swing, as received from a YB1F2 remote: pulses
# jitter around the nominal lengths, and block B sets bit 27, which the encoder
# never does.
_YB1F2_HEAT_24 = [
    9098, -4549, 631, -579, 631, -579, 631, -1683, 657, -1683, 631, -579, 631, -579,
    631, -1683, 657, -579, 631, -579, 631, -579, 631, -579, 631, -1683, 657, -579, 631,
    -579, 631, -579, 631, -552, 657, -579, 631, -552, 657, -552, 657, -579, 631, -579,
    631, -1683, 631, -579, 631, -579, 657, -579, 631, -552, 657, -579, 631, -579, 631,
    -1683, 631, -579, 631, -1683, 631, -579, 631, -579, 631, -1683, 631, -579, 631,
    -20248, 631, -1683, 657, -552, 657, -579, 631, -579, 657, -552, 631, -579, 631,
    -579, 631, -579, 631, -579, 631, -579, 631, -579, 631, -579, 631, -579, 631, -1683,
    631, -579, 657, -552, 631, -579, 631, -579, 631, -579, 631, -579, 631, -579, 631,
    -579, 657, -552, 631, -579, 631, -579, 631, -579, 631, -579, 631, -1683, 631, -579,
    631, -579, 631, -579, 631, -579, 631,
]  # fmt: skip

# Fan only, as received from a YT1F remote: block B leaves bit 13 clear, which the
# encoder always sets.
_YT1F_FAN_24_ON = [
    8944, -4447, 650, -1634, 651, -1634, 650, -545, 650, -1635, 651, -544, 651, -546,
    649, -545, 650, -546, 650, -545, 651, -545, 650, -545, 650, -1634, 650, -546, 651,
    -544, 650, -545, 651, -545, 650, -546, 650, -545, 650, -546, 649, -546, 650, -545,
    650, -1635, 650, -1635, 649, -546, 650, -546, 649, -546, 650, -545, 650, -545, 650,
    -1635, 650, -545, 650, -1635, 650, -546, 650, -545, 650, -1635, 649, -546, 650,
    -19857, 650, -546, 650, -545, 650, -545, 650, -546, 650, -545, 650, -545, 651, -545,
    650, -545, 650, -546, 650, -545, 650, -546, 650, -545, 650, -545, 650, -546, 650,
    -546, 650, -545, 650, -546, 649, -546, 650, -545, 650, -546, 650, -545, 650, -546,
    649, -546, 650, -546, 649, -546, 650, -545, 650, -546, 650, -545, 650, -1634, 650,
    -546, 649, -1636, 649, -1635, 649,
]  # fmt: skip
_YT1F_FAN_26_OFF = [
    8944, -4447, 650, -1634, 651, -1634, 650, -545, 650, -545, 651, -545, 650, -546,
    650, -545, 650, -546, 649, -545, 651, -1634, 651, -545, 650, -1634, 650, -546, 650,
    -545, 650, -546, 650, -545, 650, -546, 650, -545, 650, -545, 650, -546, 650, -545,
    650, -1635, 650, -545, 650, -546, 650, -545, 650, -546, 649, -546, 650, -546, 649,
    -1635, 649, -546, 651, -1634, 650, -545, 650, -546, 649, -1636, 649, -546, 650,
    -19857, 650, -545, 651, -545, 650, -546, 650, -544, 651, -545, 650, -545, 651, -545,
    650, -545, 651, -545, 651, -544, 651, -544, 651, -545, 650, -546, 650, -545, 650,
    -545, 650, -546, 650, -545, 650, -546, 649, -546, 650, -547, 649, -545, 650, -546,
    649, -546, 650, -545, 650, -546, 650, -545, 650, -545, 650, -546, 650, -1635, 649,
    -1635, 650, -1635, 649, -546, 649,
]  # fmt: skip


@pytest.mark.parametrize(
    ("timings", "expected"),
    [
        pytest.param(
            _YB1F2_HEAT_24,
            GreeAcCommand(mode=GreeAcMode.HEAT, temperature=24, swing_v=True),
            id="yb1f2_heat_24",
        ),
        pytest.param(
            _YT1F_FAN_24_ON,
            GreeAcCommand(mode=GreeAcMode.FAN_ONLY, temperature=24, anion=True),
            id="yt1f_fan_24_on",
        ),
        pytest.param(
            _YT1F_FAN_26_OFF,
            GreeAcCommand(power=False, mode=GreeAcMode.FAN_ONLY, temperature=26),
            id="yt1f_fan_26_off",
        ),
    ],
)
def test_decode_remote_capture(timings: list[int], expected: GreeAcCommand) -> None:
    """A raw remote capture decodes to its state and re-encodes with bit 13 set."""
    result = GreeAcCommand.from_raw_timings(timings)

    assert result is not None
    assert vars(result) == vars(expected)
    _, frame_b = _extract_frames(result.get_raw_timings())
    assert frame_b[13] == "1"


@pytest.mark.parametrize("label", list(_CAPTURED))
def test_encode_matches_captured_frames(label: str) -> None:
    """The encoder reproduces frames captured from a physical remote, bit for bit."""
    frame_a, frame_b = _extract_frames(_command_for(label).get_raw_timings())

    assert (frame_a, frame_b) == _CAPTURED[label]


@pytest.mark.parametrize("label", list(_CAPTURED))
def test_decode_captured_frames(label: str) -> None:
    """A captured frame decodes back to the state it was sent with."""
    expected = _command_for(label)
    result = GreeAcCommand.from_raw_timings(expected.get_raw_timings())

    assert result is not None
    assert result.power is expected.power
    assert result.mode is expected.mode
    assert result.temperature == expected.temperature
    assert result.fan is expected.fan
    assert result.swing_v is expected.swing_v
    assert result.swing_h is expected.swing_h
    assert result.turbo is expected.turbo
    assert result.display is expected.display
    assert result.blow is expected.blow


def test_swing_v_and_h_share_frame_a_bit() -> None:
    """Block A carries a single swing bit; block B distinguishes v from h."""
    v_only = _extract_frames(
        GreeAcCommand(
            mode=GreeAcMode.COOL, temperature=24, swing_v=True
        ).get_raw_timings()
    )
    h_only = _extract_frames(
        GreeAcCommand(
            mode=GreeAcMode.COOL, temperature=24, swing_h=True
        ).get_raw_timings()
    )

    assert v_only[0] == h_only[0]  # block A identical
    assert v_only[1] != h_only[1]  # block B differs


def test_horizontal_swing_changes_checksum_vertical_does_not() -> None:
    """Only horizontal swing enters the checksum."""
    base = _extract_frames(
        GreeAcCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    )[1]
    v = _extract_frames(
        GreeAcCommand(
            mode=GreeAcMode.COOL, temperature=24, swing_v=True
        ).get_raw_timings()
    )[1]
    h = _extract_frames(
        GreeAcCommand(
            mode=GreeAcMode.COOL, temperature=24, swing_h=True
        ).get_raw_timings()
    )[1]

    assert base[28:] == v[28:]
    assert base[28:] != h[28:]


@pytest.mark.parametrize(
    ("power", "mode", "temperature", "fan", "swing_v", "swing_h", "turbo", "blow"),
    [
        pytest.param(
            True,
            GreeAcMode.COOL,
            16,
            GreeAcFanSpeed.AUTO,
            False,
            False,
            False,
            False,
            id="cool_min",
        ),
        pytest.param(
            True,
            GreeAcMode.DRY,
            30,
            GreeAcFanSpeed.HIGH,
            True,
            True,
            True,
            True,
            id="dry_max_all_on",
        ),
        pytest.param(
            False,
            GreeAcMode.FAN_ONLY,
            23,
            GreeAcFanSpeed.MEDIUM,
            True,
            False,
            False,
            True,
            id="off_fanonly",
        ),
        pytest.param(
            True,
            GreeAcMode.COOL,
            21,
            GreeAcFanSpeed.LOW,
            False,
            True,
            True,
            False,
            id="cool_hswing_turbo",
        ),
    ],
)
def test_roundtrip(
    power: bool,
    mode: GreeAcMode,
    temperature: int,
    fan: GreeAcFanSpeed,
    swing_v: bool,
    swing_h: bool,
    turbo: bool,
    blow: bool,
) -> None:
    """Every encodable state decodes back to the settings it was built from."""
    cmd = GreeAcCommand(
        power=power,
        mode=mode,
        temperature=temperature,
        fan=fan,
        swing_v=swing_v,
        swing_h=swing_h,
        turbo=turbo,
        blow=blow,
    )
    result = GreeAcCommand.from_raw_timings(cmd.get_raw_timings())

    assert result is not None
    assert result.power is power
    assert result.mode is mode
    assert result.temperature == temperature
    assert result.fan is fan
    assert result.swing_v is swing_v
    assert result.swing_h is swing_h
    assert result.turbo is turbo
    assert result.blow is blow


def test_default_modulation() -> None:
    """The command defaults to 38 kHz and sends a single command."""
    cmd = GreeAcCommand(mode=GreeAcMode.COOL, temperature=24)

    assert cmd.modulation == 38000
    assert cmd.repeat_count == 0


@pytest.mark.parametrize(
    "temperature",
    [
        pytest.param(15, id="below_min"),
        pytest.param(31, id="above_max"),
        pytest.param(0, id="zero"),
    ],
)
def test_temperature_out_of_range(temperature: int) -> None:
    """A temperature outside 16..30 is rejected."""
    with pytest.raises(ValueError, match="out of range"):
        GreeAcCommand(mode=GreeAcMode.COOL, temperature=temperature)


def test_decode_returns_none_for_short_timings() -> None:
    """A truncated frame is rejected."""
    timings = GreeAcCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()

    assert GreeAcCommand.from_raw_timings(timings[:100]) is None


@pytest.mark.parametrize(
    ("index", "value"),
    [
        pytest.param(0, 3000, id="leader_mark"),
        pytest.param(1, -1650, id="leader_space"),
    ],
)
def test_decode_returns_none_for_invalid_leader(index: int, value: int) -> None:
    """A frame with a leader outside tolerance is rejected."""
    timings = GreeAcCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    timings[index] = value

    assert GreeAcCommand.from_raw_timings(timings) is None


def test_decode_returns_none_for_bad_checksum() -> None:
    """A frame whose checksum does not match its state is rejected."""
    timings = GreeAcCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    # Bit 28 of block B is a one here; forcing it to a zero corrupts the checksum.
    timings[_frame_b_space(28)] = -_BIT_ZERO_SPACE

    assert GreeAcCommand.from_raw_timings(timings) is None


def test_decode_returns_none_for_nec_signal() -> None:
    """A standard NEC signal (no second frame) is rejected."""
    timings = [9000, -4500]
    for _ in range(32):
        timings += [562, -1687]
    timings.append(562)

    assert GreeAcCommand.from_raw_timings(timings) is None


@pytest.mark.parametrize(
    ("space_index", "space_value"),
    [
        pytest.param(_frame_a_space(28), -_BIT_ZERO_SPACE, id="trailer_bit_28_cleared"),
        pytest.param(_frame_a_space(30), -_BIT_ZERO_SPACE, id="trailer_bit_30_cleared"),
        pytest.param(_frame_a_space(33), -_BIT_ZERO_SPACE, id="trailer_bit_33_cleared"),
        pytest.param(_frame_a_space(2), -_BIT_ONE_SPACE, id="mode_field_undefined"),
    ],
)
def test_decode_returns_none_for_corrupted_bit(
    space_index: int, space_value: int
) -> None:
    """A cleared marker bit or an out-of-range mode field is rejected."""
    timings = GreeAcCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    timings[space_index] = space_value

    assert GreeAcCommand.from_raw_timings(timings) is None


def test_decode_returns_none_for_decoded_temperature_out_of_range() -> None:
    """A temperature field that decodes above the max is rejected."""
    timings = GreeAcCommand(mode=GreeAcMode.COOL, temperature=30).get_raw_timings()
    # 30 °C encodes temp field 14 (bits 8-11); setting bit 8 makes it 15 -> 31 °C.
    timings[_frame_a_space(8)] = -_BIT_ONE_SPACE

    assert GreeAcCommand.from_raw_timings(timings) is None


def test_decode_returns_none_for_bad_data_bit() -> None:
    """A data bit whose mark is out of tolerance is rejected."""
    timings = GreeAcCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    timings[2] = 3000  # first block A bit mark, far from the 620 nominal

    assert GreeAcCommand.from_raw_timings(timings) is None


@pytest.mark.parametrize(
    "index",
    [
        pytest.param(2 + 2 * _FRAME_A_BITS, id="block_a"),
        pytest.param(_FRAME_B_END_MARK_INDEX, id="block_b"),
    ],
)
def test_decode_returns_none_for_bad_end_mark(index: int) -> None:
    """A block whose terminating mark is out of tolerance is rejected."""
    timings = GreeAcCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    timings[index] = 3000

    assert GreeAcCommand.from_raw_timings(timings) is None


@pytest.mark.parametrize(
    "gap",
    [
        pytest.param(-_BIT_ONE_SPACE, id="too_short"),
        pytest.param(-60000, id="too_long"),
        pytest.param(_FRAME_GAP, id="mark_not_space"),
    ],
)
def test_decode_returns_none_for_bad_mid_frame_gap(gap: int) -> None:
    """A frame whose mid-frame gap is not the expected long space is rejected."""
    timings = GreeAcCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    timings[_MID_GAP_INDEX] = gap

    assert GreeAcCommand.from_raw_timings(timings) is None


# Captured by switching one axis off while both were swinging. Block A's swing bit is
# clear while block B still carries the other axis, so these cannot be produced by the
# encoder and are decode-only.
_CAPTURED_LATCHED_SWING = {
    "v_off_from_both": (
        "10010000000100000000010000001010010",
        "00001000000001000000000000000111",
    ),
    "h_off_from_both": (
        "10010000000100000000010000001010010",
        "10000000000001000000000000001011",
    ),
}


@pytest.mark.parametrize("label", list(_CAPTURED_LATCHED_SWING))
def test_decode_latched_swing_bits_read_as_off(label: str) -> None:
    """Block B's swing bits only count while block A says something is swinging."""
    frame_a, frame_b = _CAPTURED_LATCHED_SWING[label]
    result = GreeAcCommand.from_raw_timings(_build_timings(frame_a, frame_b))

    assert result is not None
    assert result.swing_v is False
    assert result.swing_h is False


def _checksum(frame_a: str, frame_b: str) -> int:
    """Recompute the checksum nibble here rather than importing the module's."""
    total = _CHECKSUM_BASE
    total += sum(_bits_to_int_lsb(frame_a, 8 * i, 4) for i in range(4))
    total += sum(_bits_to_int_lsb(frame_b, 8 * i + 4, 4) for i in range(3))
    return total & 0xF


def _set_bits(frame: str, start: int, width: int, value: int) -> str:
    """Return the bitstring with a LSB-first field overwritten."""
    bits = list(frame)
    for i in range(width):
        bits[start + i] = "1" if (value >> i) & 1 else "0"
    return "".join(bits)


def _timings_with_block_a_field(start: int, width: int, value: int) -> list[int]:
    """Build a cool/24 frame with one block A field overwritten and a valid checksum.

    Fixing the checksum keeps these frames rejected for the field under test rather
    than for the checksum that overwriting it would otherwise break.
    """
    frame_a, frame_b = _extract_frames(
        GreeAcCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    )
    frame_a = _set_bits(frame_a, start, width, value)
    frame_b = _set_bits(frame_b, 28, 4, _checksum(frame_a, frame_b))
    return _build_timings(frame_a, frame_b)


@pytest.mark.parametrize(
    ("sleep", "timer_hours", "anion", "fresh_air"),
    [
        pytest.param(False, None, False, GreeAcFreshAir.OFF, id="all_off"),
        pytest.param(True, 0.5, True, GreeAcFreshAir.LEVEL_1, id="half_hour_all_on"),
        pytest.param(False, 3, True, GreeAcFreshAir.LEVEL_2, id="whole_hour_timer"),
        pytest.param(True, 10.5, False, GreeAcFreshAir.OFF, id="two_digit_timer"),
        pytest.param(False, 24, True, GreeAcFreshAir.LEVEL_1, id="max_timer"),
    ],
)
def test_roundtrip_sleep_timer_anion_and_fresh_air(
    sleep: bool, timer_hours: float | None, anion: bool, fresh_air: GreeAcFreshAir
) -> None:
    """The fields the Onida captures leave at zero round-trip on their own bits."""
    cmd = GreeAcCommand(
        mode=GreeAcMode.COOL,
        temperature=24,
        sleep=sleep,
        timer_hours=timer_hours,
        anion=anion,
        fresh_air=fresh_air,
    )
    result = GreeAcCommand.from_raw_timings(cmd.get_raw_timings())

    assert result is not None
    assert result.sleep is sleep
    assert result.timer_hours == timer_hours
    assert result.anion is anion
    assert result.fresh_air is fresh_air


def test_timer_splits_the_hour_into_decimal_digits() -> None:
    """The hour is two decimal digits in separate fields, not a binary hour count."""
    frame_a, _ = _extract_frames(
        GreeAcCommand(
            mode=GreeAcMode.COOL, temperature=24, timer_hours=10.5
        ).get_raw_timings()
    )

    assert frame_a[12] == "1"
    assert _bits_to_int_lsb(frame_a, 13, 2) == 1
    assert frame_a[15] == "1"
    assert _bits_to_int_lsb(frame_a, 16, 4) == 0


def test_timer_off_zeroes_the_whole_field() -> None:
    """An off timer leaves bits 12-19 clear, as the remote sends them."""
    frame_a, _ = _extract_frames(
        GreeAcCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    )

    assert frame_a[12:20] == "0" * 8


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(
            GreeAcCommand(mode=GreeAcMode.COOL, temperature=24, timer_hours=3),
            id="timer_hour_units",
        ),
        pytest.param(
            GreeAcCommand(
                mode=GreeAcMode.COOL, temperature=24, fresh_air=GreeAcFreshAir.LEVEL_1
            ),
            id="fresh_air",
        ),
    ],
)
def test_fields_inside_the_checksum_nibbles_change_it(command: GreeAcCommand) -> None:
    """The timer hour units and fresh air sit in nibbles the checksum sums."""
    base = _extract_frames(
        GreeAcCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    )[1]

    assert _extract_frames(command.get_raw_timings())[1][28:] != base[28:]


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(
            GreeAcCommand(mode=GreeAcMode.COOL, temperature=24, sleep=True),
            id="sleep",
        ),
        pytest.param(
            GreeAcCommand(mode=GreeAcMode.COOL, temperature=24, anion=True),
            id="anion",
        ),
        pytest.param(
            GreeAcCommand(mode=GreeAcMode.COOL, temperature=24, timer_hours=10),
            id="timer_half_tens_and_enabled",
        ),
    ],
)
def test_fields_outside_the_checksum_nibbles_leave_it_alone(
    command: GreeAcCommand,
) -> None:
    """Sleep, anion and the timer bits above the hour units stay out of the sum."""
    base = _extract_frames(
        GreeAcCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    )[1]

    assert _extract_frames(command.get_raw_timings())[1][28:] == base[28:]


@pytest.mark.parametrize(
    ("start", "width", "value", "fresh_air", "timer_hours"),
    [
        pytest.param(24, 2, 0b10, GreeAcFreshAir.LEVEL_2, None, id="fresh_air_level_2"),
        pytest.param(
            12, 8, 0b0010_1_00_1, GreeAcFreshAir.OFF, 2.5, id="timer_2_5_hours"
        ),
    ],
)
def test_overwritten_block_a_field_decodes_when_the_value_is_defined(
    start: int,
    width: int,
    value: int,
    fresh_air: GreeAcFreshAir,
    timer_hours: float | None,
) -> None:
    """Pin that the rejection cases below fail on the field, not on the checksum."""
    result = GreeAcCommand.from_raw_timings(
        _timings_with_block_a_field(start, width, value)
    )

    assert result is not None
    assert result.fresh_air is fresh_air
    assert result.timer_hours == timer_hours


@pytest.mark.parametrize(
    ("start", "width", "value"),
    [
        pytest.param(24, 2, 0b11, id="fresh_air_undefined_value"),
        pytest.param(12, 8, 0b0000_0_00_1, id="timer_half_set_while_off"),
        pytest.param(12, 8, 0b0001_0_00_0, id="timer_units_set_while_off"),
        pytest.param(12, 8, 0b0000_0_01_0, id="timer_tens_set_while_off"),
        pytest.param(12, 8, 0b1010_1_00_0, id="timer_units_digit_above_nine"),
        pytest.param(12, 8, 0b0000_1_11_0, id="timer_hours_above_max"),
        pytest.param(12, 8, 0b0000_1_00_0, id="timer_zero_hours_while_on"),
    ],
)
def test_decode_returns_none_for_undefined_field_value(
    start: int, width: int, value: int
) -> None:
    """A field carrying a value no remote produces is rejected, checksum aside."""
    assert (
        GreeAcCommand.from_raw_timings(_timings_with_block_a_field(start, width, value))
        is None
    )


@pytest.mark.parametrize(
    ("timer_hours", "match"),
    [
        pytest.param(-0.5, "out of range", id="negative"),
        pytest.param(0, "out of range", id="zero"),
        pytest.param(24.5, "out of range", id="above_max"),
        pytest.param(1.25, "not a multiple", id="quarter_hour"),
    ],
)
def test_timer_hours_out_of_range(timer_hours: float, match: str) -> None:
    """A timer the remote cannot set is rejected at construction."""
    with pytest.raises(ValueError, match=match):
        GreeAcCommand(mode=GreeAcMode.COOL, temperature=24, timer_hours=timer_hours)


_YAP1F_FRAME_TIMINGS = 2 + 2 * _FRAME_A_BITS + 1 + 1 + 2 * _FRAME_B_BITS + 1
_YAP1F_PAIR_GAP = 40000


def _bytes_of(bits: str) -> list[int]:
    """Pack the first 32 bits of a bitstring into bytes, least-significant first."""
    values = [1 if bit == "1" else 0 for bit in bits]
    return [sum(values[i + j] << j for j in range(8)) for i in range(0, 32, 8)]


def _yap1f_base_frames() -> tuple[list[int], list[int]]:
    """Return baseline COOL 16 °C (frame_a, frame_b) bit lists for YAP1F tests."""
    frame_a = [0] * _FRAME_A_BITS
    frame_a[0] = 1  # COOL
    frame_a[3] = 1  # power
    for idx in (28, 30, 33):
        frame_a[idx] = 1
    frame_b = [0] * _FRAME_B_BITS
    for idx, bit in enumerate((0, 1, 0, 0, 0, 0, 1, 1)):  # 0xC2
        frame_b[8 + idx] = bit
    return frame_a, frame_b


def _set_bits_lsb(bits: list[int], start: int, width: int, value: int) -> None:
    """Write an integer into a bit list LSB-first."""
    for offset in range(width):
        bits[start + offset] = (value >> offset) & 1


def _yap1f_timings_from_bits(frame_a: list[int], frame_b: list[int]) -> list[int]:
    """Build raw 4-burst YAP1F timings from bit lists with a valid checksum."""
    total = _CHECKSUM_BASE
    total += sum(sum(frame_a[8 * i + j] << j for j in range(4)) for i in range(4))
    total += sum(sum(frame_b[8 * i + 4 + j] << j for j in range(4)) for i in range(3))
    checksum = total & 0xF
    for j in range(4):
        frame_b[28 + j] = (checksum >> j) & 1

    fixed_a = [0] * _FRAME_A_BITS
    fixed_a[29] = 1
    fixed_a[31] = 1
    fixed_a[33] = 1
    fixed_b = [0] * _FRAME_B_BITS
    fixed_b[29] = 1
    fixed_b[31] = 1

    def encode(bits: list[int], *, leader: bool) -> list[int]:
        out = [_LEADER_MARK, -_LEADER_SPACE] if leader else []
        for b in bits:
            out.extend([_BIT_MARK, -(_BIT_ONE_SPACE if b else _BIT_ZERO_SPACE)])
        out.append(_BIT_MARK)
        return out

    return [
        *encode(frame_a, leader=True),
        -_FRAME_GAP,
        *encode(frame_b, leader=False),
        -_YAP1F_PAIR_GAP,
        *encode(fixed_a, leader=True),
        -_FRAME_GAP,
        *encode(fixed_b, leader=False),
    ]


def _split_captures(raw: list[int], *, idle: int = 10000) -> list[list[int]]:
    """Model a receiver reporting its configured idle space at the end of each burst."""
    result: list[list[int]] = []
    start = 0
    for index, duration in enumerate(raw):
        if duration <= -idle:
            result.append([*raw[start:index], -idle])
            start = index + 1
    if start < len(raw):
        body = raw[start:]
        if body[-1] < 0:
            body = body[:-1]
        result.append([*body, -idle])
    return result


def test_yap1f_and_generic_commands_are_siblings() -> None:
    """GreeYap1fCommand does not subclass GreeAcCommand (contracts differ)."""
    yap1f = GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=24)
    generic = GreeAcCommand(mode=GreeAcMode.COOL, temperature=24)
    assert not isinstance(yap1f, GreeAcCommand)
    assert not isinstance(generic, GreeYap1fCommand)


def test_yap1f_timing_values_and_gap_boundaries() -> None:
    """YAP1F timings match standard Gree pulse/space classes and end at a mark."""
    timings = GreeYap1fCommand(
        mode=GreeAcMode.COOL,
        temperature=16,
        fan=GreeAcFanSpeed.HIGH,
    ).get_raw_timings()

    assert len(timings) == 279
    assert timings[0:2] == [_LEADER_MARK, -_LEADER_SPACE]
    assert [timings[index] for index in (73, 139, 213)] == [
        -_FRAME_GAP,
        -_YAP1F_PAIR_GAP,
        -_FRAME_GAP,
    ]
    assert timings[-1] == _BIT_MARK
    assert {value for value in timings if value > 0} == {_BIT_MARK, _LEADER_MARK}
    assert {abs(value) for value in timings if value < 0} == {
        _BIT_ZERO_SPACE,
        _BIT_ONE_SPACE,
        _LEADER_SPACE,
        _FRAME_GAP,
        _YAP1F_PAIR_GAP,
    }
    decoded = GreeYap1fCommand.from_raw_timings(timings)
    assert decoded is not None
    assert (decoded.mode, decoded.temperature, decoded.fan) == (
        GreeAcMode.COOL,
        16,
        GreeAcFanSpeed.HIGH,
    )
    invalid_gap = list(timings)
    invalid_gap[139] = -_FRAME_GAP
    assert GreeYap1fCommand.from_raw_timings(invalid_gap) is None


# Explicit command expectations vs captured YAP1F primary-pair bytes.
_YAP1F_CAPTURED = [
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.AUTO,
            temperature=25,
            display=False,
            anion=True,
        ),
        "0809405000C20070",
        id="auto_tree",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.AUTO,
            temperature=25,
            display=False,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "0809005100C20080",
        id="auto_home",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.AUTO,
            temperature=25,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "0809405100C20080",
        id="auto_tree_home",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.AUTO,
            temperature=25,
            display=True,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "0809605100C20080",
        id="auto_light_tree_home",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.COOL,
            temperature=25,
            swing_v=True,
            swing_v_position=GreeYap1fVerticalSwing.FULL_SWING,
            display=True,
            blow=True,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "4909E05101C20090",
        id="cool_25_swing_light_xfan",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.COOL,
            temperature=25,
            swing_v=True,
            swing_v_position=GreeYap1fVerticalSwing.FULL_SWING,
            display=False,
            blow=True,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "4909C05101C20090",
        id="cool_25_swing_xfan",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.DRY,
            temperature=25,
            fan=GreeAcFanSpeed.LOW,
            display=False,
            blow=True,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "1A09C05100C200A0",
        id="dry_25_fan_low",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.FAN_ONLY,
            temperature=28,
            swing_v=True,
            swing_v_position=GreeYap1fVerticalSwing.FULL_SWING,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "4B0C405101C200E0",
        id="fan_only_28_swing",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=25,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "0C09405100C200C0",
        id="heat_25",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=26,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "0C0A405100C200D0",
        id="heat_26",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=27,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "0C0B405100C200E0",
        id="heat_27",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=28,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "0C0C405100C200F0",
        id="heat_28",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=30,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "0C0E405100C20010",
        id="heat_30",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=16,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "0C00405100C20030",
        id="heat_16",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=16,
            swing_v=True,
            swing_v_position=GreeYap1fVerticalSwing.FULL_SWING,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "4C00405101C20030",
        id="heat_16_swing_v_1",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=16,
            swing_v=False,
            swing_v_position=GreeYap1fVerticalSwing.POSITION_1,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "0C00405102C20030",
        id="heat_16_swing_v_2",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=16,
            swing_v=False,
            swing_v_position=GreeYap1fVerticalSwing.POSITION_2,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "0C00405103C20030",
        id="heat_16_swing_v_3",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=16,
            swing_v=False,
            swing_v_position=GreeYap1fVerticalSwing.POSITION_3,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "0C00405104C20030",
        id="heat_16_swing_v_4",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=16,
            swing_v=False,
            swing_v_position=GreeYap1fVerticalSwing.POSITION_4,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "0C00405105C20030",
        id="heat_16_swing_v_5",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=16,
            swing_v=False,
            swing_v_position=GreeYap1fVerticalSwing.POSITION_5,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "0C00405106C20030",
        id="heat_16_swing_v_6",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=16,
            swing_v=True,
            swing_v_position=GreeYap1fVerticalSwing.LOW_SWING,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "4C00405107C20030",
        id="heat_16_swing_v_7",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=16,
            swing_v=True,
            swing_v_position=GreeYap1fVerticalSwing.MIDDLE_SWING,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "4C00405109C20030",
        id="heat_16_swing_v_9",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=16,
            swing_v=True,
            swing_v_position=GreeYap1fVerticalSwing.HIGH_SWING,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "4C0040510BC20030",
        id="heat_16_swing_v_11",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=16,
            fan=GreeAcFanSpeed.LOW,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "1C00405100C20030",
        id="heat_16_fan_low",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=16,
            fan=GreeAcFanSpeed.MEDIUM,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "2C00405100C20030",
        id="heat_16_fan_medium",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=16,
            fan=GreeAcFanSpeed.HIGH,
            display=False,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "3C00405100C20030",
        id="heat_16_fan_high",
    ),
    pytest.param(
        GreeYap1fCommand(
            mode=GreeAcMode.HEAT,
            temperature=16,
            display=False,
            sleep=True,
            anion=True,
            fresh_air=GreeAcFreshAir.LEVEL_1,
        ),
        "8C00405100C20030",
        id="heat_16_sleep",
    ),
]


@pytest.mark.parametrize(("command", "frame1"), _YAP1F_CAPTURED)
def test_yap1f_matches_captured_first_frame(
    command: GreeYap1fCommand, frame1: str
) -> None:
    """The YAP1F encoder reproduces captured remote state frames byte for byte."""
    timings = command.get_raw_timings()
    assert len(timings) == 279
    assert [timings[index] for index in (73, 139, 213)] == [
        -_FRAME_GAP,
        -_YAP1F_PAIR_GAP,
        -_FRAME_GAP,
    ]
    assert timings[-1] > 0
    frame_a, frame_b = _extract_frames(timings[:_YAP1F_FRAME_TIMINGS])
    encoded = bytes(_bytes_of(frame_a) + _bytes_of(frame_b))
    assert encoded == bytes.fromhex(frame1)
    assert [int(bit) for bit in frame_a[32:35]] == [0, 1, 0]
    fixed_a, fixed_b = _extract_frames(timings[_YAP1F_FRAME_TIMINGS + 1 :])
    assert bytes(_bytes_of(fixed_a) + _bytes_of(fixed_b)) == bytes.fromhex(
        "000000A0000000A0"
    )


@pytest.mark.parametrize("temperature", range(MIN_TEMP_F, MAX_TEMP_F + 1))
def test_yap1f_fahrenheit_setpoint_roundtrips(temperature: int) -> None:
    """All supported Fahrenheit setpoints (60..86 F) round-trip on YAP1F."""
    command = GreeYap1fCommand(
        mode=GreeAcMode.COOL,
        temperature=temperature,
        is_fahrenheit=True,
    )
    result = GreeYap1fCommand.from_raw_timings(command.get_raw_timings())

    assert result is not None
    assert result.is_fahrenheit is True
    assert result.temperature == temperature


def test_yap1f_fahrenheit_extra_degree_uses_byte_three_bit_two() -> None:
    """The extra-degree flag maps to block A bit 26."""
    command = GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=72, is_fahrenheit=True)
    frame_a, _ = _extract_frames(command.get_raw_timings())

    assert frame_a[26] == "1"


@pytest.mark.parametrize(
    ("temp_nibble", "extra_f", "use_fahrenheit"),
    [
        pytest.param(15, 0, 1, id="fahrenheit_nibble_15_87F"),
        pytest.param(15, 1, 1, id="fahrenheit_nibble_15_88F"),
        pytest.param(4, 1, 1, id="fahrenheit_unproducible_4_extra"),
        pytest.param(9, 1, 1, id="fahrenheit_unproducible_9_extra"),
        pytest.param(14, 1, 1, id="fahrenheit_unproducible_14_extra"),
        pytest.param(8, 1, 0, id="celsius_with_extra_f_bit"),
        pytest.param(15, 0, 0, id="celsius_nibble_15"),
    ],
)
def test_yap1f_rejects_unproducible_temperature_encodings(
    temp_nibble: int, extra_f: int, use_fahrenheit: int
) -> None:
    """Checksum-valid temperature encodings the encoder cannot produce return None."""
    frame_a, frame_b = _yap1f_base_frames()
    _set_bits_lsb(frame_a, 8, 4, temp_nibble)
    frame_a[26] = extra_f
    frame_a[27] = use_fahrenheit
    assert (
        GreeYap1fCommand.from_raw_timings(_yap1f_timings_from_bits(frame_a, frame_b))
        is None
    )


@pytest.mark.parametrize(
    ("field", "value", "frame_index", "bit", "width", "command"),
    [
        pytest.param(
            "is_fahrenheit",
            True,
            0,
            27,
            1,
            GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=86, is_fahrenheit=True),
            id="is-fahrenheit",
        ),
        pytest.param(
            "swing_h_position",
            GreeYap1fHorizontalSwing.MAX_RIGHT,
            1,
            4,
            4,
            GreeYap1fCommand(
                mode=GreeAcMode.COOL,
                temperature=24,
                swing_h_position=GreeYap1fHorizontalSwing.MAX_RIGHT,
            ),
            id="horizontal-swing",
        ),
        pytest.param(
            "swing_v_position",
            GreeYap1fVerticalSwing.POSITION_3,
            1,
            0,
            4,
            GreeYap1fCommand(
                mode=GreeAcMode.COOL,
                temperature=24,
                swing_v_position=GreeYap1fVerticalSwing.POSITION_3,
            ),
            id="vertical-swing",
        ),
    ],
)
def test_yap1f_fields_roundtrip_and_match_wire_bits(
    field: str,
    value: int | bool,
    frame_index: int,
    bit: int,
    width: int,
    command: GreeYap1fCommand,
) -> None:
    """YAP1F-specific options occupy their documented bit positions and round-trip."""
    frame_a, frame_b = _extract_frames(command.get_raw_timings())
    result = GreeYap1fCommand.from_raw_timings(command.get_raw_timings())

    assert result is not None
    assert getattr(result, field) == value
    assert type(getattr(result, field)) is type(value)
    assert _bits_to_int_lsb((frame_a, frame_b)[frame_index], bit, width) == int(value)


def test_yap1f_horizontal_swing_position_uses_checksum_bits() -> None:
    """The horizontal field contributes to block B checksum bits."""
    base = GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=24)
    right = GreeYap1fCommand(
        mode=GreeAcMode.COOL,
        temperature=24,
        swing_h_position=GreeYap1fHorizontalSwing.MAX_RIGHT,
    )
    base_b = _extract_frames(base.get_raw_timings())[1]
    right_b = _extract_frames(right.get_raw_timings())[1]

    assert _bits_to_int_lsb(right_b, 4, 4) == GreeYap1fHorizontalSwing.MAX_RIGHT
    assert right_b[28:] != base_b[28:]


@pytest.mark.parametrize(
    ("frame_index", "bit"),
    [
        pytest.param(0, 12, id="timer-half-bit"),
        pytest.param(0, 15, id="timer-enabled-bit"),
        pytest.param(0, 28, id="trailer-bit-28-clear"),
        pytest.param(0, 29, id="trailer-bit-29-set"),
        pytest.param(0, 30, id="trailer-bit-30-clear"),
        pytest.param(0, 31, id="trailer-bit-31-set"),
        pytest.param(0, 32, id="divider-bit-32-set"),
        pytest.param(0, 33, id="divider-bit-33-clear"),
        pytest.param(0, 34, id="divider-bit-34-set"),
        pytest.param(1, 8, id="non-default-display-temp"),
        pytest.param(1, 10, id="ifeel-bit"),
        pytest.param(1, 16, id="reserved-b2-bit"),
        pytest.param(1, 24, id="reserved-b3-bit"),
        pytest.param(1, 26, id="econo-bit"),
    ],
)
def test_yap1f_rejects_unscoped_or_invalid_fixed_bits(
    frame_index: int, bit: int
) -> None:
    """Checksum-valid frames with timer, trailer, or unscoped bits return None."""
    frame_a, frame_b = _yap1f_base_frames()
    (frame_a, frame_b)[frame_index][bit] ^= 1

    assert (
        GreeYap1fCommand.from_raw_timings(_yap1f_timings_from_bits(frame_a, frame_b))
        is None
    )


@pytest.mark.parametrize(
    ("temperature", "is_fahrenheit"),
    [
        pytest.param(15, False, id="celsius-below-min"),
        pytest.param(31, False, id="celsius-above-max"),
        pytest.param(59, True, id="fahrenheit-below-min"),
        pytest.param(87, True, id="fahrenheit-above-max"),
    ],
)
def test_yap1f_temperature_out_of_range(temperature: int, is_fahrenheit: bool) -> None:
    """Out-of-range Celsius and Fahrenheit setpoints raise ValueError."""
    with pytest.raises(ValueError, match="out of range"):
        GreeYap1fCommand(
            mode=GreeAcMode.COOL,
            temperature=temperature,
            is_fahrenheit=is_fahrenheit,
        )


@pytest.mark.parametrize("position", list(GreeYap1fVerticalSwing), ids=lambda p: p.name)
def test_yap1f_all_vertical_positions_roundtrip(
    position: GreeYap1fVerticalSwing,
) -> None:
    """Every GreeYap1fVerticalSwing enum member round-trips with enum identity."""
    command = GreeYap1fCommand(
        mode=GreeAcMode.COOL,
        temperature=24,
        swing_v=False,
        swing_v_position=position,
    )
    decoded = GreeYap1fCommand.from_raw_timings(command.get_raw_timings())
    assert decoded is not None
    assert decoded.swing_v is False
    assert decoded.swing_v_position is position


@pytest.mark.parametrize(
    "position", list(GreeYap1fHorizontalSwing), ids=lambda p: p.name
)
def test_yap1f_all_horizontal_positions_roundtrip(
    position: GreeYap1fHorizontalSwing,
) -> None:
    """Every GreeYap1fHorizontalSwing enum member round-trips with enum identity."""
    command = GreeYap1fCommand(
        mode=GreeAcMode.COOL,
        temperature=24,
        swing_h=False,
        swing_h_position=position,
    )
    decoded = GreeYap1fCommand.from_raw_timings(command.get_raw_timings())
    assert decoded is not None
    assert decoded.swing_h is False
    assert decoded.swing_h_position is position


def test_yap1f_decode_rebuild_and_power_off_retains_state() -> None:
    """Decoding and rebuilding via public constructor reproduces timings and flags."""
    command = GreeYap1fCommand(
        power=False,
        mode=GreeAcMode.HEAT,
        temperature=72,
        is_fahrenheit=True,
        fan=GreeAcFanSpeed.MEDIUM,
        swing_v=False,
        swing_v_position=GreeYap1fVerticalSwing.POSITION_3,
        swing_h=False,
        swing_h_position=GreeYap1fHorizontalSwing.POSITION_12,
        turbo=True,
        display=False,
        blow=True,
        sleep=True,
        anion=True,
        fresh_air=GreeAcFreshAir.LEVEL_2,
    )
    decoded = GreeYap1fCommand.from_raw_timings(command.get_raw_timings())
    assert decoded is not None
    rebuilt = GreeYap1fCommand(
        power=decoded.power,
        mode=decoded.mode,
        temperature=decoded.temperature,
        is_fahrenheit=decoded.is_fahrenheit,
        fan=decoded.fan,
        swing_v=decoded.swing_v,
        swing_v_position=decoded.swing_v_position,
        swing_h=decoded.swing_h,
        swing_h_position=decoded.swing_h_position,
        turbo=decoded.turbo,
        display=decoded.display,
        blow=decoded.blow,
        sleep=decoded.sleep,
        anion=decoded.anion,
        fresh_air=decoded.fresh_air,
    )
    assert rebuilt.get_raw_timings() == command.get_raw_timings()
    assert rebuilt.power is False
    assert rebuilt.mode is GreeAcMode.HEAT
    assert rebuilt.is_fahrenheit is True
    assert rebuilt.temperature == 72
    assert rebuilt.fresh_air is GreeAcFreshAir.LEVEL_2


def test_yap1f_swing_axes_behave_symmetrically() -> None:
    """swing_h defaults to False and resolves identically to swing_v."""
    h_active = GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=24, swing_h=True)
    assert h_active.swing_h is True
    assert h_active.swing_h_position is GreeYap1fHorizontalSwing.FULL_SWING

    h_latched = GreeYap1fCommand(
        mode=GreeAcMode.COOL,
        temperature=24,
        swing_h_position=GreeYap1fHorizontalSwing.FULL_SWING,
    )
    assert h_latched.swing_h is False
    assert h_latched.swing_h_position is GreeYap1fHorizontalSwing.FULL_SWING

    both_latched = GreeYap1fCommand(
        mode=GreeAcMode.COOL,
        temperature=24,
        swing_v_position=GreeYap1fVerticalSwing.FULL_SWING,
        swing_h_position=GreeYap1fHorizontalSwing.FULL_SWING,
    )
    assert both_latched.swing_v is False
    assert both_latched.swing_h is False


@pytest.mark.parametrize(
    ("swing_v", "swing_v_position", "swing_h", "swing_h_position"),
    [
        pytest.param(
            False,
            GreeYap1fVerticalSwing.POSITION_4,
            True,
            GreeYap1fHorizontalSwing.FULL_SWING,
            id="fixed_v5_active_h1",
        ),
        pytest.param(
            False,
            GreeYap1fVerticalSwing.POSITION_2,
            True,
            GreeYap1fHorizontalSwing.FULL_SWING,
            id="fixed_v3_active_h1",
        ),
        pytest.param(
            True,
            GreeYap1fVerticalSwing.FULL_SWING,
            True,
            GreeYap1fHorizontalSwing.FULL_SWING,
            id="both_v1_h1",
        ),
        pytest.param(
            True,
            GreeYap1fVerticalSwing.MIDDLE_SWING,
            True,
            GreeYap1fHorizontalSwing.SWING_13,
            id="both_v9_h13",
        ),
        pytest.param(
            False,
            GreeYap1fVerticalSwing.POSITION_2,
            False,
            GreeYap1fHorizontalSwing.FULL_SWING,
            id="latched_off_v3_h1",
        ),
        pytest.param(
            False,
            GreeYap1fVerticalSwing.MIDDLE_SWING,
            False,
            GreeYap1fHorizontalSwing.POSITION_12,
            id="latched_off_v9_h12",
        ),
    ],
)
def test_yap1f_mixed_axis_swing_roundtrips(
    swing_v: bool,
    swing_v_position: GreeYap1fVerticalSwing,
    swing_h: bool,
    swing_h_position: GreeYap1fHorizontalSwing,
) -> None:
    """Mixed-axis YAP1F swing flags and positions round-trip accurately."""
    command = GreeYap1fCommand(
        mode=GreeAcMode.COOL,
        temperature=24,
        swing_v=swing_v,
        swing_v_position=swing_v_position,
        swing_h=swing_h,
        swing_h_position=swing_h_position,
    )
    decoded = GreeYap1fCommand.from_raw_timings(command.get_raw_timings())
    assert decoded is not None
    assert (
        decoded.swing_v,
        decoded.swing_v_position,
        decoded.swing_h,
        decoded.swing_h_position,
    ) == (swing_v, swing_v_position, swing_h, swing_h_position)


@pytest.mark.parametrize(
    ("swing_v", "swing_v_position", "swing_h", "swing_h_position"),
    [
        pytest.param(True, GreeYap1fVerticalSwing.STOP, False, None, id="v_true_pos_0"),
        pytest.param(
            True, GreeYap1fVerticalSwing.POSITION_2, False, None, id="v_true_pos_3"
        ),
        pytest.param(
            False, None, True, GreeYap1fHorizontalSwing.STOP, id="h_true_pos_0"
        ),
        pytest.param(
            False, None, True, GreeYap1fHorizontalSwing.RIGHT, id="h_true_pos_5"
        ),
        pytest.param(
            False, None, True, GreeYap1fHorizontalSwing.POSITION_12, id="h_true_pos_12"
        ),
        pytest.param(
            False,
            GreeYap1fVerticalSwing.MIDDLE_SWING,
            True,
            GreeYap1fHorizontalSwing.FULL_SWING,
            id="v_false_active_pos_with_h_true",
        ),
        pytest.param(
            True,
            GreeYap1fVerticalSwing.FULL_SWING,
            False,
            GreeYap1fHorizontalSwing.FULL_SWING,
            id="h_false_active_pos_with_v_true",
        ),
    ],
)
def test_yap1f_contradictory_swing_raises(
    swing_v: bool,
    swing_v_position: GreeYap1fVerticalSwing | None,
    swing_h: bool,
    swing_h_position: GreeYap1fHorizontalSwing | None,
) -> None:
    """Contradictory swing boolean and position combinations raise ValueError."""
    with pytest.raises(ValueError, match="conflicts"):
        GreeYap1fCommand(
            mode=GreeAcMode.COOL,
            temperature=24,
            swing_v=swing_v,
            swing_v_position=swing_v_position,
            swing_h=swing_h,
            swing_h_position=swing_h_position,
        )


@pytest.mark.parametrize("swing_h_position", [7, 8, 9, 10, 11, 14, 15])
def test_yap1f_rejects_unsupported_swing_h_nibble_without_raising(
    swing_h_position: int,
) -> None:
    """Checksum-valid YAP1F frames with unsupported horizontal nibbles return None."""
    frame_a, frame_b = _yap1f_base_frames()
    frame_a[6] = 1
    frame_b[0] = 1  # vertical position 1
    _set_bits_lsb(frame_b, 4, 4, swing_h_position)
    assert (
        GreeYap1fCommand.from_raw_timings(_yap1f_timings_from_bits(frame_a, frame_b))
        is None
    )


@pytest.mark.parametrize("swing_v_position", [8, 10, 12, 13, 14, 15])
def test_yap1f_rejects_unsupported_swing_v_nibble_without_raising(
    swing_v_position: int,
) -> None:
    """Checksum-valid YAP1F frames with unsupported vertical nibbles return None."""
    frame_a, frame_b = _yap1f_base_frames()
    _set_bits_lsb(frame_b, 0, 4, swing_v_position)
    assert (
        GreeYap1fCommand.from_raw_timings(_yap1f_timings_from_bits(frame_a, frame_b))
        is None
    )


def test_yap1f_rejects_swing_bit_without_active_axis() -> None:
    """Block A swing bit set with inactive vane positions cannot decode."""
    frame_a, frame_b = _yap1f_base_frames()
    frame_a[6] = 1
    assert (
        GreeYap1fCommand.from_raw_timings(_yap1f_timings_from_bits(frame_a, frame_b))
        is None
    )


def test_yap1f_modulation() -> None:
    """YAP1F commands default to 38000 Hz modulation and preserve custom overrides."""
    default = GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=24)
    assert default.modulation == 38000
    decoded = GreeYap1fCommand.from_raw_timings(default.get_raw_timings())
    assert decoded is not None
    assert decoded.modulation == 38000
    custom = GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=24, modulation=36000)
    assert custom.modulation == 36000


@pytest.mark.parametrize(
    ("index", "replacement"),
    [
        pytest.param(131, -_BIT_ZERO_SPACE, id="state-checksum"),
        pytest.param(215, -_BIT_ONE_SPACE, id="fixed-block-b"),
        pytest.param(3, _BIT_ONE_SPACE, id="data-space-polarity"),
        pytest.param(1, _LEADER_SPACE, id="leader-space-polarity"),
        pytest.param(139, _YAP1F_PAIR_GAP, id="gap-polarity"),
        pytest.param(278, 3000, id="terminating-mark"),
    ],
)
def test_yap1f_rejects_corrupted_wire_signals(index: int, replacement: int) -> None:
    """Both from_raw_timings and from_raw_captures reject corrupted wire fields."""
    raw = GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    raw[index] = replacement
    assert GreeYap1fCommand.from_raw_timings(raw) is None
    assert (
        GreeYap1fCommand.from_raw_captures(_split_captures(raw, idle=10000), idle=10000)
        is None
    )


@pytest.mark.parametrize(
    ("index", "delta"),
    [
        pytest.param(2, -350, id="bit-mark-minus-350"),
        pytest.param(2, 350, id="bit-mark-plus-350"),
        pytest.param(5, -350, id="zero-space-minus-350"),
        pytest.param(5, 350, id="zero-space-plus-350"),
        pytest.param(3, -350, id="one-space-minus-350"),
        pytest.param(3, 350, id="one-space-plus-350"),
    ],
)
def test_yap1f_accepts_bit_timing_at_350us_boundary(index: int, delta: int) -> None:
    """Bit marks and spaces within the +-350 us tolerance window decode."""
    raw = GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    raw[index] += delta
    decoded = GreeYap1fCommand.from_raw_timings(raw)
    assert decoded is not None
    assert (decoded.mode, decoded.temperature) == (GreeAcMode.COOL, 24)


@pytest.mark.parametrize(
    ("index", "delta"),
    [
        pytest.param(2, -351, id="bit-mark-minus-351"),
        pytest.param(2, 351, id="bit-mark-plus-351"),
        pytest.param(5, 351, id="zero-space-wider-351"),
        pytest.param(5, -351, id="zero-space-narrower-351"),
        pytest.param(3, 351, id="one-space-narrower-351"),
        pytest.param(3, -351, id="one-space-wider-351"),
    ],
)
def test_yap1f_rejects_bit_timing_at_351us_boundary(index: int, delta: int) -> None:
    """Bit marks and spaces outside the +-350 us tolerance window are rejected."""
    raw = GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    raw[index] += delta
    assert GreeYap1fCommand.from_raw_timings(raw) is None


def test_yap1f_from_raw_captures_accepts_25_to_35_percent_stretched_gaps() -> None:
    """Split captures stretched 25..35% still match from_raw_timings tolerance."""
    raw = GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    stretched_pair = list(raw)
    stretched_pair[139] = -52000
    captures_pair = [stretched_pair[:139] + [-51000], stretched_pair[140:] + [-51000]]
    decoded_pair = GreeYap1fCommand.from_raw_captures(captures_pair, idle=51000)
    assert decoded_pair is not None
    assert (decoded_pair.mode, decoded_pair.temperature) == (GreeAcMode.COOL, 24)

    stretched_intra = list(raw)
    stretched_intra[73] = -26000
    stretched_intra[213] = -26000
    decoded_intra = GreeYap1fCommand.from_raw_captures(
        _split_captures(stretched_intra, idle=25500), idle=25500
    )
    assert decoded_intra is not None
    assert (decoded_intra.mode, decoded_intra.temperature) == (GreeAcMode.COOL, 24)


def test_yap1f_from_raw_captures_checks_intermediate_idle_bounds() -> None:
    """Reported intermediate gaps above +35% are rejected; final idle is preserved."""
    raw = GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    captures = _split_captures(raw, idle=10000)
    too_long_first = [captures[0][:-1] + [-27000], *captures[1:]]
    assert GreeYap1fCommand.from_raw_captures(too_long_first, idle=10000) is None

    long_final = [*captures[:-1], captures[-1][:-1] + [-90000]]
    decoded = GreeYap1fCommand.from_raw_captures(long_final, idle=10000)
    assert decoded is not None
    assert (decoded.mode, decoded.temperature) == (GreeAcMode.COOL, 24)


def test_yap1f_mutation_rejected_on_encode() -> None:
    """Mutating coupled swing or unit fields is caught before encoding."""
    swing_cmd = GreeYap1fCommand(
        mode=GreeAcMode.COOL,
        temperature=24,
        swing_v_position=GreeYap1fVerticalSwing.FULL_SWING,
        swing_h_position=GreeYap1fHorizontalSwing.FULL_SWING,
    )
    swing_cmd.swing_h = True
    with pytest.raises(ValueError, match="conflicts"):
        swing_cmd.get_raw_timings()

    f_cmd = GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=75, is_fahrenheit=True)
    f_cmd.is_fahrenheit = False
    with pytest.raises(ValueError, match="out of range"):
        f_cmd.get_raw_timings()


def test_yap1f_rejects_generic_timings() -> None:
    """YAP1F decoder rejects 2-burst generic YB1F2 timings."""
    generic = GreeAcCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    assert GreeYap1fCommand.from_raw_timings(generic) is None


def test_yap1f_trailing_receiver_idle() -> None:
    """YAP1F decoder accepts a trailing receiver idle space and rejects short spaces."""
    timings = GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=24).get_raw_timings()
    decoded = GreeYap1fCommand.from_raw_timings([*timings, -19980])
    assert decoded is not None
    assert (decoded.mode, decoded.temperature) == (GreeAcMode.COOL, 24)
    assert GreeYap1fCommand.from_raw_timings([*timings, -500]) is None


@pytest.mark.parametrize("idle", [4000, 5000, 10000, 20000, 30000, 40000])
def test_yap1f_from_raw_captures(idle: int) -> None:
    """Split YAP1F bursts decode across receiver idle thresholds."""
    command = GreeYap1fCommand(mode=GreeAcMode.COOL, temperature=24, swing_v=True)
    raw = command.get_raw_timings()
    captures = _split_captures(raw, idle=idle)
    decoded = GreeYap1fCommand.from_raw_captures(captures, idle=idle)
    assert decoded is not None
    assert decoded.get_raw_timings() == raw
    assert GreeYap1fCommand.from_raw_captures([raw], idle=idle) is not None
    assert GreeYap1fCommand.from_raw_captures(captures[:-1], idle=idle) is None
    captures[-1][0] = 0
    assert GreeYap1fCommand.from_raw_captures(captures, idle=idle) is None


@pytest.mark.parametrize(
    ("scale", "idle", "expected_bursts"),
    [
        pytest.param(1.08, 21000, 4, id="stretched-splits-intra-pair"),
        pytest.param(1.08, 42000, 2, id="stretched-splits-inter-pair"),
        pytest.param(0.92, 19000, 2, id="shortened-splits-inter-pair-only"),
        pytest.param(0.92, 40000, 1, id="shortened-stays-single-capture"),
    ],
)
def test_yap1f_from_raw_captures_jitter_near_split_threshold(
    scale: float, idle: int, expected_bursts: int
) -> None:
    """Clock drift near the receiver idle timeout still reassembles one YAP1F press."""
    command = GreeYap1fCommand(mode=GreeAcMode.HEAT, temperature=22)
    raw = [round(t * scale) for t in command.get_raw_timings()]
    captures = _split_captures(raw, idle=idle)
    assert len(captures) == expected_bursts
    decoded = GreeYap1fCommand.from_raw_captures(captures, idle=idle)
    assert decoded is not None
    assert (decoded.mode, decoded.temperature) == (GreeAcMode.HEAT, 22)


def test_yap1f_from_raw_captures_invalid_inputs() -> None:
    """Empty capture lists return None and idle timeouts below 3 ms raise ValueError."""
    assert GreeYap1fCommand.from_raw_captures([]) is None
    with pytest.raises(ValueError, match="3000"):
        GreeYap1fCommand.from_raw_captures([], idle=2999)
