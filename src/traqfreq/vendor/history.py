"""The functions of jimbo-dj's history.py the branch builder needs, under jimbo-dj's module name: ``_range`` and
``listened_keys`` (the ``listened`` condition), copied unchanged at 1d8a7cb; ``match_key``, ``norm_artist`` and
``plays_of`` (Never in mixes and most played first, T25), the copies already in vendor/jimbodj_history.py and
vendor/jimbodj_library.py; and ``track_stats``, a stand-in (below). ``listen_tz`` is T8's stand-in
(vendor/jimbodj_history.py: the zone set by ``in_zone``); ``ensure_schema`` is a stand-in that does nothing,
because the legacy database is read-only and jimbo-dj made the tables. T39 copies ``DAY``, ``last_of``, ``band_share`` and
``lost_love`` unchanged for the mixes (vendor/mixes.py ``build``) and Keep fresh (vendor/refresh.py). T45 (DISCOVER) copies
``_summaries``, ``_cached`` and ``names`` unchanged for the vendored releases.py and journey.py, and takes ``SOURCES``,
``Names``, ``_fold`` and ``norm_title`` from the copies in vendor/jimbodj_history.py (story.py, releases.py)."""
from __future__ import annotations

import datetime as dt
import math
import re
import sqlite3

import contextlib
import contextvars
from collections.abc import Callable

from .jimbodj_history import listen_tz  # noqa: F401 - stand-in (T8)
from .jimbodj_history import match_key, norm_artist  # noqa: F401 - copies (T5), bans.Bans calls them
from .jimbodj_library import plays_of  # noqa: F401 - copy (T9), browse._with_plays calls it
from .jimbodj_history import SOURCES, Names, _fold, norm_title  # noqa: F401 - copies (T5); T45: releases, journey, story

VENDORED_FROM = ("jimbo-dj 1d8a7cb src/jimbodj/history.py (_range, listened_keys; T39: DAY, last_of, band_share, lost_love; "
                 "T45: _summaries, _cached, names)")


# --- src/jimbodj/history.py -------------------------------------------------------------------------------
def _range(con: sqlite3.Connection, year: int, month: int | None, day: int | None = None) -> tuple[float, float]:
    tz = listen_tz(con)
    if month and day:
        a = dt.datetime(year, month, day, tzinfo=tz)
        b = dt.datetime.combine(a.date() + dt.timedelta(days=1), dt.time(), tzinfo=tz)
        return a.timestamp(), b.timestamp()
    a = dt.datetime(year, month or 1, 1, tzinfo=tz)
    b = dt.datetime(year + (month or 12) // 12, (month or 12) % 12 + 1, 1, tzinfo=tz)
    return a.timestamp(), b.timestamp()


def listened_keys(con: sqlite3.Connection, period: str) -> set[int]:
    """Library tracks played in a year ("2018"), a month ("2018-06") or a day ("2018-06-21") — Explore's `listened` filter."""
    ensure_schema(con)
    m = re.fullmatch(r"(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", period.strip())
    if not m:
        raise ValueError("listened is a year (2018), a month (2018-06) or a day (2018-06-21)")
    a, b = _range(con, int(m[1]), int(m[2]) if m[2] else None, int(m[3]) if m[3] else None)
    return {r[0] for r in con.execute(
        "SELECT DISTINCT COALESCE(l.rating_key, m.rating_key) FROM listens l LEFT JOIN listen_matches m ON m.match_key=l.match_key "
        "WHERE l.counted=1 AND l.started_at >= ? AND l.started_at < ? AND COALESCE(l.rating_key, m.rating_key) IS NOT NULL",
        (int(a), int(b)))}


# --- traqfreq's stand-ins, not vendored -------------------------------------------------------------------
def ensure_schema(con) -> None:  # noqa: ARG001 - jimbo-dj creates its tables; traqfreq only reads
    return None


# T25: browse._with_plays calls history.track_stats(con), jimbo-dj's _track_stats behind its background cache.
# traqfreq builds it once per data version (library.track_plays, in the right zone) and hands it in with ``using``.
_HIST: contextvars.ContextVar = contextvars.ContextVar("track_stats")


def track_stats(con) -> dict:  # noqa: ARG001 - built by library.track_plays, handed in with using()
    return _HIST.get()


@contextlib.contextmanager
def using(hist: dict):
    token = _HIST.set(hist)
    try:
        yield
    finally:
        _HIST.reset(token)


# --- src/jimbodj/history.py (T39: the mixes' and Keep fresh's play helpers) ----------------------------------
DAY = 86400


def last_of(m: dict, hist: dict[int, dict]) -> float | None:
    h = hist.get(m["rating_key"])
    return max(filter(None, [m.get("last_viewed_at"), h["last"] if h else None]), default=None)


def band_share(h: dict | None, band: str, prior: float = 2.0) -> float:
    """How much of a track's listening happens in a band, smoothed toward a quarter for little-played tracks."""
    if not h:
        return 0.25
    total = sum(h["bands"].values())
    return (h["bands"].get(band, 0) + prior * 0.25) / (total + prior)


def lost_love(m: dict, hist: dict[int, dict], now: float) -> float:
    """Rediscover score: loved once (many plays), not played for a year or more."""
    h = hist.get(m["rating_key"])
    plays = plays_of(m, hist)
    last = last_of(m, hist)
    if plays < 5 or not last or now - last < 365 * DAY:
        return 0.0
    years = (now - last) / (365 * DAY)
    return math.log1p(plays) * min(1.0, 0.6 + 0.2 * years) * (1.0 if h else 0.8)


# --- T45: names and the in-memory summaries, for releases.py and journey.py (copied unchanged) ----------------
def names(con: sqlite3.Connection) -> Names:
    """Names, kept until the next import, rematch or library sync."""
    from .db import get_meta
    return _cached(con, ("names", get_meta(con, "last_sync")), lambda: Names(con))


_summaries: dict = {}


def _cached(con: sqlite3.Connection, key: tuple, make: Callable[[], dict]) -> dict:
    """Overview and Wrapped, kept until the next import or rematch (and the day, for on this day)."""
    from .db import get_meta
    k = (get_meta(con, "history_version"), dt.date.today().isoformat(), *key)
    if k not in _summaries:
        if len(_summaries) > 64:
            _summaries.clear()
        _summaries[k] = make()
    return _summaries[k]
