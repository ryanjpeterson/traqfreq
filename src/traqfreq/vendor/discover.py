"""jimbo-dj's discover.py, whole: ``recent_keys`` (the library dig measures against it), copied unchanged at 1d8a7cb for
T39's dig mix (traqfreq.playlist_jobs); T48 copies the album of the day (``album_of_the_day``, ``_unplayed``) unchanged
for DISCOVER and Home (jimbo-dj's ``GET /api/discover``). ``history`` is vendor/history.py. Read-only."""
from __future__ import annotations

import datetime as dt
import random
import sqlite3
import time
from collections import defaultdict

import numpy as np

from . import history

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/discover.py (the whole file: DAY, recent_keys; T48: album_of_the_day, _unplayed)"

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


def album_of_the_day(con: sqlite3.Connection, index, hist: dict, today: dt.date | None = None, exclude=None) -> dict | None:
    today = today or dt.datetime.now(history.listen_tz(con)).date()
    if not len(index):
        return None
    taste = [k for k in recent_keys(con) if k in index.pos]
    if not taste:
        return None
    qc, qe = index.profile(taste[:200])
    sims = index.similarity(qc, qe)
    albums: dict[int, list[int]] = defaultdict(list)
    for k, m in index.meta.items():
        if m["album_key"] and k in index.pos:
            albums[m["album_key"]].append(k)
    cands = []
    for ak, keys in albums.items():
        if len(keys) < 4:
            continue
        ms = [index.meta[k] for k in keys]
        if sum(history.plays_of(m, hist) for m in ms) > 2 or (exclude and sum(1 for m in ms if exclude(m)) > len(ms) / 2):
            continue
        cands.append((float(np.mean([sims[index.pos[k]] for k in keys])), ak, keys))
    if not cands:
        return None
    cands.sort(key=lambda c: -c[0])
    rng = random.Random(f"jimbodj-album-{today.isoformat()}")
    sim, ak, keys = rng.choice(cands[:30])
    first = index.meta[keys[0]]
    # Why: the recent favourite it sounds most like.
    pc, pe = index.profile(keys)
    near = index.similarity(pc, pe)
    taste_set = taste[:100]
    best = max(taste_set, key=lambda k: float(near[index.pos[k]]))
    bm = index.meta[best]
    year =con.execute("SELECT year, added_at FROM tracks WHERE rating_key=?", (keys[0],)).fetchone()
    added = dt.datetime.fromtimestamp(year["added_at"]).date().isoformat() if year and year["added_at"] else None
    plays = sum(history.plays_of(index.meta[k], hist) for k in keys)
    return {"album_key": ak, "album": first["album"], "artist": first["artist"], "artist_key": first["artist_key"],
            "year": first["year"], "tracks": len(keys), "plays": plays, "added": added, "similarity": round(sim, 3),
            "like": {"artist": bm["artist"], "title": bm["title"], "album": bm["album"], "rating_key": best},
            "why": f"It sounds like {bm['title']} by {bm['artist']}, which you've been playing lately. {_unplayed(plays, added)}"}


def _unplayed(plays: int, added: str | None) -> str:
    since = f" since you added it in {dt.date.fromisoformat(added).strftime('%B %Y')}" if added else ""
    if not plays:
        return f"You haven't played it once{since}." if since else "You've never played it."
    return f"You've played it {plays} time{'s' if plays != 1 else ''}{since}."
