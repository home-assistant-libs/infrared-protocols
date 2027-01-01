"""TCL 112-bit air-conditioner state commands."""

from dataclasses import dataclass
from enum import Enum, IntEnum
from typing import override

from ._climate import ClimatePacket
from ._climate_fields import temperature_value
from ._timing import PulseTiming
from .pioneer_wyt import PioneerWytCommand

_DLET_SIGNATURE = b"\x23\xcb\x26\x01\x00"


class Tcl112Mode(IntEnum):
    """Tcl112 operating modes."""

    HEAT = 0x1
    DRY = 0x2
    COOL = 0x3
    FAN_ONLY = 0x7
    AUTO = 0x8


class Tcl112FanSpeed(IntEnum):
    """Tcl112 fan speeds."""

    QUIET = 0x1
    AUTO = 0x0
    LOW = 0x2
    MEDIUM = 0x3
    HIGH = 0x5


@dataclass(frozen=True, kw_only=True)
class Tcl112State:
    """Settings carried by a Tcl112 packet, using its native enums and units."""

    power: bool | None = None
    mode: Tcl112Mode | None = None
    temperature: float | None = None
    fan: Tcl112FanSpeed | None = None
    swing_v: bool | None = None


class Tcl112Command(ClimatePacket[Tcl112State]):
    """TCL state with half-degree temperature and vertical swing."""

    HEADER = PioneerWytCommand.HEADER
    TIMING = PioneerWytCommand.TIMING
    LENGTH = 14
    GAP = 1650

    def __init__(
        self,
        *,
        mode: Tcl112Mode | None,
        temperature: float,
        power: bool = True,
        fan: Tcl112FanSpeed = Tcl112FanSpeed.AUTO,
        swing_v: bool = False,
    ) -> None:
        """Build a state for 16..31 °C in half degrees."""
        temperature_value(temperature, 16, 31, 0.5)
        data = bytes(
            [
                0x23,
                0xCB,
                0x26,
                1,
                0,
                0x20 | (4 if power else 0),
                int(Tcl112Mode(mode)) if power else 3,
                31 - int(temperature),
                0x40 | int(Tcl112FanSpeed(fan)) | (0x38 if swing_v else 0),
                0,
                0,
                0,
                0x20 if temperature % 1 else 0,
            ]
        )
        super().__init__(data=data + bytes([self.checksum(data)]))

    @classmethod
    def parse(cls, data: bytes) -> Tcl112State:
        """Read a validated state, including the half-degree bit."""
        cls._validate_packet(data)
        if data[:2] != b"\x23\xcb":
            raise ValueError("invalid TCL signature")
        temperature = 31 - (data[7] & 15) + (0.5 if data[12] & 32 else 0)
        temperature_value(temperature, 16, 31, 0.5)
        return Tcl112State(
            power=bool(data[5] & 4),
            mode=Tcl112Mode(data[6] & 15) if data[5] & 4 else None,
            temperature=temperature,
            fan=Tcl112FanSpeed(data[8] & 7),
            swing_v=data[8] & 0x38 == 0x38,
        )


class Tcl112DletMode(Enum):
    """D-LET cooling-only operating modes; 0x01 is FAN_ONLY, not HEAT."""

    FAN_ONLY = 0x1
    DRY = 0x2
    COOL = 0x3
    AUTO = 0x8


class Tcl112DletFanSpeed(IntEnum):
    """D-LET fan speeds (no QUIET code on hardware)."""

    AUTO = 0x0
    LOW = 0x2
    MEDIUM = 0x3
    HIGH = 0x5


class Tcl112DletVerticalSwing(IntEnum):
    """D-LET vertical vane positions and full sweep (byte 8 bits 3-5)."""

    DEFAULT = 0x00
    POSITION_1 = 0x08
    POSITION_2 = 0x10
    POSITION_3 = 0x18
    POSITION_4 = 0x20
    POSITION_5 = 0x28
    SWING = 0x38


@dataclass(frozen=True, kw_only=True)
class Tcl112DletState:
    """Settings carried by a non-timer D-LET KF-25GW/HB packet."""

    power: bool
    mode: Tcl112DletMode
    temperature: int
    fan: Tcl112DletFanSpeed
    swing_v: Tcl112DletVerticalSwing


class Tcl112DletCommand(ClimatePacket[Tcl112DletState]):
    """D-LET KF-25GW/HB cooling-only TCL112 variant (4175 us header).

    Differs from :class:`Tcl112Command` in timing (4175/-1632 us header,
    593/396/1243 us pulses), mode 0x01 meaning ``FAN_ONLY`` instead of ``HEAT``,
    whole-degree temperatures, discrete vertical vane positions without byte 8
    bit 6, and ``power=False`` retaining the active mode byte.

    Captured timer/flag frames (byte 5 bits 0x18, byte 7 upper-nibble flags, or
    non-zero bytes 9..12) are intentionally rejected because their full timer
    and flag semantics are unconfirmed.
    """

    HEADER = (4175, -1632)
    TIMING = PulseTiming(593, 396, 1243)
    LENGTH = 14
    GAP = 1632

    def __init__(
        self,
        *,
        mode: Tcl112DletMode,
        temperature: int,
        power: bool = True,
        fan: Tcl112DletFanSpeed = Tcl112DletFanSpeed.AUTO,
        swing_v: Tcl112DletVerticalSwing = Tcl112DletVerticalSwing.DEFAULT,
    ) -> None:
        """Build a 14-byte state for 16..31 °C in whole degrees."""
        temp_offset = 15 - temperature_value(temperature, 16, 31)
        data = bytes(
            [
                *_DLET_SIGNATURE,
                0x20 | (0x04 if power else 0),
                Tcl112DletMode(mode).value,
                temp_offset,
                int(Tcl112DletFanSpeed(fan)) | int(Tcl112DletVerticalSwing(swing_v)),
                0,
                0,
                0,
                0,
            ]
        )
        super().__init__(data=data + bytes([self.checksum(data)]))

    @classmethod
    @override
    def parse(cls, data: bytes) -> Tcl112DletState:
        """Validate signature, checksum, and non-timer fields."""
        cls._validate_packet(data)
        if data[:5] != _DLET_SIGNATURE:
            raise ValueError("invalid D-LET TCL112 signature")
        if data[5] not in (0x20, 0x24) or data[7] & 0xF0 or data[8] & 0xC0:
            raise ValueError("unsupported D-LET TCL112 timer or flag bits")
        if any(data[9:13]):
            raise ValueError("unsupported D-LET TCL112 timer or extension bytes")
        if data[6] & 0xF0:
            raise ValueError("invalid D-LET TCL112 mode flags")
        return Tcl112DletState(
            power=bool(data[5] & 0x04),
            mode=Tcl112DletMode(data[6] & 0x0F),
            temperature=31 - (data[7] & 0x0F),
            fan=Tcl112DletFanSpeed(data[8] & 0x07),
            swing_v=Tcl112DletVerticalSwing(data[8] & 0x38),
        )
