"""HISTORY's period recap (the Years page's Wrapped-style view), read-only, traqfreq's own.

A year, a month, a week (Monday to Sunday) or a day of listening, set against the period before it: plays, hours,
artists, songs, albums and artists new to you, the top artists, albums and songs with their plays then and now, and
the period split into months, days or hours, each beside the period before. Counted from jimbo-dj's plays
(``counted = 1``) under one name per artist, song and album (``Names``) with the vendored ``_minutes``, read with
``periods.plays``, as Wrapped and Top are; nothing counts twice. An artist is the track's artist tag
(``track_artist``) where the library has one, not the album artist a Plex play carries, and "Various Artists" is never
one: a compilation's plays count for the artists on it (its album still goes under its album artist).

Not part of the P1 gate: Wrapped (``periods.wrapped``) stays jimbo-dj's number for number. This view adds the week,
the comparison and the cards. While a period is still running, the one before is cut at the same point ("so far"), so
the two are compared like for like.

Every number carries the span (UTC epoch seconds, ``start`` inclusive, ``end`` exclusive) its rows are in; an entry
also its key (the artist's ``norm_artist``, the rows' ``artist_tag``, the song's match_key, the album's ``artist|album``), the rows filter.
"""
from __future__ import annotations

import datetime as dt
from collections import Counter

from . import periods
from .vendor import jimbodj_history as jd
from .vendor.jimbodj_history import Names, norm_artist, norm_title

KINDS = ("year", "month", "week", "day")
TOP = 20
RECAP_VERSION = 4
# Not an artist: a compilation's album artist. Never a top artist, nor counted among the artists.
VARIOUS = {norm_artist(n) for n in ("Various Artists", "Various", "VA", "Varios Artistas", "Verschiedene Interpreten")}


def track_artists(conn) -> dict[int, str]:
    """Each library track's artist tag (``track_artist``) where it has one: a play's artist is that, not the album
    artist a Plex play carries (a compilation's tracks are then their own artists', not "Various Artists")."""
    return {rk: a for rk, a in conn.execute(
        "SELECT rating_key, track_artist FROM tracks WHERE track_artist IS NOT NULL AND TRIM(track_artist) != ''")}


def first_seen(conn, nm: Names) -> dict[str, float]:
    """When each artist was first played, by the artist tag where the library has one (``periods.first_seen`` goes
    by the play's artist, as jimbo-dj's Wrapped does). Kept with ``nm``."""
    cached = getattr(nm, "_traqfreq_recap_seen", None)
    if cached is not None:
        return cached
    out: dict[str, float] = {}
    for a, t in conn.execute(
            "SELECT COALESCE(NULLIF(TRIM(t.track_artist), ''), l.artist), MIN(l.started_at) FROM listens l "
            "LEFT JOIN listen_matches m ON m.match_key = l.match_key "
            "LEFT JOIN tracks t ON t.rating_key = COALESCE(l.rating_key, m.rating_key) WHERE l.counted = 1 GROUP BY 1"):
        k = nm.artist(a)
        out[k] = min(out.get(k, t), t)
    nm._traqfreq_recap_seen = out
    return out


def bounds(kind: str, at: dt.date) -> tuple[dt.date, dt.date]:
    """The period of ``kind`` that ``at`` falls in, as [first day, the day after the last)."""
    if kind == "year":
        return dt.date(at.year, 1, 1), dt.date(at.year + 1, 1, 1)
    if kind == "month":
        nxt = dt.date(at.year + (at.month == 12), at.month % 12 + 1, 1)
        return dt.date(at.year, at.month, 1), nxt
    if kind == "week":
        first = at - dt.timedelta(days=at.weekday())
        return first, first + dt.timedelta(days=7)
    if kind == "day":
        return at, at + dt.timedelta(days=1)
    raise ValueError(f"kind is one of {', '.join(KINDS)}")


def shift(kind: str, at: dt.date, n: int) -> dt.date:
    """The first day of the period ``n`` periods away from the one ``at`` is in."""
    first, after = bounds(kind, at)
    if kind == "year":
        return dt.date(first.year + n, 1, 1)
    if kind == "month":
        m = first.year * 12 + first.month - 1 + n
        return dt.date(m // 12, m % 12 + 1, 1)
    return first + (after - first) * n


def _ts(d: dt.date, tz) -> int:
    return int(dt.datetime(d.year, d.month, d.day, tzinfo=tz).timestamp())


def _label(kind: str, first: dt.date) -> str:
    if kind == "year":
        return str(first.year)
    if kind == "month":
        return first.strftime("%Y-%m")
    if kind == "week":
        return f"{first.isocalendar().year}-W{first.isocalendar().week:02d}"
    return first.isoformat()


def _buckets(kind: str, first: dt.date) -> list[tuple[str, str]]:
    """(id, label) of the parts a period is split into: months of a year, days of a month or week, hours of a day."""
    if kind == "year":
        return [(f"{m:02d}", dt.date(2000, m, 1).strftime("%b")) for m in range(1, 13)]
    if kind == "month":
        return [(f"{d:02d}", str(d)) for d in range(1, 32)]  # cut to the longer of the two months below
    if kind == "week":
        return [(str(i), (first + dt.timedelta(days=i)).strftime("%a")) for i in range(7)]
    return [(f"{h:02d}", f"{h:02d}") for h in range(24)]


def _bucket(kind: str, when: dt.datetime, first: dt.date) -> str:
    if kind == "year":
        return f"{when.month:02d}"
    if kind == "month":
        return f"{when.day:02d}"
    if kind == "week":
        return str((when.date() - first).days)
    return f"{when.hour:02d}"


def _tally(rows: list[dict], tz, kind: str, first: dt.date, seen: dict[str, float], a: int, nm: Names,
           tags: dict[int, str]) -> dict:
    artists, songs, albums = {}, {}, {}
    minutes = 0.0
    parts: Counter = Counter()
    sources: Counter = Counter()
    days = set()

    def add(group: dict, key: str, make, mins: float, album_key, rating_key, artist_key):
        g = group.get(key)
        if g is None:
            g = group[key] = {**make(), "key": key, "plays": 0, "minutes": 0.0, "_art": Counter(),
                              "rating_key": None, "artist_key": None}
        g["plays"] += 1
        g["minutes"] += mins
        if album_key:
            g["_art"][album_key] += 1
        g["rating_key"] = g["rating_key"] or rating_key
        g["artist_key"] = g["artist_key"] or artist_key

    for r in rows:
        when = dt.datetime.fromtimestamp(r["started_at"], tz)
        mins = jd._minutes(r)
        minutes += mins
        parts[_bucket(kind, when, first)] += 1
        sources[r["source"]] += 1
        days.add(when.date())
        ak, rk = r["album_key"], r["rk"]
        tag = tags.get(rk)  # the artist tag; the album artist (r["artist"]) only names the album
        who = nm.artist(tag) if tag else r["artist"]
        artk = None if tag and nm.artist(tag) != r["artist"] else r["artist_key"]  # Plex's key is the album artist's
        na = norm_artist(who)
        if na not in VARIOUS:
            add(artists, na, lambda: {"name": who, "sub": None}, mins, ak, None, artk)
        add(songs, r["match_key"], lambda: {"name": r["title"], "sub": who}, mins, ak, rk, artk)
        if r["album"]:  # Top's album key: the album artist's
            add(albums, f"{norm_artist(r['artist'])}|{norm_title(r['album'])}",
                lambda: {"name": r["album"], "sub": r["artist"]}, mins, ak, None, r["artist_key"])
    new = sorted({a_["name"] for k, a_ in artists.items() if seen.get(a_["name"], 0) >= a})
    return {"plays": len(rows), "minutes": round(minutes), "hours": round(minutes / 60, 1), "artists": len(artists),
            "songs": len(songs), "albums": len(albums), "new_artists": len(new), "new_artist_names": new[:12],
            "days_played": len(days), "parts": parts, "sources": sources,
            "groups": {"artists": artists, "songs": songs, "albums": albums}}


def _top(group: dict, before: dict, n: int = TOP) -> list[dict]:
    items = sorted(group.values(), key=lambda x: (-x["plays"], -x["minutes"], str(x["name"] or "").lower()))[:n]
    ranked_before = {k: i + 1 for i, k in enumerate(
        sorted(before, key=lambda k: (-before[k]["plays"], -before[k]["minutes"], str(before[k]["name"] or "").lower())))}
    out = []
    for i, it in enumerate(items, 1):
        prev = before.get(it["key"])
        out.append({"rank": i, "key": it["key"], "name": it["name"], "sub": it["sub"], "plays": it["plays"],
                    "minutes": round(it["minutes"]), "album_key": it["_art"].most_common(1)[0][0] if it["_art"] else None,
                    "rating_key": it["rating_key"], "artist_key": it["artist_key"],
                    "before": {"plays": prev["plays"], "rank": ranked_before[it["key"]]} if prev else None})
    return out


def summary(conn, tz, nm: Names, kind: str, at: dt.date, today: dt.date) -> dict:
    """The recap of the ``kind`` period ``at`` is in, against the one before (cut at the same point while running)."""
    first, after = bounds(kind, at)
    if first > today:
        raise ValueError("that period hasn't started yet")
    pfirst = shift(kind, at, -1)
    pafter = first
    a, b = _ts(first, tz), _ts(after, tz)
    pa, pb = _ts(pfirst, tz), _ts(pafter, tz)
    running = first <= today < after
    if running:  # like for like: the period before, up to the same point
        now = int(dt.datetime.now(tz).timestamp())
        if kind in ("year", "month"):
            gone = dt.datetime.now(tz) - dt.datetime(first.year, first.month, first.day, tzinfo=tz)
            same = dt.datetime(pfirst.year, pfirst.month, pfirst.day, tzinfo=tz) + gone
            pb = min(int(same.timestamp()), pb)
        else:
            pb = min(pa + (now - a), pb)
        b = min(b, now + 1)
    seen, tags = first_seen(conn, nm), track_artists(conn)
    cur = _tally(periods.plays(conn, nm, a, b), tz, kind, first, seen, a, nm, tags)
    prev = _tally(periods.plays(conn, nm, pa, pb), tz, kind, pfirst, seen, pa, nm, tags)
    numbers = {k: {"now": cur[k], "before": prev[k]}
               for k in ("plays", "hours", "minutes", "artists", "songs", "albums", "new_artists", "days_played")}
    parts = [{"id": i, "label": lab, "plays": cur["parts"].get(i, 0), "before": prev["parts"].get(i, 0)}
             for i, lab in _buckets(kind, first)]
    if kind == "month":
        n = (after - first).days
        parts = parts[:max(n, (pafter - pfirst).days)]
    if running:  # no parts still to come: the chart stops at now
        now_part = _bucket(kind, dt.datetime.now(tz), first)
        parts = parts[:next(i for i, p in enumerate(parts) if p["id"] == now_part) + 1]
    peak = max(parts, key=lambda p: p["plays"]) if cur["plays"] else None
    span = {"start": a, "end": b}
    return {
        "kind": kind, "period": _label(kind, first), "first": first.isoformat(),
        "last": (after - dt.timedelta(days=1)).isoformat(), "running": running, "timezone": str(tz), **span,
        "before": {"period": _label(kind, pfirst), "first": pfirst.isoformat(),
                   "last": (pafter - dt.timedelta(days=1)).isoformat(), "start": pa, "end": pb, "so_far": running},
        "prev_at": pfirst.isoformat(), "next_at": after.isoformat() if after <= today else None,
        "numbers": numbers, "new_artist_names": cur["new_artist_names"],
        "sources": [{"source": s, "plays": n} for s, n in cur["sources"].most_common()],
        "parts": parts, "peak": peak,
        "top": {k: _top(cur["groups"][k], prev["groups"][k]) for k in ("artists", "albums", "songs")},
    }
