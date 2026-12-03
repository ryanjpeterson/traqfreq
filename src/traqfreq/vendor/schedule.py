"""jimbo-dj's schedule.py, the times only: ``JOBS``, ``DAYS``, ``HOURLY``, ``tz``, ``spec``, ``describe`` and ``next_after``,
copied unchanged at 1d8a7cb. T39 runs cut-over 4's six playlist jobs at jimbo-dj's times (its SCHEDULE_* variables and
defaults, in TZ) from traqfreq.playlist_jobs until cut-over 6's scheduler. jimbo-dj's loop, settings and state (meta
``schedule``, ``schedule_last``) are not copied: traqfreq keeps each run in ``runs``."""
from __future__ import annotations

import datetime as dt
import os
from zoneinfo import ZoneInfo

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/schedule.py (DAYS, JOBS, tz, HOURLY, spec, describe, next_after)"

# --- src/jimbodj/schedule.py ------------------------------------------------------------------------------
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


JOBS: dict[str, tuple[str, str, str, bool]] = {
    "sync": ("Sync the library from Plex", "SCHEDULE_SYNC", "02:00", True),
    "daily_mix": ("Daily mix", "SCHEDULE_DAILY_MIX", "06:00", True),
    "weekly_mix": ("Weekly mix", "SCHEDULE_WEEKLY_MIX", "mon 06:30", True),
    "recluster": ("Re-cluster the library", "SCHEDULE_RECLUSTER", "sun 04:00", True),
    "dig_mix": ("Library dig", "SCHEDULE_DIG_MIX", "mon 06:45", True),
    "this_day": ("This day across the years", "SCHEDULE_THIS_DAY", "05:45", True),
    "refresh": ("Refresh kept-fresh playlists", "SCHEDULE_REFRESH", "05:30", True),
    "releases": ("Check for new releases", "SCHEDULE_RELEASES", "03:30", True),
    "journey": ("Update your journey", "SCHEDULE_JOURNEY", "04:30", True),
    "stats": ("Rebuild the stats", "SCHEDULE_STATS", "hourly :05", True),
    "file_tags": ("Read the files' genre tags", "SCHEDULE_FILE_TAGS", "02:45", True),
}


def tz() -> ZoneInfo:
    try:
        return ZoneInfo(os.environ.get("TZ", "America/Denver"))
    except Exception:  # noqa: BLE001
        return ZoneInfo("UTC")


HOURLY = -1  # spec()'s hour for a job that runs every hour ("hourly :05")


def spec(job: str) -> tuple[int | None, int, int]:
    """(weekday or None for daily, hour or HOURLY, minute)."""
    raw = os.environ.get(JOBS[job][1], JOBS[job][2]).strip().lower()
    if raw.startswith("hourly"):
        return None, HOURLY, int(raw.removeprefix("hourly").strip().lstrip(":") or 0)
    parts = raw.split()
    day = DAYS.index(parts[0][:3]) if len(parts) == 2 else None
    h, m = (int(x) for x in parts[-1].split(":"))
    return day, h, m


def describe(job: str) -> str:
    day, h, m = spec(job)
    if h == HOURLY:
        return f"Every hour at :{m:02d}"
    return (f"Every {DAYS[day].capitalize()}" if day is not None else "Every day") + f" at {h:02d}:{m:02d}"


def next_after(job: str, after: float) -> float:
    """The first scheduled time strictly after `after` (epoch seconds)."""
    day, h, m = spec(job)
    z = tz()
    t = dt.datetime.fromtimestamp(after, z)
    if h == HOURLY:
        cand = t.replace(minute=m, second=0, microsecond=0)
        return (cand if cand.timestamp() > after else cand + dt.timedelta(hours=1)).timestamp()
    cand = t.replace(hour=h, minute=m, second=0, microsecond=0)
    for _ in range(9):
        if cand.timestamp() > after and (day is None or cand.weekday() == day):
            return cand.timestamp()
        cand = (cand + dt.timedelta(days=1)).replace(hour=h, minute=m)
    return cand.timestamp()
