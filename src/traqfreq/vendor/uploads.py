"""jimbo-dj's history uploads, for P6 cut-over 2 (T32, docs/specs/t29-cutovers.md): Spotify's Extended Streaming History
(``spotify_rows``, ``import_spotify``), Apple Music's privacy export (``applemusic_kind``, ``applemusic_activity_rows``,
``applemusic_daily_rows``, ``_fill_artists``, ``_drop_covered_daily``, ``import_applemusic``, ``fix_applemusic_utc``,
``APPLEMUSIC_NOT_MUSIC``) and Last.fm exports (``lastfm_rows``, ``import_lastfm_files``), with the helpers they use
(``_iso``, ``_int``, ``_csv``, ``TIMEZONES``, ``listen_tz``) and, from T34, ``set_listen_tz`` (the listening time zone
setting; it calls vendor/playlog.py's ``_bump``), copied unchanged from jimbo-dj's history.py at 1d8a7cb.
Never edit the copies; copy them again when jimbo-dj changes.

What they call comes from the copies already here (vendor/playlog.py: ``_insert``, ``_finish_import``, ``dedupe``,
``rematch``, ``ensure_schema`` (a stand-in that does nothing); vendor/jimbodj_history.py: ``norm_title``) and jimbo-dj's
``schedule.tz`` (copied unchanged from schedule.py, under a class of that name).

They write the connection they're given. traqfreq hands them only ``db.connect(own.path(...))``, which opens
library.sqlite and refuses unless the ``plex`` cut-over is owned (traqfreq.imports is the only caller). jimbo-dj's
database is never written. Only the columns jimbo-dj's code names are read from a file: never Spotify's ip_addr,
platform or conn_country, never Apple's IP, device or location columns.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import os
import re
import sqlite3
from collections.abc import Iterable
from zoneinfo import ZoneInfo

from .jimbodj_history import norm_title
from .playlog import _bump, _finish_import, _insert, dedupe, ensure_schema, rematch

VENDORED_FROM = ("jimbo-dj 1d8a7cb src/jimbodj/history.py (TIMEZONES, listen_tz, set_listen_tz, APPLEMUSIC_NOT_MUSIC, "
                 "fix_applemusic_utc, _iso, spotify_rows, import_spotify, lastfm_rows, import_lastfm_files, _int, _csv, "
                 "applemusic_kind, applemusic_activity_rows, applemusic_daily_rows, _fill_artists, _drop_covered_daily, "
                 "import_applemusic); src/jimbodj/schedule.py (tz)")


# --- src/jimbodj/schedule.py (tz, copied unchanged at 1d8a7cb, under its module name) ----------------------
class schedule:  # noqa: N801 - jimbo-dj's module name, so listen_tz reads as it does there
    @staticmethod
    def tz() -> ZoneInfo:
        try:
            return ZoneInfo(os.environ.get("TZ", "America/Denver"))
        except Exception:  # noqa: BLE001
            return ZoneInfo("UTC")


# --- src/jimbodj/history.py -------------------------------------------------------------------------------
TIMEZONES = {"America/New_York": "Eastern", "America/Chicago": "Central", "America/Denver": "Mountain",
             "America/Los_Angeles": "Pacific", "UTC": "UTC"}


def listen_tz(con: sqlite3.Connection):
    """The time zone your listening is read in: hours, days, Wrapped, on this day and the times of day.
    Set in Settings (meta history_tz); otherwise TZ. Only how plays are read changes: they're stored as
    UTC moments, so switching zones never touches the data."""
    from zoneinfo import ZoneInfo
    from .db import get_meta
    name = get_meta(con, "history_tz")
    if name:
        try:
            return ZoneInfo(name)
        except Exception:  # noqa: BLE001 - a bad value falls back to TZ
            pass
    return schedule.tz()


def set_listen_tz(con: sqlite3.Connection, name: str | None) -> str:
    """Pick the listening time zone (None or "" goes back to TZ). Every history summary is worked out again."""
    from zoneinfo import ZoneInfo
    from .db import set_meta
    if name:
        ZoneInfo(name)  # raises for an unknown zone
    with con:
        if name:
            set_meta(con, "history_tz", name)
        else:
            con.execute("DELETE FROM meta WHERE key='history_tz'")
    _bump(con)
    return str(listen_tz(con))


# Apple Music things that aren't music: sleep sounds and Apple's own radio shows (approved 2026-11-12).
APPLEMUSIC_NOT_MUSIC = ("White Noise", "The Story of Classical")


def fix_applemusic_utc(con: sqlite3.Connection, tz=None, drop_not_music: bool = False) -> dict:
    """Once: Play History Daily Tracks' dates and hours are UTC, but imports before 2026-11-12 read them in
    the listening time zone, so each of those plays sits that zone's offset away (4-5 h late in New York).
    Moves them to UTC, then dedupes (many turn out to be Last.fm scrobbles) and rematches. meta
    applemusic_utc marks it done. `drop_not_music` also deletes APPLEMUSIC_NOT_MUSIC's listens."""
    from .db import get_meta, set_meta
    ensure_schema(con)
    out = {"shifted": 0, "kept": 0, "dropped": 0}
    if drop_not_music:
        marks = ",".join("?" * len(APPLEMUSIC_NOT_MUSIC))
        with con:
            out["dropped"] = con.execute(f"DELETE FROM listens WHERE source='applemusic' AND artist IN ({marks})",
                                         APPLEMUSIC_NOT_MUSIC).rowcount
    if get_meta(con, "applemusic_utc") != "1":
        tz = tz or listen_tz(con)
        rows = con.execute("SELECT id, started_at FROM listens WHERE source='applemusic' AND uri LIKE 'daily:%'").fetchall()
        moves = [(int(t + dt.datetime.fromtimestamp(t, tz).utcoffset().total_seconds()), i) for i, t in rows]
        with con:
            for new, i in moves:
                if con.execute("UPDATE OR IGNORE listens SET started_at=? WHERE id=?", (new, i)).rowcount:
                    out["shifted"] += 1
                else:
                    out["kept"] += 1
            set_meta(con, "applemusic_utc", "1")
    if out["shifted"] or out["dropped"]:
        out["duplicates"] = dedupe(con)
        rematch(con)
    return out



# --- Spotify -----------------------------------------------------------------------------------

def _iso(ts: str) -> float:
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()


def spotify_rows(data: list[dict]) -> Iterable[dict]:
    """Music rows of one Streaming_History_Audio_*.json (podcasts and audiobooks have no track name).
    Only the fields below are read: never ip_addr, platform or conn_country."""
    for r in data:
        if not r.get("master_metadata_track_name") or not r.get("ts"):
            continue
        ms = int(r.get("ms_played") or 0)
        yield {"started_at": _iso(r["ts"]) - ms / 1000, "ms_played": ms, "artist": r.get("master_metadata_album_artist_name"),
               "title": r["master_metadata_track_name"], "album": r.get("master_metadata_album_album_name"),
               "uri": r.get("spotify_track_uri")}


def import_spotify(con: sqlite3.Connection, files: Iterable[tuple[str, bytes]]) -> dict:
    """Import Spotify Extended Streaming History files: (name, contents). Video files are skipped, and
    importing the same file again adds nothing."""
    ensure_schema(con)
    total = added = used = 0
    for name, raw in files:
        if "Video" in name or not name.lower().endswith(".json"):
            continue
        data = json.loads(raw)
        if not isinstance(data, list):
            raise ValueError(f"{name} isn't a Spotify streaming history file")
        n, a = _insert(con, "spotify", spotify_rows(data))
        total, added, used = total + n, added + a, used + 1
    if not used:
        raise ValueError("no Streaming_History_Audio_*.json files in that upload")
    return _finish_import(con, "spotify", total, added, f"{used} files")


# --- Plex --------------------------------------------------------------------------------------


# --- Last.fm exports ---------------------------------------------------------------------------

def lastfm_rows(name: str, raw: bytes) -> list[dict]:
    """An export (lastfm.ghan.nl and similar): CSV with uts / artist / album / track columns, or JSON."""
    text = raw.decode("utf-8-sig")
    out = []

    def add(uts, artist, title, album=None, mbid=None):
        if uts and artist and title:
            out.append({"started_at": int(float(uts)), "artist": artist, "title": title, "album": album or None, "uri": mbid or None})

    if name.lower().endswith(".json"):
        data = json.loads(text)
        items = data if isinstance(data, list) else [t for page in data.get("pages", []) for t in page.get("track", [])] or data.get("scrobbles", [])
        for t in items:
            if isinstance(t, list):  # ghan.nl JSON: a list of pages
                for x in t:
                    add((x.get("date") or {}).get("uts"), (x.get("artist") or {}).get("#text"), x.get("name"),
                        (x.get("album") or {}).get("#text"), x.get("mbid"))
            elif "date" in t:
                add((t.get("date") or {}).get("uts"), (t.get("artist") or {}).get("#text") or t.get("artist"), t.get("name"),
                    (t.get("album") or {}).get("#text") if isinstance(t.get("album"), dict) else t.get("album"), t.get("mbid"))
            else:
                add(t.get("uts") or t.get("timestamp"), t.get("artist"), t.get("track") or t.get("name"), t.get("album"), t.get("track_mbid"))
        return out
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return out
    head = [h.strip().lower() for h in rows[0]]
    if "uts" in head and "artist" in head:
        ix = {h: i for i, h in enumerate(head)}
        title_col = ix.get("track", ix.get("name"))
        for r in rows[1:]:
            get = lambda c: r[ix[c]] if c in ix and ix[c] < len(r) else None  # noqa: E731
            add(get("uts"), get("artist"), r[title_col] if title_col is not None and title_col < len(r) else None, get("album"), get("track_mbid"))
    else:  # benjaminbenben's exporter: artist, album, track, "06 Nov 2026 09:12" (UTC), no header
        for r in rows:
            if len(r) >= 4:
                try:
                    when = dt.datetime.strptime(r[3].strip(), "%d %b %Y %H:%M").replace(tzinfo=dt.timezone.utc).timestamp()
                except ValueError:
                    continue
                add(when, r[0], r[2], r[1])
    return out


def import_lastfm_files(con: sqlite3.Connection, files: Iterable[tuple[str, bytes]]) -> dict:
    ensure_schema(con)
    got = [row for name, raw in files for row in lastfm_rows(name, raw)]
    if not got:
        raise ValueError("no scrobbles found: upload a CSV or JSON export with timestamps")
    n, added = _insert(con, "lastfm", got)
    return _finish_import(con, "lastfm", n, added, "export")


# --- Apple Music ------------------------------------------------------------------------------

def _int(v) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def _csv(raw: bytes) -> csv.DictReader:
    return csv.DictReader(io.StringIO(raw.decode("utf-8-sig", errors="replace")))


def applemusic_kind(fields: Iterable[str]) -> str | None:
    """Which Apple Music export file this is, by its columns: "activity" (Play Activity, one row per play
    event) or "daily" (Play History Daily Tracks, plays per track per day and hour). Others: None."""
    f = set(fields or [])
    if "Song Name" in f and f & {"Event Start Timestamp", "Event End Timestamp", "Event Timestamp"}:
        return "activity"
    if "Track Description" in f and "Date Played" in f:
        return "daily"
    return None


def applemusic_activity_rows(reader: csv.DictReader) -> Iterable[dict]:
    """Play Activity: the PLAY_END events of songs (not videos, not lyrics views). Only these columns are
    read: Song Name, Artist Name / Container Artist Name, Album Name / Container Album Name, the event
    timestamps, Play / Media Duration, End Reason Type. Never the IP, device or location columns."""
    for r in reader:
        title = (r.get("Song Name") or "").strip()
        if not title:
            continue
        if (r.get("Event Type") or "PLAY_END") != "PLAY_END":
            continue
        if (r.get("Media Type") or "AUDIO").upper() not in ("AUDIO", ""):
            continue
        ms = max(_int(r.get("Play Duration Milliseconds")), 0)
        start = r.get("Event Start Timestamp") or ""
        try:
            started = _iso(start) if start else _iso(r.get("Event End Timestamp") or r["Event Timestamp"]) - ms / 1000
        except (KeyError, ValueError):
            continue
        yield {"started_at": started, "ms_played": ms, "title": title,
               "artist": (r.get("Artist Name") or r.get("Container Artist Name") or "").strip() or None,
               "album": (r.get("Album Name") or r.get("Container Album Name") or "").strip() or None,
               "uri": None}


def applemusic_daily_rows(reader: csv.DictReader) -> Iterable[dict]:
    """Play History Daily Tracks: "Artist - Title", a day, the hours it was played in and its plays (its skip
    count is ignored).
    Each play becomes a listen at one of those hours, a few minutes apart; uri daily:… marks them as only
    hour-exact, so they're matched against other sources within the hour. The day and hours are UTC (the
    plays line up with the same songs' Last.fm scrobbles only that way; see fix_applemusic_utc)."""
    tz = dt.timezone.utc
    for r in reader:
        desc, day = (r.get("Track Description") or "").strip(), (r.get("Date Played") or "").strip()
        if " - " not in desc or not re.fullmatch(r"\d{8}", day):
            continue
        if (r.get("Media type") or r.get("Media Type") or "AUDIO").upper() not in ("AUDIO", ""):
            continue
        artist, title = (x.strip() for x in desc.split(" - ", 1))
        hours = [int(h) for h in re.findall(r"\d+", r.get("Hours") or "") if int(h) < 24] or [12]
        plays = _int(r.get("Play Count"))
        ms = _int(r.get("Play Duration Milliseconds"))
        base = dt.datetime(int(day[:4]), int(day[4:6]), int(day[6:]), tzinfo=tz)
        for i in range(plays):
            when = base + dt.timedelta(hours=hours[i % len(hours)], minutes=4 * (i // len(hours)))
            yield {"started_at": when.timestamp(), "ms_played": ms // max(plays, 1) or None,
                   "artist": artist, "title": title, "album": None, "uri": f"daily:{day}"}


def _fill_artists(con: sqlite3.Connection, rows: list[dict]) -> int:
    """Newer Play Activity exports leave the artist out. Fill it in from a library track, or another
    source's listen, with the same title and album. Returns how many were filled."""
    missing = [r for r in rows if not r.get("artist")]
    if not missing:
        return 0
    known: dict[tuple[str, str], str] = {}
    for title, album, artist in con.execute("SELECT title, album, artist FROM listens WHERE source!='applemusic' AND album IS NOT NULL"):
        known.setdefault((norm_title(title), norm_title(album)), artist)
    for title, album, artist in con.execute("SELECT title, album, artist FROM tracks WHERE removed_at IS NULL"):
        known[(norm_title(title), norm_title(album))] = artist
    filled = 0
    for r in missing:
        if a := known.get((norm_title(r["title"]), norm_title(r.get("album")))):
            r["artist"] = a
            filled += 1
    return filled


def _drop_covered_daily(con: sqlite3.Connection) -> int:
    """Play Activity and the day-by-hour summary describe the same plays. Whichever was uploaded first,
    the summary's listens on days Play Activity covers are removed, so the two never count twice."""
    with con:
        cur = con.execute(
            "DELETE FROM listens WHERE source='applemusic' AND uri LIKE 'daily:%' AND EXISTS ("
            "SELECT 1 FROM (SELECT MIN(started_at) a, MAX(started_at) b FROM listens WHERE source='applemusic' "
            "AND (uri IS NULL OR uri NOT LIKE 'daily:%')) r WHERE r.a IS NOT NULL "
            "AND listens.started_at BETWEEN r.a - 86400 AND r.b + 86400)")
    return cur.rowcount


def import_applemusic(con: sqlite3.Connection, files: Iterable[tuple[str, bytes]]) -> dict:
    """Apple Music history from Apple's privacy export (privacy.apple.com → Apple Media Services): the
    Play Activity CSV, or, without it, Play History Daily Tracks (both would count the same plays twice).
    Other files in the export are skipped. Importing the same file again adds nothing."""
    ensure_schema(con)
    activity, daily = [], []
    for name, raw in files:
        if not name.lower().endswith(".csv"):
            continue
        reader = _csv(raw)
        kind = applemusic_kind(reader.fieldnames or [])
        if kind == "activity":
            activity += list(applemusic_activity_rows(reader))
        elif kind == "daily":
            daily += list(applemusic_daily_rows(reader))
    if not activity and not daily:
        raise ValueError("no Apple Music play history found: upload the Play Activity CSV "
                         "(or Play History Daily Tracks) from the Apple Media Services export")
    rows, used = (activity, "Play Activity") if activity else (daily, "Play History Daily Tracks")
    fix_applemusic_utc(con)  # an earlier import's daily plays to UTC first, so this one lines up with them
    filled = _fill_artists(con, rows)
    n, added = _insert(con, "applemusic", rows)
    dropped = _drop_covered_daily(con)
    if dropped:
        added -= dropped
    note = f"{used}" + (f"; artist filled in for {filled:,}" if filled else "") + ("; daily summary skipped" if activity and daily else "")
    return _finish_import(con, "applemusic", n, added, note)
