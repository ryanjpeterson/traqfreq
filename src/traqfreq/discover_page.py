"""T46, P7 DISCOVER: the DISCOVER page (docs/specs/p7-new-modules.md, "Built in T46"). Read-only: nothing here writes.

What jimbo-dj's routes answer (read at 1d8a7cb, ``git show`` only), on traqfreq's reading connection (``own.reader``:
DISCOVER's caches are jimbo-dj's until cut-over 8 copies them, traqfreq's after):

- **New releases** (``GET /api/releases``: ``releases.new_releases`` and ``releases.status``, vendored unchanged): out
  now (the last 120 days), coming soon (up to a year ahead) and the ones already in the library, most played artist
  first. Each release says which artist it is (the library's, or the history's by its normalised name) so the page
  links to its artist and to its plays.
- **The journey** (``GET /api/journey``: ``journey.load``, vendored unchanged): phases, eras and firsts, newest first,
  and what's happening now. Each event says whose story it opens.
- **A story** (jimbo-dj's artist, album, song and style pages' ``story``: ``story.moments`` over the page's own listens
  and ``journey.for_item``): an artist (a library artist by key, as LIBRARY's artist page counts its listens, or one
  only in the history by its normalised name), an album and a song (every copy, as LIBRARY's song history), and an
  analyzer style (the live tracks keeping it, as TAGS' style page chooses them). Every moment opens its plays.

PX: DISCOVER's numbers are four metrics (``numbers.REGISTRY``, module D), each counted from the rows built here:
``discover.releases``, ``discover.followed``, ``discover.events`` and ``discover.plays`` (a story's listens, narrowed
to a moment's day, month, year or span). "Today" is the listening time zone's, from ``time.time()``.

Reading never creates a table: before jimbo-dj (or cut-over 8) made DISCOVER's caches, each part says it isn't there.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import time
from collections import Counter

from . import entities, history, legacy, library, tagpages, tags
from .vendor import journey, musicbrainz, releases, story
from .vendor import jimbodj_pages as jp
from .vendor.jimbodj_history import norm_artist, norm_title
from .sources import SOURCES

RELEASE_TABLES = ("mb_artist_pages", "mb_artist_names", "listens", "tracks", "artists")
JOURNEY_TABLES = ("journey_events", "meta")
SUBJECTS = ("artist_key", "artist", "album_key", "track", "style")
LISTS = ("out_now", "coming_up", "owned")
EVENTS = ("phase", "first")
KINDS = ("artist", "album", "track", "family", "style")
SCALES = ("phase", "era")

RULES = {
    "releases": "release groups on each followed artist's MusicBrainz page (cached in mb_artist_pages), dated to the "
                "month or day, first released in the last {out} days (out now) or up to {ahead} days ahead (coming "
                "soon); one already in the library (same release group, or same artist and title without its edition) "
                "is owned. Most played artist first (releases.new_releases, vendored)",
    "followed": "every artist in the history with at least {min} counted plays, most played first, up to 2,000; "
                "matched: a MusicBrainz ID (Plex's, or a confident name match); checked: its page read at the current "
                "version; due: a check is due (releases.followed, status, due, vendored)",
    "events": "journey_events: phases (a stretch when one artist, album, song, genre family or style took a much "
              "bigger share of your plays than usual; 13 weeks or more is an era) and firsts (when a genre, style or "
              "big artist first became a habit), newest first (journey.load, vendored)",
    "plays": "the counted listens of {what} (jimbo-dj's {page}), in the listening time zone",
    "phase_plays": "a phase's plays and share are its own row's values (journey_events.plays, .share): the journey "
                   "counts each play in a week, a style's plays outside the library by the styles most of the "
                   "artist's tracks have, so they are the journey's, not a filter of listens",
}
SUBJECT_WORDS = {
    "artist_key": ("this library artist: by its name, plus those matched to its tracks", "artist page"),
    "artist": ("this artist: every listen whose match key starts with its normalised name", "artist page"),
    "album_key": ("this album's exact copies", "album page"),
    "track": ("every copy of this song", "song page"),
    "style": ("the live tracks keeping this analyzer style", "style page"),
}


class NotReady(LookupError):
    """DISCOVER's cache for this part isn't there yet (jimbo-dj hasn't made it, or cut-over 8 hasn't copied it)."""


class NotFound(LookupError):
    """No such artist, album, song or style."""


# --- what's there --------------------------------------------------------------------------------------------------

def ready(conn: sqlite3.Connection) -> dict:
    have = legacy.table_names(conn)
    return {"releases": all(t in have for t in RELEASE_TABLES), "journey": all(t in have for t in JOURNEY_TABLES)}


def today_in(tz) -> dt.date:
    return dt.datetime.fromtimestamp(time.time(), tz).date()


def _need(conn: sqlite3.Connection, part: str) -> None:
    if not ready(conn)[part]:
        tables = RELEASE_TABLES if part == "releases" else JOURNEY_TABLES
        raise NotReady(f"no {part} yet: {', '.join(t for t in tables if t not in legacy.table_names(conn))} "
                       "not made (jimbo-dj makes them; cut-over 8 copies them)")


def _artists(conn: sqlite3.Connection) -> tuple[dict[str, int], dict[str, int]]:
    """Library artists with a live track: normalised name → artist key, MusicBrainz ID → artist key."""
    by_norm: dict[str, int] = {}
    by_mbid: dict[str, int] = {}
    for r in conn.execute("SELECT a.artist_key, a.title, a.mbid FROM artists a WHERE EXISTS (SELECT 1 FROM tracks t "
                          "WHERE t.artist_key = a.artist_key AND t.removed_at IS NULL) ORDER BY a.artist_key"):
        by_norm.setdefault(norm_artist(r["title"]), r["artist_key"])
        if r["mbid"]:
            by_mbid.setdefault(r["mbid"], r["artist_key"])
    return by_norm, by_mbid


def artist_subject(conn: sqlite3.Connection, norm: str, mbid: str | None = None, lib=None) -> dict:
    """The story of an artist known by its normalised name: the library artist's (its key) when there is one."""
    by_norm, by_mbid = lib or _artists(conn)
    key = by_norm.get(norm) or (by_mbid.get(mbid) if mbid else None)
    return {"artist_key": key} if key else {"artist": norm}


# --- new releases --------------------------------------------------------------------------------------------------

def _release_list(conn: sqlite3.Connection, default_tz: str | None) -> dict:
    _need(conn, "releases")
    tz = history.listen_tz(conn, default_tz)
    today = today_in(tz)
    new = releases.new_releases(conn, today=today)
    followed = {a["mbid"]: a for a in releases.followed(conn) if a["mbid"]}
    lib = _artists(conn)
    out: dict = {k: [] for k in LISTS}
    for k in LISTS:
        for r in new[k]:
            a = followed.get(r["artist_mbid"])
            norm = a["norm"] if a else norm_artist(r["artist"])
            out[k].append({**r, "list": k, "artist_norm": norm, "story": artist_subject(conn, norm, r["artist_mbid"], lib),
                           "wish": f"album:{norm}|{norm_title(r['title'])}"})  # T47: its wishlist key
    return {"today": today.isoformat(), "lists": out, "out_now_days": new["out_now_days"],
            "ahead_days": new["ahead_days"]}


def release_rows(conn: sqlite3.Connection, default_tz: str | None, which: str | None = None,
                 artist: str | None = None) -> list[dict]:
    """PX: ``discover.releases``' rows: one list (or all three), one artist's (its normalised name) or all."""
    if which is not None and which not in LISTS:
        raise ValueError(f"list is one of {', '.join(LISTS)}")
    if not ready(conn)["releases"]:
        return []  # before cut-over 8 copies the caches: nothing counted yet (the page says so)
    got = _release_list(conn, default_tz)
    rows = [r for k in LISTS if which in (None, k) for r in got["lists"][k]]
    return [r for r in rows if artist is None or r["artist_norm"] == artist]


def followed_rows(conn: sqlite3.Connection, matched: bool | None = None, checked: bool | None = None,
                  due: bool | None = None) -> list[dict]:
    """PX: ``discover.followed``' rows: the artists watched for releases, each matched, checked and due or not, as
    ``releases.status`` counts them."""
    if not ready(conn)["releases"]:
        return []
    ages = releases._page_ages(conn)
    due_now = {a["norm"] for a in releases.due(conn)}
    lib = _artists(conn)
    out = []
    for a in releases.followed(conn):
        row = {**a, "matched": bool(a["mbid"]), "due": a["norm"] in due_now,
               "checked": bool(a["mbid"]) and ages.get(a["mbid"], (0, 0))[1] >= musicbrainz.PAGE_VERSION,
               "story": artist_subject(conn, a["norm"], a["mbid"], lib)}
        if all(want is None or row[k] == want for k, want in (("matched", matched), ("checked", checked), ("due", due))):
            out.append(row)
    return out


def releases_page(conn: sqlite3.Connection, default_tz: str | None) -> dict:
    """``GET /api/discover/releases``: jimbo-dj's ``GET /api/releases``, each release with its artist's story."""
    got = _release_list(conn, default_tz)
    st = releases.status(conn)
    return {**got["lists"], "today": got["today"], "out_now_days": got["out_now_days"], "ahead_days": got["ahead_days"],
            "status": {k: st[k] for k in ("followed", "matched", "checked", "due", "min_plays", "enabled")},
            "rules": {"releases": RULES["releases"].format(out=got["out_now_days"], ahead=got["ahead_days"]),
                      "followed": RULES["followed"].format(min=st["min_plays"])}}


# --- the journey ---------------------------------------------------------------------------------------------------

def _event_subject(conn: sqlite3.Connection, e: dict, lib, lib_keys: dict) -> dict | None:
    """Whose story an event opens: the thing's own when it has one, else its artist's; None for a genre family."""
    link = e.get("link") or {}
    if e["kind"] == "artist":
        return artist_subject(conn, e["key"], None, lib)
    if e["kind"] == "album":
        key = link.get("album_key")
        if key and key in lib_keys["albums"]:
            return {"album_key": int(key)}
    if e["kind"] == "track":
        rk = lib_keys["matches"].get(e["key"])
        if rk:
            return {"track": rk}
    if e["kind"] in ("album", "track"):
        return artist_subject(conn, norm_artist(e["sub"] or link.get("artist")), None, lib) if (e["sub"] or link.get("artist")) else None
    if e["kind"] == "style":
        return {"style": e["key"]} if e["key"].lower() in lib_keys["styles"] else None
    return None


def _lib_keys(conn: sqlite3.Connection, events: list[dict]) -> dict:
    albums = {r[0] for r in conn.execute("SELECT DISTINCT album_key FROM tracks WHERE removed_at IS NULL")}
    mks = [e["key"] for e in events if e["kind"] == "track"]
    matches: dict[str, int] = {}
    if mks and "listen_matches" in legacy.table_names(conn):
        for mk, rk in conn.execute("SELECT m.match_key, m.rating_key FROM listen_matches m JOIN tracks t ON "
                                   "t.rating_key = m.rating_key AND t.removed_at IS NULL WHERE m.match_key IN "
                                   "(SELECT value FROM json_each(?))", (json.dumps(mks),)):
            matches.setdefault(mk, rk)
    styles: set[str] = set()
    if any(e["kind"] == "style" for e in events):
        try:
            lib, _ = tags._ready(conn)
            styles = set(tagpages.sound_sets(conn, lib)["style"])
        except (tags.NotFound, library.NoLibrary):
            styles = set()
    return {"albums": albums, "matches": matches, "styles": styles}


def _events(conn: sqlite3.Connection, items: list[dict] | None = None) -> list[dict]:
    _need(conn, "journey")
    have = legacy.table_names(conn)
    if items is None:
        items = journey.load(conn)["events"] if "journey_events" in have else []
    lib = _artists(conn)
    keys = _lib_keys(conn, items)
    return [{**e, "story": _event_subject(conn, e, lib, keys)} for e in items]


def event_rows(conn: sqlite3.Connection, event: str | None = None, scale: str | None = None, kind: str | None = None,
               key: str | None = None, ongoing: bool | None = None) -> list[dict]:
    """PX: ``discover.events``' rows: the journey's events, newest first, narrowed by what they are."""
    for name, v, allowed in (("event", event, EVENTS), ("scale", scale, SCALES), ("kind", kind, KINDS)):
        if v is not None and v not in allowed:
            raise ValueError(f"{name} is one of {', '.join(allowed)}")
    if not ready(conn)["journey"]:
        return []
    return [e for e in _events(conn)
            if (event is None or e["event"] == event) and (scale is None or e["scale"] == scale)
            and (kind is None or e["kind"] == kind) and (key is None or e["key"] == key)
            and (ongoing is None or e["ongoing"] == ongoing)]


def journey_page(conn: sqlite3.Connection) -> dict:
    """``GET /api/discover/journey``: jimbo-dj's ``GET /api/journey``, each event with the story it opens."""
    _need(conn, "journey")
    page = journey.load(conn)
    events = _events(conn, page["events"])
    return {"events": events, "now": [e for e in events if e["ongoing"]], "built_at": page["built_at"],
            "seconds": page["seconds"],
            "counts": {"phases": sum(e["event"] == "phase" for e in events),
                       "eras": sum(e["scale"] == "era" for e in events),
                       "firsts": sum(e["event"] == "first" for e in events),
                       "now": sum(bool(e["ongoing"]) for e in events)},
            "rules": {"events": RULES["events"], "phase_plays": RULES["phase_plays"]}}


# --- a story -------------------------------------------------------------------------------------------------------

def subject_of(params: dict) -> tuple[str, object]:
    """The one subject a story (and its plays) is about: (param, value)."""
    given = [(k, params[k]) for k in SUBJECTS if params.get(k) not in (None, "")]
    if len(given) != 1:
        raise ValueError(f"give one of {', '.join(SUBJECTS)}")
    return given[0]


def _story_rows(conn: sqlite3.Connection, param: str, value, default_tz: str | None) -> dict:
    """The listens a story is told from, as the subject's own page counts them, and what it is."""
    tz = history.listen_tz(conn, default_tz)
    if param == "artist_key":
        try:
            what, _, _, rows = entities.plays_rows(conn, artist=int(value), default_tz=default_tz)
        except entities.NotFound as e:
            raise NotFound(str(e)) from e
        return {"kind": "artist", "name": what["name"], "sub": None, "rows": rows, "tz": tz,
                "page": {"artist": int(value)}, "journey": what["name"]}
    if param == "artist":
        norm = str(value)
        rows = jp._listens(conn, "l.match_key >= ? AND l.match_key < ?", [norm + "|", norm + "}"]) if \
            {"listens", "listen_matches"} <= legacy.table_names(conn) else []
        if not rows:
            raise NotFound(f"no plays of an artist {norm!r}")
        nm = history_names(conn)
        name = nm.get(norm) or Counter(r["artist"] for r in rows).most_common(1)[0][0]
        return {"kind": "artist", "name": name, "sub": None, "rows": rows, "tz": tz, "page": None, "journey": norm}
    if param == "album_key":
        try:
            what, _, _, rows = entities.plays_rows(conn, album=int(value), default_tz=default_tz)
        except entities.NotFound as e:
            raise NotFound(str(e)) from e
        r = conn.execute("SELECT album, artist FROM tracks WHERE album_key = ? AND removed_at IS NULL LIMIT 1",
                         (int(value),)).fetchone()
        n = conn.execute("SELECT COUNT(*) FROM tracks WHERE album_key = ? AND removed_at IS NULL", (int(value),)).fetchone()[0]
        return {"kind": "album", "name": r["album"], "sub": r["artist"], "rows": rows, "tz": tz,
                "page": {"album": int(value)}, "tracks": n,
                "journey": {str(int(value)), f"{norm_artist(r['artist'])}|{norm_title(r['album'])}"}}
    if param == "track":
        try:
            what, _, _, rows = entities.plays_rows(conn, track=int(value), song=True, default_tz=default_tz)
        except entities.NotFound as e:
            raise NotFound(str(e)) from e
        r = conn.execute("SELECT title, artist FROM tracks WHERE rating_key = ?", (int(value),)).fetchone()
        return {"kind": "track", "name": r["title"], "sub": r["artist"], "rows": rows, "tz": tz,
                "page": {"track": int(value), "song": "true"}, "journey": {x["match_key"] for x in rows if x["match_key"]}}
    if param == "style":
        try:
            q = tagpages.sound_rows(conn, "style", str(value), default_tz)
        except tags.NotFound as e:
            raise NotFound(str(e)) from e
        keys = [r["rating_key"] for r in q["rows"]]
        rows = entities._keys_rows(conn, keys)
        return {"kind": "style", "name": q["name"], "sub": None, "rows": rows, "tz": tz, "page": None,
                "journey": q["name"]}
    raise ValueError(f"no subject {param!r}")


def history_names(conn: sqlite3.Connection) -> dict[str, str]:
    from .vendor import history as vh
    try:
        return vh.names(conn).artists
    except sqlite3.Error:
        return {}


def _local_day(ts: float, tz) -> dt.date:
    return dt.datetime.fromtimestamp(ts, tz).date()


def _bounds(day: dt.date, tz) -> int:
    return int(dt.datetime(day.year, day.month, day.day, tzinfo=tz).timestamp())


def _moment_params(m: dict, days: set[dt.date], tz) -> dict:
    """What a moment's plays are: its day, month or year (a period), or a streak's days (a span)."""
    link = m.get("link") or {}
    if m["type"] == "streak":
        d0 = dt.date.fromisoformat(m["date"])
        d1 = d0
        while d1 + dt.timedelta(days=1) in days:
            d1 += dt.timedelta(days=1)
        return {"start": _bounds(d0, tz), "end": _bounds(d1 + dt.timedelta(days=1), tz)}
    if "month" in link:
        return {"period": f"{link['year']:04d}-{link['month']:02d}"}
    if "year" in link and "day" not in link:
        return {"period": f"{link['year']:04d}"}
    return {"period": m["date"]}


def narrow(rows: list, tz, period: str | None = None, start: int | None = None, end: int | None = None) -> list:
    """A story's listens on a day (YYYY-MM-DD), in a month (YYYY-MM) or year (YYYY), in the listening time zone, or
    between two instants (epoch seconds, end not included)."""
    out = rows
    if period is not None:
        if len(period) not in (4, 7, 10):
            raise ValueError("period is YYYY, YYYY-MM or YYYY-MM-DD")
        out = [r for r in out if _local_day(r["started_at"], tz).isoformat()[:len(period)] == period]
    if start is not None:
        out = [r for r in out if r["started_at"] >= start]
    if end is not None:
        out = [r for r in out if r["started_at"] < end]
    return out


def plays_rows(conn: sqlite3.Connection, params: dict, default_tz: str | None) -> dict:
    """PX: ``discover.plays``' rows: a story's listens (newest first), narrowed to a period or a span."""
    param, value = subject_of(params)
    s = _story_rows(conn, param, value, default_tz)
    rows = narrow(s["rows"], s["tz"], params.get("period"), params.get("start"), params.get("end"))
    rows = sorted(rows, key=lambda r: -r["started_at"])
    what, page = SUBJECT_WORDS[param]
    return {**s, "rows": rows, "param": param, "value": value,
            "rule": RULES["plays"].format(what=what, page=page)}


def listen_out(r, tz) -> dict:
    """One listen as HISTORY's rows show it."""
    return {"id": None, "source": r["source"], "started_at": legacy._iso(r["started_at"]), "ms_played": None,
            "artist": r["artist"], "title": r["lib_title"] or r["title"], "album": r["album"], "dup_of": None,
            "rating_key": r["rk"], "source_name": SOURCES.get(r["source"], r["source"])}


def story_page(conn: sqlite3.Connection, params: dict, default_tz: str | None) -> dict:
    """``GET /api/discover/story?<one subject>``: jimbo-dj's ``story`` of an artist, album, song or style: its dated
    moments (story.moments over its listens) and its phases and firsts (journey.for_item), each opening its plays."""
    param, value = subject_of(params)
    s = _story_rows(conn, param, value, default_tz)
    tz, rows = s["tz"], s["rows"]
    today = today_in(tz)
    moments = story.moments(rows, tz, s["kind"], tracks=s.get("tracks"), today=today)
    days = {_local_day(r["started_at"], tz) for r in rows}
    for m in moments:
        m["plays"] = {param: value, **_moment_params(m, days, tz)}
        m["value"] = len(narrow(rows, tz, m["plays"].get("period"), m["plays"].get("start"), m["plays"].get("end")))
    phases: list[dict] = []
    if ready(conn)["journey"]:
        kind = "track" if s["kind"] == "track" else s["kind"]
        phases = _events(conn, journey.for_item(conn, kind, s["journey"]))
    first = min((r["started_at"] for r in rows), default=None)
    last = max((r["started_at"] for r in rows), default=None)
    what, page = SUBJECT_WORDS[param]
    return {"subject": {"param": param, "value": value, "kind": s["kind"], "name": s["name"], "sub": s["sub"],
                        "page": s["page"]},
            "plays": len(rows), "first": _local_day(first, tz).isoformat() if first else None,
            "last": _local_day(last, tz).isoformat() if last else None, "today": today.isoformat(),
            "timezone": getattr(tz, "key", str(tz)), "moments": list(reversed(moments)), "phases": phases,
            "rules": {"plays": RULES["plays"].format(what=what, page=page), "phase_plays": RULES["phase_plays"]}}


# --- T47: played not owned ---------------------------------------------------------------------------------------------
# jimbo-dj's "Not in your library" (pages.missing, vendored unchanged: vendor/missing.py) lists the most played first
# (100, as its GET /api/history/missing). For PX each item also needs its key and its plays' rows, which the copy
# doesn't return: ``_unowned`` walks the same listens the same way (the copy's query and rules) keeping the keys, and
# tests/test_discover_wishlist.py checks its lists are the copy's, item for item.

UNOWNED_KINDS = ("artist", "album", "track")
UNOWNED_LIMIT = 100
UNOWNED_SQL = ("SELECT l.id, l.source, l.artist, l.title, l.album, l.match_key, l.started_at FROM listens l "
               "LEFT JOIN listen_matches m ON m.match_key = l.match_key "
               "WHERE l.counted=1 AND l.rating_key IS NULL AND m.rating_key IS NULL")
RULES.update({
    "unowned": "what you've played that isn't in the library (jimbo-dj's pages.missing, vendored): the counted listens "
               "that matched no library track; an artist with no live track is not owned, an album not owned is one "
               "no live album has (same artist and title, normalised), most played first",
    "unowned_plays": "the counted listens that matched no library track (a listen's own track, or its match key's): "
                     "{what}",
})
UNOWNED_WORDS = {"artist": "by this artist", "album": "on this album", "song": "of this song", None: "all of them"}


def _unowned_ready(conn: sqlite3.Connection) -> bool:
    return {"listens", "listen_matches", "tracks"} <= legacy.table_names(conn)


def _unowned(conn: sqlite3.Connection) -> dict:
    """pages.missing's counts, keyed: artists by normalised name, albums by (name, title), songs by match key."""
    from .vendor.missing import norm_artist as na_, norm_title as nt_
    lib_artists = set()
    for r in conn.execute("SELECT DISTINCT artist FROM tracks WHERE removed_at IS NULL UNION SELECT DISTINCT "
                          "track_artist FROM tracks WHERE removed_at IS NULL"):
        if r[0]:
            lib_artists.add(na_(r[0]))
    owned_albums = {(na_(r[0]), nt_(r[1])) for r in conn.execute(
        "SELECT artist, album FROM tracks WHERE removed_at IS NULL GROUP BY album_key")}
    artists, artist_names, songs, song_meta, albums, album_meta = Counter(), {}, Counter(), {}, Counter(), {}
    first, last = {}, {}
    for r in conn.execute(UNOWNED_SQL):
        na = r["match_key"].split("|", 1)[0]
        if not na:
            continue
        if na not in lib_artists:
            artists[na] += 1
            artist_names.setdefault(na, Counter())[r["artist"]] += 1
            first[na] = min(first.get(na, r["started_at"]), r["started_at"])
            last[na] = max(last.get(na, 0), r["started_at"])
        songs[r["match_key"]] += 1
        song_meta.setdefault(r["match_key"], (r["artist"], r["title"], na in lib_artists))
        if r["album"]:
            ak = (na, nt_(r["album"]))
            if ak not in owned_albums and ak[1]:
                albums[ak] += 1
                album_meta.setdefault(ak, (r["artist"], r["album"], na in lib_artists))
    return {
        "artist": [{"kind": "artist", "key": a, "name": artist_names[a].most_common(1)[0][0], "artist": None,
                    "plays": n, "first": first[a], "last": last[a], "artist_in_library": False,
                    "params": {"artist": a}, "wish": f"artist:{a}"} for a, n in artists.most_common()],
        "album": [{"kind": "album", "key": f"{k[0]}|{k[1]}", "name": album_meta[k][1], "artist": album_meta[k][0],
                   "plays": n, "artist_in_library": album_meta[k][2], "params": {"album": f"{k[0]}|{k[1]}"},
                   "wish": f"album:{k[0]}|{k[1]}"} for k, n in albums.most_common()],
        "track": [{"kind": "track", "key": k, "name": song_meta[k][1], "artist": song_meta[k][0], "plays": n,
                   "artist_in_library": song_meta[k][2], "params": {"song": k}, "wish": f"track:{k}"}
                  for k, n in songs.most_common()],
        "plays": sum(songs.values()),
    }


def unowned_rows(conn: sqlite3.Connection, kind: str) -> list[dict]:
    """PX: ``discover.unowned``' rows: every artist, album or song played and not owned, most played first."""
    if kind not in UNOWNED_KINDS:
        raise ValueError(f"kind is one of {', '.join(UNOWNED_KINDS)}")
    if not _unowned_ready(conn):
        return []
    return _unowned(conn)[kind]


def unowned_page(conn: sqlite3.Connection, limit: int = UNOWNED_LIMIT) -> dict:
    """``GET /api/discover/unowned``: jimbo-dj's ``GET /api/history/missing`` (the most played 100 of each), each item
    with its key, its plays' params and its wishlist key, and the totals."""
    if not _unowned_ready(conn):
        raise NotReady("no play log yet: listens and listen_matches not there")
    u = _unowned(conn)
    return {"artists": u["artist"][:limit], "albums": u["album"][:limit], "tracks": u["track"][:limit], "limit": limit,
            "totals": {"artists": len(u["artist"]), "albums": len(u["album"]), "tracks": len(u["track"]),
                       "plays": u["plays"]},
            "rules": {"unowned": RULES["unowned"]}}


def unowned_plays_rows(conn: sqlite3.Connection, params: dict, default_tz: str | None) -> dict:
    """PX: ``discover.unowned_plays``' rows: the listens played and not owned (all of them, an artist's by normalised
    name, an album's by "name|title", a song's by match key), newest first, as HISTORY's rows."""
    from .vendor.missing import norm_title as nt_
    given = [k for k in ("artist", "album", "song") if params.get(k)]
    if len(given) > 1:
        raise ValueError("give one of artist, album or song, or none")
    tz = history.listen_tz(conn, default_tz)
    if not _unowned_ready(conn):
        return {"rows": [], "tz": tz, "rule": RULES["unowned_plays"].format(what=UNOWNED_WORDS[None]), "name": None}
    owned_albums: set = set()
    if "album" in params:
        owned_albums = {(norm_artist(r[0]), nt_(r[1])) for r in conn.execute(
            "SELECT artist, album FROM tracks WHERE removed_at IS NULL GROUP BY album_key")}
    rows, names = [], Counter()
    for r in conn.execute(UNOWNED_SQL + " ORDER BY l.started_at DESC, l.id DESC"):
        na = r["match_key"].split("|", 1)[0]
        if not na:
            continue
        if "artist" in params and na != params["artist"]:
            continue
        if "song" in params and r["match_key"] != params["song"]:
            continue
        if "album" in params:
            if not r["album"]:
                continue
            ak = (na, nt_(r["album"]))
            if f"{ak[0]}|{ak[1]}" != params["album"] or ak in owned_albums or not ak[1]:
                continue
            names[r["album"]] += 1
        elif "song" in params:
            names[r["title"]] += 1
        else:
            names[r["artist"]] += 1
        rows.append(r)
    word = given[0] if given else None
    name = names.most_common(1)[0][0] if given and names else None
    return {"rows": rows, "tz": tz, "rule": RULES["unowned_plays"].format(what=UNOWNED_WORDS[word]), "name": name}


def unowned_listen(r, tz) -> dict:
    """One listen played and not owned, as HISTORY's rows show it."""
    return {"id": r["id"], "source": r["source"], "started_at": legacy._iso(r["started_at"]), "ms_played": None,
            "artist": r["artist"], "title": r["title"], "album": r["album"], "dup_of": None, "rating_key": None,
            "source_name": SOURCES.get(r["source"], r["source"])}
