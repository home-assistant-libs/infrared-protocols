"""Tests for the RCA IR command encoder."""

import pytest

from infrared_protocols.commands.rca import RCACommand

# The 24-bit word 0xF2A0D5, read from a logic analyzer capture of a TCL remote's
# power key: address 0xF, command 0x2A, then both inverted.
TCL_POWER_TIMINGS: list[int] = [
    4000, -4000, 500, -2000, 500, -2000, 500, -2000, 500, -2000,
    500, -1000, 500, -1000, 500, -2000, 500, -1000, 500, -2000,
    500, -1000, 500, -2000, 500, -1000, 500, -1000, 500, -1000,
    500, -1000, 500, -1000, 500, -2000, 500, -2000, 500, -1000,
    500, -2000, 500, -1000, 500, -2000, 500, -1000, 500, -2000,
    500,
]  # fmt: skip


def test_rca_command_get_raw_timings_tcl_power() -> None:
    """Test RCA timings for a TCL power press."""
    command = RCACommand(address=0xF, command=0x2A)
    assert command.get_raw_timings() == TCL_POWER_TIMINGS
    assert command.modulation == 56000


@pytest.mark.parametrize(
    ("word", "address", "command"),
    [
        pytest.param(0xF2F0D0, 0xF, 0x2F, id="tcl_volume_up"),
        pytest.param(0xFF400B, 0xF, 0xF4, id="tcl_ok"),
        pytest.param(0xFA305C, 0xF, 0xA3, id="tcl_source"),
        pytest.param(0x000FFF, 0x0, 0x00, id="all_clear"),
        pytest.param(0xFFF000, 0xF, 0xFF, id="all_set"),
    ],
)
def test_rca_command_sends_word_msb_first(
    word: int, address: int, command: int
) -> None:
    """The address, the command and their inverses go out as one MSB-first word."""
    timings = RCACommand(address=address, command=command).get_raw_timings()
    spaces = [-space for space in timings[3:-1:2]]
    assert spaces == [2000 if word >> i & 1 else 1000 for i in range(23, -1, -1)]


@pytest.mark.parametrize(
    ("address", "command"),
    [
        pytest.param(0x0, 0x00, id="all_clear"),
        pytest.param(0xF, 0xFF, id="all_set"),
        pytest.param(0xF, 0x2A, id="tcl_power"),
        pytest.param(0x1, 0x80, id="opposite_ends"),
    ],
)
def test_rca_command_round_trip(address: int, command: int) -> None:
    """Encoding then decoding must return the original fields."""
    timings = RCACommand(address=address, command=command).get_raw_timings()
    decoded = RCACommand.from_raw_timings(timings)
    assert decoded is not None
    assert decoded.address == address
    assert decoded.command == command


def test_rca_command_from_raw_timings_accepts_receiver_jitter() -> None:
    """A frame with the drift seen in TCL captures and a trailing idle decodes."""
    captured = [
        3900, -4000, 450, -2050, 450, -2050, 450, -2050, 450, -2050,
        450, -1050, 450, -1050, 450, -2050, 450, -1050, 450, -2050,
        450, -2050, 450, -1050, 450, -2050, 450, -1050, 450, -1050,
        450, -1050, 450, -1050, 450, -2050, 450, -2050, 450, -1050,
        450, -2050, 450, -1050, 450, -1050, 450, -2050, 450, -1050,
        450, -12000,
    ]  # fmt: skip
    decoded = RCACommand.from_raw_timings(captured)
    assert decoded is not None
    assert (decoded.address, decoded.command) == (0xF, 0x2D)


@pytest.mark.parametrize(
    ("timings", "reason"),
    [
        pytest.param([], "empty", id="empty"),
        pytest.param(TCL_POWER_TIMINGS[:30], "truncated", id="truncated"),
        pytest.param([9000, *TCL_POWER_TIMINGS[1:]], "bad leader", id="bad_leader"),
        pytest.param(
            [*TCL_POWER_TIMINGS[:3], -1000, *TCL_POWER_TIMINGS[4:]],
            "address bit no longer matches its inverse",
            id="bad_inverse",
        ),
        pytest.param(
            [*TCL_POWER_TIMINGS, -500, 500],
            "trailing pulses",
            id="trailing_pulses",
        ),
    ],
)
def test_rca_command_from_raw_timings_rejects(timings: list[int], reason: str) -> None:
    """Timings that are not an RCA frame decode to None."""
    assert RCACommand.from_raw_timings(timings) is None, reason


@pytest.mark.parametrize(
    ("address", "command"),
    [
        pytest.param(-1, 0x00, id="address_negative"),
        pytest.param(0x10, 0x00, id="address_too_large"),
        pytest.param(0x0, -1, id="command_negative"),
        pytest.param(0x0, 0x100, id="command_too_large"),
    ],
)
def test_rca_command_rejects_out_of_range_fields(address: int, command: int) -> None:
    """Fields that do not fit their bit width raise ValueError."""
    with pytest.raises(ValueError):
        RCACommand(address=address, command=command)
