"""jimbo-dj's ``mixes.latest`` and ``POOL_LABEL``, copied unchanged at 1d8a7cb, for the ``in:mix:daily`` condition
(facets.scope). It reads the newest ``mixes`` row of the kind and keeps the tracks the vectors index knows
(``index.meta``: analysed at the current version, status ok, with features), each with its flow details and its
transition (flow.describe). Building, saving and pushing mixes are not copied: P5 only reads.

Until T27 a stand-in kept every live track with an ok analysis at any version; jimbo-dj's keeps only what its index
knows, so a track analysed at an old version no longer counts toward ``in:mix:``. ``ensure_schema`` is a stand-in:
the legacy DB is read-only, so a database without the table reads as no mix built yet. Read-only."""
from __future__ import annotations

import datetime as dt
import json
import math
import random
import sqlite3
import time

import numpy as np

from . import flow, history
from .similar import _norm_title, _public
from .vectors import Index

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/mixes.py (POOL_LABEL, latest; T39: DAY, KINDS, _BAND_MIX, SCHEMA, period, _favourite_score, _sample, build, save, mark_pushed)"

# --- src/jimbodj/mixes.py ---------------------------------------------------------------------------------
POOL_LABEL = {"favourite": "a favourite", "overlooked": "overlooked", "new": "recently added", "rediscover": "an old love",
              "unplayed": "never played"}


# --- traqfreq's stand-in, not vendored ---------------------------------------------------------------------
class NoTable(ValueError):
    pass


def ensure_schema(con: sqlite3.Connection) -> None:
    """jimbo-dj creates the table; the legacy DB is read-only, so a missing one means no mix is built yet
    (facets.scope's answer for a mix that isn't there)."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='mixes'").fetchone():
        raise NoTable("that mix isn't built yet")


# --- src/jimbodj/mixes.py ---------------------------------------------------------------------------------
def latest(con: sqlite3.Connection, index: Index, kind: str) -> dict | None:
    ensure_schema(con)
    r = con.execute("SELECT * FROM mixes WHERE kind=? ORDER BY id DESC LIMIT 1", (kind,)).fetchone()
    if not r:
        return None
    tracks = []
    for key, pool in json.loads(r["tracks"]):
        m = index.meta.get(key)
        if m:
            tracks.append({**_public(m), "pool": pool, "similarity": 0.0, "score": 0.0, "transition": {}})
    prev = None
    for t in tracks:
        t["transition"] = flow.describe(prev, t)
        prev = t
    return {"id": r["id"], "kind": kind, "period": r["period"], "title": r["title"], "created_at": r["created_at"],
            "summary": r["summary"], "pushed_at": r["pushed_at"],
            "push_result": json.loads(r["push_result"]) if r["push_result"] else None, "tracks": tracks,
            "minutes": round(sum((t["duration_ms"] or 0) for t in tracks) / 60000),
            "counts": {p: sum(1 for t in tracks if t["pool"] == p) for p in POOL_LABEL}}


# --- src/jimbodj/mixes.py (T39: building and saving; ensure_schema stays traqfreq's stand-in above) -------------
DAY = 86400
KINDS = {
    "daily": {"title": "Daily mix", "n": 50, "mix": {"favourite": 0.35, "overlooked": 0.3, "new": 0.2, "rediscover": 0.15},
              "per_artist": 2, "rest_days": 2},
    "weekly": {"title": "Weekly mix", "n": 80, "mix": {"favourite": 0.2, "overlooked": 0.4, "new": 0.2, "rediscover": 0.2},
               "per_artist": 3, "rest_days": 5},
}
# Time-of-day mixes: what you play in that part of the day (from the listening history, by hour in TZ).
_BAND_MIX = {"favourite": 0.45, "overlooked": 0.3, "new": 0.1, "rediscover": 0.15}
for _band, _title in (("morning", "Morning mix"), ("afternoon", "Afternoon mix"), ("evening", "Evening mix"), ("night", "Late night mix")):
    KINDS[_band] = {"title": _title, "n": 50, "mix": _BAND_MIX, "per_artist": 2, "rest_days": 1, "band": _band}
# The library dig: tracks you own and have never played (anywhere), closest to what you've played in the last
# 30 days. Weekly, like the weekly mix; `taste` comes from discover.recent_keys.
KINDS["dig"] = {"title": "Library dig", "n": 50, "mix": {"unplayed": 1.0}, "per_artist": 2, "rest_days": 0, "weekly": True}
SCHEMA = """
CREATE TABLE IF NOT EXISTS mixes (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, period TEXT NOT NULL, created_at INTEGER NOT NULL,
    title TEXT NOT NULL, tracks TEXT NOT NULL, summary TEXT, pushed_at INTEGER, push_result TEXT
);
CREATE INDEX IF NOT EXISTS mixes_kind ON mixes(kind, created_at);
"""


def period(kind: str, today: dt.date | None = None) -> str:
    today = today or dt.date.today()
    if kind != "weekly" and not KINDS.get(kind, {}).get("weekly"):
        return today.isoformat()
    y, w, _ = today.isocalendar()
    return f"{y}-W{w:02d}"


def _favourite_score(m: dict, now: float, hist: dict | None = None) -> float:
    hist = hist or {}
    plays = history.plays_of(m, hist)
    if plays == 0 and not m["user_rating"]:
        return 0.0
    last = history.last_of(m, hist)
    days = (now - last) / DAY if last else 365
    fresh = 0.5 + 0.5 * math.exp(-days / 120)  # loved lately counts more than loved years ago
    return (math.log1p(plays) * fresh + ((m["user_rating"] or 0) / 10) * 1.5) 


def _sample(rng: random.Random, items: list[tuple[float, dict]], k: int) -> list[dict]:
    """Weighted sample without replacement (weights = score²), so strong picks are likely but not certain."""
    pool = [(max(w, 1e-6) ** 2, it) for w, it in items]
    out = []
    for _ in range(min(k, len(pool))):
        total = sum(w for w, _ in pool)
        r = rng.random() * total
        acc = 0.0
        for i, (w, it) in enumerate(pool):
            acc += w
            if acc >= r:
                out.append(it)
                pool.pop(i)
                break
    return out


def build(index: Index, kind: str, now: float | None = None, today: dt.date | None = None, hist: dict | None = None,
          taste: list[int] | None = None, exclude=None) -> dict:
    """`hist`: history.track_stats (plays from Spotify, Apple Music, Last.fm and Plex). Without it, Plex's counts.
    `taste`: the tracks whose sound the mix leans toward (your top favourites when not given). `exclude`: a test
    for tracks that never go in (bans.get)."""
    if kind not in KINDS:
        raise ValueError(f"unknown mix {kind!r}")
    cfg = KINDS[kind]
    now = now or time.time()
    per = period(kind, today)
    rng = random.Random(f"jimbodj-{kind}-{per}")
    if not len(index):
        raise LookupError("nothing has been analysed yet")
    metas = {k: m for k, m in index.meta.items() if not exclude(m)} if exclude else index.meta
    hist = hist or {}
    band = cfg.get("band")
    rest_cut = now - cfg["rest_days"] * DAY
    # In a time-of-day mix, everything leans toward what you play in that part of the day (1 = no lean).
    lean = (lambda m: 4 * history.band_share(hist.get(m["rating_key"]), band)) if band else (lambda m: 1.0)  # noqa: E731

    def resting(m: dict) -> bool:
        last = history.last_of(m, hist)
        return bool(last and last > rest_cut)

    # Favourites: what you play most (and lately), minus what you played in the last few days
    favs = sorted(((s * lean(m), m) for m in metas.values() if (s := _favourite_score(m, now, hist)) > 0 and m["rating_key"] in index.pos),
                  key=lambda x: -x[0])
    # Your taste: the sound of your top favourites
    taste_keys = [k for k in taste if k in index.pos][:300] if taste else [m["rating_key"] for _, m in favs[:300]]
    if taste_keys:
        qc, qe = index.profile(taste_keys)
        sim = index.similarity(qc, qe)
    else:
        sim = np.zeros(len(index), np.float32)
    sim_of = lambda k: float(sim[index.pos[k]]) if k in index.pos else 0.0  # noqa: E731

    pools: dict[str, list[tuple[float, dict]]] = {
        "favourite": [(s, m) for s, m in favs[:600] if not resting(m)],
        "overlooked": sorted(((sim_of(m["rating_key"]), m) for m in metas.values()
                              if history.plays_of(m, hist) <= 1 and m["rating_key"] in index.pos and not resting(m)),
                             key=lambda x: -x[0])[:1500],
        "new": [],
        # Never played, anywhere: the library dig
        "unplayed": sorted(((sim_of(m["rating_key"]), m) for m in metas.values()
                            if history.plays_of(m, hist) == 0 and m["rating_key"] in index.pos), key=lambda x: -x[0])[:1500]
        if "unplayed" in cfg["mix"] else [],
        # Old loves: many plays once, none for a year or more
        "rediscover": sorted(((s * lean(m), m) for m in metas.values()
                              if m["rating_key"] in index.pos and (s := history.lost_love(m, hist, now)) > 0),
                             key=lambda x: -x[0])[:800],
    }
    for days in (45, 90, 180):
        new = [(0.5 + max(sim_of(m["rating_key"]), 0), m) for m in metas.values()
               if m["added_at"] and m["added_at"] > now - days * DAY and history.plays_of(m, hist) <= 2 and m["rating_key"] in index.pos]
        if len(new) >= cfg["n"]:
            break
    pools["new"] = new

    want = {p: round(cfg["n"] * share) for p, share in cfg["mix"].items()}
    picked, seen, per_artist = [], set(), {}

    def take(pool: str, k: int) -> int:
        got = 0
        cands = _sample(rng, pools[pool], k * 4)
        for m in cands:
            t = ((m["artist"] or "").lower(), _norm_title(m["title"]))
            if m["rating_key"] in {p["rating_key"] for p in picked} or t in seen:
                continue
            if per_artist.get(m["artist_key"], 0) >= cfg["per_artist"]:
                continue
            seen.add(t)
            per_artist[m["artist_key"]] = per_artist.get(m["artist_key"], 0) + 1
            picked.append({**_public(m), "pool": pool, "score": round(sim_of(m["rating_key"]), 4),
                           "similarity": round(sim_of(m["rating_key"]), 4),
                           "why": {"plays": history.plays_of(m, hist), "rated": m["user_rating"], "plex_sonic": False,
                                   "played_days_ago": round((now - last) / DAY, 1) if (last := history.last_of(m, hist)) else None}})
            got += 1
            if got >= k:
                break
        return got

    short = 0
    for pool, k in want.items():
        short += k - take(pool, k)
    if short > 0:  # a thin pool (no new music lately): top up from overlooked, then favourites
        for pool in (("unplayed",) if "unplayed" in cfg["mix"] else ("overlooked", "favourite")):
            short -= take(pool, short)
            if short <= 0:
                break

    # Start with a favourite, then flow
    start = next((p for p in picked if p["pool"] == "favourite"), picked[0] if picked else None)
    rest = [p for p in picked if p is not start]
    ordered = ([start] if start else []) + flow.order(rest, start=start) if start else flow.order(rest)
    prev = None
    for p in ordered:
        p["transition"] = flow.describe(prev, p)
        prev = p
    counts = {p: sum(1 for x in ordered if x["pool"] == p) for p in POOL_LABEL}
    minutes = sum((t["duration_ms"] or 0) for t in ordered) / 60000
    if kind == "dig":
        summary = (f"{len(ordered)} tracks from your library you've never played, the closest to what you've played lately. "
                   "Ordered so key and tempo flow. Made by jimbo-dj.")
    else:
        when = {"daily": "today", "weekly": "this week"}.get(kind, f"the {band}" if band != "night" else "late night")
        summary = (f"{len(ordered)} tracks for {when}: {counts['favourite']} favourites, "
                   f"{counts['overlooked']} you rarely play that sound like them, {counts['new']} recently added, "
                   f"{counts['rediscover']} old loves you haven't played in a year. Ordered so key and tempo flow. Made by jimbo-dj.")
    return {"kind": kind, "period": per, "title": cfg["title"], "tracks": ordered, "counts": counts,
            "minutes": round(minutes), "summary": summary, "library_analysed": len(index)}


def save(con: sqlite3.Connection, mix: dict) -> int:
    ensure_schema(con)
    with con:
        cur = con.execute(
            "INSERT INTO mixes (kind, period, created_at, title, tracks, summary) VALUES (?,?,?,?,?,?)",
            (mix["kind"], mix["period"], int(time.time()), mix["title"],
             json.dumps([[t["rating_key"], t["pool"]] for t in mix["tracks"]]), mix["summary"]))
        # keep the last 30 of each kind
        con.execute("DELETE FROM mixes WHERE kind=? AND id NOT IN (SELECT id FROM mixes WHERE kind=? ORDER BY id DESC LIMIT 30)",
                    (mix["kind"], mix["kind"]))
    return cur.lastrowid


def mark_pushed(con: sqlite3.Connection, mix_id: int, result: dict) -> None:
    with con:
        con.execute("UPDATE mixes SET pushed_at=?, push_result=? WHERE id=?", (int(time.time()), json.dumps(result), mix_id))


