"""Private shared constants and helpers for Gree AC protocol layouts."""

# Fixed 8-byte continuation payload sent by YAW1F and YAP1F after the state frame.
FOLLOWUP = bytes([0, 0, 0, 0xA0, 0, 0, 0, 0xA0])

# Fixed 3-bit divider appended to block A's 32 data bits in every Gree frame.
DIVIDER_BITS = (0, 1, 0)


def fahrenheit_to_half_steps(temperature: int) -> int:
    """Map a 60..86 °F setpoint to the Gree 0.5 °C half-step offset from 16 °C."""
    return max(0, (10 * temperature - 608 + 8) // 9)


def half_steps_to_fahrenheit(half_steps: int) -> int:
    """Map a Gree 0.5 °C half-step offset from 16 °C back to whole °F."""
    return (608 + 9 * half_steps) // 10
