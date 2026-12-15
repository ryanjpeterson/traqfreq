"""T48, P7 DISCOVER: neighbours, the album of the day and the dig (docs/specs/p7-new-modules.md, "Built in T48").
Read-only: nothing here writes.

- **Neighbours of an artist or a style** (a library artist by key, an analyzer style by name), two ways, each neighbour
  saying why it's there:

  - *by sound*: jimbo-dj's Radio search (``similar.more_like``, vendored unchanged) over the vectors index
    (``jimbodj_vectors.Index``, vendored unchanged): the 50 tracks closest in sound to the seed's tracks, re-ranked by
    your listening with jimbo-dj's variety rules (Never in mixes left out, as Radio does). The artists those tracks are
    by are the artist neighbours ("3 of the 50 closest tracks are theirs; the closest …"), and the analyzer styles they
    keep (TAGS' style sets) are the style neighbours ("12 of the 50 closest tracks keep it").
  - *by MusicBrainz relations, where cached* (artists only; no request is ever made): the artist's MusicBrainz page in
    ``mb_artist_pages`` (DISCOVER's cache: its members and the bands it's in) and jimbo-dj's ``mb_related`` cache
    (related.py: associated acts, members' other bands, collaborators, label-mates, each with MusicBrainz's reasons as
    jimbo-dj cached them). Each related artist says whether the library has it and links its plays.

- **The album of the day** (jimbo-dj's ``discover.album_of_the_day``, vendored unchanged): an owned album you've barely
  played (two plays or fewer), four or more analysed tracks, whose sound is closest to your recent taste; one of the 30
  closest, the same all day (seeded by the listening time zone's date), with the track it sounds like.
- **The dig** (jimbo-dj's ``_dig_summary``): the newest library dig mix (``mixes.latest``, vendored), which traqfreq's
  ``dig_mix`` job builds since cut-over 4/6, and its saved playlist.

``day_page`` is jimbo-dj's ``GET /api/discover`` (Home's discovery). PX: ``discover.neighbours``, ``discover.close``,
``discover.day``, ``discover.day_plays`` and ``discover.dig`` (module D) count the rows built here.

Before the analyzer has read anything (no ``embeddings``), each part says so: no neighbours by sound, no album of the
day; the relations need only the caches. Answers are kept in memory for the same data (the index's stamp, the plays'
version, the day).
"""
from __future__ import annotations

import json
import sqlite3
import threading
from collections import Counter

from . import discover_page as dp, history, legacy, library, tagpages, tags
from .vendor import bans, jimbodj_vectors, mixes, similar, vectors
from .vendor import discover as vd
from .vendor import history as vh
from .vendor.jimbodj_history import norm_artist

SOUND_N = 50  # Radio's default (more_like n)
SEEDS = ("artist_key", "style")
BY = ("sound", "styles", "relations")
RULES = {
    "sound": "the {n} tracks closest in sound to the seed's analysed tracks (jimbo-dj's Radio: similar.more_like over "
             "the vectors index, CLAP and EffNet, vendored), re-ranked by your plays, rating and how lately you played "
             "them, at most 3 an artist, the same song once, Never in mixes left out; an artist neighbour has tracks "
             "among them, a style neighbour is an analyzer style some of them keep (TAGS' style sets), most tracks "
             "first",
    "relations": "artists MusicBrainz relates to this one, only as cached (no request is made): its members and the "
                 "bands it's in (its artist page, mb_artist_pages) and jimbo-dj's related artists (mb_related: "
                 "associated acts, members' other bands, collaborators, label-mates), each with MusicBrainz's reason",
    "close": "the tracks closest in sound to the seed (the neighbours' rows), in Radio's order",
    "day": "an owned album you've barely played (two plays or fewer across every track and source), four or more "
           "analysed tracks, whose sound is closest to your recent taste (the library tracks you've played most in "
           "the last 30 days, 90 when that's thin); one of the closest 30, picked the same way all day "
           "(jimbo-dj's discover.album_of_the_day, vendored); its tracks are its analysed tracks",
    "dig": "the newest library dig (jimbo-dj's mix kind \"dig\": 50 tracks you've never played, two an artist at most, "
           "leaning to your recent taste), built by the dig_mix job (mixes.latest, vendored)",
}


class NotFound(dp.NotFound):
    """No such artist or style."""


# --- the vectors index -------------------------------------------------------------------------------------------

_lock = threading.Lock()
_idx: dict[tuple, object] = {}
_memo: dict[tuple, object] = {}
MEMO = 64


def _stamp(conn: sqlite3.Connection) -> tuple | None:
    if not {"embeddings", "features", "analysis", "tracks"} <= legacy.table_names(conn):
        return None
    db = conn.execute("PRAGMA database_list").fetchone()
    return (db[2] if db else "", *vectors._stamp(conn))


def index(conn: sqlite3.Connection):
    """jimbo-dj's vectors Index (vendored) for this data, or None before anything is analysed for sound."""
    key = _stamp(conn)
    if key is None:
        return None
    with _lock:
        idx = _idx.get(key)
        if idx is None:
            _idx.clear()
            idx = _idx[key] = jimbodj_vectors.Index(conn)
        return idx


def _memoised(key: tuple, make):
    with _lock:
        if key in _memo:
            return _memo[key]
    got = make()
    with _lock:
        if len(_memo) >= MEMO:
            _memo.clear()
        _memo[key] = got
    return got


def _bans(conn: sqlite3.Connection):
    """Never in mixes (jimbo-dj's bans.get) or None, as jimbo-dj's Radio passes it."""
    if "bans" not in legacy.table_names(conn):
        return None
    return bans.get(conn) or None


def _bans_key(conn: sqlite3.Connection):
    if "bans" not in legacy.table_names(conn):
        return None
    return tuple(tuple(r) for r in conn.execute("SELECT * FROM bans ORDER BY 1"))


# --- neighbours --------------------------------------------------------------------------------------------------

def seed_of(params: dict) -> tuple[str, object]:
    given = [(k, params[k]) for k in SEEDS if params.get(k) not in (None, "")]
    if len(given) != 1:
        raise ValueError(f"give one of {', '.join(SEEDS)}")
    k, v = given[0]
    if k == "artist_key":
        try:
            v = int(v)
        except (TypeError, ValueError):
            raise ValueError("artist_key is a whole number")
    return k, v


def _artist(conn: sqlite3.Connection, key: int) -> dict:
    r = conn.execute("SELECT t.artist_key, COALESCE(a.title, t.artist) name, a.mbid FROM tracks t LEFT JOIN artists a "
                     "ON a.artist_key = t.artist_key WHERE t.artist_key = ? AND t.removed_at IS NULL LIMIT 1",
                     (key,)).fetchone()
    if not r:
        raise NotFound(f"no library artist {key}")
    return {"artist_key": key, "name": r["name"], "mbid": r["mbid"], "norm": norm_artist(r["name"])}


def _style_sets(conn: sqlite3.Connection) -> dict[str, tuple[str, set[int]]]:
    try:
        lib, _ = tags._ready(conn)
    except (tags.NotFound, library.NoLibrary):
        return {}
    return tagpages.sound_sets(conn, lib)["style"]


def _seed(conn: sqlite3.Connection, param: str, value, tz) -> tuple[dict, dict]:
    """jimbo-dj's seed for more_like, and what the seed is."""
    if param == "artist_key":
        a = _artist(conn, value)
        return {"type": "artist", "key": value}, {"param": param, "value": value, "kind": "artist", "name": a["name"],
                                                  "artist_key": value}
    try:
        q = tagpages.sound_rows(conn, "style", str(value), tz)
    except tags.NotFound as e:
        raise NotFound(str(e)) from e
    keys = [r["rating_key"] for r in q["rows"]]
    return ({"type": "filter", "keys": keys, "label": q["name"]},
            {"param": param, "value": q["name"], "kind": "style", "name": q["name"], "tracks": len(keys)})


def sound(conn: sqlite3.Connection, params: dict, tz: str | None) -> dict:
    """The seed's sound neighbours: Radio's closest tracks (more_like), the artists they're by and the styles they
    keep. ``analysed`` is False (with nothing listed) when the seed or the library has nothing analysed for sound."""
    param, value = seed_of(params)
    seed, what = _seed(conn, param, value, tz)
    idx = index(conn)
    base = {"seed": what, "n": SOUND_N, "analysed": False, "tracks": [], "artists": [], "styles": [],
            "seed_tracks": None, "seed_analysed": 0}
    if idx is None or not len(idx):
        return base
    key = ("sound", idx.stamp, history.cache_key(conn, tz), param, value, _bans_key(conn))

    def make():
        hist = library.track_plays(conn, tz)
        try:
            with vh.using(hist):
                res = similar.more_like(conn, idx, seed, n=SOUND_N, exclude=_bans(conn))
        except KeyError as e:
            raise NotFound(str(e)) from e
        except LookupError:  # the seed hasn't been analysed yet
            return {**base, "seed_tracks": len(seed.get("keys") or []) or None}
        sets = _style_sets(conn)
        keeps: dict[int, list[str]] = {}
        for _low, (name, keys) in sets.items():
            for k in keys:
                keeps.setdefault(k, []).append(name)
        tracks = []
        for t in res["tracks"]:
            tracks.append({"rating_key": t["rating_key"], "title": t["title"], "artist": t["artist"],
                           "artist_key": t["artist_key"], "album": t["album"], "album_key": t["album_key"],
                           "similarity": t["similarity"], "score": t["score"], "plays": t["why"]["plays"],
                           "styles": sorted(keeps.get(t["rating_key"], []))})
        by_artist: dict[int, list[dict]] = {}
        for t in tracks:
            by_artist.setdefault(t["artist_key"], []).append(t)
        artists = []
        for ak, ts in by_artist.items():
            best = max(ts, key=lambda t: t["similarity"])
            artists.append({"by": "sound", "artist_key": ak, "name": ts[0]["artist"], "tracks": len(ts),
                            "of": len(tracks), "closest": {k: best[k] for k in ("rating_key", "title", "similarity")}})
        artists.sort(key=lambda a: (-a["tracks"], -a["closest"]["similarity"], a["name"] or ""))
        counts = Counter(s for t in tracks for s in t["styles"])
        seed_style = what["name"].lower() if what["kind"] == "style" else None
        styles = [{"by": "styles", "style": s, "tracks": n, "of": len(tracks)}
                  for s, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])) if s.lower() != seed_style]
        return {**base, "analysed": True, "tracks": tracks, "artists": artists, "styles": styles,
                "seed_tracks": res["seed"]["tracks"], "seed_analysed": res["seed"]["analysed"]}

    return _memoised(key, make)


def _mbid_of(conn: sqlite3.Connection, a: dict) -> str | None:
    if a.get("mbid"):
        return a["mbid"]
    if "mb_artist_names" in legacy.table_names(conn):
        r = conn.execute("SELECT mbid FROM mb_artist_names WHERE name = ?", (a["norm"],)).fetchone()
        if r and r["mbid"]:
            return r["mbid"]
    return None


def relations(conn: sqlite3.Connection, params: dict) -> dict:
    """An artist's MusicBrainz neighbours, only as cached: its page's members and bands, jimbo-dj's related artists."""
    param, value = seed_of(params)
    out = {"artists": [], "mbid": None, "page": False, "related": False, "applies": param == "artist_key"}
    if param != "artist_key":
        return out
    a = _artist(conn, value)
    mbid = _mbid_of(conn, a)
    out["mbid"] = mbid
    if not mbid:
        return out
    have = legacy.table_names(conn)
    found: dict[str, dict] = {}

    def add(mb: str | None, name: str | None, code: str, text: str | None = None) -> None:
        if not name or mb == mbid:
            return
        k = mb or f"name:{norm_artist(name)}"
        it = found.setdefault(k, {"by": "relations", "mbid": mb, "name": name, "reasons": []})
        reason = {"code": code, "text": text}
        if reason not in it["reasons"]:
            it["reasons"].append(reason)

    if "mb_artist_pages" in have:
        r = conn.execute("SELECT status, data FROM mb_artist_pages WHERE mbid = ?", (mbid,)).fetchone()
        if r and r["status"] == "ok" and r["data"]:
            out["page"] = True
            d = json.loads(r["data"])
            for m in d.get("members") or []:
                add(m.get("mbid"), m.get("name"), "member")
            for m in d.get("member_of") or []:
                add(m.get("mbid"), m.get("name"), "band")
    if "mb_related" in have:
        r = conn.execute("SELECT status, data FROM mb_related WHERE kind = 'artist' AND mbid = ?", (mbid,)).fetchone()
        if r and r["status"] == "ok" and r["data"]:
            out["related"] = True
            for x in json.loads(r["data"]).get("artists") or []:
                for why in x.get("reasons") or [None]:
                    add(x.get("mbid"), x.get("name"), "related", why)
    by_norm, by_mbid = dp._artists(conn)
    lib = (by_norm, by_mbid)
    plays_ok = {"listens"} <= have
    rows = []
    for it in found.values():
        norm = norm_artist(it["name"])
        key = (by_mbid.get(it["mbid"]) if it["mbid"] else None) or by_norm.get(norm)
        plays = 0
        if plays_ok and norm:
            plays = conn.execute("SELECT COUNT(*) FROM listens WHERE counted = 1 AND match_key >= ? AND match_key < ?",
                                 (norm + "|", norm + "}")).fetchone()[0]
        rows.append({**it, "norm": norm, "artist_key": key, "plays": plays,
                     "story": dp.artist_subject(conn, norm, it["mbid"], lib) if (key or plays) else None})
    rows.sort(key=lambda x: (-(x["artist_key"] is not None), -x["plays"], x["name"].lower()))
    out["artists"] = rows
    return out


def neighbour_rows(conn: sqlite3.Connection, params: dict, tz: str | None, by: str | None = None) -> list[dict]:
    """PX: ``discover.neighbours``' rows: the seed's neighbours, by sound (artists), by the styles of the closest
    tracks, and by MusicBrainz relations, or one of the three."""
    if by is not None and by not in BY:
        raise ValueError(f"by is one of {', '.join(BY)}")
    out: list[dict] = []
    if by in (None, "sound", "styles"):
        s = sound(conn, params, tz)
        out += (s["artists"] if by in (None, "sound") else []) + (s["styles"] if by in (None, "styles") else [])
    if by in (None, "relations"):
        out += relations(conn, params)["artists"]
    return out


def close_rows(conn: sqlite3.Connection, params: dict, tz: str | None, near_artist: int | None = None,
               near_style: str | None = None) -> list[dict]:
    """PX: ``discover.close``' rows: the tracks closest in sound to the seed, or those of one neighbour (an artist's,
    or those keeping a style)."""
    rows = sound(conn, params, tz)["tracks"]
    if near_artist is not None:
        rows = [t for t in rows if t["artist_key"] == near_artist]
    if near_style is not None:
        rows = [t for t in rows if near_style.lower() in (s.lower() for s in t["styles"])]
    return rows


def neighbours_page(conn: sqlite3.Connection, params: dict, tz: str | None) -> dict:
    """``GET /api/discover/neighbours?artist_key=|style=``: both kinds of neighbours, each with why."""
    s = sound(conn, params, tz)
    rel = relations(conn, params)
    return {"seed": s["seed"], "sound": {k: s[k] for k in ("n", "analysed", "artists", "styles", "seed_tracks",
                                                           "seed_analysed")} | {"tracks": len(s["tracks"])},
            "relations": rel, "rules": {"sound": RULES["sound"].format(n=SOUND_N), "relations": RULES["relations"]}}


def home_seed(conn: sqlite3.Connection) -> int | None:
    """DISCOVER's neighbours teaser: the library artist you've played most lately (jimbo-dj's recent taste), else the
    library artist with the most counted plays; None without plays."""
    if not {"listens", "listen_matches", "tracks"} <= legacy.table_names(conn):
        return None
    keys = vd.recent_keys(conn)
    if keys:
        r = conn.execute("SELECT artist_key FROM tracks WHERE rating_key = ? AND removed_at IS NULL", (keys[0],)).fetchone()
        if r:
            return r["artist_key"]
    return None


# --- the album of the day and the dig ------------------------------------------------------------------------------

def _today(conn: sqlite3.Connection, tz: str | None):
    return dp.today_in(history.listen_tz(conn, tz))


def day(conn: sqlite3.Connection, tz: str | None) -> dict | None:
    """jimbo-dj's album of the day (vendored), with its analysed tracks' keys; None when nothing fits."""
    idx = index(conn)
    if idx is None or not len(idx) or not {"listens", "listen_matches"} <= legacy.table_names(conn):
        return None
    today = _today(conn, tz)
    key = ("day", idx.stamp, history.cache_key(conn, tz), today.isoformat(), _bans_key(conn))

    def make():
        hist = library.track_plays(conn, tz)
        with vh.using(hist):
            a = vd.album_of_the_day(conn, idx, hist, today=today, exclude=_bans(conn))
        if a is None:
            return None
        keys = sorted(k for k, m in idx.meta.items() if m["album_key"] == a["album_key"] and k in idx.pos)
        return {**a, "keys": keys}

    return _memoised(key, make)


def day_rows(conn: sqlite3.Connection, tz: str | None) -> list[dict]:
    """PX: ``discover.day`` and ``discover.day_plays``' rows: the album of the day's analysed tracks, each with its
    plays (jimbo-dj's plays_of: every source's counted plays, or Plex's count when it's more)."""
    a = day(conn, tz)
    if a is None:
        return []
    idx = index(conn)
    hist = library.track_plays(conn, tz)
    out = []
    for k in a["keys"]:
        m = idx.meta[k]
        out.append({"rating_key": k, "title": m["title"], "artist": m["artist"], "album": m["album"],
                    "album_key": m["album_key"], "plays": vh.plays_of(m, hist)})
    return out


def dig(conn: sqlite3.Connection) -> dict | None:
    """jimbo-dj's ``_dig_summary``: the newest dig mix (mixes.latest, vendored) and its saved playlist, or None."""
    if "tracks" not in legacy.table_names(conn):
        return None
    m = mixes.latest(conn, vectors.get(conn), "dig")
    if not m:
        return None
    saved = None
    if "saved_playlists" in legacy.table_names(conn):
        r = conn.execute("SELECT id, title FROM saved_playlists WHERE title = ? OR title LIKE ? ORDER BY id DESC LIMIT 1",
                         (m["title"], f"% {m['title']}")).fetchone()
        saved = dict(r) if r else None
    return {"title": m["title"], "period": m["period"], "created_at": m["created_at"], "tracks": len(m["tracks"]),
            "minutes": m["minutes"], "preview": [_track(t) for t in m["tracks"][:5]], "saved": saved,
            "keys": [t["rating_key"] for t in m["tracks"]]}


def _track(t: dict) -> dict:
    return {k: t.get(k) for k in ("rating_key", "title", "artist", "artist_key", "album", "album_key")}


def dig_rows(conn: sqlite3.Connection) -> list[dict]:
    """PX: ``discover.dig``' rows: the newest dig's tracks, in its order."""
    if "tracks" not in legacy.table_names(conn):
        return []
    m = mixes.latest(conn, vectors.get(conn), "dig")
    return [_track(t) for t in (m or {}).get("tracks", [])]


def day_page(conn: sqlite3.Connection, tz: str | None) -> dict:
    """``GET /api/discover/day``: jimbo-dj's ``GET /api/discover`` (Home's discovery): the album of the day and the
    newest library dig; each null with why."""
    a = day(conn, tz)
    album = None
    if a is not None:
        album = {k: v for k, v in a.items() if k != "keys"}
    idx = index(conn)
    return {"album": album, "dig": (lambda d: d and {k: v for k, v in d.items() if k != "keys"})(dig(conn)),
            "today": _today(conn, tz).isoformat(), "analysed": bool(idx is not None and len(idx)),
            "rules": {"day": RULES["day"], "dig": RULES["dig"]}}
