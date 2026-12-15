"""PX: every number opens its own page (docs/specs/px-every-number.md). TX1: the registry and HISTORY's metrics;
TX2: LIBRARY's (row kinds track, album, artist, and an album's, artist's or track's listens); TX3: TAGS' and SETUP's
(row kinds album and artist of a tag, track of a tag, tag, the inbox's albums, copy, match, run, compare, and the
``rowless`` table rows).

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

TAGS' and SETUP's numbers (TX3) count through the row builders beside their rows endpoints: ``tags.album_rows``,
``tags.artist_rows``, ``tags.shown`` (the ladder summary's lists), ``tagpages.track_rows``, ``proposals.album_rows``,
``identity.copy_rows``, ``matching.match_rows``, ``scheduler.run_where``; their value comes from the cached ladder,
inbox, identity summary, match report, runs log or legacy summary where a page shows it. A number whose rows aren't
served (jimbo-dj's raw table rows) is ``rowless``, with ``why``.

Read-only: nothing here writes anywhere.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import datetime
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import quote, urlencode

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
    # TAGS (TX3): a tag's albums, artists and tracks, the ladder summary's lists, the inbox's albums
    "tag": str, "set": str, "show": str, "broad": str, "group": str,
    # TX4: a second tag (albums together), a style, a mood, a Plex spelling, and which rows of a spelling
    "also": str, "style": str, "mood": str, "raw": str,
    # SETUP (TX3): the copies, the matches, the runs, jimbo-dj's tables, the compare gates
    "issue": str, "file": str, "has_file": bool, "versions": bool, "rating_key": int, "tier": str, "reason": str,
    "side": str, "job": str, "failed": bool, "table": str, "gate": str, "matches": bool,
    # DISCOVER (T46): a release list, the followed artists' states, the journey's events, a story's subject
    "list": str, "checked": bool, "due": bool, "event": str, "scale": str, "kind": str, "key": str, "ongoing": bool,
    # DISCOVER (T47): an album's state against its MusicBrainz release, where a wish came from, a wishlist change
    "state": str, "origin": str, "action": str,
    # DISCOVER (T48): which neighbours, and one neighbour's closest tracks (an artist's, or those keeping a style)
    "by": str, "near_artist": int, "near_style": str,
}
# LIBRARY's rows endpoints use some of HISTORY's names for other things: an artist, album or track is its key there.
LIBRARY_TYPES: dict[str, type] = {"artist": int, "album": int, "song": bool}
# TAGS' rows narrow a tag's albums and tracks by an artist's or album's key, as LIBRARY's do.
TAGS_TYPES: dict[str, type] = {"artist_key": int, "album_key": int, "decade": int}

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
        if self.module == "L":
            return LIBRARY_TYPES.get(p, PARAM_TYPES[p])
        if self.module == "T":
            return TAGS_TYPES.get(p, PARAM_TYPES[p])
        return PARAM_TYPES[p]


_PLAY_PARAMS = ("source", "year", "period", "artist", "artist_tag", "album", "song", "matched", "hour", "weekday",
                "import", "start", "end", "tag")  # start/end: a span in UTC epoch seconds (Years' recap, Counted once's checks)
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

TAGS_RULE = "jimbo-dj's tag rules (vendored), the ladder traqfreq's (T20)"
TAG_PAGE = "jimbo-dj's per-track rule (history._genre_tags, vendored), the tag page traqfreq's (T23)"
SOUND_RULE = "jimbo-dj's analyzer styles (genres.Styles, vendored) and moods (features.moods), the page traqfreq's (TX4)"
INBOX = "jimbo-dj's audit (library.tags, vendored), with traqfreq's ladder proposals and rule questions (T22)"
IDENTITY = "traqfreq's identity of every live Plex copy (T13)"
MATCHING = "traqfreq's matching on the stored snapshots (T14)"
RUNS = "traqfreq's log of every run (T42: runs)"
COMPARE = "the gate's compare: jimbo-dj's stored numbers next to traqfreq's (P1: T8, P2: T12)"
DISCOVER = "jimbo-dj's rule (releases.py, journey.py, story.py, vendored unchanged at 1d8a7cb), the page traqfreq's (T46)"
UNOWNED = "jimbo-dj's rule (pages.missing, vendored unchanged at 1d8a7cb), the page traqfreq's (T47)"
GAPS = "traqfreq's rule (T47: release_tracks), each album against its MusicBrainz release's track list"
WISHLIST = "traqfreq's wishlist (T47: the wishlist and wishlist_log tables)"
NEIGHBOURS = ("jimbo-dj's Radio (similar.more_like and the vectors index, vendored unchanged at 1d8a7cb) and MusicBrainz's "
              "relations as cached (mb_artist_pages, jimbo-dj's mb_related), the page traqfreq's (T48)")
DAY = "jimbo-dj's rule (discover.album_of_the_day, mixes.latest, vendored unchanged at 1d8a7cb), the page traqfreq's (T48)"
_COPY_PARAMS = ("issue", "song", "file", "has_file", "versions", "rating_key")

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
    # --- TAGS (TX3) ---
    Metric("tags.albums", "T", "px.metric.tags.albums", "album", "album", "", ("tag", "set", "artist_key", "decade", "also"),
           "carries", TAGS_RULE, ("/tags",), required=("tag",)),
    Metric("tags.artists", "T", "px.metric.tags.artists", "artist", "artist", "", ("tag",), "artists", TAGS_RULE,
           ("/tags",), required=("tag",)),
    Metric("tags.tracks", "T", "px.metric.tags.tracks", "track", "track", "", ("tag", "artist_key", "album_key"),
           "tracks", TAG_PAGE, ("/tags/tracks",), required=("tag",)),
    Metric("tags.plays", "T", "px.metric.tags.plays", "track", "play", "", ("tag", "artist_key", "album_key"),
           "plays", TAG_PAGE, ("/tags/tracks",), required=("tag",), sum="plays"),
    # --- TAGS (TX4): a style's or mood's tracks and plays, a Plex spelling's rows ---
    Metric("tags.sound_tracks", "T", "px.metric.tags.sound_tracks", "track", "track", "",
           ("style", "mood", "also", "artist_key", "album_key"), "tracks", SOUND_RULE, ("/tags",)),
    Metric("tags.sound_plays", "T", "px.metric.tags.sound_plays", "track", "play", "",
           ("style", "mood", "also", "artist_key", "album_key"), "plays", SOUND_RULE, ("/tags",), sum="plays"),
    Metric("tags.spelling", "T", "px.metric.tags.spelling", "album", "row", "", ("raw", "of"), "spelling",
           TAGS_RULE, ("/tags",), required=("raw",)),
    Metric("tags.tags", "T", "px.metric.tags.tags", "tag", "tag", "", ("show", "broad"), "node", TAGS_RULE,
           ("/tags",)),
    Metric("tags.proposals", "T", "px.metric.tags.proposals", "album", "album", "", ("group", "value"), "all",
           INBOX, ("/tags/proposals",)),
    # --- SETUP (TX3): SERVERS' identity and matches, the log, jimbo-dj's tables, the compare gates ---
    Metric("setup.copies", "S", "px.metric.setup.copies", "copy", "copy", "", _COPY_PARAMS, "copies", IDENTITY,
           ("/setup/servers",)),
    Metric("setup.files", "S", "px.metric.setup.files", "copy", "file", "", _COPY_PARAMS, "files", IDENTITY,
           ("/setup/servers",), sum="file"),
    Metric("setup.songs", "S", "px.metric.setup.songs", "copy", "song", "", _COPY_PARAMS, "songs", IDENTITY,
           ("/setup/servers",), sum="song"),
    Metric("setup.match_keys", "S", "px.metric.setup.match_keys", "copy", "key", "", _COPY_PARAMS, "match_keys",
           IDENTITY, ("/setup/servers",), sum="match_key"),
    Metric("setup.matches", "S", "px.metric.setup.matches", "match", "row", "",
           ("server", "tier", "reason", "side", "rating_key"), "matched", MATCHING, ("/setup/servers",)),
    Metric("setup.runs", "S", "px.metric.setup.runs", "run", "run", "", ("job", "failed"), "runs", RUNS,
           ("/setup/log",)),
    Metric("setup.table_rows", "S", "px.metric.setup.table_rows", "row", "row", "", ("table",), "table",
           "jimbo-dj's tables, counted by traqfreq (T1: legacy.summary)", ("/setup",), required=("table",),
           rowless=True, why="jimbo-dj's raw rows: the table is counted with COUNT(*) through the read-only "
                             "connection, and its rows are not served (each module's rows pages serve the rows it "
                             "reads)"),
    Metric("setup.compared", "S", "px.metric.setup.compared", "compare", "row", "", ("gate", "matches"), "stored",
           COMPARE, ("/setup",), required=("gate",)),
    # --- DISCOVER (T46): new releases, the artists followed for them, the journey, a story's plays ---
    Metric("discover.releases", "D", "px.metric.discover.releases", "release", "release", "", ("list", "artist"),
           "releases", DISCOVER, ("/discover",)),
    Metric("discover.followed", "D", "px.metric.discover.followed", "artist", "artist", "",
           ("matched", "checked", "due"), "followed", DISCOVER, ("/discover",)),
    Metric("discover.events", "D", "px.metric.discover.events", "event", "event", "",
           ("event", "scale", "kind", "key", "ongoing"), "events", DISCOVER, ("/discover",)),
    Metric("discover.plays", "D", "px.metric.discover.plays", "listen", "play", "",
           ("artist_key", "artist", "album_key", "track", "style", "period", "start", "end"), "plays", DISCOVER,
           ("/discover",)),
    # --- DISCOVER (T47): played not owned and its plays, albums against their release, missing tracks, the wishlist ---
    Metric("discover.unowned", "D", "px.metric.discover.unowned", "entry", "entry", "", ("kind",), "unowned", UNOWNED,
           ("/discover", "/discover/unowned"), required=("kind",)),
    Metric("discover.unowned_plays", "D", "px.metric.discover.unowned_plays", "listen", "play", "",
           ("artist", "album", "song"), "unowned_plays", UNOWNED, ("/discover/unowned",)),
    Metric("discover.albums", "D", "px.metric.discover.albums", "album", "album", "", ("state",), "albums", GAPS,
           ("/discover", "/discover/tracks")),
    Metric("discover.gaps", "D", "px.metric.discover.gaps", "track", "track", "", ("album_key",), "gaps", GAPS,
           ("/discover", "/discover/tracks")),
    Metric("discover.wishlist", "D", "px.metric.discover.wishlist", "entry", "entry", "", ("kind", "origin"),
           "wishlist", WISHLIST, ("/discover", "/discover/wishlist")),
    Metric("discover.wishlist_changes", "D", "px.metric.discover.wishlist_changes", "change", "change", "",
           ("action",), "changes", WISHLIST, ("/discover/wishlist",)),
    # --- DISCOVER (T48): neighbours of an artist or a style, their closest tracks, the album of the day, the dig ---
    Metric("discover.neighbours", "D", "px.metric.discover.neighbours", "neighbour", "neighbour", "",
           ("artist_key", "style", "by"), "sound", NEIGHBOURS, ("/discover", "/discover/neighbours")),
    Metric("discover.close", "D", "px.metric.discover.close", "track", "track", "",
           ("artist_key", "style", "near_artist", "near_style"), "close", NEIGHBOURS, ("/discover/neighbours",)),
    Metric("discover.day", "D", "px.metric.discover.day", "track", "track", "", (), "day", DAY, ("/discover",)),
    Metric("discover.day_plays", "D", "px.metric.discover.day_plays", "track", "play", "", (), "day", DAY,
           ("/discover",), sum="plays"),
    Metric("discover.dig", "D", "px.metric.discover.dig", "track", "track", "", (), "dig", DAY, ("/discover",)),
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
    module = {"H": "history", "L": "library", "T": "tags", "S": "setup", "D": "discover"}[m.module]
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
    settings: object = None
    cache_of: Callable[[str], dict] | None = None  # TX3: a page's cached answer by name (tags.ladder, …)
    _summary: dict | None = None
    _stats: dict | None = None
    _cached: dict = field(default_factory=dict)

    def summary(self) -> dict:
        if self._summary is None:
            self._summary = self.summary_of()
        return self._summary

    def stats(self) -> dict:
        if self._stats is None:
            self._stats = self.stats_of() if self.stats_of else library.stats(self.conn, self.tz)
        return self._stats

    def cached(self, name: str) -> dict:
        """A page's own answer, as the app caches it (the ladder, the inbox, the identity summary, …); built here
        when the app gives none."""
        if name not in self._cached:
            self._cached[name] = self.cache_of(name) if self.cache_of else _build(self, name)
        return self._cached[name]


def answer(conn: sqlite3.Connection, metric_id: str, raw: dict[str, str], default_tz: str | None,
           summary_of: Callable[[], dict] | None = None, stats_of: Callable[[], dict] | None = None,
           data_dir=None, roots: tuple[str, ...] = (), settings=None,
           cache_of: Callable[[str], dict] | None = None) -> dict:
    """``GET /api/numbers/{id}``: a number's page. ``summary_of`` gives the cached HISTORY summary, ``stats_of``
    LIBRARY's cached stats and ``cache_of`` TAGS' and SETUP's cached answers (the value as the page shows it)."""
    m = metric(metric_id)
    params = parse_params(m, raw)
    name = raw.get("name") or None
    ctx = Ctx(conn, default_tz, summary_of, stats_of, data_dir=data_dir, roots=roots, settings=settings,
              cache_of=cache_of)
    if m.module in ("T", "S", "D"):
        return _ts_answer(ctx, m, params, name)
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
    if m.module in ("T", "S", "D"):
        r = _ts_rows(ctx, m, params, values_only=True)
        return r["total"] if r["page"] is None else r["page"]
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
        except (LookupError, ValueError, TypeError, history.NoHistory, library.NoLibrary, KeyError):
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


# --- TAGS and SETUP (TX3) ---------------------------------------------------------------------------------------
# Each row kind's rows come from the builder beside its rows endpoint; ``_ts_rows`` gives, for one metric and its
# params: the rows' value (a count, a sum of plays, or a count of distinct keys), the page's own value (or None), the
# first rows with a line each for the number page, the rule and its parts, the rows page's URL, and the facets.

def _build(ctx: Ctx, name: str) -> dict:
    """A page's answer when the app gives no cache (tests): built the way its endpoint builds it."""
    from . import identity, matching, proposals, scheduler, tags
    conn = ctx.conn
    if name == "tags.ladder":
        return tags.overview(conn)
    if name == "tags.proposals":
        return proposals.inbox(conn)
    if name == "servers.identity":
        return identity.summary(conn, ctx.roots)
    if name == "servers.matches":
        return matching.report(conn, ctx.data_dir, ctx.roots)
    if name == "runs":
        return scheduler.runs_log(ctx.settings, limit=1)
    if name == "legacy.summary":
        return legacy.summary(conn)
    raise LookupError(f"no cached answer {name!r}")


def _line(title, sub: str | None = None, link: str | None = None, key=None, fact: str | None = None) -> dict:
    """One row as the number page lists it: its title, a sub line, and what it opens (``link``: album, artist,
    track, tag, with ``key``)."""
    return {"title": title, "sub": sub, "link": link, "key": key, "fact": fact}


def _facet(m: Metric, params: dict, name: str, counts: Counter, names: dict, param: str | None = None,
           named: bool = False) -> list[dict]:
    param = param or name
    top = sorted(((k, n) for k, n in counts.items() if n), key=lambda kv: (-kv[1], str(names.get(kv[0], kv[0])).lower()))
    return [{"key": str(k), "name": str(names.get(k, k)), "value": n,
             "href": href(m, {**params, param: k, **({"name": names.get(k, k)} if named else {})})}
            for k, n in top[:FACET_TOP]]


def _album_lines(rows: list[dict]) -> list[dict]:
    return [_line(a["title"] or "?", " · ".join(str(x) for x in (a["artist"], a["year"]) if x), "album",
                  a["album_key"]) for a in rows]


def _tag_albums(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import tags
    which = p.get("set", "carries")
    q = tags.album_rows(ctx.conn, p["tag"], which, p.get("artist_key"), p.get("decade"), p.get("also"))
    rows, node = q["rows"], q["node"]
    page = None
    if set(p) <= {"tag", "set"}:
        page = {"carries": node["albums"], "under": node["under"], "missing": node.get("missing")}.get(which)
    out = {"total": len(rows), "page": page}
    if values_only:
        return out
    facets = {}
    if "artist_key" not in p:
        c, nm = Counter(), {}
        for a in rows:
            if a["artist_key"] is not None:
                c[a["artist_key"]] += 1
                nm.setdefault(a["artist_key"], a["artist"] or "?")
        facets["artist"] = _facet(m, p, "artist", c, nm, "artist_key", named=True)
    if "decade" not in p:
        c = Counter(a["year"] // 10 * 10 for a in rows if a["year"])
        facets["decade"] = _facet(m, p, "decade", c, {d: f"{d}s" for d in c})
    qs = _qs({k: v for k, v in p.items()})
    return {**out, "first": rows[:FIRST], "lines": _album_lines(rows[:FIRST]), "rule": tags.RULES[which],
            "rules": {"node": tags.RULES["node"], **({"decade": DECADE_RULE} if "decade" in p else {})},
            "query": f"tags.album_rows(tag={q['key']!r}, set={which!r}"
                     + (f", also={q['also']['key']!r})" if "also" in q else ")"), "api": f"/api/tags/albums?{qs}",
            "href": f"/tags/albums?{qs}", "facets": facets, "name": node["name"]}


def _tag_artists(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import tags
    k, node, rows = tags.artist_rows(ctx.conn, p["tag"])
    out = {"total": len(rows), "page": node["artists"]}
    if values_only:
        return out
    qs = _qs(p)
    return {**out, "first": rows[:FIRST],
            "lines": [_line(a["name"] or "?", None, "artist", a["artist_key"]) for a in rows[:FIRST]],
            "rule": tags.RULES["artists"], "rules": {"node": tags.RULES["node"]},
            "query": f"tags.artist_rows(tag={k!r})", "api": f"/api/tags/artists?{qs}", "href": f"/tags/artists?{qs}",
            "facets": {}, "name": node["name"]}


def _tag_tracks(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import tagpages
    q = tagpages.track_rows(ctx.conn, p["tag"], "plays", ctx.tz, p.get("artist_key"), p.get("album_key"))
    rows = q["rows"]
    total = sum(r["plays"] for r in rows) if m.sum == "plays" else len(rows)
    out = {"total": total, "page": None, "count": len(rows)}
    if values_only:
        return out
    facets = {}
    for f, key, label in (("artist", "artist_key", "artist"), ("album", "album_key", "album")):
        if key in p:
            continue
        c, nm = Counter(), {}
        for r in rows:
            if r[key] is not None:
                c[r[key]] += r["plays"] if m.sum == "plays" else 1
                nm.setdefault(r[key], r[label] if f == "artist" else f"{r['album'] or '?'} · {r['artist'] or '?'}")
        facets[f] = _facet(m, p, f, c, nm, key, named=True)
    qs = _qs(p)
    rules = tagpages.RULES
    return {**out, "first": rows[:FIRST],
            "lines": [_line(r["title"] or "?", " · ".join(x for x in (r["artist"], r["album"]) if x), "track",
                            r["rating_key"]) for r in rows[:FIRST]],
            "rule": rules["plays"] if m.sum == "plays" else rules["tracks"],
            "rules": {"tracks": rules["tracks"]} if m.sum == "plays" else {},
            "query": f"tagpages.track_rows(tag={q['key']!r})", "api": f"/api/tags/tracks?{qs}",
            "href": f"/tags/tracks?{qs}", "facets": facets, "name": q["name"], "kind": "track"}


def _sound_tracks(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    """TX4: a style's or mood's live tracks (or their plays), through tagpages.sound_rows."""
    from . import tagpages
    if ("style" in p) == ("mood" in p):
        raise ValueError("give one of style or mood")
    kind = "style" if "style" in p else "mood"
    q = tagpages.sound_rows(ctx.conn, kind, p[kind], ctx.tz, p.get("also"), p.get("artist_key"), p.get("album_key"))
    rows = q["rows"]
    total = sum(r["plays"] for r in rows) if m.sum == "plays" else len(rows)
    out = {"total": total, "page": None, "count": len(rows)}
    if values_only:
        return out
    facets = {}
    for f, key, label in (("artist", "artist_key", "artist"), ("album", "album_key", "album")):
        if key in p:
            continue
        c, nm = Counter(), {}
        for r in rows:
            if r[key] is not None:
                c[r[key]] += r["plays"] if m.sum == "plays" else 1
                nm.setdefault(r[key], r[label] if f == "artist" else f"{r['album'] or '?'} · {r['artist'] or '?'}")
        facets[f] = _facet(m, p, f, c, nm, key, named=True)
    qs = _qs({k: v for k, v in p.items() if k != kind})
    path = quote(q["name"], safe="")
    rules = tagpages.RULES
    return {**out, "first": rows[:FIRST],
            "lines": [_line(r["title"] or "?", " · ".join(x for x in (r["artist"], r["album"]) if x), "track",
                            r["rating_key"]) for r in rows[:FIRST]],
            "rule": rules["sound_plays"] if m.sum == "plays" else rules[kind],
            "rules": {"tracks": rules[kind]} if m.sum == "plays" else {},
            "query": f"tagpages.sound_rows({kind}={q['name']!r}" + (f", also={q['also']['name']!r})" if q["also"] else ")"),
            "api": f"/api/tags/{kind}/{path}" + (f"?{qs}" if qs else ""),
            "href": f"/tags/{kind}/{path}" + (f"?{qs}" if qs else ""), "facets": facets, "name": q["name"],
            "kind": "track"}


def _spelling(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    """TX4: the albums, artists or live tracks a Plex spelling is on, through tagpages.spelling_rows."""
    from . import tagpages
    of = p.get("of", "albums")
    q = tagpages.spelling_rows(ctx.conn, p["raw"], of)
    rows = q["rows"]
    out = {"total": len(rows), "page": None}
    if values_only:
        return out
    if of == "albums":
        lines = _album_lines(rows[:FIRST])
    elif of == "artists":
        lines = [_line(a["name"] or "?", None, "artist", a["artist_key"]) for a in rows[:FIRST]]
    else:
        lines = [_line(r["title"] or "?", " · ".join(x for x in (r["artist"], r["album"]) if x), "track",
                       r["rating_key"]) for r in rows[:FIRST]]
    qs = _qs(p)
    return {**out, "first": rows[:FIRST], "lines": lines, "rule": tagpages.RULES["spelling"], "rules": {},
            "query": f"tagpages.spelling_rows(raw={p['raw']!r}, of={of!r})", "api": f"/api/tags/spelled?{qs}",
            "href": f"/tags/spelling/{quote(p['raw'], safe='')}#{of}", "facets": {}, "name": p["raw"],
            "kind": {"albums": "album", "artists": "artist", "tracks": "track"}[of]}


def _tag_list(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import tags
    lad = ctx.cached("tags.ladder")
    show = p.get("show", "tags")
    rows = tags.shown(lad, show, p.get("broad"))
    page = lad["summary"][show] if show != "deepest" and "broad" not in p else None
    out = {"total": len(rows), "page": page}
    if values_only:
        return out
    facets = {}
    if "broad" not in p:
        c = Counter(n["broad"] for n in rows if n["broad"])
        facets["broad"] = _facet(m, p, "broad", c, {b: b for b in c})
    qs = _qs(p)
    return {**out, "first": [{"key": n["key"], "name": n["name"], "broad": n["broad"], "rung": n["rung"],
                              "under": n["under"]} for n in rows[:FIRST]],
            "lines": [_line(n["name"], n["broad"], "tag", n["key"]) for n in rows[:FIRST]],
            "rule": tags.SHOW_RULES[show], "rules": {"node": tags.RULES["node"], "parent": tags.RULES["parent"]},
            "query": f"tags.shown(ladder, show={show!r})", "api": "/api/tags/ladder",
            "href": f"/tags/list?{qs}" if qs else "/tags/list", "facets": facets, "name": None}


def _inbox_page(box: dict, group: str, value: str | None) -> int | None:
    if group == "all":
        return box["summary"]["proposed"]
    lists = {"kind": (box["kinds"], "kind"), "fix": (box["fixes"], "id"), "suggest": (box["suggestions"], "key"),
             "ladder": (box["ladder"], "key"), "rule": (box["rules"], "key")}
    items, k = lists[group]
    return next((x["albums"] for x in items if x.get(k) == value), None)


def _proposals(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import proposals
    group = p.get("group", "all")
    q = proposals.album_rows(ctx.conn, group, p.get("value"))
    rows = q["rows"]
    out = {"total": len(rows), "page": _inbox_page(ctx.cached("tags.proposals"), group, q["value"])}
    if values_only:
        return out
    qs = _qs(p)
    return {**out, "first": rows[:FIRST], "lines": _album_lines(rows[:FIRST]), "rule": proposals.RULES[group],
            "rules": {"before": proposals.RULES["before"], "after": proposals.RULES["after"]},
            "query": f"proposals.album_rows(group={group!r}, value={q['value']!r})",
            "api": f"/api/tags/proposals/albums?{qs}" if qs else "/api/tags/proposals/albums",
            "href": f"/tags/proposals/albums?{qs}" if qs else "/tags/proposals/albums", "facets": {},
            "name": q["title"].get("tag") or q["title"].get("label")}


# The identity summary's counts by the copies' params (identity.summary's ``rows``): metric → params → count key.
_COPY_PAGE = {
    "setup.copies": {(): "copies", (("has_file", True),): "with_file"},
    "setup.files": {(("has_file", True),): "files"},
    "setup.songs": {(): "songs", (("versions", True),): "songs_with_versions"},
    "setup.match_keys": {(): "match_keys"},
}
_DISTINCT = {"file": "file", "song": "song", "match_key": "match_key"}


def _copies(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import identity
    _, rows, rule = identity.copy_rows(ctx.conn, ctx.roots, p.get("issue"), p.get("song"), p.get("file"),
                                       p.get("has_file"), p.get("versions"), p.get("rating_key"))
    col = _DISTINCT.get(m.sum or "")
    total = len({r[col] for r in rows if r[col]}) if col else len(rows)
    summ = ctx.cached("servers.identity")
    key = _COPY_PAGE[m.id].get(tuple(sorted(p.items())))
    page = summ["counts"][key] if key else None
    if m.id == "setup.copies" and set(p) == {"issue"}:
        page = summ["issues"].get(p["issue"])
    out = {"total": total, "page": page, "count": len(rows)}
    if values_only:
        return out
    facets = {}
    if "issue" not in p:
        c = Counter(i for r in rows for i in r["issues"])
        facets["issue"] = _facet(m, p, "issue", c, {i: i for i in c})
    qs = _qs(p)
    rows = sorted(rows, key=identity.SORTS["file"])
    rules = identity.RULES
    return {**out, "first": [{k: r[k] for k in ("rating_key", "title", "artist", "album", "file", "song", "issues")}
                             for r in rows[:FIRST]],
            "lines": [_line(r["title"] or "?", r["file"] or " · ".join(r["issues"]) or None, "track", r["rating_key"])
                      for r in rows[:FIRST]],
            "rule": rules.get(m.rule_key) or rule, "rules": {"rows": rule},
            "query": f"identity.copy_rows({qs or ''})", "api": f"/api/servers/copies?{qs}" if qs else "/api/servers/copies",
            "href": f"/setup/servers/copies?{qs}" if qs else "/setup/servers/copies", "facets": facets, "name": None}


def _match_page(rep: dict, p: dict) -> int | None:
    pair = next((x for x in rep["pairs"] if x["pair"] == p.get("server")), None)
    if pair is None or "rating_key" in p:
        return None
    rest = set(p) - {"server"}
    lname = "copies" if pair["left"] == "plex" else "left"
    if rest == {"tier"}:
        return pair["tiers"].get(p["tier"])
    if rest == {"reason"}:
        r = p["reason"]
        return pair["unmatched_left"].get(r, 0) + pair["unmatched_items"].get(r, 0)
    if rest == {"side"}:
        return pair["counts"][{"both": "matched", "left": f"{lname}_unmatched", "right": "items_unmatched"}[p["side"]]]
    return None


def _matches(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import matching
    mt = matching.matches(ctx.conn, ctx.data_dir, ctx.roots)
    if values_only and p.get("server") and p["server"] not in mt.result:
        raise LookupError(f"no snapshot for {p['server']}")  # an elsewhere pair is shown only when both answer
    rows, rule = matching.match_rows(mt, p.get("server"), p.get("tier"), p.get("reason"), p.get("rating_key"),
                                     p.get("side"))
    out = {"total": len(rows), "page": _match_page(ctx.cached("servers.matches"), p)}
    if values_only:
        return out
    facets = {}
    if "server" not in p:
        facets["server"] = _facet(m, p, "server", Counter(r["pair"] for r in rows), {})
    if "tier" not in p and "reason" not in p:
        facets["tier"] = _facet(m, p, "tier", Counter(r["tier"] for r in rows if r["tier"]), {})
        facets["reason"] = _facet(m, p, "reason", Counter(r["reason"] for r in rows if r["reason"]), {})
    qs = _qs(p)

    def title(r):
        x = r["left"] or r["right"] or {}
        return x.get("title") or "?"
    return {**out, "first": rows[:FIRST],
            "lines": [_line(title(r), " · ".join(x for x in (r["pair"], r["tier"] or r["reason"]) if x),
                            "track" if (r["left"] or {}).get("rating_key") is not None else None,
                            (r["left"] or {}).get("rating_key")) for r in rows[:FIRST]],
            "rule": rule, "rules": {**({"tier": matching.TIER_RULES[p["tier"]]} if "tier" in p else {}),
                                    **({"reason": matching.REASON_RULES[p["reason"]]} if "reason" in p else {})},
            "query": f"matching.match_rows({qs})", "api": f"/api/servers/matches?{qs}",
            "href": f"/setup/servers/matches?{qs}", "facets": facets, "name": None}


def _runs(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    import json as _json
    from urllib.parse import quote
    from . import own, scheduler
    w, args = scheduler.run_where(p.get("job"), bool(p.get("failed")))
    log = ctx.cached("runs")
    page = None
    if not p:
        page = log["total"] if not log.get("job") and not log.get("failed") else None
    elif set(p) <= {"job", "failed"} and "job" in p:
        row = next((j for j in log["jobs"] if j["job"] == p["job"]), None)
        page = (row["failed"] if p.get("failed") else row["runs"]) if row else 0
    rows: list = []
    path = own.path(ctx.settings.data_dir) if ctx.settings is not None else None
    if path is not None and path.is_file():
        con = sqlite3.connect(f"file:{quote(str(path.resolve()))}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        try:
            if con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'runs'").fetchone():
                rows = [dict(r) for r in con.execute(f"SELECT * FROM runs{w} ORDER BY id DESC", args)]
        finally:
            con.close()
    out = {"total": len(rows), "page": page}
    if values_only:
        return out
    facets = {}
    if "job" not in p:
        facets["job"] = _facet(m, p, "job", Counter(r["job"] for r in rows), {})
    if "failed" not in p:
        c = Counter("true" for r in rows if not r["ok"])
        facets["failed"] = _facet(m, p, "failed", c, {"true": "failed"})
    qs = _qs(p)
    first = [{**r, "ok": bool(r["ok"]), "counts": _json.loads(r["counts"])} for r in rows[:FIRST]]
    return {**out, "first": first,
            "lines": [_line(f"{r['job']} #{r['id']}", r["reason"] or r["note"] or None, None, None,
                            "ok" if r["ok"] else "failed") for r in rows[:FIRST]],
            "rule": scheduler.runs_log.__doc__.split(".")[0].strip(), "rules": {},
            "query": f"SELECT * FROM runs{w} ORDER BY id DESC", "query_params": args,
            "api": f"/api/runs?{qs}" if qs else "/api/runs", "href": f"/setup/log?{qs}" if qs else "/setup/log",
            "facets": facets, "name": None}


def _table_rows(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    summ = ctx.cached("legacy.summary")
    if p["table"] not in legacy.KEY_TABLES:
        raise ValueError(f"table is one of {', '.join(legacy.KEY_TABLES)}")
    v = summ["counts"].get(p["table"])
    if v is None:
        raise LookupError(f"jimbo-dj's database has no table {p['table']!r}")
    out = {"total": v, "page": v}
    if values_only:
        return out
    return {**out, "first": None, "lines": None, "rule": f"COUNT(*) of jimbo-dj's {p['table']} table, read-only",
            "rules": {}, "query": f'SELECT COUNT(*) FROM "{p["table"]}"', "api": None, "href": None, "facets": {},
            "name": p["table"]}


_GATES = {"history": ("/history/compare", "history.compare"), "library": ("/library/compare", "library.compare")}


def _compared(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    if p["gate"] not in _GATES:
        raise ValueError(f"gate is one of {', '.join(_GATES)}")
    page_path, name = _GATES[p["gate"]]
    c = ctx.cached(name)
    rows = c["rows"]
    if "matches" in p:
        rows = [r for r in rows if bool(r["matches"]) == p["matches"]]
    page = c["stored"] if "matches" not in p else c["matching"] if p["matches"] else c["stored"] - c["matching"]
    out = {"total": len(rows), "page": page}
    if values_only:
        return out
    return {**out, "first": rows[:FIRST],
            "lines": [_line(r["name"], r["params"] or None, None, None, "ok" if r["matches"] else "differs")
                      for r in rows[:FIRST]],
            "rule": (c.get("rules") or {}).get("passed") or COMPARE, "rules": {},
            "query": f"{name}: every stored row", "api": f"/api{page_path}", "href": page_path, "facets": {},
            "name": None}


# --- DISCOVER (T46): the rows the page lists (discover_page), counted here ------------------------------------------

def _d_urls(m: Metric, p: dict) -> tuple[str, str]:
    qs = _qs(p)
    name = m.id.split(".", 1)[1]
    return (f"/api/discover/rows/{name}" + (f"?{qs}" if qs else ""), f"/discover/rows/{name}" + (f"?{qs}" if qs else ""))


def _d_release_line(r: dict) -> dict:
    sub = " · ".join(x for x in (r["artist"], r["date"], r.get("type")) if x)
    return _line(r["title"], sub, "album" if r.get("album_key") else None, r.get("album_key"), r["list"])


def _d_releases(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import discover_page as dp
    from .vendor import releases
    rows = dp.release_rows(ctx.conn, ctx.tz, p.get("list"), p.get("artist"))
    out = {"total": len(rows), "page": None}
    if values_only:
        return out
    api, page = _d_urls(m, p)
    facets = {}
    if "list" not in p:
        facets["list"] = _facet(m, p, "list", Counter(r["list"] for r in rows), {})
    if "artist" not in p:
        facets["artist"] = _facet(m, p, "artist", Counter(r["artist_norm"] for r in rows),
                                  {r["artist_norm"]: r["artist"] for r in rows})
    return {**out, "first": rows[:FIRST], "lines": [_d_release_line(r) for r in rows[:FIRST]],
            "rule": dp.RULES["releases"].format(out=releases.OUT_NOW_DAYS, ahead=releases.AHEAD_DAYS), "rules": {},
            "query": "releases.new_releases(con, today) → out_now, coming_up, owned", "api": api, "href": page,
            "facets": facets, "name": None}


def _d_followed(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import discover_page as dp
    from .vendor import releases
    rows = dp.followed_rows(ctx.conn, p.get("matched"), p.get("checked"), p.get("due"))
    page = None
    if dp.ready(ctx.conn)["releases"] and (not p or (len(p) == 1 and next(iter(p.values())) is True)):
        st = releases.status(ctx.conn)
        page = st["followed"] if not p else st[next(iter(p))]
    out = {"total": len(rows), "page": page}
    if values_only:
        return out
    api, href_ = _d_urls(m, p)
    return {**out, "first": rows[:FIRST],
            "lines": [_line(r["name"], None, "artist" if r["story"].get("artist_key") else None,
                            r["story"].get("artist_key"), f"{r['plays']:,}") for r in rows[:FIRST]],
            "rule": dp.RULES["followed"].format(min=releases.MIN_PLAYS), "rules": {},
            "query": "releases.followed(con), releases.due(con)", "api": api, "href": href_, "facets": {}, "name": None}


def _d_event_line(e: dict) -> dict:
    story = e.get("story") or {}
    link, key = None, None
    for param, kind in (("album_key", "album"), ("artist_key", "artist"), ("track", "track")):
        if story.get(param):
            link, key = kind, story[param]
            break
    return _line(e["title"], e.get("span"), link, key, e["scale"] or e["event"])


def _d_events(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import discover_page as dp
    rows = dp.event_rows(ctx.conn, p.get("event"), p.get("scale"), p.get("kind"), p.get("key"), p.get("ongoing"))
    out = {"total": len(rows), "page": None}
    if values_only:
        return out
    api, href_ = _d_urls(m, p)
    facets = {}
    for f in ("event", "kind"):
        if f not in p:
            facets[f] = _facet(m, p, f, Counter(e[f] for e in rows), {})
    return {**out, "first": rows[:FIRST], "lines": [_d_event_line(e) for e in rows[:FIRST]],
            "rule": dp.RULES["events"], "rules": {"phase_plays": dp.RULES["phase_plays"]},
            "query": "SELECT * FROM journey_events ORDER BY start DESC, event DESC", "api": api, "href": href_,
            "facets": facets, "name": None}


def _d_span_words(p: dict, tz) -> str | None:
    if "start" not in p and "end" not in p:
        return None
    fmt = lambda ts: datetime.fromtimestamp(ts, tz).strftime("%-d %b %Y")  # noqa: E731
    a = fmt(p["start"]) if "start" in p else "…"
    b = fmt(p["end"] - 1) if "end" in p else "…"
    return a if a == b else f"{a} – {b}"


def _d_plays(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import discover_page as dp
    q = dp.plays_rows(ctx.conn, p, ctx.tz)
    rows, tz = q["rows"], q["tz"]
    out = {"total": len(rows), "page": None}
    if values_only:
        return out
    api, href_ = _d_urls(m, p)
    name = " · ".join(x for x in (q["name"], _d_span_words(p, tz)) if x)
    return {**out, "kind": "listen", "first": [dp.listen_out(r, tz) for r in rows[:FIRST]], "lines": None,
            "rule": q["rule"], "rules": {},
            "query": f"story listens of {q['param']}={q['value']}" + (f", period {p['period']}" if "period" in p else ""),
            "api": api, "href": href_, "facets": {}, "name": name, "timezone": getattr(tz, "key", str(tz))}


# --- DISCOVER (T47): played not owned, missing tracks, the wishlist ----------------------------------------------------

def _d_unowned_line(r: dict) -> dict:
    return _line(r["name"] or "?", r["artist"], None, r["key"], f"{r['plays']:,}")


def _d_unowned(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import discover_page as dp
    rows = dp.unowned_rows(ctx.conn, p["kind"])
    out = {"total": len(rows), "page": None}
    if values_only:
        return out
    api, href_ = _d_urls(m, p)
    return {**out, "first": rows[:FIRST], "lines": [_d_unowned_line(r) for r in rows[:FIRST]],
            "rule": dp.RULES["unowned"], "rules": {}, "query": dp.UNOWNED_SQL, "api": api, "href": href_,
            "facets": {}, "name": None}


def _d_unowned_plays(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import discover_page as dp
    q = dp.unowned_plays_rows(ctx.conn, p, ctx.tz)
    rows, tz = q["rows"], q["tz"]
    out = {"total": len(rows), "page": None}
    if values_only:
        return out
    api, href_ = _d_urls(m, p)
    return {**out, "kind": "listen", "first": [dp.unowned_listen(r, tz) for r in rows[:FIRST]], "lines": None,
            "rule": q["rule"], "rules": {"unowned": dp.RULES["unowned"]}, "query": dp.UNOWNED_SQL, "api": api,
            "href": href_, "facets": {}, "name": q["name"], "timezone": getattr(tz, "key", str(tz))}


def _d_album_line(a: dict) -> dict:
    sub = " · ".join(x for x in (a["artist"], f"{a['missing']} of {a['tracks_release']} missing"
                                 if a["state"] == "gaps" else None) if x)
    return _line(a["album"] or "?", sub, "album", a["album_key"], a["state"])


def _d_albums(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import release_tracks as rt
    rows = rt.album_rows(ctx.conn, ctx.data_dir, p.get("state"))
    out = {"total": len(rows), "page": None}
    if values_only:
        return out
    api, href_ = _d_urls(m, p)
    facets = {}
    if "state" not in p:
        facets["state"] = _facet(m, p, "state", Counter(a["state"] for a in rows), {})
    return {**out, "first": rows[:FIRST], "lines": [_d_album_line(a) for a in rows[:FIRST]], "rule": rt.RULES["albums"],
            "rules": {"gaps": rt.RULES["gaps"]}, "query": "albums (live tracks) ⟕ mb_release_tracks ON albums.mbid",
            "api": api, "href": href_, "facets": facets, "name": None}


def _d_gap_line(g: dict) -> dict:
    sub = " · ".join(x for x in (g["album"], g["artist"]) if x)
    return _line(g["title"] or "?", sub, None, g["wish"], f"{g['disc']}-{g['number'] or g['position']}")


def _d_gaps(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import release_tracks as rt
    rows = rt.gap_rows(ctx.conn, ctx.data_dir, p.get("album_key"))
    out = {"total": len(rows), "page": None}
    if values_only:
        return out
    api, href_ = _d_urls(m, p)
    facets = {}
    if "album_key" not in p:
        facets["album_key"] = _facet(m, p, "album_key", Counter(g["album_key"] for g in rows),
                                     {g["album_key"]: g["album"] for g in rows})
    name = rows[0]["album"] if "album_key" in p and rows else None
    return {**out, "first": rows[:FIRST], "lines": [_d_gap_line(g) for g in rows[:FIRST]], "rule": rt.RULES["gaps"],
            "rules": {"albums": rt.RULES["albums"]}, "query": "the release's tracks no live track of the album matches",
            "api": api, "href": href_, "facets": facets, "name": name}


def _d_wish_line(r: dict) -> dict:
    sub = " · ".join(x for x in (r["artist"] if r["kind"] != "artist" else None, r.get("album")) if x)
    return _line(r["title"] or r["artist"], sub or None, None, r["key"], r["kind"])


def _d_wishlist(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import wishlist
    rows = wishlist.items(ctx.data_dir, p.get("kind"), p.get("origin"))
    out = {"total": len(rows), "page": None}
    if values_only:
        return out
    api, href_ = _d_urls(m, p)
    facets = {}
    for f in ("kind", "origin"):
        if f not in p:
            facets[f] = _facet(m, p, f, Counter(r[f] for r in rows), {})
    return {**out, "first": rows[:FIRST], "lines": [_d_wish_line(r) for r in rows[:FIRST]],
            "rule": wishlist.RULES["wishlist"], "rules": {}, "query": "SELECT * FROM wishlist WHERE listed = 1 "
            "ORDER BY added_at DESC", "api": api, "href": href_, "facets": facets, "name": None}


def _d_change_line(c: dict) -> dict:
    return _line(f"#{c['id']} {c['what']}", c["reason"], None, c["id"], c["action"])


def _d_changes(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import wishlist
    rows = wishlist.changes(ctx.data_dir, p.get("action"))
    out = {"total": len(rows), "page": None}
    if values_only:
        return out
    api, href_ = _d_urls(m, p)
    facets = {}
    if "action" not in p:
        facets["action"] = _facet(m, p, "action", Counter(c["action"] for c in rows), {})
    return {**out, "first": rows[:FIRST], "lines": [_d_change_line(c) for c in rows[:FIRST]],
            "rule": wishlist.RULES["changes"], "rules": {}, "query": "SELECT * FROM wishlist_log ORDER BY id DESC",
            "api": api, "href": href_, "facets": facets, "name": None}


# --- DISCOVER (T48): neighbours, their closest tracks, the album of the day, the dig ------------------------------------

def _seed_params(p: dict) -> dict:
    return {k: p[k] for k in ("artist_key", "style") if k in p}


def _d_neighbour_line(r: dict) -> dict:
    if r["by"] == "styles":
        return _line(r["style"], None, "style", r["style"], f"{r['tracks']} of {r['of']}")
    if r["by"] == "sound":
        return _line(r["name"], r["closest"]["title"], "artist", r["artist_key"], f"{r['tracks']} of {r['of']}")
    why = "; ".join(x["text"] or x["code"] for x in r["reasons"])
    return _line(r["name"], why, "artist" if r.get("artist_key") else None, r.get("artist_key") or r["mbid"],
                 f"{r['plays']:,}")


def _d_neighbours(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import neighbours as nb
    rows = nb.neighbour_rows(ctx.conn, _seed_params(p), ctx.tz, p.get("by"))
    out = {"total": len(rows), "page": None}
    if values_only:
        return out
    api, href_ = _d_urls(m, p)
    facets = {}
    if "by" not in p:
        facets["by"] = _facet(m, p, "by", Counter(r["by"] for r in rows), {})
    return {**out, "first": rows[:FIRST], "lines": [_d_neighbour_line(r) for r in rows[:FIRST]],
            "rule": nb.RULES["sound"].format(n=nb.SOUND_N), "rules": {"relations": nb.RULES["relations"]},
            "query": "similar.more_like(con, index, seed, n=50, exclude=bans.get) grouped by artist and kept style; "
                     "mb_artist_pages members, member_of; mb_related artists",
            "api": api, "href": href_, "facets": facets, "name": None}


def _d_close_line(t: dict) -> dict:
    return _line(t["title"], " · ".join(x for x in (t["artist"], t["album"]) if x), "track", t["rating_key"],
                 f"{t['similarity']:.2f}")


def _d_close(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import neighbours as nb
    rows = nb.close_rows(ctx.conn, _seed_params(p), ctx.tz, p.get("near_artist"), p.get("near_style"))
    out = {"total": len(rows), "page": None}
    if values_only:
        return out
    api, href_ = _d_urls(m, p)
    facets = {}
    if "near_artist" not in p and "near_style" not in p:
        facets["near_artist"] = _facet(m, p, "near_artist", Counter(t["artist_key"] for t in rows),
                                       {t["artist_key"]: t["artist"] for t in rows})
    return {**out, "first": rows[:FIRST], "lines": [_d_close_line(t) for t in rows[:FIRST]],
            "rule": nb.RULES["close"], "rules": {"sound": nb.RULES["sound"].format(n=nb.SOUND_N)},
            "query": "similar.more_like(con, index, seed, n=50, exclude=bans.get)['tracks']", "api": api,
            "href": href_, "facets": facets, "name": None}


def _d_day_line(t: dict) -> dict:
    return _line(t["title"], t["album"], "track", t["rating_key"], f"{t['plays']:,}")


def _d_day(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import neighbours as nb
    rows = nb.day_rows(ctx.conn, ctx.tz)
    plays = m.id == "discover.day_plays"
    a = nb.day(ctx.conn, ctx.tz)
    total = sum(t["plays"] for t in rows) if plays else len(rows)
    page = (a["plays"] if plays else a["tracks"]) if a else None
    out = {"total": total, "page": page, "count": len(rows)}
    if values_only:
        return out
    api, href_ = _d_urls(m, p)
    return {**out, "first": rows[:FIRST], "lines": [_d_day_line(t) for t in rows[:FIRST]], "rule": nb.RULES["day"],
            "rules": {}, "query": "discover.album_of_the_day(con, index, track_stats, today, exclude=bans.get)",
            "api": api, "href": href_, "facets": {}, "name": a["album"] if a else None}


def _d_dig_line(t: dict) -> dict:
    return _line(t["title"], " · ".join(x for x in (t["artist"], t["album"]) if x), "track", t["rating_key"], None)


def _d_dig(ctx: Ctx, m: Metric, p: dict, values_only: bool) -> dict:
    from . import neighbours as nb
    rows = nb.dig_rows(ctx.conn)
    out = {"total": len(rows), "page": None}
    if values_only:
        return out
    api, href_ = _d_urls(m, p)
    return {**out, "first": rows[:FIRST], "lines": [_d_dig_line(t) for t in rows[:FIRST]], "rule": nb.RULES["dig"],
            "rules": {}, "query": "SELECT * FROM mixes WHERE kind='dig' ORDER BY id DESC LIMIT 1", "api": api,
            "href": href_, "facets": {}, "name": None}


def discover_rows(conn: sqlite3.Connection, metric_id: str, raw: dict[str, str], default_tz: str | None,
                  offset: int = 0, limit: int = 100, data_dir=None) -> dict:
    """``GET /api/discover/rows/{name}``: every row a DISCOVER number counts, paged, one line each (a story's plays as
    HISTORY's listens): the rows page its "All N rows" opens."""
    from . import discover_page as dp
    m = metric(metric_id)
    if m.module != "D":
        raise UnknownNumber(f"{metric_id!r} is not a DISCOVER number")
    p = parse_params(m, raw)
    limit, offset = max(1, min(int(limit), 500)), max(0, int(offset))
    out = {"metric": m.id, "params": p, "kind": m.kind, "unit": m.unit, "offset": offset, "limit": limit,
           "number": href(m, p), "lines": None, "items": None, "timezone": None, "name": raw.get("name")}
    if m.id == "discover.plays":
        q = dp.plays_rows(conn, p, default_tz)
        rows, tz = q["rows"], q["tz"]
        return {**out, "total": len(rows), "items": [dp.listen_out(r, tz) for r in rows[offset:offset + limit]],
                "timezone": getattr(tz, "key", str(tz)), "name": out["name"] or q["name"]}
    if m.id == "discover.unowned_plays":
        q = dp.unowned_plays_rows(conn, p, default_tz)
        rows, tz = q["rows"], q["tz"]
        return {**out, "total": len(rows), "items": [dp.unowned_listen(r, tz) for r in rows[offset:offset + limit]],
                "timezone": getattr(tz, "key", str(tz)), "name": out["name"] or q["name"]}
    from . import release_tracks as rt, wishlist
    more = {"discover.unowned": (lambda: dp.unowned_rows(conn, p["kind"]), _d_unowned_line),
            "discover.albums": (lambda: rt.album_rows(conn, data_dir, p.get("state")), _d_album_line),
            "discover.gaps": (lambda: rt.gap_rows(conn, data_dir, p.get("album_key")), _d_gap_line),
            "discover.wishlist": (lambda: wishlist.items(data_dir, p.get("kind"), p.get("origin")), _d_wish_line),
            "discover.wishlist_changes": (lambda: wishlist.changes(data_dir, p.get("action")), _d_change_line)}
    from . import neighbours as nb
    more.update({
        "discover.neighbours": (lambda: nb.neighbour_rows(conn, _seed_params(p), default_tz, p.get("by")),
                                _d_neighbour_line),
        "discover.close": (lambda: nb.close_rows(conn, _seed_params(p), default_tz, p.get("near_artist"),
                                                 p.get("near_style")), _d_close_line),
        "discover.day": (lambda: nb.day_rows(conn, default_tz), _d_day_line),
        "discover.day_plays": (lambda: nb.day_rows(conn, default_tz), _d_day_line),
        "discover.dig": (lambda: nb.dig_rows(conn), _d_dig_line)})
    if m.id in more:
        rows_of, line = more[m.id]
        rows = rows_of()
        return {**out, "total": len(rows), "lines": [line(r) for r in rows[offset:offset + limit]]}
    if m.id == "discover.releases":
        rows = dp.release_rows(conn, default_tz, p.get("list"), p.get("artist"))
        lines = [_d_release_line(r) for r in rows[offset:offset + limit]]
    elif m.id == "discover.followed":
        rows = dp.followed_rows(conn, p.get("matched"), p.get("checked"), p.get("due"))
        lines = [_line(r["name"], None, "artist" if r["story"].get("artist_key") else None, r["story"].get("artist_key"),
                       f"{r['plays']:,}") for r in rows[offset:offset + limit]]
    else:
        rows = dp.event_rows(conn, p.get("event"), p.get("scale"), p.get("kind"), p.get("key"), p.get("ongoing"))
        lines = [_d_event_line(e) for e in rows[offset:offset + limit]]
    return {**out, "total": len(rows), "lines": lines}


_TS = {
    "discover.releases": _d_releases, "discover.followed": _d_followed, "discover.events": _d_events,
    "discover.plays": _d_plays, "discover.unowned": _d_unowned, "discover.unowned_plays": _d_unowned_plays,
    "discover.albums": _d_albums, "discover.gaps": _d_gaps, "discover.wishlist": _d_wishlist,
    "discover.wishlist_changes": _d_changes, "discover.neighbours": _d_neighbours, "discover.close": _d_close,
    "discover.day": _d_day, "discover.day_plays": _d_day, "discover.dig": _d_dig,
    "tags.albums": _tag_albums, "tags.artists": _tag_artists, "tags.tracks": _tag_tracks, "tags.plays": _tag_tracks,
    "tags.tags": _tag_list, "tags.proposals": _proposals,
    "tags.sound_tracks": _sound_tracks, "tags.sound_plays": _sound_tracks, "tags.spelling": _spelling,
    "setup.copies": _copies, "setup.files": _copies, "setup.songs": _copies, "setup.match_keys": _copies,
    "setup.matches": _matches, "setup.runs": _runs, "setup.table_rows": _table_rows, "setup.compared": _compared,
}


def _ts_rows(ctx: Ctx, m: Metric, params: dict, values_only: bool = False) -> dict:
    return _TS[m.id](ctx, m, params, values_only)


def _ts_answer(ctx: Ctx, m: Metric, params: dict, name: str | None) -> dict:
    """A TAGS or SETUP number's page (TX3): dispatched by its row kind to the builder beside its rows endpoint."""
    r = _ts_rows(ctx, m, params)
    total, page = r["total"], r["page"]
    value = total if page is None else page
    rows = None
    if not m.rowless:
        rows = {"kind": r.get("kind", m.kind), "api": r["api"], "href": _with_name(r["href"], name),
                "total": r.get("count", total), "sum": total if m.sum else None, "first": r["first"],
                "lines": r["lines"]}
    return {
        **_base(m, params, name or r.get("name")),
        "value": value, "value_from": "rows" if page is None else "page", "adds_up": value == total,
        "rule": r["rule"], "query": r["query"], "query_params": r.get("query_params", []),
        "rules": {k: v for k, v in r["rules"].items() if v and v != r["rule"]}, "timezone": r.get("timezone"),
        "rows": rows, "why": m.why if m.rowless else None,
        "periods": None, "facets": {k: v for k, v in r["facets"].items() if v},
        "elsewhere": _elsewhere(ctx, m, params),
    }


def _with_name(url: str, name: str | None) -> str:
    if not name:
        return url
    return f"{url}{'&' if '?' in url else '?'}{urlencode({'name': name})}"


# P3's copies per server: the live Plex copies, and those matched one to one on each other server.
_P3 = ("every live Plex copy (identity); a server's matched copies are only those matched one to one to an item of "
       "its stored snapshot (file, MusicBrainz IDs, then tags), so the rest is unmatched, each with its reason")
ELSEWHERE["setup.copies"] = [
    (lambda p, s=s: {"server": s, "side": "both"} if not p else None, "setup.matches", _P3)
    for s in ("jellyfin", "navidrome")]
ELSEWHERE["setup.matches"] = [
    (lambda p: {} if set(p) == {"server", "side"} and p["side"] == "both" and p["server"] != "jellyfin-navidrome"
     else None, "setup.copies", _P3)]
