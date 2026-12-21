"""Tests for the RCA IR command encoder."""

import pytest

from infrared_protocols.commands.rca import RCACommand

# Synthetic: the ideal timings of word 0xF2A0D5, which a logic analyzer showed for
# a TCL remote's power key. Address 0xF, command 0x2A, then both inverted.
TCL_POWER_TIMINGS: list[int] = [
    4000, -4000, 500, -2000, 500, -2000, 500, -2000, 500, -2000,
    500, -1000, 500, -1000, 500, -2000, 500, -1000, 500, -2000,
    500, -1000, 500, -2000, 500, -1000, 500, -1000, 500, -1000,
    500, -1000, 500, -1000, 500, -2000, 500, -2000, 500, -1000,
    500, -2000, 500, -1000, 500, -2000, 500, -1000, 500, -2000,
    500,
]  # fmt: skip


# Recorded: the first frame of Pronto captures of a TCL remote, at 0x6D units of
# 0.241246µs (38 kHz).
PRONTO_UNIT_US = 0x6D * 0.241246
TCL_PRONTO_FRAMES = {
    0x3F: (
        "0098 009B 0012 004D 0012 004D 0012 004D 0012 004D 0013 0027 0013 0027 "
        "0013 004C 0013 004C 0013 004C 0013 004C 0013 004C 0013 004C 0013 0027 "
        "0013 0027 0013 0027 0013 0027 0013 004C 0013 004C 0013 0027 0013 0027 "
        "0013 0027 0013 0027 0013 0027 0013 0027 0013"
    ),
    0x2A: (
        "0098 009B 0012 004D 0012 004D 0012 004D 0012 004D 0013 0027 0012 0028 "
        "0013 004C 0013 0027 0013 004C 0013 0027 0013 004C 0013 0027 0013 0027 "
        "0013 0027 0013 0027 0013 0027 0013 004C 0013 004C 0013 0027 0013 004C "
        "0013 0027 0013 004C 0013 0027 0013 004C 0013"
    ),
    0xA3: (
        "0098 009B 0012 004D 0012 004D 0012 004D 0012 004D 0013 004C 0012 0028 "
        "0013 004C 0013 0027 0013 0027 0013 0027 0013 004C 0013 004C 0013 0027 "
        "0013 0027 0013 0027 0013 0027 0013 0027 0013 004C 0013 0027 0013 004C "
        "0013 004C 0013 004C 0013 0027 0013 0027 0013"
    ),
    0xEC: (
        "0098 009B 0012 004D 0012 004D 0012 004D 0012 004D 0013 004C 0013 004C "
        "0013 004C 0013 0027 0013 004C 0013 004C 0013 0027 0013 0027 0013 0027 "
        "0013 0027 0013 0027 0013 0027 0013 0027 0013 0027 0013 0027 0013 004C "
        "0013 0027 0013 0027 0013 004C 0013 004C 0013"
    ),
}


def pronto_timings(frame: str) -> list[int]:
    """Convert Pronto burst pairs to signed microsecond timings."""
    return [
        round(int(word, 16) * PRONTO_UNIT_US) * (-1 if index % 2 else 1)
        for index, word in enumerate(frame.split())
    ]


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


@pytest.mark.parametrize(
    ("command", "frame"),
    [
        pytest.param(command, frame, id=f"0x{command:02X}")
        for command, frame in TCL_PRONTO_FRAMES.items()
    ],
)
def test_rca_command_from_raw_timings_tcl_capture(command: int, frame: str) -> None:
    """Recorded TCL frames decode to the TCL address and their command."""
    decoded = RCACommand.from_raw_timings(pronto_timings(frame))
    assert decoded is not None
    assert (decoded.address, decoded.command, decoded.repeat_count) == (
        0xF,
        command,
        0,
    )


@pytest.mark.parametrize(
    "modulation",
    [pytest.param(56000, id="default"), pytest.param(38000, id="tcl")],
)
def test_rca_command_modulation(modulation: int) -> None:
    """The carrier changes, the timings do not."""
    command = RCACommand(address=0xF, command=0x2A, modulation=modulation)
    assert command.modulation == modulation
    assert command.get_raw_timings() == TCL_POWER_TIMINGS


def test_rca_command_get_raw_timings_repeats() -> None:
    """Repeats resend the full frame every 64ms, start to start."""
    timings = RCACommand(address=0xF, command=0x2A, repeat_count=2).get_raw_timings()
    assert timings == [
        *TCL_POWER_TIMINGS,
        -7500,
        *TCL_POWER_TIMINGS,
        -7500,
        *TCL_POWER_TIMINGS,
    ]


@pytest.mark.parametrize(
    ("gap", "repeats"),
    [
        pytest.param(-7500, 1, id="nominal_gap"),
        pytest.param(-8000, 2, id="8ms_gap"),
        pytest.param(-9400, 3, id="tcl_9_4ms_gap"),
    ],
)
def test_rca_command_from_raw_timings_joined_repeats(gap: int, repeats: int) -> None:
    """Frames joined by a gap below ESPHome's 10ms idle decode as one press."""
    timings = list(TCL_POWER_TIMINGS)
    for _ in range(repeats):
        timings += [gap, *TCL_POWER_TIMINGS]
    decoded = RCACommand.from_raw_timings([*timings, -12000])
    assert decoded is not None
    assert (decoded.address, decoded.command, decoded.repeat_count) == (
        0xF,
        0x2A,
        repeats,
    )


def test_rca_command_from_raw_timings_recorded_repeats() -> None:
    """Joined recorded frames decode with their repeat count."""
    frame = pronto_timings(TCL_PRONTO_FRAMES[0x3F])
    decoded = RCACommand.from_raw_timings([*frame, -9300, *frame, -9300, *frame])
    assert decoded is not None
    assert (decoded.command, decoded.repeat_count) == (0x3F, 2)


def test_rca_command_from_raw_timings_clipped_repeat() -> None:
    """A clipped final repeat that matches the first frame is accepted, not counted."""
    decoded = RCACommand.from_raw_timings(
        [*TCL_POWER_TIMINGS, -7500, *TCL_POWER_TIMINGS[:20]]
    )
    assert decoded is not None
    assert (decoded.command, decoded.repeat_count) == (0x2A, 0)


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
        pytest.param(
            [
                *TCL_POWER_TIMINGS,
                -7500,
                *RCACommand(address=0xF, command=0x2F).get_raw_timings(),
            ],
            "repeat has a different command",
            id="conflicting_repeat",
        ),
        pytest.param(
            [*TCL_POWER_TIMINGS, -7500, *TCL_POWER_TIMINGS[:3], -1000],
            "clipped repeat differs from the first frame",
            id="conflicting_clipped_repeat",
        ),
        pytest.param(
            [*TCL_POWER_TIMINGS, -40000, *TCL_POWER_TIMINGS],
            "frames too far apart to be a held key",
            id="wrong_repeat_period",
        ),
        pytest.param(
            [*TCL_POWER_TIMINGS[:30], -7500, *TCL_POWER_TIMINGS],
            "damaged first frame",
            id="damaged_first_frame",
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
