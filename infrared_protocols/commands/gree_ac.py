"""Gree air-conditioner IR protocol for the captured YB1F2 and YAP1F layouts.

``GreeAcCommand`` covers the captured YB1F2 layout, retaining mode on power-off
and decoding effective swing booleans (discarding latched axis bits once swing is
disabled). ``GreeYap1fCommand`` covers the captured YAP1F / YAP1FB remote layout,
retaining mode on power-off and preserving latched 4-bit vane positions
independently alongside ``swing_v`` / ``swing_h``. Both sit alongside
``GreeModelCommand`` (in ``gree_models``): unlike the simplified ``GreeModel``
layouts that clear mode on power-off and expose only boolean swing flags and
``GreeFeature`` bitmasks, YB1F2 and YAP1F retain power-off mode and carry
``fresh_air``. Note that ``GreeAcCommand.from_raw_timings`` and
``GreeModelCommand(..., model=GreeModel.YAW1F)`` share framing with YAP1F and do
not identify the remote model; callers must select ``GreeYap1fCommand`` explicitly
for YAP1F remotes. Similar framing does not imply identical field semantics.

Generic (YB1F2) framing:
A 9000/4500 leader, 620 marks, and 540 and 1600 spaces. Remotes vary around these
values, so the decoder matches bits with a window wide enough to also take a 562
mark and 562/1687 spaces.

A generic command is a single frame built from two bit blocks separated by a long
space:

  leader + block A (35 data bits) + end pulse + ~19980 us space
         + block B (32 data bits) + end pulse

YAP1F framing:
Reuses the standard Gree 9000/4500 us leader, 620 us marks, 540/1600 us zero/one
spaces, and 19980 us intra-pair gap, sending two pairs separated by a 40000 us
inter-pair gap and ending on the final mark: 4 bursts total (state A, state B,
fixed ``000000a0``, fixed ``000000a0``). The shared ±35% leader/gap and ±350 us bit
tolerances accommodate receiver AGC stretch as well as Broadlink-quantized remote
captures (~5% short clock).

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
              hour units at 16-19; generic YB1F2 only, must be zero on YAP1F)
  bit 20:     turbo
  bit 21:     display light
  bit 22:     anion
  bit 23:     blow
  bits 24-25: fresh-air intake (the fourth value is undefined)
  bit 26:     YAP1F Fahrenheit half-step offset (extra °F bit)
  bit 27:     YAP1F Fahrenheit display-unit flag
  bits 28-34: fixed trailer (0x5 nibble at 28-31 + 0,1,0 divider at 32-34)

Block B (32 bits):
  bit 0:      vertical swing (generic YB1F2)
  bits 0-3:   YAP1F vertical vane position (0=off; 1,7,9,11=active sweep; 2..6=fixed)
  bit 4:      horizontal swing (generic YB1F2)
  bits 4-7:   YAP1F horizontal vane position (0=off; 1,13=active sweep; 2..6,12=fixed)
  bits 8-15:  YAP1F byte 1 (fixed 0xC2 in standard 4-burst state captures)
  bit 13:     generic signature bit (set by encoder; generic decoder ignores it)
  bits 28-31: checksum

Block A's bit 6 records whether anything is swinging; block B says which axis (or
vane selection on YAP1F). Block B's fields latch: they keep the last selected axis
after swing is switched off, so they only describe live movement while block A's
bit 6 is set. The checksum is computed over block B's latched nibbles rather than
the effective state (including block B's horizontal vane nibble, while excluding the
vertical vane nibble and block A's bit 6).

Only part of the state enters the checksum, so many fields do not affect it; see
``_checksum``.
"""

from enum import IntEnum
from typing import Self, override

from . import Command
from ._gree import (
    DIVIDER_BITS,
    FOLLOWUP,
    fahrenheit_to_half_steps,
    half_steps_to_fahrenheit,
)
from ._timing import byte_bits, capture_gap_options, join_captures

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
# Space between YAP1F's state pair and fixed continuation pair.
_YAP1F_PAIR_GAP = 40000

_FRAME_A_BITS = 35
_FRAME_B_BITS = 32

# YAP1F block B byte 1 default (bits 8-15).
_YAP1F_B1_DEFAULT = 0xC2

_YAP1F_FIXED_A = [*byte_bits(FOLLOWUP[:4]), *DIVIDER_BITS]
_YAP1F_FIXED_B = byte_bits(FOLLOWUP[4:])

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


class GreeYap1fVerticalSwing(IntEnum):
    """YAP1F vertical vane position; value is the nibble at block B bits 0-3.

    Fixed positions ``POSITION_1`` (2) through ``POSITION_5`` (6) carry their
    remote wire values.
    """

    STOP = 0
    FULL_SWING = 1
    POSITION_1 = 2
    POSITION_2 = 3
    POSITION_3 = 4
    POSITION_4 = 5
    POSITION_5 = 6
    LOW_SWING = 7
    MIDDLE_SWING = 9
    HIGH_SWING = 11


class GreeYap1fHorizontalSwing(IntEnum):
    """YAP1F horizontal vane position; value is the nibble at block B bits 4-7.

    Values 0-6 are the standard Gree horizontal positions (off, full sweep, and
    five fixed angles); ``POSITION_12`` (stopped) and ``SWING_13`` (active sweep)
    are named from their captured 4-bit wire values because no native manual names
    are established.
    """

    STOP = 0
    FULL_SWING = 1
    MAX_LEFT = 2
    LEFT = 3
    MIDDLE = 4
    RIGHT = 5
    MAX_RIGHT = 6
    POSITION_12 = 12
    SWING_13 = 13


_YAP1F_ACTIVE_SWING_V_POSITIONS = (
    GreeYap1fVerticalSwing.FULL_SWING,
    GreeYap1fVerticalSwing.LOW_SWING,
    GreeYap1fVerticalSwing.MIDDLE_SWING,
    GreeYap1fVerticalSwing.HIGH_SWING,
)
_YAP1F_ACTIVE_SWING_H_POSITIONS = (
    GreeYap1fHorizontalSwing.FULL_SWING,
    GreeYap1fHorizontalSwing.SWING_13,
)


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


def _decode_bit(mark: int, space: int) -> int | None:
    """Decode one bit from its mark and space, or None if it matches neither."""
    if abs(mark - _BIT_MARK) > _BIT_TOLERANCE:
        return None
    if abs(space - _BIT_ZERO_SPACE) <= _BIT_TOLERANCE:
        return 0
    if abs(space - _BIT_ONE_SPACE) <= _BIT_TOLERANCE:
        return 1
    return None


def _encode_frame(bits: list[int], *, leader: bool) -> list[int]:
    """Encode a bit list into raw timings, with or without the leader."""
    timings: list[int] = [_LEADER_MARK, -_LEADER_SPACE] if leader else []
    for bit in bits:
        timings.append(_BIT_MARK)
        timings.append(-(_BIT_ONE_SPACE if bit else _BIT_ZERO_SPACE))
    timings.append(_BIT_MARK)
    return timings


def _decode_bits(timings: list[int], offset: int, count: int) -> list[int] | None:
    """Decode ``count`` bits starting at ``offset``, or None on any bad bit."""
    bits: list[int] = []
    for i in range(count):
        space = timings[offset + 2 * i + 1]
        if space >= 0:
            return None
        bit = _decode_bit(timings[offset + 2 * i], -space)
        if bit is None:
            return None
        bits.append(bit)
    return bits


def _resolve_yap1f_axis[SwingT: (GreeYap1fVerticalSwing, GreeYap1fHorizontalSwing)](
    axis_name: str,
    swing: bool,
    position: SwingT | None,
    enum_cls: type[SwingT],
    active_values: tuple[SwingT, ...],
) -> SwingT:
    """Validate and resolve one YAP1F swing flag and vane position."""
    if position is None:
        return active_values[0] if swing else enum_cls(0)
    if not isinstance(position, enum_cls):
        raise TypeError(
            f"{axis_name}_position must be {enum_cls.__name__}, "
            f"got {type(position).__name__}"
        )
    return position


class _GreeAcCommandBase(Command):
    """Shared fields and block-A packing for captured Gree YB1F2 and YAP1F commands."""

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
    anion: bool
    fresh_air: GreeAcFreshAir

    def __init__(
        self,
        *,
        power: bool,
        mode: GreeAcMode,
        temperature: int,
        fan: GreeAcFanSpeed,
        swing_v: bool,
        swing_h: bool,
        turbo: bool,
        display: bool,
        blow: bool,
        sleep: bool,
        anion: bool,
        fresh_air: GreeAcFreshAir,
        modulation: int,
    ) -> None:
        super().__init__(modulation=modulation)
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
        self.anion = anion
        self.fresh_air = fresh_air

    def _build_common_frame_a(self) -> list[int]:
        """Build block A with the fields shared across Gree AC layouts."""
        frame_a = [0] * _FRAME_A_BITS
        _set_field(frame_a, *_A_MODE, self.mode.value)
        frame_a[_A_POWER] = int(self.power)
        _set_field(frame_a, *_A_FAN, self.fan.value)
        frame_a[_A_SWING] = int(self.swing_v or self.swing_h)
        frame_a[_A_SLEEP] = int(self.sleep)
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
        bool,
        bool,
        bool,
        bool,
        bool,
    ]:
        """Decode shared block A fields, raising ValueError on undefined values."""
        return (
            bool(frame_a[_A_POWER]),
            GreeAcMode(_get_field(frame_a, *_A_MODE)),
            GreeAcFanSpeed(_get_field(frame_a, *_A_FAN)),
            GreeAcFreshAir(_get_field(frame_a, *_A_FRESH_AIR)),
            bool(frame_a[_A_TURBO]),
            bool(frame_a[_A_DISPLAY]),
            bool(frame_a[_A_BLOW]),
            bool(frame_a[_A_SLEEP]),
            bool(frame_a[_A_ANION]),
        )


class GreeAcCommand(_GreeAcCommandBase):
    """Gree air-conditioner IR command for the captured YB1F2 layout.

    ``temperature`` is in whole degrees celsius, 16 to 30.

    ``timer_hours`` is the countdown the remote is set to, 0.5 to 24 in half-hour
    steps, or None when the timer is off.
    """

    timer_hours: float | None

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
        if not MIN_TEMP <= temperature <= MAX_TEMP:
            raise ValueError(
                f"temperature {temperature} out of range {MIN_TEMP}..{MAX_TEMP}"
            )
        if timer_hours is not None:
            if not MIN_TIMER_HOURS <= timer_hours <= MAX_TIMER_HOURS:
                raise ValueError(
                    f"timer_hours {timer_hours} out of range "
                    f"{MIN_TIMER_HOURS}..{MAX_TIMER_HOURS}"
                )
            if (timer_hours * 2) % 1:
                raise ValueError(f"timer_hours {timer_hours} is not a multiple of 0.5")

        super().__init__(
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
            anion=anion,
            fresh_air=fresh_air,
            modulation=modulation,
        )
        self.timer_hours = timer_hours

    @override
    def get_raw_timings(self) -> list[int]:
        """Get raw timings for the Gree AC command."""
        frame_a = self._build_common_frame_a()
        _set_field(frame_a, *_A_TEMP, self.temperature - _TEMP_OFFSET)
        _pack_timer(frame_a, self.timer_hours)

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
                turbo,
                display,
                blow,
                sleep,
                anion,
            ) = cls._decode_common_fields(frame_a)
            timer_hours = _unpack_timer(frame_a)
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


class GreeYap1fCommand(_GreeAcCommandBase):
    """Gree YAP1F / YAP1FB air-conditioner IR command.

    ``temperature`` is in whole degrees Celsius (16 to 30), or Fahrenheit (60 to
    86) when ``is_fahrenheit`` is true.

    ``swing_v`` and ``swing_h`` default to ``False``; ``swing_v_position`` and
    ``swing_h_position`` accept ``GreeYap1fVerticalSwing`` and
    ``GreeYap1fHorizontalSwing`` wire values. Passing an active sweep position
    with its axis boolean ``False`` latches that position stopped, unless the
    other axis is actively swinging (which sets block A bit 6 and conflicts).

    Captured variant ``000800a0/00000020`` (``capture_039``) is intentionally
    rejected because its continuation semantics are unconfirmed.

    Decoding requires all four bursts in one sequence. Configure the receiver idle
    timeout above 40 ms (nominal; accepted up to 54 ms within ±35% tolerance), or
    pass the consecutive bursts from one press to ``from_raw_captures()``. Callers
    must establish press boundaries independently because bursts from adjacent
    presses can still pass checksum validation.
    """

    is_fahrenheit: bool
    swing_v_position: GreeYap1fVerticalSwing
    swing_h_position: GreeYap1fHorizontalSwing

    def __init__(
        self,
        *,
        power: bool = True,
        mode: GreeAcMode,
        temperature: int,
        fan: GreeAcFanSpeed = GreeAcFanSpeed.AUTO,
        swing_v: bool = False,
        swing_h: bool = False,
        swing_v_position: GreeYap1fVerticalSwing | None = None,
        swing_h_position: GreeYap1fHorizontalSwing | None = None,
        is_fahrenheit: bool = False,
        turbo: bool = False,
        display: bool = True,
        blow: bool = False,
        sleep: bool = False,
        anion: bool = False,
        fresh_air: GreeAcFreshAir = GreeAcFreshAir.OFF,
        modulation: int = 38000,
    ) -> None:
        """Initialize the Gree YAP1F IR command."""
        resolved_v_pos = _resolve_yap1f_axis(
            "swing_v",
            swing_v,
            swing_v_position,
            GreeYap1fVerticalSwing,
            _YAP1F_ACTIVE_SWING_V_POSITIONS,
        )
        resolved_h_pos = _resolve_yap1f_axis(
            "swing_h",
            swing_h,
            swing_h_position,
            GreeYap1fHorizontalSwing,
            _YAP1F_ACTIVE_SWING_H_POSITIONS,
        )

        super().__init__(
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
            anion=anion,
            fresh_air=fresh_air,
            modulation=modulation,
        )
        self.is_fahrenheit = is_fahrenheit
        self.swing_v_position = resolved_v_pos
        self.swing_h_position = resolved_h_pos
        self._validate_state()

    def _validate_state(self) -> None:
        """Validate temperature and coupled swing invariants."""
        if isinstance(self.temperature, bool) or not isinstance(self.temperature, int):
            raise TypeError("temperature must be an integer")
        min_temp, max_temp = (
            (MIN_TEMP_F, MAX_TEMP_F) if self.is_fahrenheit else (MIN_TEMP, MAX_TEMP)
        )
        if not min_temp <= self.temperature <= max_temp:
            raise ValueError(
                f"temperature {self.temperature} out of range {min_temp}..{max_temp}"
            )
        if not isinstance(self.swing_v_position, GreeYap1fVerticalSwing):
            raise TypeError(
                "swing_v_position must be GreeYap1fVerticalSwing, "
                f"got {type(self.swing_v_position).__name__}"
            )
        if not isinstance(self.swing_h_position, GreeYap1fHorizontalSwing):
            raise TypeError(
                "swing_h_position must be GreeYap1fHorizontalSwing, "
                f"got {type(self.swing_h_position).__name__}"
            )
        if (
            self.swing_v
            and self.swing_v_position not in _YAP1F_ACTIVE_SWING_V_POSITIONS
        ):
            raise ValueError(
                "swing_v=True conflicts with fixed "
                f"swing_v_position {self.swing_v_position}"
            )
        if (
            self.swing_h
            and self.swing_h_position not in _YAP1F_ACTIVE_SWING_H_POSITIONS
        ):
            raise ValueError(
                "swing_h=True conflicts with fixed "
                f"swing_h_position {self.swing_h_position}"
            )
        if (
            self.swing_h
            and not self.swing_v
            and self.swing_v_position in _YAP1F_ACTIVE_SWING_V_POSITIONS
        ):
            raise ValueError(
                "swing_v=False conflicts with active swing_v_position "
                f"{self.swing_v_position} while swing_h=True"
            )
        if (
            self.swing_v
            and not self.swing_h
            and self.swing_h_position in _YAP1F_ACTIVE_SWING_H_POSITIONS
        ):
            raise ValueError(
                "swing_h=False conflicts with active swing_h_position "
                f"{self.swing_h_position} while swing_v=True"
            )

    @override
    def get_raw_timings(self) -> list[int]:
        """Get raw timings for the 4-burst YAP1F command."""
        self._validate_state()
        frame_a = self._build_common_frame_a()
        if self.is_fahrenheit:
            half_steps = fahrenheit_to_half_steps(self.temperature)
            temp_nibble, extra_f = divmod(half_steps, 2)
            _set_field(frame_a, *_A_TEMP, temp_nibble)
            frame_a[_A_TEMP_EXTRA_F] = extra_f
            frame_a[_A_USE_FAHRENHEIT] = 1
        else:
            _set_field(frame_a, *_A_TEMP, self.temperature - _TEMP_OFFSET)

        frame_b = [0] * _FRAME_B_BITS
        _set_field(frame_b, *_B_SWING_V_FIELD, self.swing_v_position.value)
        _set_field(frame_b, *_B_SWING_H_FIELD, self.swing_h_position.value)
        _set_field(frame_b, 8, 8, _YAP1F_B1_DEFAULT)
        _set_field(frame_b, *_B_CHECKSUM, _checksum(frame_a, frame_b))

        frames = (frame_a, frame_b, _YAP1F_FIXED_A, _YAP1F_FIXED_B)
        gaps = (_FRAME_GAP, _YAP1F_PAIR_GAP, _FRAME_GAP)
        timings: list[int] = []
        for index, bits in enumerate(frames):
            timings.extend(_encode_frame(bits, leader=index % 2 == 0))
            if index < len(gaps):
                timings.append(-gaps[index])
        return timings

    @classmethod
    def from_raw_timings(cls, timings: list[int]) -> Self | None:
        """Decode raw 4-burst YAP1F timings into a GreeYap1fCommand."""
        if timings and timings[-1] <= -3000:
            timings = timings[:-1]
        a_length = 2 + 2 * _FRAME_A_BITS + 1
        b_length = 2 * _FRAME_B_BITS + 1
        if len(timings) != 2 * (a_length + b_length) + 3:
            return None

        gaps = (_FRAME_GAP, _YAP1F_PAIR_GAP, _FRAME_GAP)
        decoded_frames: list[list[int]] = []
        offset = 0
        for burst in range(4):
            leader = burst % 2 == 0
            length = a_length if leader else b_length
            frame = timings[offset : offset + length]
            if leader and (
                frame[1] >= 0
                or not _is_close(frame[0], _LEADER_MARK, _TOLERANCE)
                or not _is_close(-frame[1], _LEADER_SPACE, _TOLERANCE)
            ):
                return None
            bit_offset = 2 if leader else 0
            bit_count = _FRAME_A_BITS if leader else _FRAME_B_BITS
            bits = _decode_bits(frame, bit_offset, bit_count)
            if bits is None or abs(frame[-1] - _BIT_MARK) > _BIT_TOLERANCE:
                return None
            if burst < len(gaps):
                gap = timings[offset + length]
                if gap >= 0 or not _is_close(-gap, gaps[burst], _TOLERANCE):
                    return None
                offset += length + 1
            decoded_frames.append(bits)

        state_a, state_b, fixed_a, fixed_b = decoded_frames
        if (fixed_a, fixed_b) != (_YAP1F_FIXED_A, _YAP1F_FIXED_B):
            return None

        if (
            _get_field(state_a, 28, 4) != 0x5
            or tuple(state_a[32:35]) != DIVIDER_BITS
            or _get_field(state_a, 12, 8) != 0
        ):
            return None
        if (
            _get_field(state_b, 8, 8) != _YAP1F_B1_DEFAULT
            or _get_field(state_b, 16, 12) != 0
            or _get_field(state_b, *_B_CHECKSUM) != _checksum(state_a, state_b)
        ):
            return None

        try:
            swing_v_position = GreeYap1fVerticalSwing(
                _get_field(state_b, *_B_SWING_V_FIELD)
            )
            swing_h_position = GreeYap1fHorizontalSwing(
                _get_field(state_b, *_B_SWING_H_FIELD)
            )
            (
                power,
                mode,
                fan,
                fresh_air,
                turbo,
                display,
                blow,
                sleep,
                anion,
            ) = cls._decode_common_fields(state_a)
        except ValueError:
            return None

        temp_nibble = _get_field(state_a, *_A_TEMP)
        extra_f = state_a[_A_TEMP_EXTRA_F]
        is_fahrenheit = bool(state_a[_A_USE_FAHRENHEIT])
        if is_fahrenheit:
            half_steps = 2 * temp_nibble + extra_f
            temperature = half_steps_to_fahrenheit(half_steps)
            if (
                not MIN_TEMP_F <= temperature <= MAX_TEMP_F
                or fahrenheit_to_half_steps(temperature) != half_steps
            ):
                return None
        else:
            if extra_f:
                return None
            temperature = temp_nibble + _TEMP_OFFSET
            if not MIN_TEMP <= temperature <= MAX_TEMP:
                return None

        # Block A's swing bit indicates whether either axis is actively swinging;
        # each axis is active when its position nibble holds an active sweep code.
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
            turbo=turbo,
            display=display,
            blow=blow,
            sleep=sleep,
            anion=anion,
            fresh_air=fresh_air,
        )

    @classmethod
    def from_raw_captures(
        cls, captures: list[list[int]], *, idle: int = 10000
    ) -> Self | None:
        """Decode consecutive bursts of one press split by a receiver idle timeout.

        Supply all sections in order; incomplete or corrupt presses return None.
        """
        if idle < 3000:
            raise ValueError("idle must be at least 3000 microseconds")
        if len(captures) == 1:
            return cls.from_raw_timings(captures[0])
        if not captures:
            return None
        boundaries = (
            _LEADER_SPACE,
            _FRAME_GAP,
            _YAP1F_PAIR_GAP,
            _LEADER_SPACE,
            _FRAME_GAP,
        )
        for gaps in capture_gap_options(
            boundaries, idle=idle, count=len(captures) - 1, tolerance=_TOLERANCE
        ):
            if any(
                capture
                and capture[-1] <= -3000
                and -capture[-1] > gap * (1 + _TOLERANCE)
                for capture, gap in zip(captures[:-1], gaps, strict=True)
            ):
                continue
            try:
                result = cls.from_raw_timings(join_captures(captures, gaps))
            except ValueError:
                continue
            if result is not None:
                return result
        return None
