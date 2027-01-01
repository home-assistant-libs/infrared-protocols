"""Tests for the LG air-conditioner IR command."""

import pytest

from infrared_protocols.codes.lg.ac import LGACCode
from infrared_protocols.commands.lg_ac import (
    LgAcCommand,
    LgAcFanSpeed,
    LgAcFixedCommand,
    LgAcMode,
    LgAcSleepTimerCommand,
)

# Physical-layer constants are duplicated here rather than imported
# so the tests are independent
_BITS = 28
_BIT_MARK = 550
_BIT_ONE_SPACE = 1600
_BIT_ZERO_SPACE = 550

_HDR = (3200, 9900)
_ALT_HDR = (8500, 4250)

# Power-on frames: settings bit clear. The encoder emits these.
_COOL_26_MEDIUM = 0x8800B2D
_COOL_24_MEDIUM_LOW = 0x8800992
_COOL_24_MEDIUM_HIGH = 0x88009A3
_OFF = 0x88C0051

# Settings frames: settings bit set. Decode-only.
_SET_COOL_24_AUTO = 0x8808956
_SET_COOL_16_MEDIUM_HIGH = 0x88081A3
_SET_COOL_30_MEDIUM_HIGH = 0x8808FA1
_SET_DRY_24_LOW = 0x8809902
_SET_FAN_ONLY_24_HIGH = 0x880A947

# Sleep timer minutes and frame. Whole hours are captured from an LG TSNH072YMA0
# remote; 90 minutes is computed, to cover partial hours.
_SLEEP_FRAMES = [
    pytest.param(0, 0x88A000A, id="off"),
    pytest.param(60, 0x88A03C9, id="1h"),
    pytest.param(90, 0x88A05A9, id="90min_computed"),
    pytest.param(120, 0x88A0789, id="2h"),
    pytest.param(180, 0x88A0B49, id="3h"),
    pytest.param(240, 0x88A0F09, id="4h"),
    pytest.param(300, 0x88A12C9, id="5h"),
    pytest.param(360, 0x88A1689, id="6h"),
    pytest.param(420, 0x88A1A49, id="7h"),
]


_ONE_THRESHOLD = (_BIT_ONE_SPACE + _BIT_ZERO_SPACE) // 2


def _extract_frame(timings: list[int]) -> int:
    """Extract the frame integer from raw timings, one bit per mark/space pair."""
    frame = 0
    for i in range(2, 2 + 2 * _BITS, 2):
        frame = (frame << 1) | (1 if abs(timings[i + 1]) > _ONE_THRESHOLD else 0)
    return frame


def _build_timings(frame: int, header: tuple[int, int] = _HDR) -> list[int]:
    """Build raw timings for a frame without going through the encoder."""
    timings = [header[0], -header[1]]
    for i in reversed(range(_BITS)):
        one = (frame >> i) & 1
        timings += [_BIT_MARK, -(_BIT_ONE_SPACE if one else _BIT_ZERO_SPACE)]
    timings.append(_BIT_MARK)
    return timings


def test_encode_timing_values() -> None:
    """Pin the physical layer: LG2 header, bit mark, and the two bit spaces."""
    timings = LgAcCommand(mode=LgAcMode.COOL, temperature=24).get_raw_timings()

    assert timings[:2] == [3200, -9900]
    assert len(timings) == 2 + 2 * 28 + 1
    assert all(mark == 550 for mark in timings[2::2])
    assert {abs(space) for space in timings[3::2]} == {550, 1600}


@pytest.mark.parametrize(
    ("mode", "temperature", "fan", "expected_frame"),
    [
        pytest.param(
            LgAcMode.COOL,
            26,
            LgAcFanSpeed.MEDIUM,
            _COOL_26_MEDIUM,
            id="cool_26_medium",
        ),
        pytest.param(
            LgAcMode.COOL,
            24,
            LgAcFanSpeed.MEDIUM_LOW,
            _COOL_24_MEDIUM_LOW,
            id="cool_24_medium_low",
        ),
        pytest.param(
            LgAcMode.COOL,
            24,
            LgAcFanSpeed.MEDIUM_HIGH,
            _COOL_24_MEDIUM_HIGH,
            id="cool_24_medium_high",
        ),
        pytest.param(LgAcMode.OFF, None, LgAcFanSpeed.AUTO, _OFF, id="off"),
    ],
)
def test_encode_matches_captured_frame(
    mode: LgAcMode,
    temperature: int | None,
    fan: LgAcFanSpeed,
    expected_frame: int,
) -> None:
    """Encoder output must equal the frame the remote sends."""
    cmd = LgAcCommand(mode=mode, temperature=temperature, fan=fan)
    assert _extract_frame(cmd.get_raw_timings()) == expected_frame


@pytest.mark.parametrize(
    "fan",
    [
        pytest.param(LgAcFanSpeed.LOW, id="low"),
        pytest.param(LgAcFanSpeed.HIGH, id="high"),
        pytest.param(LgAcFanSpeed.MEDIUM_HIGH, id="medium_high"),
    ],
)
def test_encode_off_ignores_fan(fan: LgAcFanSpeed) -> None:
    """Power-off is a fixed frame; the fan argument must not reach it."""
    cmd = LgAcCommand(mode=LgAcMode.OFF, fan=fan)
    assert _extract_frame(cmd.get_raw_timings()) == _OFF


def test_encode_dry_pins_temperature() -> None:
    """Dry encodes 24 °C whatever the caller asks for."""
    dry = LgAcCommand(mode=LgAcMode.DRY, temperature=20, fan=LgAcFanSpeed.LOW)
    cool_24 = LgAcCommand(mode=LgAcMode.COOL, temperature=24, fan=LgAcFanSpeed.LOW)

    dry_temp_nibble = (_extract_frame(dry.get_raw_timings()) >> 8) & 0xF
    cool_temp_nibble = (_extract_frame(cool_24.get_raw_timings()) >> 8) & 0xF
    assert dry_temp_nibble == cool_temp_nibble


@pytest.mark.parametrize(
    "mode",
    [
        pytest.param(LgAcMode.OFF, id="off"),
        pytest.param(LgAcMode.DRY, id="dry"),
        pytest.param(LgAcMode.FAN_ONLY, id="fan_only"),
    ],
)
def test_temperature_dropped_for_modes_that_ignore_it(mode: LgAcMode) -> None:
    """A temperature the frame cannot carry must not be stored."""
    assert LgAcCommand(mode=mode, temperature=25).temperature is None


def test_fan_dropped_for_off() -> None:
    """OFF is a fixed frame; a fan the caller passes must not be stored."""
    assert LgAcCommand(mode=LgAcMode.OFF, fan=LgAcFanSpeed.HIGH).fan is None


def test_default_modulation() -> None:
    """Default modulation must be 38 kHz."""
    cmd = LgAcCommand(mode=LgAcMode.OFF)
    assert cmd.modulation == 38000
    assert cmd.repeat_count == 0


@pytest.mark.parametrize(
    "mode",
    [
        pytest.param(LgAcMode.COOL, id="cool"),
        pytest.param(LgAcMode.HEAT, id="heat"),
    ],
)
def test_temperature_required_for_cool_heat(mode: LgAcMode) -> None:
    """COOL and HEAT modes must raise when temperature is omitted."""
    with pytest.raises(ValueError, match="temperature is required"):
        LgAcCommand(mode=mode)


@pytest.mark.parametrize(
    ("temp", "mode"),
    [
        pytest.param(15, LgAcMode.COOL, id="below_min_cool"),
        pytest.param(31, LgAcMode.COOL, id="above_max_cool"),
        pytest.param(15, LgAcMode.HEAT, id="below_min_heat"),
        pytest.param(31, LgAcMode.HEAT, id="above_max_heat"),
    ],
)
def test_temperature_out_of_range(temp: int, mode: LgAcMode) -> None:
    """Out-of-range temperatures must raise ValueError."""
    with pytest.raises(ValueError, match="out of range"):
        LgAcCommand(mode=mode, temperature=temp)


@pytest.mark.parametrize(
    ("frame", "mode", "temperature", "fan"),
    [
        pytest.param(
            _SET_COOL_24_AUTO, LgAcMode.COOL, 24, LgAcFanSpeed.AUTO, id="cool_24_auto"
        ),
        pytest.param(
            _SET_COOL_16_MEDIUM_HIGH,
            LgAcMode.COOL,
            16,
            LgAcFanSpeed.MEDIUM_HIGH,
            id="cool_16_medium_high",
        ),
        pytest.param(
            _SET_COOL_30_MEDIUM_HIGH,
            LgAcMode.COOL,
            30,
            LgAcFanSpeed.MEDIUM_HIGH,
            id="cool_30_medium_high",
        ),
        pytest.param(
            _SET_DRY_24_LOW, LgAcMode.DRY, None, LgAcFanSpeed.LOW, id="dry_low"
        ),
        pytest.param(
            _SET_FAN_ONLY_24_HIGH,
            LgAcMode.FAN_ONLY,
            None,
            LgAcFanSpeed.HIGH,
            id="fan_only_high",
        ),
        pytest.param(_OFF, LgAcMode.OFF, None, None, id="off"),
        pytest.param(
            _COOL_26_MEDIUM, LgAcMode.COOL, 26, LgAcFanSpeed.MEDIUM, id="cool_26_medium"
        ),
    ],
)
def test_decode_captured_frame(
    frame: int, mode: LgAcMode, temperature: int | None, fan: LgAcFanSpeed | None
) -> None:
    """Settings frames and power-on frames must decode to the same state."""
    result = LgAcCommand.from_raw_timings(_build_timings(frame))
    assert result is not None
    assert result.mode == mode
    assert result.temperature == temperature
    assert result.fan == fan


@pytest.mark.parametrize(
    ("mode", "temperature", "fan"),
    [
        pytest.param(LgAcMode.COOL, 22, LgAcFanSpeed.QUIET, id="cool_22_quiet"),
        pytest.param(LgAcMode.HEAT, 26, LgAcFanSpeed.MEDIUM, id="heat_26_medium"),
        pytest.param(LgAcMode.HEAT, 20, LgAcFanSpeed.LOW, id="heat_20_low"),
        pytest.param(LgAcMode.FAN_ONLY, None, LgAcFanSpeed.AUTO, id="fan_only_auto"),
    ],
)
def test_roundtrip(mode: LgAcMode, temperature: int | None, fan: LgAcFanSpeed) -> None:
    """Roundtrip encode-decode must preserve mode, fan, and temperature."""
    cmd = LgAcCommand(mode=mode, temperature=temperature, fan=fan)
    result = LgAcCommand.from_raw_timings(cmd.get_raw_timings())
    assert result is not None
    assert result.mode == mode
    assert result.temperature == temperature
    assert result.fan == fan


def test_decode_accepts_stretched_header_mark() -> None:
    """Receivers stretch marks; a 3200 µs header mark can arrive as 5121 µs."""
    result = LgAcCommand.from_raw_timings(
        _build_timings(_SET_COOL_24_AUTO, (5121, 9900))
    )
    assert result is not None
    assert result.mode == LgAcMode.COOL


def test_decode_accepts_alternate_header() -> None:
    """Some LG units use the longer 8500/4250 header with an identical payload."""
    result = LgAcCommand.from_raw_timings(_build_timings(_SET_COOL_24_AUTO, _ALT_HDR))
    assert result is not None
    assert result.mode == LgAcMode.COOL
    assert result.temperature == 24


def test_decode_returns_none_for_short_timings() -> None:
    """from_raw_timings must return None for incomplete signals."""
    assert LgAcCommand.from_raw_timings([500, -400]) is None


def test_decode_returns_none_without_trailing_mark() -> None:
    """A frame truncated before its trailing mark must not decode as valid."""
    timings = _build_timings(_SET_COOL_24_AUTO)
    assert LgAcCommand.from_raw_timings(timings[:-1]) is None


def test_decode_returns_none_for_invalid_header() -> None:
    """from_raw_timings must return None when the header space matches no LG variant."""
    timings = _build_timings(_SET_COOL_24_AUTO, (3200, 500))
    assert LgAcCommand.from_raw_timings(timings) is None


def test_decode_returns_none_for_nec_signal() -> None:
    """A NEC leader is close enough to the alternate LG header to pass the header gate.

    The signature is what rejects it, so it must keep doing so.
    """
    junk = [9000, -4500] + [560, -1690] * 32 + [560]
    assert LgAcCommand.from_raw_timings(junk) is None


def test_decode_returns_none_for_out_of_tolerance_bit() -> None:
    """A space matching neither a zero nor a one must reject the frame."""
    timings = _build_timings(_SET_COOL_24_AUTO)
    timings[3] = -1000  # between the zero (550) and one (1600) spaces
    assert LgAcCommand.from_raw_timings(timings) is None


@pytest.mark.parametrize(
    "frame",
    [
        # Valid signature and mode, checksum nibble 0x1 where 0x0 is correct.
        pytest.param(0x8800001, id="bad_checksum"),
        # Mode byte 0xFF maps to no LgAcMode; checksum 0xE is correct.
        pytest.param(0x88FF00E, id="unknown_mode"),
        # Fan nibble 0xF maps to no LgAcFanSpeed; checksum 0x0 is correct.
        pytest.param(0x88089F0, id="unknown_fan"),
        # COOL with temp nibble 0x0 decodes to 15 °C, below MIN_TEMP.
        pytest.param(0x8800055, id="temp_below_min"),
        # Display toggle: shares the 0xC0 mode byte with power-off but is not it.
        pytest.param(0x88C00A6, id="display_toggle"),
    ],
)
def test_decode_returns_none_for_invalid_frame(frame: int) -> None:
    """from_raw_timings must reject frames that fail validation."""
    assert LgAcCommand.from_raw_timings(_build_timings(frame)) is None


# The full 28-bit frame each code transmits, from the captures and IRremoteESP8266's
# ir_LG.h. Pins every button to its documented code and guards the 16-bit bodies against
# a typo, since the encoder derives the signature and checksum and cannot reveal one.
_CODE_FRAMES: dict[LGACCode, int] = {
    LGACCode.ION_GENERATOR_ON: 0x88C000C,
    LGACCode.ION_GENERATOR_OFF: 0x88C0084,
    LGACCode.LIGHT_TOGGLE: 0x88C00A6,
    LGACCode.AUTO_CLEAN_ON: 0x88C00B7,
    LGACCode.AUTO_CLEAN_OFF: 0x88C00C8,
    LGACCode.WIFI_TOGGLE: 0x88C0297,
    LGACCode.AUDIO_TOGGLE: 0x88C0758,
    LGACCode.ENERGY_LIMIT_80: 0x88C07D0,
    LGACCode.ENERGY_LIMIT_60: 0x88C07E1,
    LGACCode.ENERGY_LIMIT_OFF: 0x88C07F2,
    LGACCode.ENERGY_LIMIT_40: 0x88C0804,
    LGACCode.DIAGNOSE: 0x88C0CE6,
    LGACCode.JET: 0x8810089,
    LGACCode.VIRAAT: 0x88100DE,
    LGACCode.ECO: 0x88101F1,
    LGACCode.AI_CONVERTIBLE: 0x881408D,
    LGACCode.SWING_V_TOGGLE: 0x8810001,
    LGACCode.SWING_V_LOWEST: 0x8813048,
    LGACCode.SWING_V_LOW: 0x8813059,
    LGACCode.SWING_V_MIDDLE_LOW: 0x881306A,
    LGACCode.SWING_V_MIDDLE_HIGH: 0x881307B,
    LGACCode.SWING_V_HIGH: 0x881308C,
    LGACCode.SWING_V_HIGHEST: 0x881309D,
    LGACCode.SWING_V_SWING: 0x8813149,
    LGACCode.SWING_V_OFF: 0x881315A,
    LGACCode.SWING_H_LEFT: 0x88130BF,
    LGACCode.SWING_H_MIDDLE_LEFT: 0x88130C0,
    LGACCode.SWING_H_MIDDLE: 0x88130D1,
    LGACCode.SWING_H_MIDDLE_RIGHT: 0x88130E2,
    LGACCode.SWING_H_RIGHT: 0x88130F3,
    LGACCode.SWING_H_MIDDLE_TO_LEFT: 0x8813105,
    LGACCode.SWING_H_MIDDLE_TO_RIGHT: 0x8813116,
    LGACCode.SWING_H_SWING: 0x881316B,
    LGACCode.SWING_H_OFF: 0x881317C,
}


def test_code_frame_table_covers_every_code() -> None:
    """The expected-frame table must list every code, so parametrization is total."""
    assert set(_CODE_FRAMES) == set(LGACCode)


def test_fixed_command_encodes_signature_and_checksum() -> None:
    """A fixed-code command wraps its body in the LG2 header, signature and checksum."""
    timings = LgAcFixedCommand(code=LGACCode.LIGHT_TOGGLE).get_raw_timings()

    assert timings[:2] == [3200, -9900]
    assert len(timings) == 2 + 2 * _BITS + 1
    assert _extract_frame(timings) == _CODE_FRAMES[LGACCode.LIGHT_TOGGLE]


@pytest.mark.parametrize(
    "code",
    [
        pytest.param(1 << 16, id="too_wide"),
        pytest.param(-1, id="negative"),
    ],
)
def test_fixed_command_rejects_out_of_range_code(code: int) -> None:
    """A code body outside 16 bits must raise."""
    with pytest.raises(ValueError, match="16-bit value"):
        LgAcFixedCommand(code=code)


def test_fixed_command_default_modulation() -> None:
    """Default modulation must be 38 kHz."""
    cmd = LgAcFixedCommand(code=LGACCode.JET)
    assert cmd.modulation == 38000
    assert cmd.repeat_count == 0


@pytest.mark.parametrize("code", list(LGACCode), ids=lambda c: c.name)
def test_code_to_command_encodes_expected_frame(code: LGACCode) -> None:
    """Each code must encode to its documented full frame."""
    assert _extract_frame(code.to_command().get_raw_timings()) == _CODE_FRAMES[code]


@pytest.mark.parametrize("code", list(LGACCode), ids=lambda c: c.name)
def test_fixed_command_roundtrip(code: LGACCode) -> None:
    """Encoding then decoding a code must recover its body."""
    decoded = LgAcFixedCommand.from_raw_timings(code.to_command().get_raw_timings())
    assert decoded is not None
    assert decoded.code == code.value


def test_fixed_command_decodes_captured_frame() -> None:
    """A captured full frame must decode to the matching code body."""
    decoded = LgAcFixedCommand.from_raw_timings(_build_timings(0x88C00A6))
    assert decoded is not None
    assert decoded.code == LGACCode.LIGHT_TOGGLE


def test_fixed_command_from_raw_timings_rejects_bad_checksum() -> None:
    """A frame whose checksum nibble is wrong must not decode."""
    assert LgAcFixedCommand.from_raw_timings(_build_timings(0x8800001)) is None


@pytest.mark.parametrize("code", list(LGACCode), ids=lambda c: c.name)
def test_state_decoder_rejects_every_fixed_code(code: LGACCode) -> None:
    """A fixed-code frame carries no state, so LgAcCommand must not decode one."""
    timings = code.to_command().get_raw_timings()
    assert LgAcCommand.from_raw_timings(timings) is None


@pytest.mark.parametrize(("minutes", "frame"), _SLEEP_FRAMES)
def test_sleep_timer_encodes_frame(minutes: int, frame: int) -> None:
    """The sleep timer encoder output must equal the expected frame."""
    cmd = LgAcSleepTimerCommand(minutes=minutes)
    timings = cmd.get_raw_timings()

    assert timings[:2] == [3200, -9900]
    assert _extract_frame(timings) == frame
    assert cmd.modulation == 38000
    assert cmd.repeat_count == 0


@pytest.mark.parametrize(("minutes", "frame"), _SLEEP_FRAMES)
def test_sleep_timer_decodes_frame(minutes: int, frame: int) -> None:
    """A sleep timer frame decodes to its minutes, rebuilds, and is not a state."""
    timings = _build_timings(frame)
    result = LgAcSleepTimerCommand.from_raw_timings(timings)

    assert result is not None
    assert result.minutes == minutes
    rebuilt = LgAcSleepTimerCommand(minutes=result.minutes)
    assert _extract_frame(rebuilt.get_raw_timings()) == frame
    assert LgAcCommand.from_raw_timings(timings) is None


@pytest.mark.parametrize(
    "minutes",
    [
        pytest.param(-1, id="negative"),
        pytest.param(421, id="above_max"),
    ],
)
def test_sleep_timer_rejects_out_of_range_minutes(minutes: int) -> None:
    """A duration outside 0..420 must raise."""
    with pytest.raises(ValueError, match="out of range"):
        LgAcSleepTimerCommand(minutes=minutes)


@pytest.mark.parametrize(
    "frame",
    [
        pytest.param(_COOL_26_MEDIUM, id="state"),
        # Bodies just outside 0xA000..0xA1A4, with correct checksums.
        pytest.param(0x889FFF6, id="body_below_range"),
        pytest.param(0x88A1A5A, id="body_above_range"),
        pytest.param(0x88A03C8, id="bad_checksum"),
    ],
)
def test_sleep_timer_decode_returns_none_for_other_frames(frame: int) -> None:
    """Only a valid frame with a sleep timer body in range may decode."""
    assert LgAcSleepTimerCommand.from_raw_timings(_build_timings(frame)) is None


_ONE_HOUR = 0x88A03C9
# About the 40 ms LG leaves before a repeat.
_GAP = -40000
_REPEAT_CODE = [3200, -2250, _BIT_MARK]


@pytest.mark.parametrize(
    "capture",
    [
        pytest.param([*_build_timings(_ONE_HOUR), -10000], id="trailing_idle"),
        pytest.param(
            [*_build_timings(_ONE_HOUR), _GAP, *_REPEAT_CODE, _GAP, *_REPEAT_CODE],
            id="repeat_codes",
        ),
        pytest.param(
            [*_build_timings(_ONE_HOUR, _ALT_HDR), _GAP, 8500, -2250, _BIT_MARK],
            id="alternate_header_repeat_code",
        ),
        pytest.param(
            [*_build_timings(_ONE_HOUR), _GAP, *_build_timings(_ONE_HOUR)],
            id="frame_repeated",
        ),
        pytest.param(
            [*_build_timings(_ONE_HOUR), _GAP, *_build_timings(_ONE_HOUR)[:20]],
            id="frame_repeat_cut_short",
        ),
        pytest.param(
            [*_build_timings(_ONE_HOUR), _GAP, *_REPEAT_CODE[:2]],
            id="repeat_code_cut_short",
        ),
        # A receiver skew of +250 us lengthens marks and shortens spaces.
        pytest.param(
            [
                *_build_timings(_ONE_HOUR),
                _GAP,
                *[t + 250 for t in _build_timings(_ONE_HOUR)],
            ],
            id="skewed_second_copy",
        ),
        pytest.param(
            [*[t + 250 for t in _build_timings(_ONE_HOUR)], _GAP, 3450, -2000, 800],
            id="skewed_repeat_code",
        ),
        pytest.param(
            [
                *_build_timings(_ONE_HOUR),
                _GAP,
                *[t + 250 for t in _build_timings(_ONE_HOUR)[:20]],
            ],
            id="skewed_second_copy_cut_short",
        ),
        pytest.param(
            [*_build_timings(_ONE_HOUR), _GAP, 3450, -2000, 800],
            id="long_marks_in_repeat_code",
        ),
        pytest.param(
            [5121, *_build_timings(_ONE_HOUR)[1:], _GAP, *_REPEAT_CODE],
            id="stretched_header_mark",
        ),
        pytest.param(
            [3200, -12300, *_build_timings(_ONE_HOUR)[2:]],
            id="stretched_header_space",
        ),
        pytest.param(
            [
                *_build_timings(_ONE_HOUR),
                _GAP,
                *[t - 250 for t in _build_timings(_ONE_HOUR)],
            ],
            id="negatively_skewed_second_copy",
        ),
        # The shape of public captures that end in a blip (SmartIR 1062.json).
        pytest.param(
            [*_build_timings(_ONE_HOUR), -13661, 558, -109455],
            id="noise_blip",
        ),
    ],
)
def test_decode_accepts_repeats(capture: list[int]) -> None:
    """Idle and repeats of the frame after it do not stop it from decoding."""
    result = LgAcSleepTimerCommand.from_raw_timings(capture)

    assert result is not None
    assert result.minutes == 60


@pytest.mark.parametrize(
    "tail",
    [
        pytest.param([_GAP, *_build_timings(0x88A03C8)], id="damaged_copy"),
        pytest.param([_GAP, *_build_timings(_OFF)[:45]], id="other_frame_cut_short"),
        pytest.param([_GAP, 500, -500, 500], id="noise"),
        pytest.param([-500, 500], id="noise_without_gap"),
        pytest.param([_GAP, *_REPEAT_CODE, -500, 500], id="noise_glued_to_repeat"),
        pytest.param(
            [_GAP, *_REPEAT_CODE[:2], _GAP, *_REPEAT_CODE],
            id="cut_short_before_the_last",
        ),
        pytest.param(
            [_GAP, *_build_timings(_ONE_HOUR)[:3], -1200], id="unreadable_bit_cut_short"
        ),
        pytest.param([_GAP, _GAP], id="empty_repeat"),
        pytest.param(
            [_GAP, 3200, _GAP, *_REPEAT_CODE], id="header_mark_before_the_last"
        ),
    ],
)
def test_decode_rejects_damaged_trailing_data(tail: list[int]) -> None:
    """Anything after the frame that is not a repeat of it rejects the capture."""
    capture = [*_build_timings(_ONE_HOUR), *tail]

    assert LgAcSleepTimerCommand.from_raw_timings(capture) is None


def test_decode_rejects_a_cut_short_repeat_with_another_bit() -> None:
    """A repeat's bit must read as the frame's, however close the two timings are."""
    first = _build_timings(_ONE_HOUR)
    first[5] = -900  # Still a zero.
    repeat = [*_build_timings(_ONE_HOUR)[:5], -1250]  # A one.

    assert LgAcSleepTimerCommand.from_raw_timings([*first, _GAP, *repeat]) is None


@pytest.mark.parametrize(
    ("command", "frame"),
    [
        pytest.param(LgAcCommand, _COOL_26_MEDIUM, id="state"),
        pytest.param(LgAcFixedCommand, _ONE_HOUR, id="fixed"),
        pytest.param(LgAcSleepTimerCommand, _ONE_HOUR, id="sleep_timer"),
    ],
)
def test_decode_rejects_a_different_trailing_frame(
    command: type[LgAcCommand | LgAcFixedCommand | LgAcSleepTimerCommand], frame: int
) -> None:
    """A second, different frame in the capture is a conflict for every decoder."""
    capture = [*_build_timings(frame), _GAP, *_build_timings(_OFF)]

    assert command.from_raw_timings(capture) is None
