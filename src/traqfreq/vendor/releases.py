"""jimbo-dj's new releases (P7 DISCOVER, T45; docs/specs/p7-new-modules.md, "Built in T45"): the whole of
src/jimbodj/releases.py, copied unchanged at 1d8a7cb (its docstring as a comment below). Never edit the copy; copy it
again when jimbo-dj changes.

It reads the play log (listens, artists, tracks) and writes only mb_artist_pages and mb_artist_names, through the
vendored musicbrainz.artist_page and find_artist, on the connection traqfreq.discover hands it (library.sqlite, only
once the ``discover`` cut-over is owned). ``refresh`` is the ``releases`` job; ``new_releases`` and ``status`` are what
DISCOVER's page reads (T46).
"""
from __future__ import annotations

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/releases.py (the whole file)"

# --- src/jimbodj/releases.py -----------------------------------------------------------------
# """New releases from the artists you play, ranked by how much you play them: a new AFI album comes before
# a new record by someone you've heard once.
#
# The artists followed are everyone in the listening history (every source) with at least MIN_PLAYS plays.
# Each one's whole discography is the MusicBrainz artist page (musicbrainz.artist_page, cached in
# mb_artist_pages), refreshed by the `releases` job more often the more you play them (TIERS). An artist
# only in the history is matched by name (musicbrainz.find_artist, a confident match only); a library
# artist uses Plex's MusicBrainz ID. Releases dated only by year are left out (no way to tell new from old).
#
# Releases already in the library are set aside (`owned`), so the page is what you haven't got yet. A release
# is owned when a library album is from the same MusicBrainz release group (albums.mbid → mb_releases.group_mbid),
# or by the same artist (name or MusicBrainz ID) with the same title once editions are stripped: "Sing the
# Sorrow (Deluxe Edition)", "Sing the Sorrow - 20th Anniversary Remaster" and "Sing the Sorrow" are one album.
# """
import datetime as dt
import json
import logging
import re
import time
from collections.abc import Callable

from . import history, musicbrainz
from .history import _cached, _fold, norm_artist, norm_title

log = logging.getLogger(__name__)

MIN_PLAYS = 3
MAX_FOLLOWED = 2000
# (artists ranked at most this, or with at least this many plays) → check every this many days
TIERS = [(100, None, 7), (None, 25, 14)]
DEFAULT_DAYS = 45
RUN_BUDGET = 50 * 60  # seconds a scheduled run may spend (about 1 request a second); the rest waits a day
OUT_NOW_DAYS = 120
AHEAD_DAYS = 365
NOT_ARTISTS = {"variousartists", "various", "va", "unknownartist", "unknown", "soundtrack", "originalsoundtrack"}


def artist_plays(con) -> list[dict]:
    """Every artist in the history, most played first: {norm, name, plays, last}. `name` is the most
    common spelling. Kept until the next import."""
    def make():
        rows = con.execute(
            "SELECT substr(match_key, 1, instr(match_key, '|') - 1) AS n, artist, COUNT(*) AS plays, MAX(started_at) AS last "
            "FROM listens WHERE counted=1 GROUP BY n, artist").fetchall()
        by: dict[str, dict] = {}
        for r in rows:
            if not r["n"] or r["n"] in NOT_ARTISTS:
                continue
            a = by.setdefault(r["n"], {"norm": r["n"], "name": r["artist"], "plays": 0, "last": 0, "_top": 0})
            a["plays"] += r["plays"]
            a["last"] = max(a["last"], r["last"] or 0)
            if r["plays"] > a["_top"]:
                a["name"], a["_top"] = r["artist"], r["plays"]
        out = sorted(by.values(), key=lambda a: -a["plays"])
        nm = history.names(con)
        for a in out:
            a.pop("_top")
            a["name"] = nm.artists.get(a["norm"], a["name"])
        return {"artists": out}
    return _cached(con, ("artist_plays",), make)["artists"]


def _library_mbids(con) -> dict[str, tuple[str, int]]:
    """norm name → (MusicBrainz ID, artist key) for library artists Plex has an ID for."""
    return {norm_artist(r["title"]): (r["mbid"], r["artist_key"])
            for r in con.execute("SELECT artist_key, title, mbid FROM artists WHERE mbid IS NOT NULL AND mbid != ''")}


def _cached_names(con) -> dict[str, str | None]:
    musicbrainz._ensure_page_schema(con)
    return {r["name"]: r["mbid"] for r in con.execute("SELECT name, mbid FROM mb_artist_names")}


def followed(con) -> list[dict]:
    """The artists watched for releases, most played first, with their rank and MusicBrainz ID (None when
    not looked up yet, or no confident match: `looked_up` says which)."""
    lib, names = _library_mbids(con), _cached_names(con)
    out = []
    for rank, a in enumerate(x for x in artist_plays(con) if x["plays"] >= MIN_PLAYS):
        if rank >= MAX_FOLLOWED:
            break
        mbid = lib.get(a["norm"], (None, None))[0] or names.get(a["norm"])
        out.append({**a, "rank": rank, "mbid": mbid, "looked_up": a["norm"] in lib or a["norm"] in names})
    return out


def check_every(a: dict) -> int:
    """Days between checks of an artist's discography."""
    for max_rank, min_plays, days in TIERS:
        if (max_rank is not None and a["rank"] < max_rank) or (min_plays is not None and a["plays"] >= min_plays):
            return days
    return DEFAULT_DAYS


def _page_ages(con) -> dict[str, tuple[int, int]]:
    """mbid → (fetched_at, page version) of every cached artist page."""
    musicbrainz._ensure_page_schema(con)
    out = {}
    for r in con.execute("SELECT mbid, fetched_at, status, CASE WHEN json_valid(data) THEN json_extract(data, '$.v') END AS v FROM mb_artist_pages"):
        out[r["mbid"]] = (r["fetched_at"], (r["v"] or 1) if r["status"] == "ok" else musicbrainz.PAGE_VERSION)
    return out


def due(con, now: float | None = None) -> list[dict]:
    """Followed artists whose discography is due a check (or who still need matching by name), most
    played first."""
    now = now or time.time()
    ages = _page_ages(con)
    out = []
    for a in followed(con):
        if not a["looked_up"]:
            out.append(a)
            continue
        if not a["mbid"]:
            continue
        at, v = ages.get(a["mbid"], (0, 0))
        if v < musicbrainz.PAGE_VERSION or now - at >= check_every(a) * 86400:
            out.append(a)
    return out


def refresh(con, progress: Callable[[int, int, str], None] | None = None, budget: float = RUN_BUDGET) -> dict:
    """Check every due artist's discography, most played first, until `budget` seconds are spent."""
    if not musicbrainz.enabled():
        return {"checked": 0, "left": 0, "note": "MusicBrainz is off"}
    todo = due(con)
    t0, checked, matched = time.time(), 0, 0
    for i, a in enumerate(todo):
        if time.time() - t0 > budget:
            break
        if progress:
            progress(i, len(todo), a["name"])
        mbid = a["mbid"]
        if not a["looked_up"]:
            mbid = musicbrainz.find_artist(con, a["name"])
            matched += bool(mbid)
        if mbid:
            musicbrainz.artist_page(con, mbid, max_age_days=check_every(a))
            checked += 1
    left = len(due(con))
    return {"checked": checked, "matched": matched, "left": left}


def _date(s: str | None) -> tuple[dt.date, str] | None:
    """A release date and how precise it is ("day" or "month"); None for year-only or no date."""
    if not s or len(s) < 7:
        return None
    try:
        if len(s) >= 10:
            return dt.date.fromisoformat(s[:10]), "day"
        return dt.date(int(s[:4]), int(s[5:7]), 1), "month"
    except ValueError:
        return None


_EDITION = (r"(?:deluxe|expanded|anniversary|remaster(?:ed)?|special|collector'?s|bonus|edition|version|reissue|"
            r"super|limited|complete|definitive|platinum|tour|redux|\d+(?:st|nd|rd|th))")
_NOT_EDITION = r"\b(?:remix|mix|live|demo|instrumental|acoustic|session|bpm|from|feat|ft|with)\b"


def edition_free(title: str | None) -> str:
    """A title without its edition: a bracket, or a part after " - " or ":", that names one ("(Deluxe
    Edition)", " - 20th Anniversary Remaster"), and trailing edition words. A remix, live take or anything
    else in brackets stays (it's a different record), and so does a title that's nothing but edition words."""
    s = _fold(title or "")

    def drop(m: re.Match) -> str:
        part = m.group(0)
        return "" if re.search(rf"\b{_EDITION}\b", part) and not re.search(_NOT_EDITION, part) else part
    s = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", drop, s)
    s = re.sub(r"\s*(?:\s[-\u2013\u2014/]|:)\s+[^:]*$", drop, s)
    s = re.sub(rf"(?:\s+{_EDITION}\b)+\s*$", "", s)
    return re.sub(r"[^a-z0-9]+", "", s) or re.sub(r"[^a-z0-9]+", "", _fold(title or ""))


def _plain(title: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "", _fold(title or ""))


def _owned(con) -> tuple[dict[str, int], dict[tuple[str, str], list[tuple[int, int | None]]]]:
    """What the library has, two ways: release group MBID → album key, and (artist, edition-free title) →
    [(album key, year)], the artist both as a normalised name and as its MusicBrainz ID."""
    groups: dict[str, int] = {}
    names: dict[tuple[str, str], list[tuple[int, int | None]]] = {}
    for r in con.execute(
            "SELECT t.album_key, t.artist, t.album, COALESCE(al.year, MIN(t.year)) AS year, ar.mbid AS artist_mbid, "
            "m.group_mbid FROM tracks t LEFT JOIN albums al ON al.album_key = t.album_key "
            "LEFT JOIN artists ar ON ar.artist_key = t.artist_key "
            "LEFT JOIN mb_releases m ON m.mbid = al.mbid AND m.status = 'ok' "
            "WHERE t.removed_at IS NULL GROUP BY t.album_key"):
        if r["group_mbid"]:
            groups[r["group_mbid"]] = r["album_key"]
        title = edition_free(r["album"])
        for who in {norm_artist(r["artist"]), r["artist_mbid"]} - {None, ""}:
            names.setdefault((who, title), []).append((r["album_key"], r["year"]))
    return groups, names


def _owned_key(groups, names, g: dict, artists: list[str], year: int) -> int | None:
    """The library album a release group is, if any. By release group first; then by artist and title with
    editions stripped. A title that had no edition to strip must match the year too (give or take one), so
    this year's self-titled album isn't the one from 1994."""
    if g["mbid"] in groups:
        return groups[g["mbid"]]
    title = edition_free(g["title"])
    strict = title == _plain(g["title"])
    for who in artists:
        for key, y in names.get((who, title), []):
            if not strict or (y and abs(y - year) <= 1):
                return key
    return None


_released: dict = {}


def new_releases(con, today: dt.date | None = None, out_now_days: int = OUT_NOW_DAYS, ahead_days: int = AHEAD_DAYS) -> dict:
    """Releases from followed artists out in the last `out_now_days` days, and those dated up to
    `ahead_days` ahead, that the library doesn't have yet. Each list is most-played artist first, then newest
    (soonest for coming up). The ones it has are in `owned` (with their album key, `upcoming` saying which
    list they'd be in). Kept until an artist page is fetched, the history or library changes or the day turns."""
    from .db import get_meta
    today = today or dt.date.today()
    musicbrainz._ensure_page_schema(con)
    key = (tuple(con.execute("SELECT MAX(fetched_at), COUNT(*) FROM mb_artist_pages").fetchone()), get_meta(con, "history_version"),
           tuple(con.execute("SELECT COUNT(*), MAX(added_at) FROM tracks WHERE removed_at IS NULL").fetchone()),
           tuple(con.execute("SELECT COUNT(group_mbid), MAX(fetched_at) FROM mb_releases").fetchone()),
           today.isoformat(), out_now_days, ahead_days)
    if key not in _released:
        _released.clear()
        _released[key] = _new_releases(con, today, out_now_days, ahead_days)
    return _released[key]


def _new_releases(con, today: dt.date, out_now_days: int, ahead_days: int) -> dict:
    fol = [a for a in followed(con) if a["mbid"]]
    by_mbid = {a["mbid"]: a for a in fol}
    groups, names = _owned(con)
    out_now, coming, owned = [], [], []
    if by_mbid:
        rows = con.execute(
            "SELECT mbid, data FROM mb_artist_pages WHERE status='ok' AND mbid IN (SELECT value FROM json_each(?))",
            (json.dumps(list(by_mbid)),)).fetchall()
        seen: set[str] = set()
        for r in sorted(rows, key=lambda r: -by_mbid[r["mbid"]]["plays"]):  # a shared release goes to the most played artist
            a = by_mbid[r["mbid"]]
            page = json.loads(r["data"])
            for g in page.get("discography") or []:
                d = _date(g.get("first_release"))
                if not d:
                    continue
                day, precision = d
                age = (today - day).days
                if not (-ahead_days <= age <= out_now_days) or g["mbid"] in seen:
                    continue
                seen.add(g["mbid"])
                item = {"mbid": g["mbid"], "title": g["title"], "type": g.get("type"), "secondary": g.get("secondary") or [],
                        "date": g["first_release"], "precision": precision, "artist": page.get("name") or a["name"],
                        "artist_mbid": r["mbid"], "artist_plays": a["plays"], "artist_rank": a["rank"],
                        "upcoming": day > today}
                item["album_key"] = _owned_key(groups, names, g, [a["norm"], r["mbid"], norm_artist(page.get("name"))], day.year)
                (owned if item["album_key"] else coming if item["upcoming"] else out_now).append(item)
    out_now.sort(key=lambda x: x["date"], reverse=True)   # newest first within an artist (the sort is stable)
    out_now.sort(key=lambda x: -x["artist_plays"])
    coming.sort(key=lambda x: (-x["artist_plays"], x["date"]))
    owned.sort(key=lambda x: (x["upcoming"], -x["artist_plays"], x["date"]))
    return {"out_now": out_now, "coming_up": coming, "owned": owned, "out_now_days": out_now_days, "ahead_days": ahead_days}


def status(con) -> dict:
    fol = followed(con)
    ages = _page_ages(con)
    checked = sum(1 for a in fol if a["mbid"] and ages.get(a["mbid"], (0, 0))[1] >= musicbrainz.PAGE_VERSION)
    return {"followed": len(fol), "matched": sum(1 for a in fol if a["mbid"]), "checked": checked,
            "due": len(due(con)), "min_plays": MIN_PLAYS, "enabled": musicbrainz.enabled()}
