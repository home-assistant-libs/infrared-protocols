"""Whirlpool 112-bit WLP climate state commands (e.g. SAI12B33SED0)."""

from dataclasses import dataclass
from enum import IntEnum

from ._climate import ClimatePacket
from ._climate_fields import temperature_value
from ._timing import PulseTiming

MIN_TEMP = 16
MAX_TEMP = 30
_TEMP_OFFSET = 31


class WhirlpoolWlpMode(IntEnum):
    """Whirlpool WLP operating modes."""

    DRY = 0x2
    COOL = 0x3
    FAN_ONLY = 0x7
    AUTO = 0x8  # 6th Sense


class WhirlpoolWlpFanSpeed(IntEnum):
    """Whirlpool WLP fan speed bars (wire bits 2:0 of byte 8)."""

    AUTO = 0x0
    LOW = 0x2
    MEDIUM = 0x3
    HIGH = 0x5


class WhirlpoolWlpSwingV(IntEnum):
    """Whirlpool WLP vertical louver positions (wire bits 5:3 of byte 8)."""

    OFF = 0
    POSITION_1 = 1
    POSITION_2 = 2
    POSITION_3 = 3
    POSITION_4 = 4
    POSITION_5 = 5
    SWING = 7


class WhirlpoolWlpConvert(IntEnum):
    """Whirlpool WLP capacity converter levels (wire bits 7 and 1:0 of byte 5)."""

    OFF = 0x00
    C1 = 0x80
    C2 = 0x02
    C3 = 0x01
    C4 = 0x82


@dataclass(frozen=True, kw_only=True)
class WhirlpoolWlpState:
    """Settings carried by a Whirlpool WLP frame, using wire-native enums."""

    power: bool
    mode: WhirlpoolWlpMode | None = None
    temperature: int
    fan: WhirlpoolWlpFanSpeed = WhirlpoolWlpFanSpeed.AUTO
    swing_v: WhirlpoolWlpSwingV = WhirlpoolWlpSwingV.OFF
    silent: bool = False
    eco: bool = False
    turbo: bool = False
    sleep: bool = False
    display: bool = True
    convert: WhirlpoolWlpConvert = WhirlpoolWlpConvert.OFF
    around_u_temperature: int | None = None


class WhirlpoolWlpCommand(ClimatePacket[WhirlpoolWlpState]):
    """14-byte (112-bit) Whirlpool WLP full-state climate frame."""

    HEADER = (3350, -1375)
    TIMING = PulseTiming(560, 310, 1045)
    LENGTH = 14
    GAP = 1375

    def __init__(
        self,
        *,
        mode: WhirlpoolWlpMode | None = WhirlpoolWlpMode.COOL,
        temperature: int = 24,
        power: bool = True,
        fan: WhirlpoolWlpFanSpeed = WhirlpoolWlpFanSpeed.AUTO,
        swing_v: WhirlpoolWlpSwingV = WhirlpoolWlpSwingV.OFF,
        silent: bool = False,
        eco: bool = False,
        turbo: bool = False,
        sleep: bool = False,
        display: bool = True,
        convert: WhirlpoolWlpConvert = WhirlpoolWlpConvert.OFF,
        around_u_temperature: int | None = None,
    ) -> None:
        """Build a 14-byte Whirlpool WLP state frame for 16..30 °C."""
        temp_step = temperature_value(temperature, MIN_TEMP, MAX_TEMP)
        if power and mode is None:
            raise ValueError("mode is required when power is on")

        byte4 = (
            (0x40 if eco else 0)
            | (0x80 if silent else 0)
            | ((around_u_temperature & 0x1F) if around_u_temperature is not None else 0)
        )
        byte5 = (
            0x20
            | (0x04 if power else 0)
            | (0x40 if turbo else 0)
            | int(WhirlpoolWlpConvert(convert))
        )
        wire_mode = int(
            WhirlpoolWlpMode.COOL if mode is None else WhirlpoolWlpMode(mode)
        )
        byte6 = (
            wire_mode
            | (0x20 if display else 0)
            | (0x40 if around_u_temperature is not None else 0)
        )
        byte7 = (_TEMP_OFFSET - MIN_TEMP) - temp_step
        byte8 = (
            int(WhirlpoolWlpFanSpeed(fan))
            | (int(WhirlpoolWlpSwingV(swing_v)) << 3)
            | (0x40 if turbo else 0)
            | (0x80 if sleep else 0)
        )

        data = bytes(
            [
                0x57,
                0x4C,
                0x50,
                0x00,
                byte4,
                byte5,
                byte6,
                byte7,
                byte8,
                0x00,
                0x00,
                0x00,
                0x00,
            ]
        )
        super().__init__(data=data + bytes([self.checksum(data)]))

    @classmethod
    def parse(cls, data: bytes) -> WhirlpoolWlpState:
        """Decode and validate a 14-byte Whirlpool WLP state frame."""
        cls._validate_packet(data)
        if data[:3] != b"WLP":
            raise ValueError("invalid Whirlpool WLP header")

        temp_c = _TEMP_OFFSET - (data[7] & 0x0F)
        temperature_value(temp_c, MIN_TEMP, MAX_TEMP)
        power = bool(data[5] & 0x04)

        return WhirlpoolWlpState(
            power=power,
            mode=WhirlpoolWlpMode(data[6] & 0x0F) if power else None,
            temperature=temp_c,
            fan=WhirlpoolWlpFanSpeed(data[8] & 0x07),
            swing_v=WhirlpoolWlpSwingV((data[8] >> 3) & 0x07),
            silent=bool(data[4] & 0x80),
            eco=bool(data[4] & 0x40),
            turbo=bool((data[5] & 0x40) or (data[8] & 0x40)),
            sleep=bool(data[8] & 0x80),
            display=bool(data[6] & 0x20),
            convert=WhirlpoolWlpConvert(data[5] & 0x83),
            around_u_temperature=(data[4] & 0x1F) if (data[6] & 0x40) else None,
        )
