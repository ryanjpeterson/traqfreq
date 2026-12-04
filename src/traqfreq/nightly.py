"""T31, P6 cut-over 1: the nightly sync and imports (docs/specs/t29-cutovers.md).

jimbo-dj's schedule job ``sync`` (02:00 in TZ) runs its Plex sync, and its Last.fm and Plex history imports and the
MusicBrainz enricher follow it. traqfreq runs the same chain (``plexsync.run_all``) once a night at
TRAQFREQ_NIGHTLY ("HH:MM", default 02:00; ``off`` turns it off) in TZ (jimbo-dj's default zone, America/Denver, when
TZ isn't set).

- **Only once owned.** Every step refuses until the ``plex`` cut-over is owned, and the scheduler doesn't even try
  before ``traqfreq-cutover copy plex``.
- **A missed night runs once,** as jimbo-dj's scheduler does.
- **When it runs:** from T42 the job ``sync`` of traqfreq's one scheduler (``traqfreq.scheduler``), which keeps its last
  start in ``jobs`` and switches it on or off. Until T42 it had a thread of its own here.

The gate (``scripts/c1_gate.py``) checks the run log for a sync and an import every night.
"""
from __future__ import annotations

import datetime as dt
import logging
import time
from zoneinfo import ZoneInfo

from . import plexsync
from .settings import Settings

log = logging.getLogger(__name__)
REASON = "Nightly ({at})"


def zone(settings: Settings) -> ZoneInfo:
    try:
        return ZoneInfo(settings.tz or "America/Denver")
    except Exception:  # noqa: BLE001 - a bad TZ falls back as jimbo-dj's schedule.tz does
        return ZoneInfo("UTC")


def next_after(at: str, after: float, tz: ZoneInfo) -> float:
    """The first ``at`` ("HH:MM" in ``tz``) strictly after ``after`` (epoch seconds)."""
    h, m = (int(x) for x in at.split(":"))
    t = dt.datetime.fromtimestamp(after, tz)
    cand = t.replace(hour=h, minute=m, second=0, microsecond=0)
    for _ in range(3):
        if cand.timestamp() > after:
            return cand.timestamp()
        cand = (cand + dt.timedelta(days=1)).replace(hour=h, minute=m)
    return cand.timestamp()


def run_once(settings: Settings, transport=None) -> dict:
    """One nightly run now, with the nightly reason (the scheduler's ``sync`` job runs exactly this)."""
    return plexsync.run_all(settings, REASON.format(at=settings.nightly), transport)


def state(settings: Settings) -> dict:
    """What SETUP's cut-overs card shows: the time and zone, whether it's on (TRAQFREQ_NIGHTLY and the scheduler's
    switch), the next run and the last one."""
    from . import scheduler

    j = scheduler.job_state(settings, "sync")
    return {"at": settings.nightly, "tz": str(zone(settings)), "enabled": j["on"], "started": scheduler._state["started"],
            "next": j["next"] if j["owned"] else (next_after(settings.nightly, time.time(), zone(settings))
                                                 if j["on"] else None),
            "last": j["last_scheduled"], "env": "TRAQFREQ_NIGHTLY"}
