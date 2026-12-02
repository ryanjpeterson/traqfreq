"""T31, P6 cut-over 1: the nightly sync and imports (docs/specs/t29-cutovers.md).

jimbo-dj's schedule job ``sync`` (02:00 in TZ) runs its Plex sync, and its Last.fm and Plex history imports and the
MusicBrainz enricher follow it. traqfreq runs the same chain (``plexsync.run_all``) once a night at
TRAQFREQ_NIGHTLY ("HH:MM", default 02:00; ``off`` turns it off) in TZ (jimbo-dj's default zone, America/Denver, when
TZ isn't set).

- **Only once owned.** Every step refuses until the ``plex`` cut-over is owned, so deploying this changes nothing
  before ``traqfreq-cutover copy plex``. A refusal before the copy writes nothing at all (no library.sqlite).
- **A missed night runs once.** As jimbo-dj's scheduler does: the last nightly run is read from ``runs`` (the newest
  ``plex_sync`` whose reason starts with "Nightly"); when the app starts after a time it missed, it runs once. On the
  very first start nothing is overdue yet.
- **One thread in the one process,** started with the app. Cut-over 6 brings every job under one scheduler.

The gate (``scripts/c1_gate.py``) checks the run log for a sync and an import every night.
"""
from __future__ import annotations

import datetime as dt
import logging
import threading
import time
from zoneinfo import ZoneInfo

from . import own, plexsync
from .settings import Settings

log = logging.getLogger(__name__)
REASON = "Nightly ({at})"
CHECK_EVERY = 30.0

_state = {"started": False, "started_at": None, "last_run": None, "last_ok": None}
_lock = threading.Lock()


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


def last_nightly(settings: Settings) -> float | None:
    """When the newest nightly run started (from ``runs``, refused ones too), or None."""
    for r in own.runs(settings.data_dir, limit=200, job=plexsync.JOB):
        if (r["reason"] or "").startswith("Nightly"):
            return r["started_at"]
    return None


def due(settings: Settings, now: float, since: float, ran: float | None = None) -> bool:
    """Whether a nightly run is due at ``now``: the next ``settings.nightly`` after the last nightly run (in ``runs``,
    or ``ran`` in this process, whichever is newer), or after ``since`` (the process start) if there's none."""
    if not settings.nightly:
        return False
    marks = [x for x in (last_nightly(settings), ran) if x is not None]
    base = max(marks) if marks else since
    return now >= next_after(settings.nightly, base, zone(settings))


def run_once(settings: Settings, transport=None) -> dict:
    out = plexsync.run_all(settings, REASON.format(at=settings.nightly), transport)
    _state.update(last_run=time.time(), last_ok=out.get("ok"))
    return out


def _loop(settings: Settings, transport, interval: float) -> None:
    since = _state["started_at"]
    ran = None
    while True:
        try:
            now = time.time()
            if due(settings, now, since, ran):
                ran = now
                out = run_once(settings, transport)
                log.info("nightly: %s", "done" if out.get("ok") else (out.get("sync") or {}).get("note"))
        except Exception:  # noqa: BLE001 - the loop must never die
            log.exception("nightly loop")
        time.sleep(interval)


def start(settings: Settings, transport=None, interval: float = CHECK_EVERY) -> bool:
    """Start the nightly thread once, when TRAQFREQ_NIGHTLY is set. Returns whether it's on."""
    if not settings.nightly:
        return False
    with _lock:
        if _state["started"]:
            return True
        _state.update(started=True, started_at=time.time())
    threading.Thread(target=_loop, args=(settings, transport, interval), daemon=True, name="traqfreq-nightly").start()
    return True


def state(settings: Settings) -> dict:
    """What SETUP shows: the time and zone, whether it's on, the next run and the last one."""
    tz = zone(settings)
    nxt = next_after(settings.nightly, time.time(), tz) if settings.nightly else None
    return {"at": settings.nightly, "tz": str(tz), "enabled": bool(settings.nightly), "started": _state["started"],
            "next": nxt, "last": last_nightly(settings), "env": "TRAQFREQ_NIGHTLY"}
