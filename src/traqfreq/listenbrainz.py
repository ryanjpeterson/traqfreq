"""T33, P6 cut-over 2: ListenBrainz's listens into traqfreq's library.sqlite (docs/specs/t29-cutovers.md, "2. History
imports"). jimbo-dj never had it, so this is traqfreq's own code, not vendored; it writes through jimbo-dj's vendored
``_insert`` and ``_finish_import`` (vendor/playlog.py) like every other source, so the same rules hold: reading the
same listens again adds nothing, ``dedupe`` decides what counts (ListenBrainz last, after Last.fm: traqfreq.sources)
and ``rematch`` matches them to the library.

ListenBrainz's free API (``GET /1/user/<user>/listens``), from the newest ListenBrainz listen there is on, as
jimbo-dj's Last.fm API import reads from the newest scrobble on. Pages go back in time with ``max_ts`` (ListenBrainz
gives the newest ``count`` listens before it, newest first) until a page reaches the newest listen already here
(``min_ts``, kept on this side: the API's own ``min_ts`` alone pages forward from the oldest, and older servers refuse
both at once). Politely: one request a second at most, and when its rate-limit headers say none are left
(``X-RateLimit-Remaining: 0``) or it answers 429, it waits ``X-RateLimit-Reset-In`` seconds.

The token is optional (listens are public unless the user made them private). It goes in the ``Authorization``
header only, never in the URL, and is never shown, returned or logged (traqfreq.playlog cleans it out of errors).
"""
from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from urllib.parse import quote

from .sources import LISTENBRAINZ
from .vendor.playlog import _finish_import, _insert

API = "https://api.listenbrainz.org/1/user/{user}/listens"
COUNT = 1000  # ListenBrainz's most per request (MAX_ITEMS_PER_GET)
INTERVAL = 1.0  # seconds between requests, at least
WAIT_429 = 10  # seconds, when a 429 comes without X-RateLimit-Reset-In
USER_AGENT = "traqfreq (self-hosted)"


def _reset_in(r) -> float | None:
    try:
        return max(0.0, float(r.headers.get("X-RateLimit-Reset-In")))
    except (TypeError, ValueError):
        return None


def _get(sess, url: str, params: dict):
    """One page, retried on 429 (after the wait its headers ask for) and on 5xx (2, 4, 8 s)."""
    for attempt in range(5):
        r = sess.get(url, params=params, timeout=30)
        if r.status_code == 429:
            time.sleep(_reset_in(r) or WAIT_429)
            continue
        if r.status_code >= 500 and attempt < 4:
            time.sleep(2 ** (attempt + 1))
            continue
        break
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code >= 400:
        raise RuntimeError(f"ListenBrainz: {r.status_code} {body.get('error') or 'error'}")
    if r.headers.get("X-RateLimit-Remaining") == "0":
        time.sleep(_reset_in(r) or INTERVAL)
    else:
        time.sleep(INTERVAL)
    return body


def _row(listen: dict) -> dict:
    tm = listen.get("track_metadata") or {}
    info = tm.get("additional_info") or {}
    mbid = (tm.get("mbid_mapping") or {}).get("recording_mbid") or info.get("recording_mbid")
    return {"started_at": int(listen["listened_at"]), "artist": tm.get("artist_name"), "title": tm.get("track_name"),
            "album": tm.get("release_name") or None, "uri": mbid or None}


def fetch(user: str, token: str | None, since: int | None = None,
          progress: Callable[[int, int], None] | None = None) -> list[dict]:
    """Every listen of ``user`` after ``since`` (all of them when None), oldest first, as rows for ``_insert``."""
    import requests

    sess = requests.Session()
    sess.headers["User-Agent"] = USER_AGENT
    if token:
        sess.headers["Authorization"] = f"Token {token}"
    url = API.format(user=quote(user, safe=""))
    got: dict[tuple, dict] = {}
    max_ts: int | None = None
    page = 0
    while True:
        params = {"count": COUNT, **({"max_ts": max_ts} if max_ts is not None else {})}
        listens = (_get(sess, url, params).get("payload") or {}).get("listens") or []
        page += 1
        if not listens:
            break
        done = False
        for listen in listens:
            row = _row(listen)
            if since is not None and row["started_at"] <= since:
                done = True
                continue
            got[(row["started_at"], listen.get("recording_msid"), row["artist"], row["title"])] = row
        if progress:
            progress(page, len(got))
        if done:
            break
        oldest = min(int(x["listened_at"]) for x in listens)
        # max_ts is exclusive: ask again from just after the oldest second, so listens sharing it across the page
        # boundary aren't lost (read twice, kept once); if a whole page is that one second, move on past it.
        nxt = oldest + 1
        max_ts = oldest if nxt == max_ts else nxt
    return sorted(got.values(), key=lambda r: r["started_at"])


def import_api(con: sqlite3.Connection, user: str, token: str | None,
               progress: Callable[[int, int], None] | None = None) -> dict:
    """New ListenBrainz listens, from the newest one we have on, into ``con`` (library.sqlite: traqfreq.playlog)."""
    last = con.execute("SELECT MAX(started_at) FROM listens WHERE source = ?", (LISTENBRAINZ,)).fetchone()[0]
    rows = fetch(user, token, int(last) if last else None, progress)
    n, added = _insert(con, LISTENBRAINZ, rows)
    return _finish_import(con, LISTENBRAINZ, n, added, f"user {user}")
