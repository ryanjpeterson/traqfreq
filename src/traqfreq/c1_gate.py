"""T31: the gate of P6 cut-over 1, "Plex scan and play log" (docs/specs/t29-cutovers.md). Read-only.

A week with jimbo-dj's switch off and nothing missed. Six checks, each with the rows behind it:

1. **Switch-off:** the ``plex`` cut-over is owned and its switch-off check is clean (jimbo-dj's last_sync, listens and
   imports unchanged since the copy). The check reads jimbo-dj's file as it is now, so a clean answer at the end of the
   week means nothing moved all week: a row jimbo-dj writes stays in its file.
2. **Tracks:** every track Plex lists is in traqfreq, live, and traqfreq has no live track Plex doesn't list (Plex read
   now, GET only; a track added since the last sync shows here until the next one).
3. **Plex plays:** every play in Plex's history in the week (from the copy, or the last 7 days, until traqfreq's last
   Plex import) is a Plex listen in traqfreq, by jimbo-dj's rule (``_insert``: the same track at the same second, or
   exactly an hour off).
4. **Last.fm:** Last.fm's own scrobble count for the same window (``user.getrecenttracks``' total) equals traqfreq's
   Last.fm listens. Not checked when Last.fm isn't set up.
5. **The P1 and P2 numbers move only by what's new:** jimbo-dj's frozen file against traqfreq's copy, per
   ``legacy.MEASURES``. Tracks, albums and artists: the difference is exactly the rows new and gone (listed). Plays:
   the plays new since the copy (listen id above the copy's highest), and every copied listen whose ``counted`` changed
   must be a duplicate of a new listen of the same song (a late scrobble, say).
6. **Runs:** every night since the copy (the last 7) has a sync and a Plex import that finished, and a Last.fm import
   when it's set up (``runs`` in library.sqlite).

``passed`` needs all six and a full week (7 nights since the copy). Plex and Last.fm are read with GET only; the
token and the key are never in the answer.
"""
from __future__ import annotations

import datetime as dt
import time
from pathlib import Path

from . import legacy, nightly, own
from .settings import Settings

CUTOVER = "plex"
WEEK = 7
DAY = 86400
EXAMPLES = 10
LASTFM_API = "https://ws.audioscrobbler.com/2.0/"


def _when(ts) -> str | None:
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat(timespec="seconds") if ts else None


def _last_import(conn, source: str) -> float | None:
    return conn.execute("SELECT MAX(at) FROM own.history_imports WHERE source = ?", (source,)).fetchone()[0]


# --- 1 --------------------------------------------------------------------------------------------------------
def switch_off(rec: dict) -> dict:
    so = rec.get("switch_off") or {}
    owned = rec["state"] == own.OWNED
    moved = [t["table"] for t in so.get("tables", []) if t.get("moved")] + \
            [m for m, v in (so.get("marks") or {}).items() if v.get("moved")]
    return {"id": "switch_off", "passed": owned and bool(so.get("clean")), "state": rec["state"],
            "missed": so.get("missed"), "moved": moved, "error": so.get("error")}


# --- 2 --------------------------------------------------------------------------------------------------------
def tracks(conn, server, section) -> dict:
    from .vendor import plex

    in_plex: set[int] = set()
    for els, _total in plex.iter_track_pages(server, section.key):
        in_plex.update(int(e.get("ratingKey")) for e in els if e.get("ratingKey"))
    live = {r[0]: r[1] for r in conn.execute(
        f"SELECT rating_key, artist || ' – ' || title FROM own.tracks WHERE {legacy.LIVE}")}
    missing = sorted(in_plex - set(live))
    extra = sorted(set(live) - in_plex)
    return {"id": "tracks", "passed": not missing and not extra, "plex": len(in_plex), "traqfreq": len(live),
            "missing": len(missing), "missing_examples": missing[:EXAMPLES], "extra": len(extra),
            "extra_examples": [{"rating_key": k, "track": live[k]} for k in extra[:EXAMPLES]]}


# --- 3 --------------------------------------------------------------------------------------------------------
def plex_plays(conn, server, section, since: float) -> dict:
    until = _last_import(conn, "plex")
    items = server.history(librarySectionID=section.key, mindate=dt.datetime.fromtimestamp(since))
    seen = {(u, t) for u, t in conn.execute(
        "SELECT uri, started_at FROM own.listens WHERE source = 'plex' AND started_at >= ?", (int(since) - 3600,))}
    plays = later = 0
    missing = []
    for h in items:
        if h.type != "track" or not h.viewedAt:
            continue
        raw = h._data.get("viewedAt")
        at = int(raw) if raw and raw.isdigit() else int(h.viewedAt.timestamp())
        if at < since:
            continue
        if until is None or at >= until:
            later += 1
            continue
        plays += 1
        uri = f"plex:{int(h.ratingKey)}" if h.ratingKey else None
        if not any((uri, at + d) in seen for d in (0, -3600, 3600)):
            missing.append({"rating_key": h.ratingKey, "viewed_at": _when(at), "artist": h.grandparentTitle,
                            "title": h.title})
    return {"id": "plex_plays", "passed": until is not None and not missing, "since": _when(since),
            "until": _when(until), "plays": plays, "missing": len(missing), "missing_examples": missing[:EXAMPLES],
            "after_last_import": later}


# --- 4 --------------------------------------------------------------------------------------------------------
def lastfm(conn, settings: Settings, since: float, get=None) -> dict:
    out = {"id": "lastfm", "passed": None, "set_up": bool(settings.lastfm_user and settings.lastfm_api_key)}
    if not out["set_up"]:
        return {**out, "note": "Last.fm isn't set up (TRAQFREQ_LASTFM_USER, TRAQFREQ_LASTFM_API_KEY): not checked."}
    until = _last_import(conn, "lastfm")
    if until is None:
        return {**out, "passed": False, "note": "No Last.fm import since the copy."}
    if get is None:
        import requests

        sess = requests.Session()
        sess.headers["User-Agent"] = "traqfreq (self-hosted)"
        get = sess.get
    try:
        r = get(LASTFM_API, params={"method": "user.getrecenttracks", "user": settings.lastfm_user,
                                    "api_key": settings.lastfm_api_key, "format": "json", "limit": 1,
                                    "from": int(since), "to": int(until) - 1}, timeout=30)
        body = r.json()
    except Exception as e:  # noqa: BLE001 - reported, never with the key
        return {**out, "passed": False, "error": f"{type(e).__name__}".replace(settings.lastfm_api_key, "…")}
    if "error" in body:
        return {**out, "passed": False, "error": f"Last.fm: {body.get('message', body['error'])}"}
    theirs = int(((body.get("recenttracks") or {}).get("@attr") or {}).get("total") or 0)
    ours = conn.execute("SELECT COUNT(*) FROM own.listens WHERE source = 'lastfm' AND started_at >= ? AND started_at < ?",
                        (int(since), int(until))).fetchone()[0]
    return {**out, "passed": theirs == ours, "since": _when(since), "until": _when(until), "lastfm": theirs,
            "traqfreq": ours}


# --- 5 --------------------------------------------------------------------------------------------------------
def measures(conn, rec: dict) -> dict:
    top = (rec.get("stamp") or {}).get("max_listen_id") or 0
    rows = []
    for mid, table, sql, _stat in legacy.MEASURES:
        then = conn.execute(own._measure_sql(sql, table, "main")).fetchone()[0]  # jimbo-dj's frozen file
        now = conn.execute(own._measure_sql(sql, table, "own")).fetchone()[0]
        row = {"id": mid, "jimbodj": then, "traqfreq": now}
        if table == "tracks":
            col = {"tracks": "rating_key", "albums": "album_key", "artists": "artist_key"}[mid]
            q = f"SELECT DISTINCT {col} FROM {{}}.tracks WHERE {legacy.LIVE}"
            a = {r[0] for r in conn.execute(q.format("main"))}
            b = {r[0] for r in conn.execute(q.format("own"))}
            new, gone = sorted(b - a), sorted(a - b)
            row.update(new=len(new), gone=len(gone), new_examples=new[:EXAMPLES], gone_examples=gone[:EXAMPLES],
                       passed=now == then + len(new) - len(gone))
        else:
            fresh = conn.execute(f"SELECT COUNT(*) FROM own.listens WHERE {legacy.PLAYS} AND id > ?", (top,)).fetchone()[0]
            changed = [dict(r) for r in conn.execute(
                "SELECT o.id, o.source, o.match_key, o.started_at, m.counted AS counted_then, o.counted AS counted_now, "
                "o.dup_of, EXISTS (SELECT 1 FROM own.listens n WHERE n.id > ? AND n.match_key = o.match_key "
                "AND n.started_at BETWEEN o.started_at - 3600 AND o.started_at + 3600) AS explained "
                "FROM own.listens o JOIN main.listens m ON m.id = o.id WHERE o.id <= ? AND o.counted != m.counted",
                (top, top))]
            gone = conn.execute("SELECT COUNT(*) FROM main.listens m WHERE m.id <= ? AND m.id NOT IN "
                                "(SELECT id FROM own.listens)", (top,)).fetchone()[0]
            unexplained = [c for c in changed if not c["explained"]]
            row.update(new=fresh, changed=len(changed), unexplained=len(unexplained), gone=gone,
                       unexplained_examples=unexplained[:EXAMPLES],
                       passed=not unexplained and not gone and now == then + fresh -
                       sum(1 for c in changed if c["counted_then"]) + sum(1 for c in changed if c["counted_now"]))
        rows.append(row)
    return {"id": "measures", "passed": all(r["passed"] for r in rows), "rows": rows}


# --- 6 --------------------------------------------------------------------------------------------------------
def runs(settings: Settings, copied_at: float, now: float) -> dict:
    tz = nightly.zone(settings)
    at = settings.nightly or "02:00"
    jobs = ["plex_sync", "plex_history"] + (["lastfm_import"] if settings.lastfm_user and settings.lastfm_api_key else [])
    done = [r for r in own.runs(settings.data_dir, limit=5000) if r["ok"] and r["started_at"] >= copied_at]
    nights = []
    start = nightly.next_after(at, copied_at, tz)
    while start + 3600 <= now:
        end = nightly.next_after(at, start, tz)
        have = {r["job"] for r in done if start - 3600 <= r["started_at"] < end - 3600}
        nights.append({"night": dt.datetime.fromtimestamp(start, tz).date().isoformat(),
                       "missing": [j for j in jobs if j not in have]})
        start = end
    nights = nights[-WEEK:]
    return {"id": "runs", "passed": bool(nights) and not any(n["missing"] for n in nights), "jobs": jobs,
            "nights": nights, "at": at, "tz": str(tz)}


def check(settings: Settings, transport=None, lastfm_get=None, now: float | None = None) -> dict:
    """The six checks, read-only. Raises LookupError before the copy (nothing to check yet)."""
    from .plexsync import config_for
    from .vendor import plex

    now = now or time.time()
    st = own.status(settings.data_dir, legacy_db=settings.legacy_db)
    rec = next(c for c in st["cutovers"] if c["name"] == CUTOVER)
    if rec["state"] != own.OWNED or settings.legacy_db is None:
        raise LookupError(f"the {CUTOVER} cut-over isn't owned yet ({rec['state'].replace('_', ' ')}): nothing to gate")
    copied_at = rec["copied_at"]
    since = max(copied_at, now - WEEK * DAY)
    days = (now - copied_at) / DAY
    conn = own.reader(Path(settings.legacy_db), settings.data_dir)
    checks = [switch_off(rec)]
    try:
        if settings.plex_url and settings.plex_token:
            cfg = config_for(settings, transport)
            try:
                server = plex.connect(cfg)
                try:
                    section = plex.music_section(server, cfg)
                    checks.append(tracks(conn, server, section))
                    checks.append(plex_plays(conn, server, section, since))
                finally:
                    server.close()
            except Exception as e:  # noqa: BLE001 - Plex down: both checks say so, never with the token
                why = f"{type(e).__name__}: {e}".replace(settings.plex_token, "…")
                checks += [{"id": "tracks", "passed": False, "error": why}, {"id": "plex_plays", "passed": False, "error": why}]
        else:
            checks += [{"id": i, "passed": False, "error": "TRAQFREQ_PLEX_URL and TRAQFREQ_PLEX_TOKEN are not both set"}
                       for i in ("tracks", "plex_plays")]
        checks.append(lastfm(conn, settings, since, lastfm_get))
        checks.append(measures(conn, rec))
    finally:
        conn.close()
    checks.append(runs(settings, copied_at, now))
    week = days >= WEEK
    ok = all(c["passed"] is not False for c in checks)
    return {"cutover": CUTOVER, "copied_at": _when(copied_at), "days": round(days, 1), "week": week,
            "passed": ok and week, "checks": checks, "checked_at": _when(now)}
