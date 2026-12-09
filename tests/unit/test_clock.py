"""Unit tests for system and controlled UTC clocks."""

from datetime import datetime, timedelta, timezone

import pytest

from app.core.clock import ControlledClock, SystemClock


def test_system_clock_returns_timezone_aware_utc_datetime() -> None:
    now = SystemClock().now_utc()

    assert now.tzinfo is timezone.utc
    assert now.utcoffset() == timedelta(0)


def test_controlled_clock_starts_at_supplied_time() -> None:
    initial = datetime(2026, 12, 9, 10, 30, tzinfo=timezone.utc)
    clock = ControlledClock(initial)

    assert clock.now_utc() == initial


def test_controlled_clock_advances_deterministically() -> None:
    initial = datetime(2026, 12, 9, 10, 30, tzinfo=timezone.utc)
    clock = ControlledClock(initial)

    assert clock.advance(90) == initial + timedelta(seconds=90)
    assert clock.advance(30) == initial + timedelta(seconds=120)


def test_controlled_clock_set_normalizes_to_utc() -> None:
    value = datetime.fromisoformat("2026-12-09T12:00:00+02:00")
    clock = ControlledClock()

    assert clock.set(value) == datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)


def test_controlled_clock_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        ControlledClock(datetime(2026, 12, 9, 10, 30))


def test_controlled_clock_set_rejects_naive_datetime() -> None:
    clock = ControlledClock()

    with pytest.raises(ValueError, match="timezone-aware"):
        clock.set(datetime(2026, 12, 9, 10, 30))


def test_controlled_clock_rejects_non_integer_advancement() -> None:
    clock = ControlledClock()

    with pytest.raises(TypeError, match="integer"):
        clock.advance(1.5)  # type: ignore[arg-type]


def test_controlled_clock_instances_are_isolated() -> None:
    initial = datetime(2026, 12, 9, 10, 30, tzinfo=timezone.utc)
    first = ControlledClock(initial)
    second = ControlledClock(initial)

    first.advance(60)

    assert first.now_utc() == initial + timedelta(minutes=1)
    assert second.now_utc() == initial
