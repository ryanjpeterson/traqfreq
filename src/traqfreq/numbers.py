"""PX: every number opens its own page (docs/specs/px-every-number.md). TX1: the registry and HISTORY's metrics;
TX2: LIBRARY's (row kinds track, album, artist, and an album's, artist's or track's listens).

A **metric** is an aggregate over rows that a page shows as a number. Each one is an entry in ``REGISTRY`` with its
row kind, the filters it takes (the same names its rows endpoint takes), the rows function the rows page already
calls, the value function the page's answer already calls, and its rule. ``answer`` builds a number's page: the value,
the rule, the first rows and their total, the rows over time, what's in them (facets), and where it's shown.

Nothing is computed a second way. The value comes from the page's own answer where the page shows it (the cached
HISTORY summary); for any other params it is the total of its rows (``value_from: "rows"``). The rows, the periods and
the facets all use ``history.where``, the one place HISTORY's filters become SQL, so a number page counts exactly the
rows its rows page lists. ``adds_up`` says whether the value equals its rows' total (gate check 2).

LIBRARY's numbers (TX2) count the same way through ``library.track_where`` (the tracks' filters), ``entities.list_base``
(the album list's) and ``entities.plays_rows`` (a page's listens). A LIBRARY number is a count of its rows or a sum
over them (``Metric.sum``: plays_of, Plex's view_count, hours, GB, one source's listens); its value comes from
``library.stats`` or the album, artist or track page where that page shows it.

Read-only: nothing here writes anywhere.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import datetime
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urlencode

from . import entities, history, legacy, library
from .sources import SOURCES
from .vendor.jimbodj_history import Names, norm_artist, norm_title

FIRST = 20  # rows shown on a number page; "All N rows" opens the rows page
FACET_TOP = 10

# Each param: its type and what it means. The names are the rows endpoint's (``/api/history/listens``), except
# ``import``, which the endpoint takes as ``import`` too (``import_id`` in Python).
PARAM_TYPES: dict[str, type] = {
    "source": str, "year": int, "period": str, "artist": str, "artist_tag": str, "album": str, "song": str,
    "matched": bool, "hour": int, "weekday": int, "import": int, "of": str, "gap": str, "start": int, "end": int,
    # LIBRARY (TX2): /api/library/tracks, …/albums and …/plays take these
    "codec": str, "container": str, "bitrate": str, "played": bool, "rated": bool, "sonic": bool, "analysis": str,
    "mapped": bool, "multi_part": bool, "removed": bool, "artist_key": int, "album_key": int, "facet": str,
    "value": str, "heard": bool, "track": int, "decade": int, "song": str,
    # PLAYLISTS (TX2): a saved playlist's rows and copies
    "ref": str, "line": str, "path": str, "which": str, "server": str, "missing": bool,
}
# LIBRARY's rows endpoints use some of HISTORY's names for other things: an artist, album or track is its key there.
LIBRARY_TYPES: dict[str, type] = {"artist": int, "album": int, "song": bool}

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
    sum: str | None = None  # LIBRARY: a sum over its rows (plays, plex, hours, size, source), else a count
    sort: str = "artist"  # LIBRARY: the rows page's order for its rows (tracks: artist, plays, plex_plays)
    required: tuple[str, ...] = ()

    def type_of(self, p: str) -> type:
        return LIBRARY_TYPES.get(p, PARAM_TYPES[p]) if self.module == "L" else PARAM_TYPES[p]


_PLAY_PARAMS = ("source", "year", "period", "artist", "artist_tag", "album", "song", "matched", "hour", "weekday",
                "import", "start", "end")  # start/end: a span in UTC epoch seconds (Years' recap, Counted once's checks)
_LISTEN_PARAMS = _PLAY_PARAMS  # every listen metric takes the rows endpoint's filters
_NOT_PLAY_PARAMS = (*_PLAY_PARAMS, "of", "gap")  # a repeat or duplicate also: the source it's of, its gap

# LIBRARY's tracks take every filter of /api/library/tracks (TX2 adds track, decade and artist).
_TRACK_PARAMS = ("codec", "container", "bitrate", "played", "rated", "sonic", "analysis", "mapped", "multi_part",
                 "removed", "artist_key", "album_key", "facet", "value", "heard", "source", "track", "decade", "artist")
LIB = "jimbo-dj's rule (library.stats, vendored unchanged)"
TQ_ALL = "traqfreq's count (T9): every source's plays per library track, by jimbo-dj's plays_of"
LIST = "jimbo-dj's rule (Library → Albums and Artists, browse._grouped, vendored)"
JUNCTION = "jimbo-dj's rule (rules.branch_sets and rules.build, vendored)"
PAGES = "jimbo-dj's rule (its album, artist and song pages, vendored)"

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
    # --- LIBRARY (TX2) ---
    Metric("library.tracks", "L", "px.metric.library.tracks", "track", "track", "", _TRACK_PARAMS, "tracks", LIB,
           ("/library", "/library/albums", "/library/artists")),
    Metric("library.plays", "L", "px.metric.library.plays", "track", "play", "", _TRACK_PARAMS, "all.plays", TQ_ALL,
           ("/library", "/library/albums", "/library/artists"), sum="plays", sort="plays"),
    Metric("library.plex_plays", "L", "px.metric.library.plex_plays", "track", "play", "", _TRACK_PARAMS,
           "total_plays", LIB, ("/library",), sum="plex", sort="plex_plays"),
    Metric("library.hours", "L", "px.metric.library.hours", "track", "hour", "", _TRACK_PARAMS, "hours", LIB,
           ("/library",), sum="hours"),
    Metric("library.size_gb", "L", "px.metric.library.size_gb", "track", "gb", "", _TRACK_PARAMS, "size_gb", LIB,
           ("/library",), sum="size"),
    Metric("library.source_plays", "L", "px.metric.library.source_plays", "track", "play", "", _TRACK_PARAMS,
           "all.by_source", TQ_ALL, ("/library",), sum="source", sort="plays", required=("source",)),
    Metric("library.albums", "L", "px.metric.library.albums", "album", "album", "", ("artist_key", "decade"),
           "list.albums", LIST, ("/library", "/library/albums")),
    Metric("library.artists", "L", "px.metric.library.artists", "artist", "artist", "", (), "list.artists", LIST,
           ("/library", "/library/artists")),
    Metric("library.listens", "L", "px.metric.library.listens", "listen", "play", "",
           ("track", "album", "artist", "song", "source", "year"), "history", PAGES,
           ("/library/albums", "/library/artists")),  # on each album's, artist's and track's page
    # --- PLAYLISTS (TX2): a saved playlist's numbers ---
    Metric("library.playlist_tracks", "L", "px.metric.library.playlist_tracks", "track", "track", "",
           ("ref", "line", "path", "which"), "count", JUNCTION, ("/library/playlists",), required=("ref",)),
    Metric("library.playlist_copies", "L", "px.metric.library.playlist_copies", "track", "track", "",
           ("ref", "server", "missing"), "copies", "traqfreq's count (T25): P3's copies of the stored tracks",
           ("/library/playlists",), required=("ref", "server")),
)}


def listing() -> dict:
    """``GET /api/numbers``: every metric in the registry."""
    return {"numbers": [{
        "id": m.id, "module": m.module, "label": m.label, "kind": m.kind, "unit": m.unit,
        "params": [{"name": p, "type": m.type_of(p).__name__, "required": p in m.required} for p in m.params],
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
        typ = m.type_of(k)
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
    missing = [p for p in m.required if p not in out]
    if missing:
        raise ValueError(f"{m.id} needs {', '.join(missing)}")
    if m.id == "library.listens" and sum(p in out for p in ("track", "album", "artist")) != 1:
        raise ValueError("library.listens needs one of track, album or artist")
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


def _history_answer(ctx: "Ctx", m: Metric, params: dict, name: str | None) -> dict:
    """A HISTORY number's page (TX1)."""
    conn, default_tz = ctx.conn, ctx.tz
    kw = _filters(m, params)
    frm, w, args, tz, _ = history.where(conn, default_tz=default_tz, **kw)
    rows = history.listens(conn, limit=FIRST, default_tz=default_tz, **kw)
    summary = ctx.summary()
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
        "elsewhere": _elsewhere(ctx, m, params),
        "shown_on": list(m.shown_on),
    }


# --- The context a number page is answered in --------------------------------------------------------------

@dataclass
class Ctx:
    """One request's connection and the cached answers the pages already use: HISTORY's summary and LIBRARY's
    stats (each built only when a number asks for it)."""
    conn: sqlite3.Connection
    tz: str | None
    summary_of: Callable[[], dict] | None = None
    stats_of: Callable[[], dict] | None = None
    data_dir: object = None
    roots: tuple[str, ...] = ()
    _summary: dict | None = None
    _stats: dict | None = None

    def summary(self) -> dict:
        if self._summary is None:
            self._summary = self.summary_of()
        return self._summary

    def stats(self) -> dict:
        if self._stats is None:
            self._stats = self.stats_of() if self.stats_of else library.stats(self.conn, self.tz)
        return self._stats


def answer(conn: sqlite3.Connection, metric_id: str, raw: dict[str, str], default_tz: str | None,
           summary_of: Callable[[], dict] | None = None, stats_of: Callable[[], dict] | None = None,
           data_dir=None, roots: tuple[str, ...] = ()) -> dict:
    """``GET /api/numbers/{id}``: a number's page. ``summary_of`` gives the cached HISTORY summary and ``stats_of``
    LIBRARY's cached stats (the value as the page shows it)."""
    m = metric(metric_id)
    params = parse_params(m, raw)
    name = raw.get("name") or None
    ctx = Ctx(conn, default_tz, summary_of, stats_of, data_dir=data_dir, roots=roots)
    if m.module == "H":
        return _history_answer(ctx, m, params, name)
    if m.id.startswith("library.playlist_"):
        return _playlist_answer(ctx, m, params, name)
    if m.kind == "track":
        return _track_answer(ctx, m, params, name)
    if m.kind in ("album", "artist"):
        return _list_answer(ctx, m, params, name)
    return _listens_answer(ctx, m, params, name)


def _base(m: Metric, params: dict, name: str | None) -> dict:
    return {"id": m.id, "module": m.module, "label": m.label, "kind": m.kind, "unit": m.unit, "params": params,
            "name": name, "source": m.source, "shown_on": list(m.shown_on), "why": None}


def _named(params: dict, name: str | None) -> dict:
    return {**params, "name": name} if name else params


# --- LIBRARY: tracks, counted or summed (TX2) -----------------------------------------------------------------

def _track_page_value(ctx: Ctx, m: Metric, params: dict) -> int | float | None:
    """The number as LIBRARY's pages show it: from ``library.stats`` (the overview), or the album, artist or track
    page; None when no page shows these params (then the value is its rows' count or sum)."""
    keys = set(params)
    if keys <= {"album_key"} and "album_key" in params and m.id in ("library.tracks", "library.plays"):
        a = entities.album(ctx.conn, params["album_key"], ctx.tz)
        return len(a["tracks"]) if m.id == "library.tracks" else a["plays"]
    if keys == {"artist"} and m.id in ("library.tracks", "library.plays"):
        a = entities.artist(ctx.conn, params["artist"], ctx.tz)
        return a["tracks"] if m.id == "library.tracks" else a["plays"]
    if keys == {"track"} and m.id in ("library.plays", "library.plex_plays"):
        t = entities.track(ctx.conn, params["track"], ctx.tz)
        return t["plays"]["plays"] if m.id == "library.plays" else t["plays"]["plex"]
    if keys & {"album_key", "artist", "track"}:
        return None
    s = ctx.stats()
    pa = s.get("plays_all") or {}
    if m.id == "library.tracks":
        if not params:
            return s["tracks"]
        if len(params) != 1:
            return None
        (k, v), = params.items()
        ph, paths = s["play_history"], s["paths"]
        table = {
            "codec": lambda: s["codecs"].get(v), "container": lambda: s["containers"].get(v),
            "bitrate": lambda: s["bitrate_kbps"].get(v),
            "played": lambda: ph["played_tracks"] if v else None, "rated": lambda: ph["rated_tracks"] if v else None,
            "sonic": lambda: s["sonic_analysis"]["tracks"] if v else None,
            "analysis": lambda: {"ok": s["analyzer"]["tracks"], "error": s["analyzer"]["errors"]}.get(v),
            "mapped": lambda: paths["mapped"] if v else s["tracks"] - paths["mapped"],
            "multi_part": lambda: paths["multi_part_tracks"] if v else None,
            "removed": lambda: paths["removed_since_first_sync"] if v else None,
            "heard": lambda: pa.get("played_tracks") if v else None,
            "source": lambda: (pa.get("tracks_by_source") or {}).get(v, 0),
        }
        return table[k]() if k in table else None
    if m.id == "library.plays":
        if keys <= {"heard"} and params.get("heard", True):
            return pa.get("plays")
        if keys == {"artist_key", "heard"} and params["heard"]:
            return next((a["plays"] for a in pa.get("top_artists", []) if a["artist_key"] == params["artist_key"]), None)
        return None
    if m.id == "library.plex_plays":
        if keys <= {"played"} and params.get("played", True):
            return s["play_history"]["total_plays"]
        if keys == {"artist_key", "played"} and params["played"]:
            return next((a["plays"] for a in s["top_artist_keys"] if a["artist_key"] == params["artist_key"]), None)
        return None
    if m.id in ("library.hours", "library.size_gb"):
        return s["hours" if m.id == "library.hours" else "size_gb"] if not params else None
    if m.id == "library.source_plays":
        return (pa.get("by_source") or {}).get(params["source"], 0) if keys == {"source"} else None
    return None


# Each sum: its SQL over the tracks (per row), and how the total is rounded as the page shows it.
_SUMS = {
    "plays": "plays(t.rating_key, t.view_count)",
    "plex": "COALESCE(t.view_count, 0)",
    "hours": "COALESCE(t.duration_ms, 0)",
    "size": "COALESCE(t.file_size, 0)",
}
_SCALE = {"hours": 3_600_000, "size": 1e9}


def _finish(m: Metric, raw: float) -> int | float:
    if m.sum in _SCALE:
        return round(raw / _SCALE[m.sum], 1)
    return int(raw)


def _track_measures(ctx: Ctx, m: Metric, q: dict, extra: str = "", extra_cols: str = "") -> list:
    """Each row's measure (1 for a count, else its part of the sum), with ``extra_cols`` for the facets."""
    expr = "1" if m.sum in (None, "source") else _SUMS[m.sum]
    cols = f"t.rating_key, {expr} measure" + (f", {extra_cols}" if extra_cols else "")
    rows = ctx.conn.execute(f"SELECT {cols} {q['frm']}{extra} WHERE {q['where']}", q["args"]).fetchall()
    if m.sum == "source":
        src, hist = q["source"], q["hist"]
        return [(r, ((hist.get(r[0]) or {}).get("sources") or {}).get(src, 0)) for r in rows]
    return [(r, r[1] or 0) for r in rows]


def _track_kw(params: dict) -> dict:
    return dict(params)


def _track_value(ctx: Ctx, m: Metric, params: dict) -> tuple[int | float, int | float | None]:
    """(the rows' count or sum, the page's value or None)."""
    q = library.track_where(ctx.conn, default_tz=ctx.tz, **_track_kw(params))
    q["source"] = params.get("source")
    if m.sum is None:
        total = ctx.conn.execute(f"SELECT COUNT(*) {q['frm']} WHERE {q['where']}", q["args"]).fetchone()[0]
    else:
        total = _finish(m, sum(v for _, v in _track_measures(ctx, m, q)))
    return total, _track_page_value(ctx, m, params)


TRACK_FACETS = ("artist_key", "album_key", "decade")  # tag (TX4), server (P3's copies), playlist: not yet


def _track_facets(ctx: Ctx, m: Metric, params: dict, q: dict) -> dict:
    fixed = set(params)
    want = []
    if not fixed & {"artist_key", "artist", "track"}:
        want.append("artist_key")
    if not fixed & {"album_key", "track"}:
        want.append("album_key")
    if not fixed & {"decade", "album_key", "track"}:
        want.append("decade")
    if not want:
        return {}
    extra = (f" LEFT JOIN (SELECT album_key ak, MAX(year) ay FROM tracks WHERE {library.LIVE} GROUP BY album_key) dy "
             "ON dy.ak = t.album_key")
    rows = _track_measures(ctx, m, q, extra, "t.artist_key, t.artist, t.album_key, t.album, dy.ay")
    sums: dict[str, Counter] = {f: Counter() for f in want}
    names: dict[str, dict] = {f: {} for f in want}
    for r, v in rows:
        _, _, ak, artist, alk, album, year = tuple(r)
        if "artist_key" in sums and ak is not None:
            sums["artist_key"][ak] += v
            names["artist_key"].setdefault(ak, artist or "?")
        if "album_key" in sums and alk is not None:
            sums["album_key"][alk] += v
            names["album_key"].setdefault(alk, f"{album or '?'} · {artist or '?'}")
        if "decade" in sums and year:
            d = year // 10 * 10
            sums["decade"][d] += v
            names["decade"].setdefault(d, f"{d}s")
    out = {}
    for f in want:
        items = [(k, _finish(m, n)) for k, n in sums[f].items()]
        items = [(k, n) for k, n in items if n]
        top = sorted(items, key=lambda kv: (-kv[1], str(names[f][kv[0]]).lower()))[:FACET_TOP]
        out[{"artist_key": "artist", "album_key": "album"}.get(f, f)] = [{
            "key": str(k), "name": names[f][k], "value": n,
            "href": href(m, {**params, f: k, **({"name": names[f][k]} if f != "decade" else {})})} for k, n in top]
    return out


def _track_answer(ctx: Ctx, m: Metric, params: dict, name: str | None) -> dict:
    conn = ctx.conn
    kw = _track_kw(params)
    q = library.track_where(conn, default_tz=ctx.tz, **kw)
    q["source"] = params.get("source")
    rows = library.tracks(conn, sort=m.sort, limit=FIRST, default_tz=ctx.tz, **kw)
    total, page = _track_value(ctx, m, params)
    value = total if page is None else page
    qs = _qs({**params, **({"sort": m.sort} if m.sort != "artist" else {})})
    rules = library.RULES
    part: dict = {m.rule_key: rules.get(m.rule_key)}
    one = {"codec": "codecs", "container": "containers", "bitrate": "bitrate_kbps", "played": "played_tracks",
           "rated": "rated_tracks", "sonic": "sonic_analysis", "mapped": "mapped", "multi_part": "multi_part_tracks",
           "removed": "removed_since_first_sync", "heard": "all.played_tracks", "source": "all.by_source"}
    for k in params:
        if k in one:
            part[one[k]] = rules.get(one[k])
    if params.get("analysis") == "ok":
        part["analyzer"] = rules["analyzer"]
    if params.get("analysis") == "error":
        part["analyzer_errors"] = rules["analyzer_errors"]
    if "artist" in params:
        part["artist.tracks"] = entities.RULES["artist.tracks"]
    if "album_key" in params:
        part["album.tracks"] = entities.RULES["album.tracks"]
    if "decade" in params:
        part["decade"] = DECADE_RULE
    if m.sum == "plays" or m.sum == "source":
        part["plays"] = rules["plays"]
    rule = rules.get(m.rule_key) or rows["rule"]
    return {
        **_base(m, params, name),
        "value": value, "value_from": "rows" if page is None else "page", "adds_up": value == total,
        "rule": rule, "query": rows["rule"], "query_params": rows["params"],
        "rules": {k: v for k, v in part.items() if v and v != rule}, "timezone": None,
        "rows": {"kind": "track", "api": f"/api/library/tracks{'?' + qs if qs else ''}",
                 "href": f"/library/tracks{'?' + _qs(_named({**params, **({'sort': m.sort} if m.sort != 'artist' else {})}, name)) if (params or m.sort != 'artist' or name) else ''}",
                 "total": rows["total"], "sum": total if m.sum else None, "first": rows["rows"]},
        "periods": None,
        "facets": _track_facets(ctx, m, params, q),
        "elsewhere": _elsewhere(ctx, m, params),
    }


DECADE_RULE = ("the album's year, MAX(year) of its live tracks as the album list shows it, from the decade's first "
               "year to the next decade's")


# --- LIBRARY: the album and artist lists (TX2) ---------------------------------------------------------------

def _list_value(ctx: Ctx, m: Metric, params: dict) -> tuple[int, int | None]:
    kind = "albums" if m.kind == "album" else "artists"
    base, args = entities.list_base(kind, params.get("artist_key"), params.get("decade"))
    col = "t.album_key" if kind == "albums" else "t.artist_key"
    total = ctx.conn.execute(f"SELECT COUNT(DISTINCT {col}) {base}", args).fetchone()[0]
    page = ctx.stats()[kind] if not params else None
    return total, page


def _list_answer(ctx: Ctx, m: Metric, params: dict, name: str | None) -> dict:
    conn = ctx.conn
    kind = "albums" if m.kind == "album" else "artists"
    rows = entities.entity_list(conn, kind, "plays", FIRST, 0, ctx.tz, params.get("artist_key"), params.get("decade"))
    total, page = _list_value(ctx, m, params)
    value = total if page is None else page
    facets: dict = {}
    if kind == "albums":
        base, args = entities.list_base(kind, params.get("artist_key"), params.get("decade"))
        if "artist_key" not in params:
            top = conn.execute(f"SELECT t.artist_key, MAX(t.artist), COUNT(DISTINCT t.album_key) n {base} "
                               "GROUP BY t.artist_key ORDER BY n DESC, MAX(t.artist) COLLATE NOCASE LIMIT ?",
                               [*args, FACET_TOP]).fetchall()
            facets["artist"] = [{"key": str(k), "name": nm or "?", "value": n,
                                 "href": href(m, {**params, "artist_key": k, "name": nm or "?"})} for k, nm, n in top]
        if "decade" not in params:
            per = conn.execute(f"SELECT t.album_key, MAX(t.year) {base} GROUP BY t.album_key", args).fetchall()
            c = Counter(y // 10 * 10 for _, y in per if y)
            top = sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:FACET_TOP]
            facets["decade"] = [{"key": str(d), "name": f"{d}s", "value": n, "href": href(m, {**params, "decade": d})}
                                for d, n in top]
    qs = _qs(params)
    rule_key = f"list.{kind}"
    part = {"plays": entities.RULES["list.plays"], "year": entities.RULES["list.year"]}
    if "decade" in params:
        part["decade"] = DECADE_RULE
    return {
        **_base(m, params, name),
        "value": value, "value_from": "rows" if page is None else "page", "adds_up": value == total,
        "rule": entities.RULES[rule_key],
        "query": f"COUNT(DISTINCT {'album_key' if kind == 'albums' else 'artist_key'}) "
                 + entities.list_base(kind, params.get("artist_key"), params.get("decade"))[0]
                 .replace("FROM tracks t LEFT JOIN features f ON f.rating_key = t.rating_key "
                          "LEFT JOIN analysis a ON a.rating_key = t.rating_key ", "FROM tracks ").replace("t.", ""),
        "query_params": entities.list_base(kind, params.get("artist_key"), params.get("decade"))[1],
        "rules": part, "timezone": None,
        "rows": {"kind": m.kind, "api": f"/api/library/{kind}{'?' + qs if qs else ''}",
                 "href": f"/library/{kind}{'?' + _qs(_named(params, name)) if params else ''}",
                 "total": rows["total"], "sum": None, "first": rows["items"]},
        "periods": None, "facets": facets, "elsewhere": [],
    }


# --- LIBRARY: an album's, artist's or track's listens (TX2) ---------------------------------------------------

def _listens_rows(ctx: Ctx, params: dict) -> tuple:
    what, rule, tz, rows = entities.plays_rows(ctx.conn, params.get("track"), params.get("album"),
                                               params.get("artist"), bool(params.get("song")), ctx.tz)
    if "source" in params:
        rows = [x for x in rows if x["source"] == params["source"]]
    if "year" in params:
        rows = [x for x in rows if datetime.fromtimestamp(x["started_at"], tz).year == params["year"]]
    return what, rule, tz, rows


def _listens_page_value(ctx: Ctx, params: dict) -> int | None:
    """The plays the album, artist or track page shows (its summarise), by source or year where it shows them."""
    if "source" in params and "year" in params:
        return None
    if "track" in params:
        d = entities.track(ctx.conn, params["track"], ctx.tz)
        h = d["song"]["history"] if params.get("song") else d["history"]
        if h is None:
            return None
    elif "album" in params:
        h = entities.album(ctx.conn, params["album"], ctx.tz)["history"]
    else:
        h = entities.artist(ctx.conn, params["artist"], ctx.tz)["history"]
    if "source" in params:
        return next((s["plays"] for s in h.get("sources", []) if s["source"] == params["source"]), 0)
    if "year" in params:
        return next((y["plays"] for y in h.get("years", []) if y["year"] == params["year"]), 0)
    return h.get("plays", 0)


def _listens_value(ctx: Ctx, params: dict) -> tuple[int, int | None]:
    return len(_listens_rows(ctx, params)[3]), _listens_page_value(ctx, params)


def _listens_answer(ctx: Ctx, m: Metric, params: dict, name: str | None) -> dict:
    what, rule, tz, rows = _listens_rows(ctx, params)
    first = entities.plays(ctx.conn, params.get("track"), params.get("album"), params.get("artist"),
                           bool(params.get("song")), params.get("source"), FIRST, 0, ctx.tz, params.get("year"))
    total = len(rows)
    page = _listens_page_value(ctx, params)
    value = total if page is None else page
    name = name or what.get("name")
    base = {k: v for k, v in params.items() if k != "year"}
    periods = None
    if "year" not in params:
        c = Counter(datetime.fromtimestamp(x["started_at"], tz).year for x in rows)
        periods = [{"period": str(y), "value": n, "href": href(m, {**base, "year": y})} for y, n in sorted(c.items())]
    facets = {}
    if "source" not in params:
        c = Counter(x["source"] for x in rows)
        top = sorted(c.items(), key=lambda kv: (-kv[1], SOURCES.get(kv[0], kv[0]).lower()))[:FACET_TOP]
        facets["source"] = [{"key": s, "name": SOURCES.get(s, s), "value": n, "href": href(m, {**params, "source": s})}
                            for s, n in top]
    qs = _qs(params)
    return {
        **_base(m, params, name),
        "value": value, "value_from": "rows" if page is None else "page", "adds_up": value == total,
        "rule": rule, "query": rule, "query_params": [], "rules": {}, "timezone": getattr(tz, "key", str(tz)),
        "rows": {"kind": "listen", "api": f"/api/library/plays?{qs}", "href": f"/library/plays?{qs}",
                 "total": total, "sum": None, "first": first["rows"]},
        "periods": periods, "facets": facets, "elsewhere": _elsewhere(ctx, m, params),
    }


# --- Elsewhere: the same rows counted another way (TX2: plays) ------------------------------------------------

def value_of(ctx: Ctx, metric_id: str, params: dict) -> int | float:
    """A number's value as its page gives it (the page's own, else its rows' count or sum)."""
    m = metric(metric_id)
    if m.module == "H":
        page = _page_value(m, params, ctx.summary()["overview"], ctx.summary()["days"])
        if page is not None:
            return page
        _, w, args, _, _ = history.where(ctx.conn, default_tz=ctx.tz, **_filters(m, params))
        frm = history.where(ctx.conn, default_tz=ctx.tz, **_filters(m, params))[0]
        return ctx.conn.execute(f"SELECT COUNT(*) {frm} WHERE {w}", args).fetchone()[0]
    if m.id.startswith("library.playlist_"):
        total, page, _ = _playlist_value(ctx, m, params)
    elif m.kind == "track":
        total, page = _track_value(ctx, m, params)
    elif m.kind in ("album", "artist"):
        total, page = _list_value(ctx, m, params)
    else:
        total, page = _listens_value(ctx, params)
    return total if page is None else page


_HIST_LIB = ("LIBRARY adds up each library track's plays, the larger of Plex's count and the history's (plays_of), "
             "never the sum; HISTORY counts every counted listen, with a library track or without")
_PLEX_ALL = ("Plex's own count (view_count) is only the plays made in Plex; plays_of takes the larger of it and the "
             "history's listens from every source, per track, never the sum")
_TRACK_HIST = ("the history's counted listens of this copy, from every source; Plex's count is only Plex's, and "
               "Plexamp may scrobble a Plex play to Last.fm too, so the two are never added")
_ENTITY = ("plays_of added up over its tracks: per track the larger of Plex's count and the history's listens; the "
           "listens are the history's alone")
_ARTIST_NAME = ("HISTORY finds an artist's plays by the listen's artist name alone; LIBRARY's artist page also counts "
                "the listens matched to its tracks under another name")

_LINE_PICKS = ("a line's count is every live track its conditions match; what it got is what it took toward its "
               "share, after Never in mixes, the pool's cap and the other lines (rules.build)")


def _line_pair(p: dict, which: str) -> dict | None:
    if not p.get("line") or p.get("path") or p.get("which", "count") == which or p.get("which", "count") not in (
            "count", "got"):
        return None
    return {**{k: v for k, v in p.items() if k != "which"}, **({"which": which} if which != "count" else {})}


# Per metric: (when its params are these, the other number and its params, why they differ).
ELSEWHERE: dict[str, list[tuple[Callable[[dict], dict | None], str, str]]] = {
    "history.plays": [(lambda p: {} if not p else None, "library.plays", _HIST_LIB)],
    "library.plays": [
        (lambda p: {} if not p or p == {"heard": True} else None, "history.plays", _HIST_LIB),
        (lambda p: {} if not p or p == {"heard": True} else None, "library.plex_plays", _PLEX_ALL),
        (lambda p: p if set(p) == {"track"} else None, "library.plex_plays", _PLEX_ALL),
        (lambda p: p if set(p) == {"track"} else None, "library.listens", _TRACK_HIST),
        (lambda p: {"album": p["album_key"]} if set(p) == {"album_key"} else None, "library.listens", _ENTITY),
        (lambda p: p if set(p) == {"artist"} else None, "library.listens", _ENTITY),
    ],
    "library.plex_plays": [
        (lambda p: {} if not p or p == {"played": True} else None, "library.plays", _PLEX_ALL),
        (lambda p: p if set(p) == {"track"} else None, "library.plays", _PLEX_ALL),
        (lambda p: p if set(p) == {"track"} else None, "library.listens", _TRACK_HIST),
    ],
    "library.playlist_tracks": [
        (lambda p: _line_pair(p, "got"), "library.playlist_tracks", _LINE_PICKS),
        (lambda p: _line_pair(p, "count"), "library.playlist_tracks", _LINE_PICKS),
    ],
    "library.listens": [
        (lambda p: p if set(p) == {"track"} else None, "library.plex_plays", _TRACK_HIST),
        (lambda p: p if set(p) == {"track"} else None, "library.plays", _TRACK_HIST),
        (lambda p: {"album_key": p["album"]} if set(p) == {"album"} else None, "library.plays", _ENTITY),
        (lambda p: p if set(p) == {"artist"} else None, "library.plays", _ENTITY),
        (lambda p: "artist_name" if set(p) == {"artist"} else None, "history.plays", _ARTIST_NAME),
    ],
}


def _elsewhere(ctx: Ctx, m: Metric, params: dict) -> list[dict]:
    """The numbers that share these rows but count them another way, each with its value and why it differs. A pair is
    shown only when both answer for these params."""
    out = []
    for when, other, why in ELSEWHERE.get(m.id, []):
        p = when(params)
        if p is None:
            continue
        try:
            if p == "artist_name":  # an artist's key as HISTORY's artist filter: its normalised name
                _, nm, _ = entities.jp.resolve_artist(ctx.conn, params["artist"], None)
                p = {"artist": norm_artist(nm)} if nm else None
                if p is None:
                    continue
            o = metric(other)
            v = value_of(ctx, other, p)
        except (LookupError, ValueError, TypeError, history.NoHistory, library.NoLibrary):
            continue
        out.append({"id": other, "value": v, "unit": o.unit, "href": href(o, p), "differs": why})
    return out


# --- PLAYLISTS: a saved playlist's numbers (TX2) ---------------------------------------------------------------

_WHICH_RULE = {"count": "count", "got": "got", "available": "available", "banned": "banned", "picked": "picked",
               "total": "total"}


def _playlist_value(ctx: Ctx, m: Metric, params: dict) -> tuple[int, int | None, dict]:
    """(the rows' count, the playlist page's value or None, the rows answer's first page)."""
    from . import junction, playlists
    ref = params["ref"]
    if m.id == "library.playlist_copies":
        r = playlists.copy_rows(ctx.conn, ref, params["server"], params.get("missing"), FIRST, 0, ctx.data_dir,
                                ctx.roots)
        pl = playlists.playlist(ctx.conn, ref, 1, 0, ctx.tz, ctx.data_dir, ctx.roots)
        c = next((s_.get("copies") for s_ in pl["playlist"]["switches"] if s_["server"] == params["server"]), None)
        # The page's "N have a copy" is missing=false, "M without one" missing=true, the stored tracks ("of") neither.
        page = c[{True: "missing", False: "count", None: "of"}[params.get("missing")]] if c else None
        return r["count"], page, r
    which = params.get("which", "count")
    if which not in junction.WHICH:
        raise ValueError(f"which must be one of {', '.join(junction.WHICH)}")
    if which == "count":
        r = playlists.playlist_rows(ctx.conn, ref, params.get("line", ""), params.get("path", ""), FIRST, 0, ctx.tz)
    else:
        tree = playlists.tree_of(playlists._get(ctx.conn, ref))
        if not tree:
            raise playlists.NotFound("this playlist has no lines")
        r = junction.rows(ctx.conn, tree, params.get("line", ""), which, params.get("path", ""), FIRST, 0, ctx.tz)
    page = None
    if not params.get("path"):
        pl = playlists.playlist(ctx.conn, ref, 1, 0, ctx.tz)
        lines = pl.get("lines") or {}
        if which == "picked":
            page = (lines.get("picked") or {}).get("count")
        elif which == "total":
            page = lines.get("total")
        else:
            line = next((x for x in lines.get("lines", []) if x["id"] == params.get("line")), None)
            page = line.get(which) if line else None
    return r["count"], page, r


def _playlist_answer(ctx: Ctx, m: Metric, params: dict, name: str | None) -> dict:
    from . import junction, playlists
    total, page, r = _playlist_value(ctx, m, params)
    value = total if page is None else page
    ref = params["ref"]
    rest = {k: v for k, v in params.items() if k != "ref"}
    if m.id == "library.playlist_copies":
        api_path, href_path = f"/api/playlists/{ref}/copies", "/library/playlists/copies"
        rule, parts = playlists.COPY_RULES.get(params["server"], ""), {"missing": r.get("rule")}
    else:
        api_path, href_path = f"/api/playlists/{ref}/rows", "/library/playlists/rows"
        rule = junction.RULES.get(_WHICH_RULE.get(params.get("which", "count"), "count")) or r["rule"]
        parts = {"rows": r["rule"]}
    return {
        **_base(m, params, name),
        "value": value, "value_from": "rows" if page is None else "page", "adds_up": value == total,
        "rule": rule, "query": r["rule"], "query_params": [], "rules": {k: v for k, v in parts.items() if v and v != rule},
        "timezone": None,
        "rows": {"kind": "track", "api": f"{api_path}?{_qs(rest)}" if rest else api_path,
                 "href": f"{href_path}?{_qs({**params, **({'name': name} if name else {})})}",
                 "total": total, "sum": None, "first": r["rows"]},
        "periods": None, "facets": {}, "elsewhere": _elsewhere(ctx, m, params),
    }
