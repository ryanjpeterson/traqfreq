"""Keep it fresh: a saved playlist made from a page (any History or Library page, Radio: its make.py
source spec, a genre blend being one), made again every day or every week from what made it, so it turns into a
smart playlist. It keeps its name, its
"In Plex" switch and its length; the schedule's `refresh` job does the ones that are due and writes the
ones in Plex there.

Each refresh changes the tracks a little: it draws from twice as many candidates as the playlist holds,
the closest most likely, leaves out what you've played in the last week (not for History pages: those are
what you played) and what's never in mixes, then orders them for flow. A refresh is seeded by its day or week, so making it again the same day gives the
same playlist.

Mixes and clusters already rebuild on their own schedule, and setlists are what was played, so those
can't be refreshed.

jimbo-dj 1d8a7cb src/jimbodj/refresh.py, whole and unchanged (T39): traqfreq.playlist_jobs runs ``due`` and
``rebuild`` on traqfreq's copy, then pushes through playlist_push. ``make``'s spec types traqfreq can't build yet
(Radio, a journey phase, New releases, the whole library) refuse there, and the job names them.
"""
from __future__ import annotations

import datetime as dt
import random
import sqlite3
import time

from . import config, flow, history, make, store

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/refresh.py (whole file)"

EVERY = ("daily", "weekly")
REST_DAYS = 7
DAY = 86400


class Unsupported(ValueError):
    pass


def ensure_schema(con: sqlite3.Connection) -> None:
    store.ensure_schema(con)
    cols = {r[1] for r in con.execute("PRAGMA table_info(saved_playlists)")}
    if "refresh" not in cols:
        con.execute("ALTER TABLE saved_playlists ADD COLUMN refresh TEXT")      # daily | weekly | NULL
    if "refreshed" not in cols:
        con.execute("ALTER TABLE saved_playlists ADD COLUMN refreshed TEXT")    # the period it was last made for


def period(every: str, today: dt.date) -> str:
    if every == "weekly":
        y, w, _ = today.isocalendar()
        return f"{y}-W{w:02d}"
    return today.isoformat()


def can_refresh(row: dict) -> str | None:
    """Why a saved playlist can't be refreshed, or None when it can."""
    src = row.get("source") or {}
    spec = make.spec_of(row)
    if spec and spec["type"] == "radio":
        seed = spec["seed"]
        t = seed.get("type")
        if t in ("track", "album", "artist") and seed.get("key"):
            return None
        if t == "filter" and seed.get("query"):
            return None
        if t == "prompt" and (seed.get("text") or seed.get("label")):
            return None
        return "it was saved before jimbo-dj kept what made it; start the radio again and save it to refresh it"
    if spec:
        return None
    if row["kind"] == "like":
        return "it was saved before jimbo-dj kept what made it; start the radio again and save it to refresh it"
    if row["kind"] in ("explore", "history"):
        return "it doesn't say which page made it"
    if row["kind"] == "blend":
        return "it doesn't say which styles made it"
    return {"mix": "mixes are made again on their own schedule", "cluster": "clusters are made again when the library is re-clustered",
            "setlist": "a setlist is what was played", "plex": "it came from Plex"}.get(row["kind"], "this kind can't be refreshed")


def set_every(con: sqlite3.Connection, pid: int, every: str | None) -> None:
    ensure_schema(con)
    if every not in (*EVERY, None):
        raise ValueError("refresh is daily, weekly or off")
    with con:
        con.execute("UPDATE saved_playlists SET refresh=? WHERE id=?", (every, pid))


def due(con: sqlite3.Connection, today: dt.date) -> list[int]:
    ensure_schema(con)
    return [r[0] for r in con.execute("SELECT id, refresh, refreshed FROM saved_playlists WHERE refresh IS NOT NULL AND stale=0")
            if r[2] != period(r[1], today)]


def _vary(index, cands: list[dict], n: int, rng: random.Random, hist: dict, now: float, rest_played: bool = True) -> list[dict]:
    """n of the candidates (best first), the better ones more likely, none played in the last week (unless
    rest_played is off: a History page's playlist is what you played)."""
    rest = now - REST_DAYS * DAY
    pool = [c for c in cands if not (rest_played and (last := history.last_of(index.meta.get(c["rating_key"], c), hist)) and last > rest)] or cands
    weighted = [(1.0 / (1 + i / max(n, 1)), c) for i, c in enumerate(pool)]
    out = []
    while weighted and len(out) < n:
        total = sum(w for w, _ in weighted)
        r, acc = rng.random() * total, 0.0
        for i, (w, c) in enumerate(weighted):
            acc += w
            if acc >= r:
                out.append(c)
                weighted.pop(i)
                break
    ordered = flow.order(out)
    return ordered


def rebuild(con: sqlite3.Connection, index, pid: int, today: dt.date | None = None, exclude=None) -> dict:
    """Make a saved playlist again from what made it. Returns the saved row."""
    ensure_schema(con)
    row = store.get(con, pid)
    if not row:
        raise KeyError("no such playlist")
    if (why := can_refresh(row)):
        raise Unsupported(why)
    today = today or dt.datetime.now(history.listen_tz(con)).date()
    every = con.execute("SELECT refresh FROM saved_playlists WHERE id=?", (pid,)).fetchone()[0] or "daily"
    per = period(every, today)
    rng = random.Random(f"jimbodj-refresh-{pid}-{per}")
    n = max(10, min(int(row["tracks"] or 50), 200))
    hist = history.track_stats(con)
    now = time.time()
    src = row["source"]
    spec = make.spec_of(row)
    if spec and spec["type"] == "radio":
        res = make.radio_tracks(con, index, spec["seed"], n=min(2 * n, 400), exclude=exclude)
        keys = [t["rating_key"] for t in _vary(index, res, n, rng, hist, now)]
    elif spec and spec["type"] == "rules":  # a new shuffle each period, the shares kept, last week's plays rested
        from . import rules
        tree = {**make.rules_tree(spec, n), "shuffle": today.toordinal() if every == "daily" else int(per.replace("-W", ""))}
        rest = now - REST_DAYS * DAY
        keys = [t["rating_key"] for t in rules.build(con, index, tree, exclude,
                                                     rest=lambda t: (history.last_of(index.meta.get(t["rating_key"], t), hist) or 0) > rest)["tracks"]]
    else:
        cands = make.tracks(con, index, make.candidates(con, index, spec, limit=max(4 * n, 400)), exclude)
        if not cands:
            raise Unsupported("nothing in the library fits its page now")
        keys = [t["rating_key"] for t in _vary(index, cands[:2 * n], n, rng, hist, now, rest_played=make.silo(spec) != "history")]
    if not keys:
        raise Unsupported("nothing to put in it")
    when = "today" if every == "daily" else "this week"
    summary = (row["summary"] or "").split(" Refreshed ")[0].rstrip()
    saved = store.save(con, config.load(), row["kind"], row["title"], keys, f"{summary} Refreshed {when} ({per}).".strip(), src)
    with con:
        con.execute("UPDATE saved_playlists SET refreshed=? WHERE id=?", (per, pid))
    return saved
