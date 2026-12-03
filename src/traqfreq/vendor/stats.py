"""A stand-in for jimbo-dj's ``stats.this_day``, not vendored: only the ``_lib`` part that ``make.candidates`` reads for an
``on`` spec (T39: the schedule's On this day), i.e. each library track played on this day across the years, with how
many years and how many plays. Worked out exactly as jimbo-dj's ``_this_day`` does it (every year from the first counted
play to this one, ``history._range`` for the day in the listening zone, 29 February skipped in other years; a play's
track is ``COALESCE(listens.rating_key, listen_matches.rating_key)``). The page's other numbers (years, top songs,
firsts) are HISTORY's (traqfreq.periods). Read-only."""
from __future__ import annotations

import datetime as dt
import sqlite3
from collections import Counter, defaultdict

from . import history


def this_day(con: sqlite3.Connection, month: int, day: int) -> dict:
    tz = history.listen_tz(con)
    today = dt.datetime.now(tz).date()
    first = con.execute("SELECT MIN(started_at) FROM listens WHERE counted=1").fetchone()[0]
    out: dict = {"month": month, "day": day, "_lib": {}}
    if not first:
        return out
    lib: Counter = Counter()
    lib_years: dict[int, set] = defaultdict(set)
    for y in range(dt.datetime.fromtimestamp(first, tz).year, today.year + 1):
        try:
            a, b = history._range(con, y, month, day)
        except ValueError:  # 29 February in a year without one
            continue
        for (rk,) in con.execute(
                "SELECT COALESCE(l.rating_key, m.rating_key) FROM listens l LEFT JOIN listen_matches m "
                "ON m.match_key = l.match_key WHERE l.counted=1 AND l.started_at >= ? AND l.started_at < ?",
                (int(a), int(b))):
            if rk:
                lib[rk] += 1
                lib_years[rk].add(y)
    out["_lib"] = {k: (len(lib_years[k]), c) for k, c in lib.items()}
    return out
