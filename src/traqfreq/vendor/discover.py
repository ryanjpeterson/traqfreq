"""jimbo-dj's discover.py, the recent taste only: ``recent_keys`` (the library dig measures against it), copied unchanged
at 1d8a7cb for T39's dig mix (traqfreq.playlist_jobs). The album of the day is not copied."""
from __future__ import annotations

import sqlite3
import time

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/discover.py (DAY, recent_keys)"

# --- src/jimbodj/discover.py ------------------------------------------------------------------------------
DAY = 86400


def recent_keys(con: sqlite3.Connection, days: int = 30, limit: int = 300) -> list[int]:
    """The library tracks you've played most lately, most played first (90 days when 30 has under 40)."""
    for span in (days, 90, 365):
        rows = con.execute(
            "SELECT COALESCE(l.rating_key, m.rating_key) rk, COUNT(*) c FROM listens l LEFT JOIN listen_matches m ON m.match_key=l.match_key "
            "WHERE l.counted=1 AND l.started_at >= ? AND COALESCE(l.rating_key, m.rating_key) IS NOT NULL GROUP BY rk ORDER BY c DESC LIMIT ?",
            (int(time.time() - span * DAY), limit)).fetchall()
        if len(rows) >= 40:
            break
    return [r[0] for r in rows]
