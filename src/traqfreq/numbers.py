"""PX: every number opens its own page (docs/specs/px-every-number.md). TX1: the registry and HISTORY's metrics.

A **metric** is an aggregate over rows that a page shows as a number. Each one is an entry in ``REGISTRY`` with its
row kind, the filters it takes (the same names its rows endpoint takes), the rows function the rows page already
calls, the value function the page's answer already calls, and its rule. ``answer`` builds a number's page: the value,
the rule, the first rows and their total, the rows over time, what's in them (facets), and where it's shown.

Nothing is computed a second way. The value comes from the page's own answer where the page shows it (the cached
HISTORY summary); for any other params it is the total of its rows (``value_from: "rows"``). The rows, the periods and
the facets all use ``history.where``, the one place HISTORY's filters become SQL, so a number page counts exactly the
rows its rows page lists. ``adds_up`` says whether the value equals its rows' total (gate check 2).

Read-only: nothing here writes anywhere.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urlencode

from . import history, legacy
from .sources import SOURCES
from .vendor.jimbodj_history import Names, norm_artist, norm_title

FIRST = 20  # rows shown on a number page; "All N rows" opens the rows page
FACET_TOP = 10

# Each param: its type and what it means. The names are the rows endpoint's (``/api/history/listens``), except
# ``import``, which the endpoint takes as ``import`` too (``import_id`` in Python).
PARAM_TYPES: dict[str, type] = {
    "source": str, "year": int, "period": str, "artist": str, "artist_tag": str, "album": str, "song": str,
    "matched": bool, "hour": int, "weekday": int, "import": int, "of": str, "gap": str, "start": int, "end": int,
}

LISTEN_FACETS = ("artist", "album", "song", "source")  # year: the periods part

VENDORED = "jimbo-dj's rule, vendored at 1d8a7cb (history.py dedupe)"


class UnknownNumber(LookupError):
    """No metric with this id."""


@dataclass(frozen=True)
class Metric:
    id: str
    module: str  # the module's letter: its line colour and SectionMark
    label: str  # a string key in strings.json (px.metric.*)
    kind: str  # the row kind: listen, track, album, …
    unit: str  # the unit of its value (unit.<unit>.one|other)
    status: str  # HISTORY: the listens' status (play, too_short, repeat, duplicate, covered, any)
    params: tuple[str, ...]
    rule_key: str  # the key in the module answer's ``rules`` that states it
    source: str  # where the rule comes from, in words
    shown_on: tuple[str, ...] = ()
    rowless: bool = False
    why: str | None = None
    elsewhere: tuple = field(default=())


_PLAY_PARAMS = ("source", "year", "period", "artist", "artist_tag", "album", "song", "matched", "hour", "weekday",
                "import", "start", "end")  # start/end: a span in UTC epoch seconds (Years' recap, Counted once's checks)
_LISTEN_PARAMS = _PLAY_PARAMS  # every listen metric takes the rows endpoint's filters
_NOT_PLAY_PARAMS = (*_PLAY_PARAMS, "of", "gap")  # a repeat or duplicate also: the source it's of, its gap

REGISTRY: dict[str, Metric] = {m.id: m for m in (
    Metric("history.plays", "H", "px.metric.history.plays", "listen", "play", "play", _PLAY_PARAMS, "play", VENDORED,
           ("/history", "/history/years", "/history/wrapped", "/history/top", "/history/counted", "/history/compare")),
    Metric("history.listens", "H", "px.metric.history.listens", "listen", "listen", "any",
           _LISTEN_PARAMS, "listens", "traqfreq's count (T7): every listen jimbo-dj imported",
           ("/history", "/history/imports")),
    Metric("history.too_short", "H", "px.metric.history.too_short", "listen", "listen", "too_short",
           _LISTEN_PARAMS, "too_short", VENDORED, ("/history",)),
    Metric("history.repeats", "H", "px.metric.history.repeats", "listen", "listen", "repeat", _NOT_PLAY_PARAMS,
           "repeat", VENDORED, ("/history", "/history/counted")),
    Metric("history.duplicates", "H", "px.metric.history.duplicates", "listen", "listen", "duplicate",
           _NOT_PLAY_PARAMS, "duplicate", VENDORED, ("/history", "/history/counted")),
    Metric("history.covered", "H", "px.metric.history.covered", "listen", "listen", "covered", _LISTEN_PARAMS,
           "covered", "traqfreq's rule (C1c): Last.fm only fills gaps from 2025-08-01", ("/history",)),
)}


def listing() -> dict:
    """``GET /api/numbers``: every metric in the registry."""
    return {"numbers": [{
        "id": m.id, "module": m.module, "label": m.label, "kind": m.kind, "unit": m.unit,
        "params": [{"name": p, "type": PARAM_TYPES[p].__name__, "required": False} for p in m.params],
        "source": m.source, "shown_on": list(m.shown_on), "rowless": m.rowless,
    } for m in REGISTRY.values()]}


def metric(metric_id: str) -> Metric:
    m = REGISTRY.get(metric_id)
    if m is None:
        raise UnknownNumber(f"no number {metric_id!r}")
    return m


def parse_params(m: Metric, raw: dict[str, str]) -> dict:
    """The query string's params, typed; a param the metric doesn't take or a bad value is a ValueError (the page:
    Not found with the reason)."""
    out: dict = {}
    for k, v in raw.items():
        if k == "name":
            continue  # the artist's, album's or song's one name, for the page's heading only (as on the rows page)
        if k not in m.params:
            raise ValueError(f"{m.id} takes no {k!r} (it takes {', '.join(m.params) or 'nothing'})")
        if v == "":
            continue
        typ = PARAM_TYPES[k]
        if typ is int:
            try:
                out[k] = int(v)
            except ValueError:
                raise ValueError(f"{k} is a whole number")
        elif typ is bool:
            if v not in ("true", "false"):
                raise ValueError(f"{k} is true or false")
            out[k] = v == "true"
        else:
            out[k] = v
    if "year" in out and "period" in out:
        raise ValueError("year and period: give one")
    return out


def _qs(params: dict) -> str:
    return urlencode({k: ("true" if v is True else "false" if v is False else v) for k, v in params.items()})


def href(m: Metric, params: dict) -> str:
    """The number page: /<module>/n/<name>?<params> (``numHref`` in web/src/app/numbers.ts builds the same)."""
    module = {"H": "history", "L": "library", "T": "tags", "S": "setup"}[m.module]
    q = _qs(params)
    return f"/{module}/n/{m.id.split('.', 1)[1]}" + (f"?{q}" if q else "")


def _filters(m: Metric, params: dict) -> dict:
    """The params as ``history.where``'s keyword arguments."""
    kw = {k: v for k, v in params.items() if k != "import"}
    if "import" in params:
        kw["import_id"] = params["import"]
    return {"status": m.status, **kw}


def _rows_url(m: Metric, params: dict) -> tuple[str, str]:
    q = _qs({"status": m.status, **params})
    return f"/api/history/listens?{q}", f"/history/listens?{q}"


def _page_value(m: Metric, params: dict, overview: dict, days: dict) -> int | None:
    """The number as the page shows it, from the HISTORY summary the overview, heatmap and years list already use;
    None when no page of HISTORY shows these params from it (then the value is its rows' total)."""
    status = m.status
    key = {"any": "listens", "play": "play"}.get(status, status)
    if not params:
        if status == "any":
            return overview["listens"]
        return overview["plays"] if status == "play" else overview["not_plays"][status]
    if set(params) == {"source"}:
        row = next((s for s in overview["sources"] if s["source"] == params["source"]), None)
        return row[key] if row else 0
    if status != "play":
        return None
    if set(params) == {"year"}:
        row = next((y for y in overview["years"] if y["year"] == params["year"]), None)
        return row["plays"] if row else 0
    if set(params) == {"matched"}:
        return overview["matched"]["plays"] if params["matched"] else overview["plays"] - overview["matched"]["plays"]
    if set(params) == {"period"}:
        p = params["period"]
        if len(p) == 4:
            row = next((y for y in overview["years"] if str(y["year"]) == p), None)
            return row["plays"] if row else 0
        return sum(n for d, n in days.items() if d.startswith(p))
    if set(params) == {"artist"}:
        row = next((a for a in overview["top_artists"] if a["key"] == params["artist"]), None)
        return row["plays"] if row else None
    return None


def _grain(params: dict) -> tuple[int, str] | None:
    """How the rows are split over time: by year (slice 4 of the local day), month inside a year, day inside a month.
    None inside a day."""
    p = params.get("period") or (str(params["year"]) if "year" in params else None)
    if p is None:
        return 4, "year"
    if len(p) == 4:
        return 7, "month"
    if len(p) == 7:
        return 10, "day"
    return None


def _periods(conn, m: Metric, params: dict, frm: str, w: str, args: list, tz, name: str | None) -> list[dict] | None:
    grain = _grain(params)
    if grain is None:
        return None
    n, _ = grain
    history._local_functions(conn, tz)
    base = {k: v for k, v in params.items() if k not in ("year", "period")}
    if name:
        base["name"] = name
    out = []
    for p, count in conn.execute(
            f"SELECT substr(local_day(l.started_at), 1, {n}) p, COUNT(*) {frm} WHERE {w} GROUP BY p ORDER BY p", args):
        out.append({"period": p, "value": count, "href": href(m, {**base, "period": p})})
    return out


def _facets(conn, m: Metric, params: dict, frm: str, w: str, args: list, tables: set[str]) -> dict:
    """The top 10 of each facet of the listen row kind not already fixed by the params, each opening the same metric
    narrowed to it. Keys are the rows endpoint's: an artist's norm_artist, an album's Top key, a song's match_key."""
    want = [f for f in LISTEN_FACETS if f not in params and f in m.params]
    if not want:
        return {}
    has_tracks = "listen_matches" in tables and "tracks" in tables
    if has_tracks and " tracks t " not in frm:
        frm = f"{frm} LEFT JOIN tracks t ON t.rating_key = {history.TRACK}"
    album_col = "COALESCE(NULLIF(l.album, ''), t.album)" if has_tracks else "l.album"
    name_of = Names(conn).artist if "tracks" in tables else (lambda a: a)
    counts: dict[str, Counter] = {f: Counter() for f in want}
    names: dict[str, dict] = {f: {} for f in want}
    for source, artist, title, album, song in conn.execute(
            f"SELECT l.source, l.artist, l.title, {album_col}, l.match_key {frm} WHERE {w}", args):
        if "artist" in counts and artist:
            k = norm_artist(artist)
            counts["artist"][k] += 1
            names["artist"].setdefault(k, name_of(artist))
        if "album" in counts and album and artist:
            k = f"{norm_artist(artist)}|{norm_title(album)}"
            counts["album"][k] += 1
            names["album"].setdefault(k, f"{album} · {name_of(artist)}")
        if "song" in counts and song:
            counts["song"][song] += 1
            names["song"].setdefault(song, f"{title or song} · {name_of(artist) if artist else ''}".rstrip(" ·"))
        if "source" in counts:
            counts["source"][source] += 1
            names["source"].setdefault(source, SOURCES.get(source, source))
    out = {}
    for f in want:
        top = sorted(counts[f].items(), key=lambda kv: (-kv[1], names[f][kv[0]].lower()))[:FACET_TOP]
        out[f] = [{"key": k, "name": names[f][k], "value": n,
                   "href": href(m, {**params, f: k, **({"name": names[f][k]} if f != "source" else {})})} for k, n in top]
    return out


def answer(conn: sqlite3.Connection, metric_id: str, raw: dict[str, str], default_tz: str | None,
           summary_of: Callable[[], dict]) -> dict:
    """``GET /api/numbers/{id}``: a number's page. ``summary_of`` gives the cached HISTORY summary (the value as the
    page shows it)."""
    m = metric(metric_id)
    params = parse_params(m, raw)
    name = raw.get("name") or None
    kw = _filters(m, params)
    frm, w, args, tz, _ = history.where(conn, default_tz=default_tz, **kw)
    rows = history.listens(conn, limit=FIRST, default_tz=default_tz, **kw)
    summary = summary_of()
    overview, days = summary["overview"], summary["days"]
    page_value = _page_value(m, params, overview, days)
    value = rows["total"] if page_value is None else page_value
    api, rows_href = _rows_url(m, params)
    tables = legacy.table_names(conn)
    rules = overview["rules"]
    # The parts that make this number: its own status's rule, and the rule of each filter that has one.
    part = {m.rule_key: rules.get(m.rule_key)}
    if "matched" in params:
        part["matched"] = rules.get("matched")
    if "artist" in params:
        part["top_artists"] = rules.get("top_artists")
    return {
        "id": m.id, "module": m.module, "label": m.label, "kind": m.kind, "unit": m.unit, "params": params, "name": name,
        "value": value, "value_from": "rows" if page_value is None else "page",
        "adds_up": value == rows["total"],
        "rule": rules.get(m.rule_key, rows["rule"]), "query": rows["rule"], "query_params": rows["params"],
        "rules": {k: v for k, v in part.items() if v}, "source": m.source, "timezone": rows["timezone"],
        "rows": {"kind": m.kind, "api": api, "href": rows_href, "total": rows["total"], "first": rows["rows"]},
        "why": None,
        "periods": _periods(conn, m, params, frm, w, args, tz, name),
        "facets": _facets(conn, m, params, frm, w, args, tables),
        "elsewhere": [],
        "shown_on": list(m.shown_on),
    }
