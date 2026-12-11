"""Gree air-conditioner IR protocol for the captured YB1F2 and YAP1F layouts.

``GreeAcCommand`` covers the captured YB1F2 layout, preserving the remote's latched
swing axes and mode on power-off. ``GreeYap1fCommand`` covers the YAP1F / YAP1FB
remote layout, and ``GreeAcIFeelReport`` covers its I-Feel room-temperature report.
For the other named remote layouts, select ``GreeModelCommand`` with an explicit
``GreeModel``. Similar framing does not imply identical field semantics.

Generic (YB1F2) framing:
A 9000/4500 leader, 620 marks, and 540 and 1600 spaces. Remotes vary around these
values, so the decoder matches bits with a window wide enough to also take a 562
mark and 562/1687 spaces.

A generic command is a single frame built from two bit blocks separated by a long
space:

  leader + block A (35 data bits) + end pulse + ~19980 us space
         + block B (32 data bits) + end pulse

YAP1F framing:
Uses captured timing means (8796/4365 us leader, 673 us marks, 516/1580 us zero/one
spaces) and 19500/39000/19500 us inter-burst gaps, ending on the final mark.
Commands send 4 bursts (state A, state B, fixed ``000000a0``, fixed ``000000a0``),
or 6 bursts when the remote's off-timer is set (state pair, companion pair carrying
the remote's timer/schedule state in block B, fixed pair).

Bits are sent least-significant first within each field; index 0 below is the first
transmitted bit.

Block A (35 bits):
  bits 0-2:   mode
  bit 3:      power
  bits 4-5:   fan speed
  bit 6:      swing (set while either axis is actually swinging)
  bit 7:      sleep
  bits 8-11:  temperature (temp_c - 16)
  bits 12-19: timer (half hour at 12, hour tens at 13-14, enabled at 15,
              hour units at 16-19; the hour is split into decimal digits)
  bit 20:     turbo
  bit 21:     display light
  bit 22:     anion
  bit 23:     blow
  bits 24-25: fresh-air intake (the fourth value is undefined)
  bit 26:     YAP1F Fahrenheit half-step offset (extra °F bit)
  bit 27:     YAP1F Fahrenheit display-unit flag
  bits 28,30,33: fixed trailer

Block B (32 bits):
  bit 0:      vertical swing (generic YB1F2)
  bits 0-3:   YAP1F vertical vane position (0=off; 1,7,9,11=active sweep; 2..6=fixed)
  bit 4:      horizontal swing (generic YB1F2)
  bits 4-7:   YAP1F horizontal vane position (0=off; 1,13=active sweep; 2..6,12=fixed)
  bits 8-9:   YAP1F display temperature source (0..3)
  bit 10:     YAP1F I-Feel enabled flag
  bit 13:     generic signature bit (set by encoder; generic decoder ignores it)
  bits 14-15: YAP1F fixed byte-1 high bits (0xC0 with bits 8-9 default 0b10 -> 0xC2)
  bit 26:     YAP1F energy-saving / 8 °C frost-protection bit (shared wire bit:
              Econo in Cool mode, 8 °C heating / absence in Heat mode)
  bits 28-31: checksum

Block A's bit 6 records whether anything is swinging; block B says which axis (or
vane selection on YAP1F). Block B's fields latch: they keep the last selected axis
after swing is switched off, so they only describe live movement while block A's
bit 6 is set. The checksum is computed over block B's latched nibbles rather than
the effective state.

Only part of the state enters the checksum, so many fields do not affect it; see
``_checksum``.
"""

from enum import IntEnum
from typing import Self, override

from . import Command

MIN_TEMP = 16
MAX_TEMP = 30
MIN_TEMP_F = 60
MAX_TEMP_F = 86

MIN_TIMER_HOURS = 0.5
MAX_TIMER_HOURS = 24

_TEMP_OFFSET = 16

_LEADER_MARK = 9000
_LEADER_SPACE = 4500
_BIT_MARK = 620
_BIT_ONE_SPACE = 1600
_BIT_ZERO_SPACE = 540

# Long mid-frame space after block A, and the trailing space after block B.
_FRAME_GAP = 19980

# YAP1F capture timing means.
_YAP1F_LEADER_MARK = 8796
_YAP1F_LEADER_SPACE = 4365
_YAP1F_BIT_MARK = 673
_YAP1F_BIT_ONE_SPACE = 1580
_YAP1F_BIT_ZERO_SPACE = 516
_YAP1F_GAPS = (19500, 39000, 19500)

# The I-Feel room-temperature report has its own, shorter leader (5854/2900 us).
_YAP1F_REPORT_LEADER_MARK = 5854
_YAP1F_REPORT_LEADER_SPACE = 2900
_YAP1F_REPORT_TAG = 0xA5
YAP1F_REPORT_MAX_TEMP = 50

_FRAME_A_BITS = 35
_FRAME_B_BITS = 32

# YAP1F vane positions accepted by ``swing_v_position`` and ``swing_h_position``.
YAP1F_SWING_POSITIONS = (0, 1, 2, 3, 4, 5, 6, 7, 9, 11)
YAP1F_SWING_H_POSITIONS = (0, 1, 2, 3, 4, 5, 6, 12, 13)
_YAP1F_ACTIVE_SWING_V_POSITIONS = (1, 7, 9, 11)
_YAP1F_ACTIVE_SWING_H_POSITIONS = (1, 13)

# Block-B byte-1 base on YAP1F: bits 14-15 set (0xC0), display_temp=2 (0x02) -> 0xC2.
_YAP1F_B1_DEFAULT = 0xC2

_TOLERANCE = 0.35
# Marks are stretched by receiver AGC far more than spaces, so bit timing is matched
# with an absolute window that keeps a zero and a one space apart (540 vs 1600). The
# window is also wide enough to decode remotes emitting a 562 mark and 562/1687
# spaces.
_BIT_TOLERANCE = 350

# Block A field positions (bit index, width), LSB-first within the field.
_A_MODE = (0, 3)
_A_POWER = 3
_A_FAN = (4, 2)
_A_SWING = 6
_A_SLEEP = 7
_A_TEMP = (8, 4)
_A_TIMER_HALF = 12
_A_TIMER_TENS = (13, 2)
_A_TIMER_ENABLED = 15
_A_TIMER_UNITS = (16, 4)
_A_TURBO = 20
_A_DISPLAY = 21
_A_ANION = 22
_A_BLOW = 23
_A_FRESH_AIR = (24, 2)
_A_TEMP_EXTRA_F = 26
_A_USE_FAHRENHEIT = 27
_A_TRAILER = (28, 30, 33)

# Block B field positions.
_B_SWING_V = 0
_B_SWING_V_FIELD = (0, 4)
_B_SWING_H = 4
_B_SWING_H_FIELD = (4, 4)
_B_SIGNATURE = 13
_B1_DISPLAY_TEMP = (8, 2)
_B1_IFEEL = 10
_B_ECONO = 26
_B_CHECKSUM = (28, 4)

# The checksum starts from a fixed base rather than zero.
_CHECKSUM_BASE = 10


class GreeAcMode(IntEnum):
    """AC operating mode; value is the mode field at block A bits 0-2."""

    AUTO = 0
    COOL = 1
    DRY = 2
    FAN_ONLY = 3
    HEAT = 4


class GreeAcFanSpeed(IntEnum):
    """Fan speed; value is the fan field at block A bits 4-5."""

    AUTO = 0
    LOW = 1
    MEDIUM = 2
    HIGH = 3


class GreeAcFreshAir(IntEnum):
    """Fresh-air intake; value is the field at block A bits 24-25.

    The field's fourth value is not produced by the remote and has no known
    meaning, so it is rejected when decoding.
    """

    OFF = 0
    LEVEL_1 = 1
    LEVEL_2 = 2


def _get_field(bits: list[int], start: int, width: int) -> int:
    """Read a LSB-first field of the given width from a bit list."""
    return sum(bits[start + i] << i for i in range(width))


def _set_field(bits: list[int], start: int, width: int, value: int) -> None:
    """Write a LSB-first field of the given width into a bit list."""
    for i in range(width):
        bits[start + i] = (value >> i) & 1


def _pack_timer(bits: list[int], hours: float | None) -> None:
    """Write a timer setting into block A bits 12-19; an off timer leaves them zero."""
    if hours is None:
        return
    whole_hours, half = divmod(round(hours * 2), 2)
    tens, units = divmod(whole_hours, 10)
    bits[_A_TIMER_HALF] = half
    _set_field(bits, *_A_TIMER_TENS, tens)
    bits[_A_TIMER_ENABLED] = 1
    _set_field(bits, *_A_TIMER_UNITS, units)


def _unpack_timer(bits: list[int]) -> float | None:
    """Read the timer from block A bits 12-19, or None when it is off.

    Raises ValueError for a digit or duration the remote cannot produce, so the
    decoder rejects the frame alongside the undefined enum values.
    """
    half = bits[_A_TIMER_HALF]
    tens = _get_field(bits, *_A_TIMER_TENS)
    units = _get_field(bits, *_A_TIMER_UNITS)

    if not bits[_A_TIMER_ENABLED]:
        # The remote zeroes the whole field when the timer is off.
        if half or tens or units:
            raise ValueError("timer bits set while the timer is off")
        return None

    hours = tens * 10 + units + 0.5 * half
    if units > 9 or not MIN_TIMER_HOURS <= hours <= MAX_TIMER_HOURS:
        raise ValueError(
            f"timer {hours} out of range {MIN_TIMER_HOURS}..{MAX_TIMER_HOURS}"
        )
    return hours


def _checksum(frame_a: list[int], frame_b: list[int]) -> int:
    """Return the block B checksum nibble for the two blocks as sent.

    The state is eight bytes, block A's 32 data bits followed by block B's. The sum
    takes the low nibble of the first four and the high nibble of the next three, so
    half of the state stays outside it: mode, power, temperature, the timer hour
    units, fresh air and horizontal swing enter, while sleep, the rest of the timer,
    turbo, display, anion, blow and vertical swing do not.
    """
    total = _CHECKSUM_BASE
    total += sum(_get_field(frame_a, 8 * i, 4) for i in range(4))
    total += sum(_get_field(frame_b, 8 * i + 4, 4) for i in range(3))
    return total & 0xF


def _is_close(actual: int, expected: int, tolerance: float) -> bool:
    """Check if a timing is within the given relative tolerance of the expected."""
    margin = expected * tolerance
    return expected - margin <= actual <= expected + margin


def _decode_bit(
    mark: int,
    space: int,
    *,
    bit_mark: int = _BIT_MARK,
    bit_zero_space: int = _BIT_ZERO_SPACE,
    bit_one_space: int = _BIT_ONE_SPACE,
) -> int | None:
    """Decode one bit from its mark and space, or None if it matches neither."""
    if abs(mark - bit_mark) > _BIT_TOLERANCE:
        return None
    if abs(space - bit_zero_space) <= _BIT_TOLERANCE:
        return 0
    if abs(space - bit_one_space) <= _BIT_TOLERANCE:
        return 1
    return None


def _encode_frame(
    bits: list[int],
    *,
    leader: bool,
    leader_mark: int = _LEADER_MARK,
    leader_space: int = _LEADER_SPACE,
    bit_mark: int = _BIT_MARK,
    bit_one_space: int = _BIT_ONE_SPACE,
    bit_zero_space: int = _BIT_ZERO_SPACE,
) -> list[int]:
    """Encode a bit list into raw timings, with or without the leader."""
    timings: list[int] = [leader_mark, -leader_space] if leader else []
    for bit in bits:
        timings.append(bit_mark)
        timings.append(-(bit_one_space if bit else bit_zero_space))
    timings.append(bit_mark)
    return timings


def _decode_bits(
    timings: list[int],
    offset: int,
    count: int,
    *,
    bit_mark: int = _BIT_MARK,
    bit_zero_space: int = _BIT_ZERO_SPACE,
    bit_one_space: int = _BIT_ONE_SPACE,
) -> list[int] | None:
    """Decode ``count`` bits starting at ``offset``, or None on any bad bit."""
    bits: list[int] = []
    for i in range(count):
        space = timings[offset + 2 * i + 1]
        if space >= 0:
            return None
        bit = _decode_bit(
            timings[offset + 2 * i],
            -space,
            bit_mark=bit_mark,
            bit_zero_space=bit_zero_space,
            bit_one_space=bit_one_space,
        )
        if bit is None:
            return None
        bits.append(bit)
    return bits


def _yap1f_fixed_pair() -> tuple[list[int], list[int]]:
    """Build the fixed ``000000a0 / 000000a0`` continuation pair (cf. gree_models)."""
    fixed_a = [0] * _FRAME_A_BITS
    fixed_a[29] = 1
    fixed_a[31] = 1
    fixed_a[33] = 1
    fixed_b = [0] * _FRAME_B_BITS
    _set_field(fixed_b, *_B_CHECKSUM, _checksum(fixed_a, fixed_b))
    return fixed_a, fixed_b


class GreeAcCommand(Command):
    """Gree air-conditioner IR command for the captured YB1F2 layout.

    ``temperature`` is in whole degrees celsius, 16 to 30.

    ``timer_hours`` is the countdown the remote is set to, 0.5 to 24 in half-hour
    steps, or None when the timer is off.
    """

    power: bool
    mode: GreeAcMode
    temperature: int
    fan: GreeAcFanSpeed
    swing_v: bool
    swing_h: bool
    turbo: bool
    display: bool
    blow: bool
    sleep: bool
    timer_hours: float | None
    anion: bool
    fresh_air: GreeAcFreshAir

    def __init__(
        self,
        *,
        power: bool = True,
        mode: GreeAcMode,
        temperature: int,
        fan: GreeAcFanSpeed = GreeAcFanSpeed.AUTO,
        swing_v: bool = False,
        swing_h: bool = False,
        turbo: bool = False,
        display: bool = True,
        blow: bool = False,
        sleep: bool = False,
        timer_hours: float | None = None,
        anion: bool = False,
        fresh_air: GreeAcFreshAir = GreeAcFreshAir.OFF,
        modulation: int = 38000,
    ) -> None:
        """Initialize the Gree AC IR command."""
        super().__init__(modulation=modulation)

        self._validate_temperature(temperature)
        if timer_hours is not None:
            if not MIN_TIMER_HOURS <= timer_hours <= MAX_TIMER_HOURS:
                raise ValueError(
                    f"timer_hours {timer_hours} out of range "
                    f"{MIN_TIMER_HOURS}..{MAX_TIMER_HOURS}"
                )
            if (timer_hours * 2) % 1:
                raise ValueError(f"timer_hours {timer_hours} is not a multiple of 0.5")

        self.power = power
        self.mode = mode
        self.temperature = temperature
        self.fan = fan
        self.swing_v = swing_v
        self.swing_h = swing_h
        self.turbo = turbo
        self.display = display
        self.blow = blow
        self.sleep = sleep
        self.timer_hours = timer_hours
        self.anion = anion
        self.fresh_air = fresh_air

    def _validate_temperature(self, temperature: int) -> None:
        """Validate the temperature setpoint range."""
        if not MIN_TEMP <= temperature <= MAX_TEMP:
            raise ValueError(
                f"temperature {temperature} out of range {MIN_TEMP}..{MAX_TEMP}"
            )

    def _build_common_frame_a(self) -> list[int]:
        """Build block A with the fields shared across Gree AC layouts."""
        frame_a = [0] * _FRAME_A_BITS
        _set_field(frame_a, *_A_MODE, self.mode.value)
        frame_a[_A_POWER] = int(self.power)
        _set_field(frame_a, *_A_FAN, self.fan.value)
        frame_a[_A_SWING] = int(self.swing_v or self.swing_h)
        frame_a[_A_SLEEP] = int(self.sleep)
        _pack_timer(frame_a, self.timer_hours)
        frame_a[_A_TURBO] = int(self.turbo)
        frame_a[_A_DISPLAY] = int(self.display)
        frame_a[_A_ANION] = int(self.anion)
        frame_a[_A_BLOW] = int(self.blow)
        _set_field(frame_a, *_A_FRESH_AIR, self.fresh_air.value)
        for index in _A_TRAILER:
            frame_a[index] = 1
        return frame_a

    @staticmethod
    def _decode_common_fields(
        frame_a: list[int],
    ) -> tuple[
        bool,
        GreeAcMode,
        GreeAcFanSpeed,
        GreeAcFreshAir,
        float | None,
        bool,
        bool,
        bool,
        bool,
        bool,
    ]:
        """Decode common block A fields, raising ValueError on undefined values."""
        return (
            bool(frame_a[_A_POWER]),
            GreeAcMode(_get_field(frame_a, *_A_MODE)),
            GreeAcFanSpeed(_get_field(frame_a, *_A_FAN)),
            GreeAcFreshAir(_get_field(frame_a, *_A_FRESH_AIR)),
            _unpack_timer(frame_a),
            bool(frame_a[_A_TURBO]),
            bool(frame_a[_A_DISPLAY]),
            bool(frame_a[_A_BLOW]),
            bool(frame_a[_A_SLEEP]),
            bool(frame_a[_A_ANION]),
        )

    @override
    def get_raw_timings(self) -> list[int]:
        """Get raw timings for the Gree AC command."""
        frame_a = self._build_common_frame_a()
        _set_field(frame_a, *_A_TEMP, self.temperature - _TEMP_OFFSET)

        frame_b = [0] * _FRAME_B_BITS
        frame_b[_B_SWING_V] = int(self.swing_v)
        frame_b[_B_SWING_H] = int(self.swing_h)
        frame_b[_B_SIGNATURE] = 1
        _set_field(frame_b, *_B_CHECKSUM, _checksum(frame_a, frame_b))

        timings = _encode_frame(frame_a, leader=True)
        timings.append(-_FRAME_GAP)
        timings.extend(_encode_frame(frame_b, leader=False))
        timings.append(-_FRAME_GAP)
        return timings

    @classmethod
    def from_raw_timings(cls, timings: list[int]) -> Self | None:
        """Decode raw IR timings into a GreeAcCommand.

        Expects block A followed by block B, as ``get_raw_timings`` emits them.
        Returns a GreeAcCommand if the timings match, or None otherwise.
        """
        # Block A: leader (2) + 35 bit pairs (70) + end mark (1).
        frame_a_len = 2 + 2 * _FRAME_A_BITS + 1
        # Then the mid-frame gap (1), then block B: 32 bit pairs (64) + end mark (1).
        if len(timings) < frame_a_len + 1 + 2 * _FRAME_B_BITS + 1:
            return None

        if not _is_close(timings[0], _LEADER_MARK, _TOLERANCE) or not _is_close(
            abs(timings[1]), _LEADER_SPACE, _TOLERANCE
        ):
            return None

        frame_a = _decode_bits(timings, 2, _FRAME_A_BITS)
        if frame_a is None:
            return None
        if abs(timings[2 + 2 * _FRAME_A_BITS] - _BIT_MARK) > _BIT_TOLERANCE:
            return None

        # The mid-frame gap is a space, so it must be negative as well as long.
        if timings[frame_a_len] >= 0 or not _is_close(
            abs(timings[frame_a_len]), _FRAME_GAP, _TOLERANCE
        ):
            return None

        frame_b_start = frame_a_len + 1
        frame_b = _decode_bits(timings, frame_b_start, _FRAME_B_BITS)
        if frame_b is None:
            return None
        if abs(timings[frame_b_start + 2 * _FRAME_B_BITS] - _BIT_MARK) > _BIT_TOLERANCE:
            return None

        for index in _A_TRAILER:
            if frame_a[index] != 1:
                return None

        # The checksum is computed over the frames as sent, so over block B's latched
        # horizontal bit rather than the effective swing state.
        if _get_field(frame_b, *_B_CHECKSUM) != _checksum(frame_a, frame_b):
            return None

        # The mode, fan, fresh-air and timer fields are wider than the values the
        # protocol defines.
        try:
            (
                power,
                mode,
                fan,
                fresh_air,
                timer_hours,
                turbo,
                display,
                blow,
                sleep,
                anion,
            ) = cls._decode_common_fields(frame_a)
        except ValueError:
            return None

        temperature = _get_field(frame_a, *_A_TEMP) + _TEMP_OFFSET
        if not MIN_TEMP <= temperature <= MAX_TEMP:
            return None

        # Block B's two bits latch the axis last selected and keep that value after
        # swing is switched off, so block A's bit is what says whether anything is
        # actually swinging. Turning one axis off while both ran sends block A's bit
        # clear with the other axis still set in block B.
        swinging = bool(frame_a[_A_SWING])
        swing_v = swinging and bool(frame_b[_B_SWING_V])
        swing_h = swinging and bool(frame_b[_B_SWING_H])

        return cls(
            power=power,
            mode=mode,
            temperature=temperature,
            fan=fan,
            swing_v=swing_v,
            swing_h=swing_h,
            turbo=turbo,
            display=display,
            blow=blow,
            sleep=sleep,
            timer_hours=timer_hours,
            anion=anion,
            fresh_air=fresh_air,
        )


class GreeYap1fCommand(GreeAcCommand):
    """Gree YAP1F / YAP1FB air-conditioner IR command.

    ``temperature`` is in whole degrees Celsius (16 to 30), or Fahrenheit (60 to
    86) when ``is_fahrenheit`` is true.

    ``econo`` sets block B bit 26 (Econo in Cool mode, 8 °C frost-protection /
    absence heating in Heat mode; the remote uses the same wire bit for both).

    ``timer_companion`` preserves the extra 28-bit timer payload from captured
    6-burst commands. When ``timer_hours`` is set without ``timer_companion``,
    the encoder emits the 4-burst state + fixed signal; the remote itself emits
    6 bursts whenever the timer is programmed.
    """

    is_fahrenheit: bool
    econo: bool
    display_temp: int
    ifeel: bool
    swing_v_position: int
    swing_h_position: int
    timer_companion: int | None

    def __init__(
        self,
        *,
        power: bool = True,
        mode: GreeAcMode,
        temperature: int,
        fan: GreeAcFanSpeed = GreeAcFanSpeed.AUTO,
        swing_v: bool = False,
        swing_h: bool | None = None,
        swing_v_position: int | None = None,
        swing_h_position: int | None = None,
        is_fahrenheit: bool = False,
        econo: bool = False,
        display_temp: int = 2,
        turbo: bool = False,
        display: bool = True,
        blow: bool = False,
        sleep: bool = False,
        timer_hours: float | None = None,
        timer_companion: int | None = None,
        anion: bool = False,
        fresh_air: GreeAcFreshAir = GreeAcFreshAir.OFF,
        ifeel: bool = False,
        modulation: int = 38000,
    ) -> None:
        """Initialize the Gree YAP1F IR command."""
        self.is_fahrenheit = is_fahrenheit
        if timer_companion is not None:
            if timer_hours is None:
                raise ValueError("timer_companion requires timer_hours")
            if not 0 <= timer_companion < 1 << 28:
                raise ValueError(f"unsupported timer_companion {timer_companion}")
        if (
            swing_v_position is not None
            and swing_v_position not in YAP1F_SWING_POSITIONS
        ):
            raise ValueError(f"unsupported swing_v_position {swing_v_position}")
        if (
            swing_h_position is not None
            and swing_h_position not in YAP1F_SWING_H_POSITIONS
        ):
            raise ValueError(f"unsupported swing_h_position {swing_h_position}")
        if display_temp not in range(4):
            raise ValueError(f"unsupported display_temp {display_temp}")

        resolved_v_pos = (
            (1 if swing_v else 0) if swing_v_position is None else swing_v_position
        )
        if swing_v and resolved_v_pos not in _YAP1F_ACTIVE_SWING_V_POSITIONS:
            raise ValueError(
                f"swing_v=True conflicts with fixed swing_v_position {resolved_v_pos}"
            )

        if swing_h is None:
            resolved_h_pos = 0 if swing_h_position is None else swing_h_position
            resolved_h = resolved_h_pos in _YAP1F_ACTIVE_SWING_H_POSITIONS
        else:
            resolved_h_pos = (
                (1 if swing_h else 0) if swing_h_position is None else swing_h_position
            )
            if swing_h and resolved_h_pos not in _YAP1F_ACTIVE_SWING_H_POSITIONS:
                raise ValueError(
                    "swing_h=True conflicts with fixed "
                    f"swing_h_position {resolved_h_pos}"
                )
            resolved_h = swing_h

        if (
            resolved_h
            and not swing_v
            and resolved_v_pos in _YAP1F_ACTIVE_SWING_V_POSITIONS
        ):
            raise ValueError(
                "swing_v=False conflicts with active swing_v_position "
                f"{resolved_v_pos} while swing_h=True"
            )
        if (
            swing_v
            and not resolved_h
            and resolved_h_pos in _YAP1F_ACTIVE_SWING_H_POSITIONS
        ):
            raise ValueError(
                "swing_h=False conflicts with active swing_h_position "
                f"{resolved_h_pos} while swing_v=True"
            )

        super().__init__(
            power=power,
            mode=mode,
            temperature=temperature,
            fan=fan,
            swing_v=swing_v,
            swing_h=resolved_h,
            turbo=turbo,
            display=display,
            blow=blow,
            sleep=sleep,
            timer_hours=timer_hours,
            anion=anion,
            fresh_air=fresh_air,
            modulation=modulation,
        )
        self.swing_v_position = resolved_v_pos
        self.swing_h_position = resolved_h_pos
        self.econo = econo
        self.display_temp = display_temp
        self.ifeel = ifeel
        self.timer_companion = timer_companion

    @override
    def _validate_temperature(self, temperature: int) -> None:
        """Validate the Celsius or Fahrenheit setpoint range."""
        min_temp, max_temp = (
            (MIN_TEMP_F, MAX_TEMP_F) if self.is_fahrenheit else (MIN_TEMP, MAX_TEMP)
        )
        if not min_temp <= temperature <= max_temp:
            raise ValueError(
                f"temperature {temperature} out of range {min_temp}..{max_temp}"
            )

    @override
    def get_raw_timings(self) -> list[int]:
        """Get raw timings for the YAP1F command (4 bursts, or 6 with companion)."""
        frame_a = self._build_common_frame_a()
        if self.is_fahrenheit:
            half_steps = max(0, (10 * self.temperature - 608 + 8) // 9)
            temp_nibble, extra_f = divmod(half_steps, 2)
            _set_field(frame_a, *_A_TEMP, temp_nibble)
            frame_a[_A_TEMP_EXTRA_F] = extra_f
            frame_a[_A_USE_FAHRENHEIT] = 1
        else:
            _set_field(frame_a, *_A_TEMP, self.temperature - _TEMP_OFFSET)

        frame_b = [0] * _FRAME_B_BITS
        _set_field(frame_b, *_B_SWING_V_FIELD, self.swing_v_position)
        _set_field(frame_b, *_B_SWING_H_FIELD, self.swing_h_position)
        _set_field(frame_b, 8, 8, _YAP1F_B1_DEFAULT)
        _set_field(frame_b, *_B1_DISPLAY_TEMP, self.display_temp)
        frame_b[_B1_IFEEL] = int(self.ifeel)
        frame_b[_B_ECONO] = int(self.econo)
        _set_field(frame_b, *_B_CHECKSUM, _checksum(frame_a, frame_b))

        frames: list[list[int]] = [frame_a, frame_b]
        if self.timer_companion is not None:
            companion_a = list(frame_a)
            companion_a[28] = 0
            companion_a[29] = 1
            companion_b = [0] * _FRAME_B_BITS
            _set_field(companion_b, 0, 28, self.timer_companion)
            _set_field(companion_b, *_B_CHECKSUM, _checksum(companion_a, companion_b))
            frames.extend((companion_a, companion_b))
        frames.extend(_yap1f_fixed_pair())

        timings: list[int] = []
        for index, bits in enumerate(frames):
            timings.extend(
                _encode_frame(
                    bits,
                    leader=index % 2 == 0,
                    leader_mark=_YAP1F_LEADER_MARK,
                    leader_space=_YAP1F_LEADER_SPACE,
                    bit_mark=_YAP1F_BIT_MARK,
                    bit_one_space=_YAP1F_BIT_ONE_SPACE,
                    bit_zero_space=_YAP1F_BIT_ZERO_SPACE,
                )
            )
            if index < len(frames) - 1:
                timings.append(-_YAP1F_GAPS[index % 2])
        return timings

    @classmethod
    @override
    def from_raw_timings(cls, timings: list[int]) -> Self | None:
        """Decode raw 4-burst or 6-burst YAP1F timings into a GreeYap1fCommand."""
        if timings and timings[-1] <= -10000:
            timings = timings[:-1]
        a_length = 2 + 2 * _FRAME_A_BITS + 1
        b_length = 2 * _FRAME_B_BITS + 1
        pair_count: int
        if len(timings) == 2 * (a_length + b_length) + 3:
            pair_count = 2
        elif len(timings) == 3 * (a_length + b_length) + 5:
            pair_count = 3
        else:
            return None

        decoded_frames: list[list[int]] = []
        offset = 0
        for burst in range(2 * pair_count):
            leader = burst % 2 == 0
            length = a_length if leader else b_length
            frame = timings[offset : offset + length]
            if leader and (
                frame[1] >= 0
                or not _is_close(frame[0], _YAP1F_LEADER_MARK, _TOLERANCE)
                or not _is_close(-frame[1], _YAP1F_LEADER_SPACE, _TOLERANCE)
            ):
                return None
            bit_offset = 2 if leader else 0
            bit_count = _FRAME_A_BITS if leader else _FRAME_B_BITS
            bits = _decode_bits(
                frame,
                bit_offset,
                bit_count,
                bit_mark=_YAP1F_BIT_MARK,
                bit_zero_space=_YAP1F_BIT_ZERO_SPACE,
                bit_one_space=_YAP1F_BIT_ONE_SPACE,
            )
            if bits is None or abs(frame[-1] - _YAP1F_BIT_MARK) > _BIT_TOLERANCE:
                return None
            if burst < 2 * pair_count - 1:
                gap = timings[offset + length]
                if gap >= 0 or not _is_close(-gap, _YAP1F_GAPS[burst % 2], _TOLERANCE):
                    return None
                offset += length + 1
            decoded_frames.append(bits)

        state_a, state_b = decoded_frames[0], decoded_frames[1]
        fixed_a, fixed_b = decoded_frames[-2], decoded_frames[-1]
        if (fixed_a, fixed_b) != _yap1f_fixed_pair():
            return None

        timer_companion: int | None = None
        if pair_count == 3:
            companion_a, companion_b = decoded_frames[2], decoded_frames[3]
            expected_companion_a = list(state_a)
            expected_companion_a[28] = 0
            expected_companion_a[29] = 1
            if companion_a != expected_companion_a or _get_field(
                companion_b, *_B_CHECKSUM
            ) != _checksum(companion_a, companion_b):
                return None
            timer_companion = _get_field(companion_b, 0, 28)

        if any(state_a[index] != 1 for index in _A_TRAILER):
            return None
        # Byte 8's low bits carry display_temp (0..1) and ifeel (2).
        if (
            _get_field(state_b, 8, 8) & ~0x07 != _YAP1F_B1_DEFAULT & ~0x07
            or _get_field(state_b, 16, 8) != 0
            or _get_field(state_b, 24, 2) != 0
            or _get_field(state_b, 27, 1) != 0
            or _get_field(state_b, *_B_CHECKSUM) != _checksum(state_a, state_b)
        ):
            return None

        swing_v_position = _get_field(state_b, *_B_SWING_V_FIELD)
        swing_h_position = _get_field(state_b, *_B_SWING_H_FIELD)
        if (
            swing_v_position not in YAP1F_SWING_POSITIONS
            or swing_h_position not in YAP1F_SWING_H_POSITIONS
        ):
            return None

        try:
            (
                power,
                mode,
                fan,
                fresh_air,
                timer_hours,
                turbo,
                display,
                blow,
                sleep,
                anion,
            ) = cls._decode_common_fields(state_a)
        except ValueError:
            return None

        if timer_companion is not None and timer_hours is None:
            return None

        temp_nibble = _get_field(state_a, *_A_TEMP)
        extra_f = state_a[_A_TEMP_EXTRA_F]
        is_fahrenheit = bool(state_a[_A_USE_FAHRENHEIT])
        if is_fahrenheit:
            half_steps = 2 * temp_nibble + extra_f
            temperature = (608 + 9 * half_steps) // 10
            if (
                not MIN_TEMP_F <= temperature <= MAX_TEMP_F
                or max(0, (10 * temperature - 608 + 8) // 9) != half_steps
            ):
                return None
        else:
            if extra_f:
                return None
            temperature = temp_nibble + _TEMP_OFFSET
            if not MIN_TEMP <= temperature <= MAX_TEMP:
                return None

        # On YAP1F, block A's swing bit indicates whether either axis is actively
        # swinging; each axis is active when its position nibble holds an active
        # sweep code.
        swinging = bool(state_a[_A_SWING])
        swing_v = swinging and swing_v_position in _YAP1F_ACTIVE_SWING_V_POSITIONS
        swing_h = swinging and swing_h_position in _YAP1F_ACTIVE_SWING_H_POSITIONS
        if swinging and not swing_v and not swing_h:
            return None

        return cls(
            power=power,
            mode=mode,
            temperature=temperature,
            is_fahrenheit=is_fahrenheit,
            fan=fan,
            swing_v=swing_v,
            swing_h=swing_h,
            swing_v_position=swing_v_position,
            swing_h_position=swing_h_position,
            econo=bool(state_b[_B_ECONO]),
            display_temp=_get_field(state_b, *_B1_DISPLAY_TEMP),
            turbo=turbo,
            display=display,
            blow=blow,
            sleep=sleep,
            timer_hours=timer_hours,
            timer_companion=timer_companion,
            anion=anion,
            fresh_air=fresh_air,
            ifeel=bool(state_b[_B1_IFEEL]),
        )


class GreeAcIFeelReport(Command):
    """Gree YAP1F "I-Feel" room-temperature report.

    With I-Feel on, the remote follows its state frames with a separate short
    burst carrying the temperature it measures: a 5854/2900 us leader, 16 data
    bits, then one bit mark. The bits are sent least-significant first per byte:
    byte 0 is the room temperature in whole degrees Celsius, byte 1 is the
    constant 0xA5. There is no checksum.
    """

    temperature: int

    def __init__(self, *, temperature: int, modulation: int = 38000) -> None:
        """Initialize the report with a room temperature in whole deg C."""
        super().__init__(modulation=modulation)
        if not 0 <= temperature <= YAP1F_REPORT_MAX_TEMP:
            raise ValueError(
                f"temperature {temperature} out of range 0..{YAP1F_REPORT_MAX_TEMP}"
            )
        self.temperature = temperature

    @override
    def get_raw_timings(self) -> list[int]:
        """Return leader, 16 data bits and the final bit mark."""
        value = self.temperature | (_YAP1F_REPORT_TAG << 8)
        bits = [(value >> i) & 1 for i in range(16)]
        return _encode_frame(
            bits,
            leader=True,
            leader_mark=_YAP1F_REPORT_LEADER_MARK,
            leader_space=_YAP1F_REPORT_LEADER_SPACE,
            bit_mark=_YAP1F_BIT_MARK,
            bit_one_space=_YAP1F_BIT_ONE_SPACE,
            bit_zero_space=_YAP1F_BIT_ZERO_SPACE,
        )

    @classmethod
    def from_raw_timings(cls, timings: list[int]) -> Self | None:
        """Strictly decode one report burst, or None if it is not one."""
        if len(timings) != 2 + 2 * 16 + 1:
            return None
        if (
            timings[1] >= 0
            or not _is_close(timings[0], _YAP1F_REPORT_LEADER_MARK, _TOLERANCE)
            or not _is_close(-timings[1], _YAP1F_REPORT_LEADER_SPACE, _TOLERANCE)
            or abs(timings[-1] - _YAP1F_BIT_MARK) > _BIT_TOLERANCE
        ):
            return None
        bits = _decode_bits(
            timings,
            2,
            16,
            bit_mark=_YAP1F_BIT_MARK,
            bit_zero_space=_YAP1F_BIT_ZERO_SPACE,
            bit_one_space=_YAP1F_BIT_ONE_SPACE,
        )
        if bits is None:
            return None
        temperature = _get_field(bits, 0, 8)
        tag = _get_field(bits, 8, 8)
        if tag != _YAP1F_REPORT_TAG or temperature > YAP1F_REPORT_MAX_TEMP:
            return None
        return cls(temperature=temperature)
