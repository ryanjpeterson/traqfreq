"""jimbo-dj's "Not in your library" (P7 DISCOVER, T47; docs/specs/p7-new-modules.md, "Built in T47"): ``missing`` from
src/jimbodj/pages.py, copied unchanged at 1d8a7cb. Never edit the copy; copy it again when jimbo-dj changes.

jimbo-dj's ``GET /api/history/missing`` answers it (``limit`` 100 by default, 10 to 500), cached on its history
version. It only reads: the live tracks, the counted listens and listen_matches.
"""
from __future__ import annotations

from collections import Counter

from .jimbodj_history import norm_artist, norm_title

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/pages.py (missing)"


# --- src/jimbodj/pages.py ----------------------------------------------------------------------
# --- Not in the library -----------------------------------------------------------------------------

def missing(con, limit: int = 100) -> dict:
    """What you've played that isn't in the library: artists with no library tracks, and songs and albums
    that didn't match a library track (by artists you may well have), most played first."""
    lib_artists = set()
    for r in con.execute("SELECT DISTINCT artist FROM tracks WHERE removed_at IS NULL UNION SELECT DISTINCT track_artist FROM tracks WHERE removed_at IS NULL"):
        if r[0]:
            lib_artists.add(norm_artist(r[0]))
    owned_albums = {(norm_artist(r[0]), norm_title(r[1])) for r in con.execute(
        "SELECT artist, album FROM tracks WHERE removed_at IS NULL GROUP BY album_key")}
    artists, artist_names, songs, song_meta, albums, album_meta = Counter(), {}, Counter(), {}, Counter(), {}
    first, last = {}, {}
    for r in con.execute("SELECT l.artist, l.title, l.album, l.match_key, l.started_at FROM listens l "
                         "LEFT JOIN listen_matches m ON m.match_key = l.match_key "
                         "WHERE l.counted=1 AND l.rating_key IS NULL AND m.rating_key IS NULL"):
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
            ak = (na, norm_title(r["album"]))
            if ak not in owned_albums and ak[1]:
                albums[ak] += 1
                album_meta.setdefault(ak, (r["artist"], r["album"], na in lib_artists))
    return {
        "artists": [{"name": artist_names[a].most_common(1)[0][0], "plays": n, "first": first[a], "last": last[a]} for a, n in artists.most_common(limit)],
        "albums": [{"artist": album_meta[k][0], "album": album_meta[k][1], "plays": n, "artist_in_library": album_meta[k][2]} for k, n in albums.most_common(limit)],
        "tracks": [{"artist": song_meta[k][0], "title": song_meta[k][1], "plays": n, "artist_in_library": song_meta[k][2]} for k, n in songs.most_common(limit)],
        "totals": {"artists": len(artists), "albums": len(albums), "tracks": len(songs), "plays": sum(songs.values())},
    }
