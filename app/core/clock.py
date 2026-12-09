"""UTC clock abstractions for deterministic application behaviour."""

from datetime import datetime, timedelta, timezone
from typing import Protocol


class Clock(Protocol):
    """Provides the current application time as a timezone-aware UTC datetime."""

    def now_utc(self) -> datetime:
        """Return the current time in UTC."""


class SystemClock:
    """Clock backed by the system wall clock."""

    def now_utc(self) -> datetime:
        return datetime.now(timezone.utc)


class ControlledClock:
    """Mutable, instance-local UTC clock intended for deterministic tests."""

    def __init__(self, initial_time: datetime | None = None) -> None:
        start = initial_time if initial_time is not None else datetime.now(timezone.utc)
        self._current_time = self._to_utc(start)

    @staticmethod
    def _to_utc(value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Clock values must be timezone-aware.")
        return value.astimezone(timezone.utc)

    def now_utc(self) -> datetime:
        return self._current_time

    def advance(self, seconds: int) -> datetime:
        if isinstance(seconds, bool) or not isinstance(seconds, int):
            raise TypeError("Clock advancement must be an integer number of seconds.")
        self._current_time += timedelta(seconds=seconds)
        return self._current_time

    def set(self, value: datetime) -> datetime:
        self._current_time = self._to_utc(value)
        return self._current_time
