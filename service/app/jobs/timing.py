"""Tenant wall clocks. Store the next scheduled instant as UTC in Client.settings."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo


def next_daily(now, timezone, clock):
    zone = ZoneInfo(timezone)
    local = now.astimezone(zone)
    for delta in range(3):
        target = datetime.combine(
            local.date() + timedelta(days=delta), time.fromisoformat(clock), zone
        )
        # First fold only. Skip a nonexistent wall time on a spring-forward day.
        instant = target.astimezone(UTC)
        if instant > now and instant.astimezone(zone).time() == target.time():
            return instant
    raise ValueError("No valid local time")


def reschedule(client, now):
    cfg = client.settings
    due = (
        next_daily(now, client.timezone, cfg["execution_time"])
        if cfg.get("analysis_frequency") == "daily"
        else None
    )
    client.settings = {**cfg, "schedule_next": due.isoformat() if due else None}
