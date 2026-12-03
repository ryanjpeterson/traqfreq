"""jimbo-dj's pause.py, for P6 cut-over 3 (T35): pausing the analysis, copied whole and unchanged at 1d8a7cb. The
switch is meta ``analysis_pause`` (an ``analysis`` key); the native analyzer reads it from every heartbeat reply (and
``GET /api/analysis/pause``). When paused it finishes the tracks it's on, posts them and waits. Never edit the copy.
"""
from __future__ import annotations

import json
import time

from . import db

KEY = "analysis_pause"


def get(con) -> dict:
    raw = db.get_meta(con, KEY)
    p = json.loads(raw) if raw else {}
    until = p.get("until")
    paused = bool(p.get("paused")) and (until is None or time.time() < until)
    return {"paused": paused, "since": p.get("since") if paused else None, "until": until if paused else None}


def set_paused(con, paused: bool, hours: float | None = None) -> dict:
    if hours is not None and not 0 < hours <= 24 * 30:
        raise ValueError("hours must be between 0 and 720")
    now = time.time()
    value = {"paused": paused, "since": now if paused else None,
             "until": now + hours * 3600 if paused and hours else None}
    with con:
        db.set_meta(con, KEY, json.dumps(value))
    return get(con)


# --- traqfreq, not vendored -------------------------------------------------------------------------------
VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/pause.py (whole)"
