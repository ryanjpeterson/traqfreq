"""jimbo-dj's live.py, for P6 cut-over 3 (T35): ``progress`` (the analysis's progress, worked out from the results
arriving: what the agent's poll counts as ``remaining`` before a nightly run) with ``RATE_WINDOW`` and
``RUNNING_IF_WITHIN``, copied unchanged at 1d8a7cb. Left out: the Analysis page's distributions and newest results
(P7). Never edit the copy. ``ANALYZER_VERSION`` comes from vendor/analyzer_version.py (a copy).
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter
import time

from .analyzer_version import ANALYZER_VERSION

RATE_WINDOW = 300  # seconds of results used for the speed and ETA
RUNNING_IF_WITHIN = 120


def progress(con: sqlite3.Connection, version: int = ANALYZER_VERSION) -> dict:
    q = lambda sql, *a: con.execute(sql, a).fetchone()  # noqa: E731
    total = q("SELECT COUNT(*) FROM tracks WHERE removed_at IS NULL")[0]
    done = q("SELECT COUNT(*) FROM analysis a JOIN tracks t USING (rating_key) "
             "WHERE t.removed_at IS NULL AND a.version>=? AND a.status='ok'", version)[0]
    errors = q("SELECT COUNT(*) FROM analysis a JOIN tracks t USING (rating_key) "
               "WHERE t.removed_at IS NULL AND a.version>=? AND a.status='error'", version)[0]
    now = int(time.time())
    last = q("SELECT MAX(analyzed_at) FROM analysis")[0]
    n, first, latest = q("SELECT COUNT(*), MIN(analyzed_at), MAX(analyzed_at) FROM analysis WHERE analyzed_at>=?",
                         now - RATE_WINDOW)
    # Results arrive in batches; measure from the first batch in the window to the newest.
    first_batch = q("SELECT COUNT(*) FROM analysis WHERE analyzed_at=?", first)[0] if first else 0
    span = (latest - first) if first and latest else 0
    rate = (n - first_batch) / span if span >= 20 and n > first_batch else None
    remaining = max(total - done - errors, 0)
    running = bool(last and now - last <= RUNNING_IF_WITHIN)
    return {
        "version": version, "tracks": total, "analysed": done, "errors": errors, "remaining": remaining,
        "pct": round(100 * (done + errors) / total, 2) if total else 0.0,
        "running": running, "last_result_at": last,
        "rate": round(rate, 3) if rate else None,
        "eta_seconds": int(remaining / rate) if rate and running else None,
        "last_sync": int(v) if (v := q("SELECT value FROM meta WHERE key='last_sync'")) and (v := v[0]) else None,
    }


# --- traqfreq, not vendored -------------------------------------------------------------------------------
VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/live.py (progress, RATE_WINDOW, RUNNING_IF_WITHIN)"
