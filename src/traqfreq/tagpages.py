"""TAGS (P4), read-only: a page per tag, the genre map and movements (T23).

- **A tag's page** (``tag``): where it sits (its ladders up to the broad tag, every path; its children; the
  names inside it under another broad tag), how it got its name (each spelling in Plex with its albums, artists
  and tracks and the tag rules that made it this tag; the broad-tag rule), and its numbers, each opening its rows:
  albums carrying it, albums under it, a broad tag's albums missing it, artists carrying it, the live tracks
  carrying it (jimbo-dj's per-track rule, ``history._genre_tags``), their plays (HISTORY's counted plays of those
  tracks: jimbo-dj's Top genres rule, all time), and its sound (albums whose analyzer styles name it, jimbo-dj's
  ``sound`` count; and what its plays sounded like, jimbo-dj's ``history.sound_of``).
- **The genre map** (``genre_map``): the whole ladder as lines, one per broad tag, its tags as stations on
  their rungs (a tag with two parents is a station on each branch, said so), and the tags with no broad tag.
- **Movements** (``movements``), read from ``movements.json`` in traqfreq's repo: a named set of tags across
  broad tags (Blackgaze with Shoegaze). Shown on the map and on each tag's page; a movement changes no ladder and
  no count: each tag keeps its own broad tag and its own numbers.

Nothing here writes anything.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import threading
from collections import Counter, defaultdict
from datetime import datetime
from itertools import combinations
from pathlib import Path

from . import history, legacy, tags
from .vendor import genres
from .vendor import jimbodj_history as jh
from .vendor import jimbodj_tags as jd

MOVEMENTS_PATH = Path(__file__).with_name("movements.json")
MAP_VERSION = 2  # TX4: a tag's related parts. Bump when the map's or a tag page's answers change
PATHS_MAX = 24   # ladders listed on a tag's page (a tag with many shared parents could have more)

RULES = {
    "ladders": "every path from the tag up to its broad tag, through its parents (the nearest heads in use under "
               "the same broad tag)",
    "children": "the tags whose nearest head is this one",
    "spellings": "each way Plex spells the tag (album, artist and track genres) and the tag rules that turned it "
                 "into this tag (jimbo-dj's tag_rules.json)",
    "tracks": "live tracks carrying the tag by jimbo-dj's per-track rule (history._genre_tags: the album's Plex "
              "genres, then the track's own, through the tag rules, junk left out)",
    "plays": "HISTORY's counted plays (counted = 1) of those tracks, all time: jimbo-dj's Top genres rule (a play "
             "counts for every tag its library track carries; a play with no library track has no genre)",
    "sound": "albums whose analyzer styles name the tag (a style counts for an album when at least "
             f"{round(jd.SOUND_SHARE * 100)}% of its analysed tracks keep it: jimbo-dj's sound count)",
    "profile": "what the tag's plays sounded like: the analysis of its tracks, each weighted by its plays "
               "(jimbo-dj's history.sound_of; at least 20 analysed plays)",
    "line": "one line per broad tag: its tags as stations, each on its rung (a tag under two parents is a station "
            "on both branches)",
    "movement": "a named set of tags across broad tags, from traqfreq's movements.json; it changes no ladder and "
                "no count",
    # TX4: a tag's related parts, each from data traqfreq already reads
    "neighbours": "its parents, its children and its siblings (the other children of its parents) on the ladder, "
                  "each ranked by the albums carrying it, most first, ties by name; siblings capped at 12",
    "together": "the tags carried by the same albums, scored by the cosine of the two album sets "
                "(shared / √(albums × albums)); only pairs sharing at least 3 albums, its own parents and children "
                "left out; the top 12 by score, then by shared albums",
    "together_tracks": "the styles or moods kept by the same tracks, scored by the cosine of the two track sets "
                       "(shared / √(tracks × tracks)); only pairs sharing at least 3 tracks; the top 12 by score, "
                       "then by shared tracks",
    "artists": "the top 10 artists by the counted plays of the tag's tracks (the tag's plays, by artist), then the "
               "top 10 by the albums carrying the tag",
    "albums": "the top 10 albums by the counted plays of the tag's tracks on them",
    "playlists": "traqfreq's saved playlists touching the tag: names it (a genre or style condition in its tree "
                 "names it), reaches it (a condition names another tag of its movement), holds it (at least 10% of "
                 "its live stored tracks carry it); ranked in that order, then by share",
    "periods": "the counted plays of the tag's tracks per year in the listening time zone (HISTORY's rows with the "
               "tag filter: jimbo-dj's Top genres rule)",
    "style": "live tracks whose analyzer styles keep the style (genres.Styles.sound_genres: jimbo-dj's strict test)",
    "mood": "live tracks whose analysis keeps the mood (features.moods: jimbo-dj's mood filter, browse.py)",
    "spelling": "the albums, artists and live tracks whose Plex genres spell the tag this way",
    "sound_plays": "HISTORY's counted plays (counted = 1) of those tracks, all time",
}

TOGETHER_MIN = 3     # shared albums (or tracks) for a pair to count
TOGETHER_TOP = 12
SIBLINGS_MAX = 12
TOP = 10
HOLDS_SHARE = 0.10   # a playlist holds a tag when this share of its live stored tracks carry it
KINDS = ("genre", "style", "mood", "spelling")


# --- movements ----------------------------------------------------------------------------------------------

def load_movements(path: Path = MOVEMENTS_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def movements_stamp(path: Path = MOVEMENTS_PATH) -> str:
    raw = path.read_bytes()
    return f"m{json.loads(raw).get('version', 0)}:{hashlib.sha1(raw).hexdigest()[:8]}"


def movements(lib: jd.Library, lad: dict, data: dict | None = None) -> list[dict]:
    """Each movement with its tags through jimbo-dj's rules: in use or not, on which line and rung, their numbers."""
    data = data or load_movements()
    R, nodes = lib.rules, lad["nodes"]
    out = []
    for m in data["movements"]:
        members, seen = [], set()
        for raw in m["tags"]:
            for p in R.parse(raw):
                k = p["key"]
                if not k or k in seen or p["junk"]:
                    continue
                seen.add(k)
                n = nodes.get(k)
                members.append({"key": k, "name": n["name"] if n else p["name"], "in_use": bool(n and n["in_use"]),
                                "broad": n["broad"] if n else R.broad(k), "rung": n["rung"] if n else None,
                                "albums": n["albums"] if n else 0, "artists": n["artists"] if n else 0})
        broads = list(dict.fromkeys(x["broad"] for x in members if x["broad"]))
        out.append({"id": m["id"], "name": m["name"], "about": m.get("about", ""), "tags": members,
                    "broads": broads, "in_use": sum(1 for x in members if x["in_use"])})
    return out


def movements_of(mvs: list[dict]) -> dict[str, list[dict]]:
    """tag key → the movements naming it."""
    out: dict[str, list[dict]] = {}
    for m in mvs:
        for x in m["tags"]:
            out.setdefault(x["key"], []).append({"id": m["id"], "name": m["name"]})
    return out


# --- plays --------------------------------------------------------------------------------------------------

_plays: dict[str, Counter] = {}
_plays_lock = threading.Lock()


def plays_by_track(conn: sqlite3.Connection, default_tz: str | None = None) -> Counter | None:
    """HISTORY's counted plays per library track (``COALESCE(listens.rating_key, listen_matches.rating_key)``, the
    track jimbo-dj's ``_plays`` gives each play), once per history state. None without HISTORY's tables."""
    if not {"listens", "listen_matches"} <= legacy.table_names(conn):
        return None
    key = f"{tags.legacy_id(conn)}|{history.cache_key(conn, default_tz)}"
    with _plays_lock:
        hit = _plays.get(key)
        if hit is None:
            _plays.clear()
            hit = _plays[key] = Counter({rk: n for rk, n in conn.execute(
                "SELECT COALESCE(l.rating_key, m.rating_key) rk, COUNT(*) FROM listens l "
                "LEFT JOIN listen_matches m ON m.match_key = l.match_key "
                "WHERE l.counted = 1 AND COALESCE(l.rating_key, m.rating_key) IS NOT NULL GROUP BY rk")})
        return hit


def _tracks_of(conn: sqlite3.Connection, key: str) -> list[int]:
    """Live tracks carrying a tag by jimbo-dj's per-track rule."""
    return [rk for rk, ks in tags.jimbodj_track_tags(conn).items() if key in ks]


def sound_index(conn: sqlite3.Connection, lib: jd.Library) -> dict[str, set[int]]:
    """tag key → the albums whose analyzer styles name it at SOUND_SHARE (what jimbo-dj's index counts as
    ``sound``). Worked out once per Library (one per data stamp; the styles' stamp is in it) and kept with it."""
    hit = getattr(lib, "_traqfreq_sound", None)
    if hit is not None:
        return hit
    out: dict[str, set[int]] = {}
    if {"features", "analysis"} <= legacy.table_names(conn):
        try:
            by_album = jd._sound_by_album(conn)
        except Exception:  # noqa: BLE001 - no analysis yet, as jimbo-dj's Library has it
            by_album = {}
        R = lib.rules
        for a, s in by_album.items():
            for k in {p["key"] for g, v in s.items() if v >= jd.SOUND_SHARE for p in R.parse(g)}:
                out.setdefault(k, set()).add(a)
    lib._traqfreq_sound = out
    return out


def _sound_albums(conn: sqlite3.Connection, lib: jd.Library, key: str) -> set[int]:
    return set(sound_index(conn, lib).get(key, ()))


# --- a tag's page -------------------------------------------------------------------------------------------

def _paths(lad: dict, key: str) -> list[list[str]]:
    """Every path up from a tag to its broad tag, broad tag first."""
    nodes = lad["nodes"]

    def up(k: str, seen: frozenset) -> list[list[str]]:
        ps = [p for p in nodes[k]["parents"] if p not in seen]
        if not ps:
            return [[k]]
        return [path + [k] for p in ps for path in up(p, seen | {k})]

    out = up(key, frozenset())
    return sorted(out, key=lambda p: (len(p), [nodes[k]["name"] for k in p]))[:PATHS_MAX]


def _broad_rule(R: jd.Rules, key: str) -> dict | None:
    """Which rule gives a tag its broad tag: an override in tag_rules.json, or a family genres.family finds."""
    for rx, tag in R.overrides:
        m = rx.search(key)
        if m:
            return {"how": "override", "pattern": rx.pattern, "match": m.group(0), "broad": tag}
    fam = genres.family(key)
    if fam and R.families.get(fam):
        m = next((rx.search(key) for f, rx in genres._FAMILIES if f == fam and rx.search(key)), None)
        return {"how": "family", "family": fam, "match": m.group(0) if m else None, "broad": R.families[fam]}
    return None


def _rule_names(R: jd.Rules) -> dict[str, dict]:
    return {r["id"]: r for r in R.rule_index()}


def tag(conn: sqlite3.Connection, key: str, default_tz: str | None = None, mvs: list[dict] | None = None) -> dict:
    """One tag's page: its place on the ladder, its spellings and rules, its numbers (each with its rows'
    query), its plays and its sound, and the movements naming it."""
    lib, lad = tags._ready(conn)
    R = lib.rules
    k = jd.norm(key)
    n = lad["nodes"].get(k)
    e = lib.index.get(k)
    if n is None and e is None:
        raise tags.NotFound(f"no tag {key!r} in use")
    rules = _rule_names(R)
    spellings = []
    for raw, uses in sorted((e["variants"] if e else {}).items(),
                            key=lambda kv: (-(kv[1]["albums"] + kv[1]["artists"] + kv[1]["tracks"]), kv[0])):
        part = next((p for p in R.parse(raw) if p["key"] == k), None)
        fired = [*(part["rules"] if part else []), *([part["junk"]] if part and part["junk"] else [])]
        spellings.append({"raw": raw, "albums": uses["albums"], "artists": uses["artists"], "tracks": uses["tracks"],
                          "same": raw == (n or e)["name"], "split": len(R.parse(raw)) > 1,
                          "rules": [{"id": r, "label": rules[r]["label"] if r in rules else r} for r in fired]})
    junk = e["junk"] if e else None
    nodes = lad["nodes"]

    def brief(c: str) -> dict:
        x = nodes[c]
        return {"key": c, "name": x["name"], "albums": x["albums"], "under": x["under"], "rung": x["rung"],
                "children": len(x["children"]), "parents": len(x["parents"])}

    tracks = _tracks_of(conn, k)
    played = plays_by_track(conn, default_tz)
    weights = Counter({rk: played[rk] for rk in tracks if played and played[rk]}) if played is not None else Counter()
    profile = None
    if weights and "features" in legacy.table_names(conn):
        profile = jh.sound_of(conn, weights)
    sound = _sound_albums(conn, lib, k)
    row = next((r for r in lib.tag_rows() if r["key"] == k), None)
    mv = [m for m in (mvs or []) if any(x["key"] == k for x in m["tags"])]
    return {
        "key": k, "name": (n or e)["name"], "in_use": bool(n and n["in_use"]) or bool(e),
        "junk": {"id": junk, "label": rules[junk]["label"] if junk in rules else junk,
                 "why": rules[junk]["why"] if junk in rules else None} if junk else None,
        "broad": n["broad"] if n else None, "root": bool(n and n["root"]), "rung": n["rung"] if n else None,
        "broad_rule": _broad_rule(R, k) if n and n["broad"] and not junk else None,
        "ladders": [[{"key": p, "name": nodes[p]["name"], "rung": nodes[p]["rung"]} for p in path]
                    for path in _paths(lad, k)] if n and n["broad"] else [],
        "parents": [brief(p) for p in n["parents"]] if n else [],
        "children": [brief(c) for c in n["children"]] if n else [],
        "below": n["below"] if n else 0,
        "other_heads": n["other_heads"] if n else [],
        "spellings": spellings,
        "issues": row["issues"] if row else [],
        "numbers": {
            "albums": len(e["albums"]) if e else 0,
            "under": n["under"] if n else 0,
            "missing": n["missing"] if n and n["root"] else None,
            "artists": len(e["artists"]) if e else 0,
            "tracks": len(tracks),
            "plays": sum(weights.values()) if played is not None else None,
            "sound": len(sound),
            "musicbrainz": e["mb"] if e else 0,
        },
        "history": played is not None,
        "profile": profile,
        "movements": mv,
        "related": related(conn, k, default_tz, mvs if mvs is not None else movements(lib, lad)),
        "rules": RULES,
    }


def track_rows(conn: sqlite3.Connection, key: str, sort: str = "plays", default_tz: str | None = None,
               artist_key: int | None = None, album_key: int | None = None) -> dict:
    """PX (TX3): the one place a tag's tracks are chosen (the rows page and the number page): its key and name, and
    every live track carrying it (jimbo-dj's per-track rule) with its counted plays, sorted as the rows page lists
    them; ``artist_key`` and ``album_key`` narrow them."""
    if sort not in ("plays", "album"):
        raise ValueError("sort is plays or album")
    lib, lad = tags._ready(conn)
    k = jd.norm(key)
    n = lad["nodes"].get(k)
    if n is None and k not in lib.index:
        raise tags.NotFound(f"no tag {key!r} in use")
    keys = _tracks_of(conn, k)
    played = plays_by_track(conn, default_tz) or Counter()
    rows = []
    for i in range(0, len(keys), 900):
        part = keys[i:i + 900]
        rows += [dict(r) for r in conn.execute(
            "SELECT rating_key, title, artist, artist_key, album, album_key, disc, track_no FROM tracks "
            f"WHERE rating_key IN ({','.join('?' * len(part))})", part)]
    if artist_key is not None:
        rows = [r for r in rows if r["artist_key"] == artist_key]
    if album_key is not None:
        rows = [r for r in rows if r["album_key"] == album_key]
    for r in rows:
        r["plays"] = played.get(r["rating_key"], 0)
    by_album = lambda r: ((r["artist"] or "").lower(), (r["album"] or "").lower(), r["disc"] or 0, r["track_no"] or 0,  # noqa: E731
                          (r["title"] or "").lower())
    rows.sort(key=(lambda r: (-r["plays"], *by_album(r))) if sort == "plays" else by_album)
    name = n["name"] if n else lib.index[k]["name"]
    return {"key": k, "name": name, "root": bool(n and n["root"]), "rows": rows}


def tag_tracks(conn: sqlite3.Connection, key: str, sort: str = "plays", limit: int = 50, offset: int = 0,
               default_tz: str | None = None, artist_key: int | None = None, album_key: int | None = None) -> dict:
    """The live tracks carrying a tag (jimbo-dj's per-track rule), each with its counted plays."""
    q = track_rows(conn, key, sort, default_tz, artist_key, album_key)
    rows = q["rows"]
    page, limit, offset = tags._page(rows, limit, offset)
    return {"tag": {"key": q["key"], "name": q["name"], "root": q["root"]}, "sort": sort, "rule": RULES["tracks"],
            "plays_rule": RULES["plays"], "total": len(rows), "plays": sum(r["plays"] for r in rows),
            "limit": limit, "offset": offset, "items": page}


# --- the genre map -------------------------------------------------------------------------------------------

def genre_map(lib: jd.Library, lad: dict, mvs: list[dict]) -> dict:
    """The whole ladder as lines: one per broad tag, its tags as stations on their rungs."""
    nodes = lad["nodes"]
    mof = movements_of(mvs)

    def station(k: str, parent: str | None, seen: frozenset) -> dict:
        x = nodes[k]
        also = [nodes[p]["name"] for p in x["parents"] if p != parent]
        kids = [c for c in x["children"] if c not in seen]
        return {"key": k, "name": x["name"], "albums": x["albums"], "under": x["under"], "rung": x["rung"],
                "in_use": x["in_use"], "also": also, "movements": [m["id"] for m in mof.get(k, [])],
                "stations": [station(c, k, seen | {k}) for c in kids]}

    def count(st: list[dict]) -> int:
        return sum(1 + count(s["stations"]) for s in st)

    lines = []
    for r in lad["roots"]:
        x = nodes[r]
        st = [station(c, r, frozenset({r})) for c in x["children"]]
        lines.append({"key": r, "name": x["name"], "albums": x["albums"], "under": x["under"], "missing": x["missing"],
                      "in_use": x["in_use"], "tags": x["below"], "stations": st, "stops": count(st),
                      "movements": [m["id"] for m in mof.get(r, [])]})
    alone = [{"key": k, "name": nodes[k]["name"], "albums": nodes[k]["albums"], "under": nodes[k]["under"],
              "movements": [m["id"] for m in mof.get(k, [])]} for k in lad["alone"]]
    return {"lines": lines, "alone": alone, "movements": mvs,
            "summary": {"lines": len(lines), "tags": lad["summary"]["tags"], "alone": len(alone),
                        "shared": lad["summary"]["shared"], "deepest": lad["summary"]["deepest"],
                        "movements": len(mvs)},
            "rules": RULES}


def map_key(conn: sqlite3.Connection) -> str:
    return f"g{MAP_VERSION}|{movements_stamp()}|{tags.cache_key(conn)}"


def overview(conn: sqlite3.Connection) -> dict:
    lib, lad = tags._ready(conn)
    return genre_map(lib, lad, movements(lib, lad))


# --- TX4: a tag's related parts --------------------------------------------------------------------------------

def _cosine_pairs(sets: dict[str, set]) -> dict[str, list[tuple[str, int, float]]]:
    """Every pair of names sharing at least TOGETHER_MIN items, with its count and cosine score, by name: one pass
    over the items' name sets."""
    per_item: dict = defaultdict(set)
    for name, items in sets.items():
        for i in items:
            per_item[i].add(name)
    pairs: Counter = Counter()
    for names in per_item.values():
        for a, b in combinations(sorted(names), 2):
            pairs[(a, b)] += 1
    out: dict[str, list[tuple[str, int, float]]] = defaultdict(list)
    for (a, b), n in pairs.items():
        if n < TOGETHER_MIN:
            continue
        score = round(n / math.sqrt(len(sets[a]) * len(sets[b])), 3)
        out[a].append((b, n, score))
        out[b].append((a, n, score))
    return out


def together_index(lib: jd.Library) -> dict[str, list[tuple[str, int, float]]]:
    """Tag key → the tags sharing its albums (cosine of the album sets), worked out for every tag at once and kept
    with the Library (one per data stamp)."""
    hit = getattr(lib, "_traqfreq_together", None)
    if hit is None:
        hit = lib._traqfreq_together = _cosine_pairs(
            {k: set(e["albums"]) for k, e in lib.index.items() if not e["junk"] and e["albums"]})
    return hit


def _rank(xs: list[dict], by: str = "albums") -> list[dict]:
    return sorted(xs, key=lambda x: (-x[by], x["name"].lower()))


def _neighbours(lad: dict, k: str) -> dict:
    nodes = lad["nodes"]
    n = nodes.get(k)
    if n is None:
        return {"parents": [], "children": [], "siblings": [], "siblings_total": 0, "siblings_of": None}

    def chip(c: str) -> dict:
        return {"key": c, "name": nodes[c]["name"], "albums": nodes[c]["albums"]}

    sib = {c for p in n["parents"] for c in nodes[p]["children"]} - {k}
    siblings = _rank([chip(c) for c in sib])
    first = _rank([chip(p) for p in n["parents"]])
    return {"parents": first, "children": _rank([chip(c) for c in n["children"]]),
            "siblings": siblings[:SIBLINGS_MAX], "siblings_total": len(siblings),
            "siblings_of": first[0] if first else None}


def _together(lib: jd.Library, lad: dict, k: str) -> list[dict]:
    n = lad["nodes"].get(k)
    skip = {k, *(n["parents"] if n else ()), *(n["children"] if n else ())}
    rows = [(o, shared, score) for o, shared, score in together_index(lib).get(k, []) if o not in skip]
    rows.sort(key=lambda x: (-x[2], -x[1], lib.index[x[0]]["name"].lower()))
    return [{"key": o, "name": lib.index[o]["name"], "shared": shared, "score": score,
             "albums": len(lib.index[o]["albums"])} for o, shared, score in rows[:TOGETHER_TOP]]


def _track_meta(conn: sqlite3.Connection, keys) -> dict[int, dict]:
    keys = list(keys)
    out = {}
    for i in range(0, len(keys), 900):
        part = keys[i:i + 900]
        for r in conn.execute("SELECT rating_key, title, artist, artist_key, album, album_key FROM tracks "
                              f"WHERE rating_key IN ({','.join('?' * len(part))})", part):
            out[r[0]] = {"title": r[1], "artist": r[2], "artist_key": r[3], "album": r[4], "album_key": r[5]}
    return out


def _by_plays(conn: sqlite3.Connection, tracks: list[int], played: Counter | None) -> tuple[list[dict], list[dict]]:
    """The top artists and albums by the counted plays of these tracks (zeros left out: nothing to open)."""
    if not played:
        return [], []
    meta = _track_meta(conn, [rk for rk in tracks if played.get(rk)])
    art, alb, an, bn = Counter(), Counter(), {}, {}
    for rk, m in meta.items():
        if m["artist_key"] is not None:
            art[m["artist_key"]] += played[rk]
            an.setdefault(m["artist_key"], m["artist"] or "?")
        if m["album_key"] is not None:
            alb[m["album_key"]] += played[rk]
            bn.setdefault(m["album_key"], (m["album"] or "?", m["artist"] or "?"))
    top = lambda c, nm: sorted(c.items(), key=lambda kv: (-kv[1], str(nm[kv[0]]).lower()))[:TOP]  # noqa: E731
    return ([{"artist_key": a, "name": an[a], "plays": n} for a, n in top(art, an)],
            [{"album_key": a, "title": bn[a][0], "artist": bn[a][1], "plays": n} for a, n in top(alb, bn)])


def _artists_by_albums(lib: jd.Library, k: str) -> list[dict]:
    e = lib.index.get(k)
    c, nm = Counter(), {}
    for a in (e["albums"] if e else ()):
        al = lib.albums.get(a)
        if al and al["artist_key"] is not None:
            c[al["artist_key"]] += 1
            nm.setdefault(al["artist_key"], al["artist"] or "?")
    return [{"artist_key": a, "name": nm[a], "albums": n}
            for a, n in sorted(c.items(), key=lambda kv: (-kv[1], nm[kv[0]].lower()))[:TOP]]


def _named_in(spec) -> list[str]:
    """Every genre or style a playlist's spec names (its tree's conditions, a blend's parts), as written."""
    out: list[str] = []
    if isinstance(spec, dict):
        if spec.get("f") in ("genre", "style") and isinstance(spec.get("v"), str):
            out.append(spec["v"])
        if isinstance(spec.get("style"), str):
            out.append(spec["style"])
        for v in spec.values():
            out += _named_in(v)
    elif isinstance(spec, list):
        for v in spec:
            out += _named_in(v)
    return out


def _playlists(conn: sqlite3.Connection, lib: jd.Library, k: str, tracks: set[int], mvs: list[dict]) -> list[dict]:
    if "saved_playlists" not in legacy.table_names(conn):
        return []
    from .vendor import make, store
    R = lib.rules
    mates = {x["key"] for m in mvs if any(t["key"] == k for t in m["tags"]) for x in m["tags"]} - {k}
    live = {r[0] for r in conn.execute("SELECT rating_key FROM tracks WHERE removed_at IS NULL")}
    out = []
    for row in store.listing(conn):
        full = store.get(conn, row["id"]) or row
        named = {p["key"] for raw in _named_in(make.spec_of(full)) for p in R.parse(raw) if not p["junk"]}
        keys = [rk for rk in dict.fromkeys(full.get("keys") or []) if rk in live]
        held = sum(1 for rk in keys if rk in tracks)
        share = held / len(keys) if keys else 0.0
        how = "names" if k in named else "reaches" if named & mates else "holds" if share >= HOLDS_SHARE else None
        if how:
            out.append({"ref": row.get("slug") or str(row["id"]), "title": row["title"], "how": how, "held": held,
                        "live": len(keys), "share": round(share * 100, 1)})
    order = {"names": 0, "reaches": 1, "holds": 2}
    return sorted(out, key=lambda x: (order[x["how"]], -x["share"], x["title"].lower()))


def periods_of(conn: sqlite3.Connection, k: str, default_tz: str | None = None) -> dict | None:
    """The counted plays of a tag's tracks per year (HISTORY's rows with the tag filter), its first play, its
    busiest month and its best year's share of all counted plays that year. None without HISTORY's tables."""
    if not {"listens", "listen_matches"} <= legacy.table_names(conn):
        return None
    frm, w, args, tz, _ = history.where(conn, "play", default_tz=default_tz, tag=k)
    years, months = Counter(), Counter()
    first = None
    for (at,) in conn.execute(f"SELECT l.started_at {frm} WHERE {w}", args):
        d = datetime.fromtimestamp(at, tz)
        years[d.year] += 1
        months[f"{d.year:04d}-{d.month:02d}"] += 1
        first = at if first is None or at < first else first
    if not years:
        return {"years": [], "first": None, "busiest": None, "best": None}
    best_year = max(years.items(), key=lambda kv: (kv[1], -kv[0]))[0]
    f2, w2, a2, _, _ = history.where(conn, "play", default_tz=default_tz, year=best_year)
    all_best = conn.execute(f"SELECT COUNT(*) {f2} WHERE {w2}", a2).fetchone()[0]
    busiest = max(months.items(), key=lambda kv: (kv[1], kv[0]))
    return {"years": [{"year": y, "plays": n} for y, n in sorted(years.items())],
            "first": datetime.fromtimestamp(first, tz).date().isoformat(),
            "busiest": {"month": busiest[0], "plays": busiest[1]},
            "best": {"year": best_year, "plays": years[best_year], "all": all_best,
                     "share": round(years[best_year] / all_best * 100, 1) if all_best else None}}


def related(conn: sqlite3.Connection, k: str, default_tz: str | None = None, mvs: list[dict] | None = None) -> dict:
    """A genre tag's related parts (TX4): neighbours, its movements' other tags, tagged together, artists, albums,
    playlists and periods, each by its rule in RULES."""
    lib, lad = tags._ready(conn)
    mvs = mvs if mvs is not None else movements(lib, lad)
    tracks = _tracks_of(conn, k)
    played = plays_by_track(conn, default_tz)
    by_plays, albums = _by_plays(conn, tracks, played)
    movement = [{"id": m["id"], "name": m["name"],
                 "tags": _rank([{"key": x["key"], "name": x["name"], "albums": x["albums"], "in_use": x["in_use"]}
                                for x in m["tags"] if x["key"] != k])}
                for m in mvs if any(x["key"] == k for x in m["tags"])]
    return {
        "neighbours": _neighbours(lad, k),
        "movement": movement,
        "together": _together(lib, lad, k),
        "artists": {"by_plays": by_plays, "by_albums": _artists_by_albums(lib, k)},
        "albums": albums,
        "playlists": _playlists(conn, lib, k, set(tracks), mvs),
        "periods": periods_of(conn, k, default_tz),
    }


def page_key(conn: sqlite3.Connection, default_tz: str | None = None) -> str:
    """A tag page's cache key: the map's (ladder, movements) and HISTORY's state (its plays and periods)."""
    hk = history.cache_key(conn, default_tz) if {"listens", "listen_matches"} <= legacy.table_names(conn) else "-"
    return f"{map_key(conn)}|{hk}"


# --- TX4: styles, moods and spellings ----------------------------------------------------------------------------

def sound_sets(conn: sqlite3.Connection, lib: jd.Library) -> dict[str, dict[str, tuple[str, set[int]]]]:
    """{"style": {lower name: (name, live tracks keeping it)}, "mood": {…}}: the analyzer's styles (Styles'
    sound_genres, the part after "---") and moods (features.moods keys) per live track, once per Library."""
    hit = getattr(lib, "_traqfreq_sound_sets", None)
    if hit is not None:
        return hit
    out: dict[str, dict[str, tuple[str, set[int]]]] = {"style": {}, "mood": {}}
    st = tags.styles(conn)
    if st is not None:
        for rk, gs in st.sound_genres.items():
            for g in gs:
                name = g.partition("---")[2] or g
                out["style"].setdefault(name.lower(), (name, set()))[1].add(rk)
        live = {r[0] for r in conn.execute("SELECT rating_key FROM tracks WHERE removed_at IS NULL")}
        for rk, raw in conn.execute("SELECT rating_key, moods FROM features WHERE moods IS NOT NULL"):
            if rk not in live:
                continue
            try:
                moods = json.loads(raw) if isinstance(raw, str) else (raw or {})
            except ValueError:
                continue
            for m in moods:
                out["mood"].setdefault(str(m).lower(), (str(m), set()))[1].add(rk)
    lib._traqfreq_sound_sets = out
    return out


def _sound_pairs(conn: sqlite3.Connection, lib: jd.Library, kind: str) -> dict[str, list[tuple[str, int, float]]]:
    attr = f"_traqfreq_pairs_{kind}"
    hit = getattr(lib, attr, None)
    if hit is None:
        hit = _cosine_pairs({k: v[1] for k, v in sound_sets(conn, lib)[kind].items()})
        setattr(lib, attr, hit)
    return hit


def style_genre(lib: jd.Library, lad: dict, name: str) -> dict | None:
    """The tag in use a style names (as the sound count maps them), or None."""
    for p in lib.rules.parse(name):
        n = lad["nodes"].get(p["key"])
        if n and n["in_use"] and not p["junk"]:
            return {"key": p["key"], "name": n["name"]}
    return None


def sound_rows(conn: sqlite3.Connection, kind: str, name: str, default_tz: str | None = None,
               also: str | None = None, artist_key: int | None = None, album_key: int | None = None) -> dict:
    """PX (TX4): the one place a style's or mood's tracks are chosen (its page and its numbers): the live tracks
    keeping it, each with its counted plays, most played first; ``also`` (a second style or mood of the same kind),
    ``artist_key`` and ``album_key`` narrow them."""
    if kind not in ("style", "mood"):
        raise ValueError("kind is style or mood")
    lib, _ = tags._ready(conn)
    sets = sound_sets(conn, lib)[kind]
    hit = sets.get(name.lower())
    if hit is None:
        raise tags.NotFound(f"no {kind} {name!r} kept by a live track")
    keys = set(hit[1])
    out_also = None
    if also is not None:
        other = sets.get(also.lower())
        if other is None:
            raise tags.NotFound(f"no {kind} {also!r} kept by a live track")
        keys &= other[1]
        out_also = {"key": other[0].lower(), "name": other[0]}
    played = plays_by_track(conn, default_tz) or Counter()
    meta = _track_meta(conn, keys)
    rows = [{"rating_key": rk, **m, "plays": played.get(rk, 0)} for rk, m in meta.items()]
    if artist_key is not None:
        rows = [r for r in rows if r["artist_key"] == artist_key]
    if album_key is not None:
        rows = [r for r in rows if r["album_key"] == album_key]
    rows.sort(key=lambda r: (-r["plays"], (r["artist"] or "").lower(), (r["album"] or "").lower(),
                             (r["title"] or "").lower(), r["rating_key"]))
    return {"kind": kind, "key": hit[0].lower(), "name": hit[0], "also": out_also, "rows": rows,
            "history": played is not None}


def sound_tag(conn: sqlite3.Connection, kind: str, name: str, default_tz: str | None = None, limit: int = 50,
              offset: int = 0, also: str | None = None, artist_key: int | None = None,
              album_key: int | None = None) -> dict:
    """A style's or a mood's page (TX4): the tracks keeping it (paged; ``also``, ``artist_key``, ``album_key``
    narrow them, as its numbers do), its numbers, the genre a style names, and its related parts: kept together,
    artists, albums."""
    q = sound_rows(conn, kind, name, default_tz, also, artist_key, album_key)
    lib, lad = tags._ready(conn)
    rows = q["rows"]
    played = Counter({r["rating_key"]: r["plays"] for r in rows})
    by_plays, albums = _by_plays(conn, [r["rating_key"] for r in rows], played)
    sets = sound_sets(conn, lib)[kind]
    together = sorted(_sound_pairs(conn, lib, kind).get(q["key"], []), key=lambda x: (-x[2], -x[1], x[0]))
    page, limit, offset = tags._page(rows, limit, offset)
    return {
        "tag": {"key": q["key"], "name": q["name"], "kind": kind}, "also": q["also"],
        "artist_key": artist_key, "album_key": album_key,
        "genre": style_genre(lib, lad, q["name"]) if kind == "style" else None,
        "numbers": {"tracks": len(rows), "plays": sum(played.values()) if q["history"] else None},
        "history": q["history"],
        "rules": {"tracks": RULES[kind], "plays": RULES["sound_plays"], "together": RULES["together_tracks"],
                  "artists": RULES["artists"], "albums": RULES["albums"]},
        "related": {"together": [{"key": o, "name": sets[o][0], "shared": n, "score": sc, "tracks": len(sets[o][1])}
                                 for o, n, sc in together[:TOGETHER_TOP]],
                    "artists": {"by_plays": by_plays, "by_albums": []}, "albums": albums},
        "total": len(rows), "limit": limit, "offset": offset, "items": page,
    }


def _spelled(raw_json, raw: str) -> bool:
    try:
        vals = json.loads(raw_json) if isinstance(raw_json, str) else (raw_json or [])
    except ValueError:
        return False
    return raw in vals if isinstance(vals, list) else False


def spelling_rows(conn: sqlite3.Connection, raw: str, of: str = "albums") -> dict:
    """PX (TX4): the one place a Plex spelling's rows are chosen: the albums, artists or live tracks whose Plex
    genres spell a tag exactly this way, and what the tag rules make of it."""
    if of not in ("albums", "artists", "tracks"):
        raise ValueError("of is albums, artists or tracks")
    lib, lad = tags._ready(conn)
    parts = lib.rules.parse(raw)
    if not any(raw in (lib.index.get(p["key"]) or {}).get("variants", {}) for p in parts):
        raise tags.NotFound(f"no Plex genre spelled {raw!r}")
    if of == "albums":
        rows = [{"album_key": r[0], "title": r[1], "artist_key": r[2], "year": r[4]}
                for r in conn.execute("SELECT album_key, title, artist_key, genres, year FROM albums") if _spelled(r[3], raw)]
        names = dict(conn.execute("SELECT artist_key, title FROM artists"))
        for r in rows:
            r["artist"] = names.get(r["artist_key"])
        rows.sort(key=lambda a: ((a["artist"] or "").lower(), a["year"] or 0, (a["title"] or "").lower()))
    elif of == "artists":
        rows = sorted(({"artist_key": r[0], "name": r[1]} for r in conn.execute(
            "SELECT artist_key, title, genres FROM artists") if _spelled(r[2], raw)),
            key=lambda a: (a["name"] or "").lower())
    else:
        rows = sorted(({"rating_key": r[0], "title": r[1], "artist": r[2], "album": r[3]} for r in conn.execute(
            "SELECT rating_key, title, artist, album, plex_genres FROM tracks WHERE removed_at IS NULL")
            if _spelled(r[4], raw)), key=lambda t: ((t["artist"] or "").lower(), (t["album"] or "").lower(),
                                                    (t["title"] or "").lower()))
    return {"raw": raw, "parts": parts, "rows": rows}


def spelling(conn: sqlite3.Connection, raw: str) -> dict:
    """A Plex spelling's page (TX4). A spelling the tag rules turn into a tag in use opens that tag's page at its
    spellings (``opens``); a junk one (or one making no tag in use) has its own: its albums, artists and tracks and
    the rule that drops it."""
    lib, lad = tags._ready(conn)
    rules = _rule_names(lib.rules)
    q = spelling_rows(conn, raw, "albums")
    kept = [p for p in q["parts"] if not p["junk"] and p["key"] in lad["nodes"]]
    if kept:
        k = kept[0]["key"]
        e = lib.index.get(k)
        order = sorted((e["variants"] if e else {}).items(),
                       key=lambda kv: (-(kv[1]["albums"] + kv[1]["artists"] + kv[1]["tracks"]), kv[0]))
        n = next((i for i, (r, _) in enumerate(order) if r == raw), 0)
        return {"raw": raw, "opens": {"key": k, "name": lad["nodes"][k]["name"], "spelling": n}}
    junk = [p["junk"] for p in q["parts"] if p["junk"]]
    return {
        "raw": raw, "opens": None,
        "tag": {"key": raw, "name": raw, "kind": "spelling"},
        "junk": [{"id": j, "label": rules[j]["label"] if j in rules else j,
                  "why": rules[j]["why"] if j in rules else None} for j in dict.fromkeys(junk)],
        "makes": [{"key": p["key"], "name": p["name"], "junk": p["junk"]} for p in q["parts"]],
        "numbers": {o: len(spelling_rows(conn, raw, o)["rows"]) for o in ("albums", "artists", "tracks")},
        "rules": {"spelling": RULES["spelling"], "spellings": RULES["spellings"]},
    }


# --- TX4: the "Tags" line on LIBRARY's album, artist and track pages ---------------------------------------------

ENTITY_RULES = {
    "album": "the album's tags (its Plex album genres through the tag rules, as TAGS lists them)",
    "artist": "the artist's top tags by its albums carrying them, most first (at most 10)",
    "track": "the track's tags by jimbo-dj's per-track rule (history._genre_tags)",
}


def entity_tags(conn: sqlite3.Connection, kind: str, key: int) -> dict | None:
    """An album's, artist's or track's tags (each a key and name opening its tag page), with the rule; None without
    jimbo-dj's tag tables."""
    try:
        lib, lad = tags._ready(conn)
    except tags.NoTags:
        return None

    def named(k: str) -> str:
        n = lad["nodes"].get(k)
        return n["name"] if n else (lib.index[k]["name"] if k in lib.index else k)

    if kind == "album":
        a = lib.albums.get(int(key))
        out = [{"key": jd.norm(t["name"]), "name": t["name"]} for t in (a["tags"] if a else [])]
    elif kind == "artist":
        c, nm = Counter(), {}
        for a in lib.albums.values():
            if a["artist_key"] == int(key):
                for t in a["tags"]:
                    k = jd.norm(t["name"])
                    c[k] += 1
                    nm.setdefault(k, t["name"])
        out = [{"key": k, "name": nm[k], "albums": n}
               for k, n in sorted(c.items(), key=lambda kv: (-kv[1], nm[kv[0]].lower()))[:TOP]]
    else:
        out = [{"key": k, "name": named(k)} for k in tags.jimbodj_track_tags(conn).get(int(key), [])]
    return {"items": out, "rule": ENTITY_RULES[kind]}
