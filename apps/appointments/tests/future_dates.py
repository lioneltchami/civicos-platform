"""Relative datetime helpers so Scheduler tests stay valid as wall-clock time moves."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from django.utils import timezone


def future_datetime(*, days: int = 60, hour: int = 9, minute: int = 0) -> datetime:
    """Return a timezone-aware UTC datetime ``days`` ahead of now."""
    now = timezone.now().astimezone(UTC)
    target = (now + timedelta(days=days)).replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return target


def future_iso(*, days: int = 60, hour: int = 9, minute: int = 0, zulu: bool = True) -> str:
    """ISO-8601 string for :func:`future_datetime`. Naive when ``zulu`` is False."""
    dt = future_datetime(days=days, hour=hour, minute=minute)
    if zulu:
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


def future_slot(*, days: int = 60, hour: int = 9, duration_hours: int = 1) -> dict[str, str]:
    """GovStack slot dict with ``from``/``to`` Zulu timestamps."""
    start = future_datetime(days=days, hour=hour)
    end = start + timedelta(hours=duration_hours)
    return {
        "from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "to": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def iso_z(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
