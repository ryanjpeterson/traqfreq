"""jimbo-dj's similar.py, the two helpers rules.build uses: ``_norm_title`` (a song goes in once, ``pick``) and
``_public`` (a track as make.details hands it on), copied unchanged at 1d8a7cb. T48 (DISCOVER's neighbours) copies
Radio's search unchanged too: ``CANDIDATES``, ``DAY``, ``log``, ``seed_tracks``, ``plex_sonic``, ``more_like`` and
``seed_info``, the sound neighbours of a seed track, album, artist or set of tracks by the vectors index
(vendor/jimbodj_vectors.py's ``Index``; ``history`` is vendor/history.py, ``track_stats`` handed in with ``using``).
Nothing here writes; ``plex_sonic`` is only called with a server, and traqfreq never passes one."""
from __future__ import annotations

import json
import logging
import math
import re
import time

import numpy as np

from . import flow
from .jimbodj_vectors import Index

VENDORED_FROM = ("jimbo-dj 1d8a7cb src/jimbodj/similar.py (_norm_title, _public; T48: CANDIDATES, DAY, log, seed_tracks, "
                 "plex_sonic, more_like, seed_info)")


# --- src/jimbodj/similar.py -------------------------------------------------------------------------------
def _norm_title(s: str | None) -> str:
    s = (s or "").lower()
    s = re.sub(r"\s*[\(\[].*?[\)\]]", "", s)  # (Remastered 2011), [Live]
    s = re.sub(r"\s+-\s+(remaster|live|mono|stereo|demo|edit|version).*$", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _public(m: dict) -> dict:
    d = {"key": m.get("key"), "scale": m.get("scale")}
    d |= {k: m[k] for k in ("rating_key", "artist", "artist_key", "track_artist", "title", "album", "album_key",
                           "year", "duration_ms", "bpm", "bpm_confidence", "camelot", "loudness_lufs",
                           "danceability", "aggressive", "relaxed", "happy", "sad", "voice")}
    d["moods"] = list(json.loads(m["moods"] or "{}"))[:3] if isinstance(m["moods"], str) else list(m["moods"] or [])[:3]
    d["genres"] = [g.split("---")[-1] for g in (json.loads(m["genres"] or "{}") if isinstance(m["genres"], str) else m["genres"] or {})][:2]
    return d


# --- src/jimbodj/similar.py (T48: Radio's search) ------------------------------------------------------------
log = logging.getLogger(__name__)
CANDIDATES = 800
DAY = 86400


def seed_tracks(con, seed: dict) -> tuple[list[int], str]:
    """The seed's rating keys and a label. seed = {"type": "track"|"album"|"artist", "key": int}."""
    if seed["type"] == "filter":
        if not seed.get("keys"):
            raise KeyError("nothing matches those filters")
        return list(seed["keys"]), seed.get("label") or "these tracks"
    kind, key = seed["type"], int(seed["key"])
    col = {"track": "rating_key", "album": "album_key", "artist": "artist_key"}.get(kind)
    if not col:
        raise ValueError(f"unknown seed type {kind!r}")
    rows = con.execute(f"SELECT rating_key, artist, album, title FROM tracks WHERE {col}=? AND removed_at IS NULL", (key,)).fetchall()
    if not rows:
        raise KeyError(f"no {kind} {key}")
    r = rows[0]
    label = {"track": f"{r['artist']} – {r['title']}", "album": f"{r['artist']} – {r['album']}", "artist": r["artist"]}[kind]
    return [x["rating_key"] for x in rows], label


def plex_sonic(server, seed: dict, limit: int = 100) -> tuple[set[int], set[int], set[int]]:
    """Plex's own sonic neighbours of the seed: (track keys, album keys, artist keys). Empty on any error."""
    try:
        item = server.fetchItem(int(seed["key"]))
        sims = item.sonicallySimilar(limit=limit)
    except Exception as e:  # noqa: BLE001 - an extra signal, never required
        log.info("sonicallySimilar unavailable for %s: %s", seed, e)
        return set(), set(), set()
    tracks, albums, artists = set(), set(), set()
    for s in sims:
        {"track": tracks, "album": albums, "artist": artists}.get(s.type, set()).add(int(s.ratingKey))
    return tracks, albums, artists


def more_like(con, index: Index, seed: dict, n: int = 50, per_artist: int = 3, seed_artist_max: int | None = None,
              server=None, now: float | None = None, exclude=None) -> dict:
    """`exclude`: a test for tracks that never go in (bans.get, Never in mixes)."""
    t0 = time.time()
    now = now or time.time()
    if seed["type"] == "prompt":
        # A prompt: its CLAP text vector against every track's CLAP audio (no EffNet: it has no text side).
        # The scores are smaller than audio-to-audio ones, so they're stretched to the same 0–1 range.
        keys, label, analysed = [], seed["text"], []
        if not len(index):
            raise LookupError("nothing has been analysed yet")
        raw = index.clap @ seed["vector"]
        lo, hi = float(np.percentile(raw, 5)), float(raw.max())
        sims = np.clip((raw - lo) / max(hi - lo, 1e-6), 0, 1).astype(np.float32)
    else:
        keys, label = seed_tracks(con, seed)
        analysed = [k for k in keys if k in index.pos]
        if not analysed:
            raise LookupError(f"{label} hasn't been analysed yet")
        qc, qe = index.profile(analysed)
        sims = index.similarity(qc, qe)
    seed_set = set(keys)
    top = np.argsort(-sims)[: CANDIDATES + len(seed_set)]

    s_tracks, s_albums, s_artists = plex_sonic(server, seed) if server is not None and seed["type"] not in ("filter", "prompt") else (set(), set(), set())
    from . import history
    hist = history.track_stats(con)
    max_views = max((history.plays_of(m, hist) for m in index.meta.values()), default=0) or 1
    seed_artist = index.meta.get(analysed[0], {}).get("artist_key") if analysed else None
    if seed_artist_max is None:
        seed_artist_max = {"track": 3, "album": 3, "artist": 2, "filter": per_artist, "prompt": per_artist}[seed["type"]]

    cands = []
    for i in top:
        k = int(index.keys[i])
        if k in seed_set or k not in index.meta:
            continue
        m = index.meta[k]
        if exclude and exclude(m):
            continue
        sim = float(sims[i])
        n_plays = history.plays_of(m, hist)
        plays = math.log1p(n_plays) / math.log1p(max_views)
        rating = ((m["user_rating"] or 0) / 10.0) if m["user_rating"] else 0.0
        sonic = k in s_tracks or m["album_key"] in s_albums or m["artist_key"] in s_artists
        last = history.last_of(m, hist)
        days = (now - last) / DAY if last else None
        recent = max(0.0, 1 - days / 14) if days is not None else 0.0
        score = sim + 0.06 * plays + 0.05 * rating + (0.05 if sonic else 0) - 0.08 * recent
        cands.append({**_public(m), "similarity": round(sim, 4), "score": round(score, 4),
                      "why": {"plays": n_plays, "rated": m["user_rating"], "plex_sonic": sonic,
                              "played_days_ago": round(days, 1) if days is not None else None}})
    cands.sort(key=lambda c: -c["score"])

    picked, seen_titles, per = [], set(), {}
    for c in cands:
        t = (c["artist"] or "").lower(), _norm_title(c["title"])
        if t in seen_titles:
            continue  # the same song on another album (live, remaster, compilation)
        cap = seed_artist_max if c["artist_key"] == seed_artist else per_artist
        if per.get(c["artist_key"], 0) >= cap:
            continue
        seen_titles.add(t)
        per[c["artist_key"]] = per.get(c["artist_key"], 0) + 1
        picked.append(c)
        if len(picked) >= n:
            break

    start = _public(index.meta[analysed[0]]) if seed["type"] == "track" else None
    ordered = flow.order(picked, start=start)
    prev = start
    for c in ordered:
        c["transition"] = flow.describe(prev, c)
        prev = c
    public_seed = {k: v for k, v in seed.items() if k not in ("keys", "vector")}
    return {"seed": {**public_seed, "label": label, "tracks": len(keys), "analysed": len(analysed)},
            "info": seed_info(con, index, seed, keys) if keys else None,
            "title": f"More like “{label}”" if seed["type"] == "prompt" else f"More like {label}", "tracks": ordered, "plex_sonic_used": bool(s_tracks or s_albums or s_artists),
            "library_analysed": len(index), "seconds": round(time.time() - t0, 2)}


def seed_info(con, index: Index, seed: dict, keys: list[int]) -> dict:
    """What the seed is, for the top of its page: a track's every measurement (key, tempo, loudness, moods,
    styles, plays across Spotify / Apple Music / Last.fm / Plex, the file); an album's or artist's cover and
    averages. `album_key` is the seed's own album, for its cover."""
    from . import genres, history
    hist = history.track_stats(con)
    if seed["type"] == "track":
        r = con.execute("SELECT t.*, f.loudness_range, f.party, f.approachability, f.engagement, f.key_strength "
                        "FROM tracks t LEFT JOIN features f USING (rating_key) WHERE t.rating_key=?", (keys[0],)).fetchone()
        if not r:
            return {}
        m = index.meta.get(keys[0], {})
        moods = json.loads(m["moods"]) if isinstance(m.get("moods"), str) else (m.get("moods") or {})
        sound = json.loads(m["genres"]) if isinstance(m.get("genres"), str) else (m.get("genres") or {})
        h = hist.get(keys[0]) or {}
        st = genres.get(con)
        kept = set(st.sound_genres.get(keys[0], ()))  # the Discogs genres its metadata allows (genres.py)
        sound = {g: v for g, v in sound.items() if g in kept}
        styles = sorted(((k, v) for k, v in st.scores.get(keys[0], {}).items() if v >= genres.MATCH), key=lambda kv: -kv[1])[:6]
        return {
            "kind": "track", "rating_key": r["rating_key"], "title": r["title"], "artist": r["artist"], "artist_key": r["artist_key"],
            "track_artist": r["track_artist"], "album": r["album"], "album_key": r["album_key"], "year": r["year"],
            "duration_ms": r["duration_ms"], "track_no": r["track_no"],
            **{k: m.get(k) for k in ("bpm", "bpm_confidence", "key", "scale", "camelot", "loudness_lufs", "danceability",
                                     "aggressive", "relaxed", "happy", "sad", "voice")},
            "loudness_range": r["loudness_range"], "party": r["party"], "key_strength": r["key_strength"],
            "moods": [{"label": k, "value": round(v, 3)} for k, v in sorted(moods.items(), key=lambda kv: -kv[1])[:6]],
            "genres": [{"label": k, "value": round(v, 3)} for k, v in sorted(sound.items(), key=lambda kv: -kv[1])[:6]],
            "styles": [{"label": k, "value": round(v, 3)} for k, v in styles],
            "plex_plays": r["view_count"] or 0, "rating": r["user_rating"],
            "last_played": history.last_of(dict(r), hist), "added_at": r["added_at"],
            "history": {"plays": h.get("plays", 0), "first": h.get("first"), "last": h.get("last"),
                        "bands": dict(h.get("bands", {})), "sources": dict(h.get("sources", {}))},
            "file": {"codec": r["codec"], "container": r["container"], "bitrate": r["bitrate"], "bit_depth": r["bit_depth"],
                     "sample_rate": r["sample_rate"], "channels": r["channels"], "size": r["file_size"]},
        }
    ms = [index.meta[k] for k in keys if k in index.meta]
    first = con.execute("SELECT album_key, artist_key, album, artist FROM tracks WHERE rating_key IN (SELECT value FROM json_each(?)) "
                        "ORDER BY view_count DESC LIMIT 1", (json.dumps(keys[:2000]),)).fetchone()
    avg = lambda c: round(float(np.mean([x[c] for x in ms if x.get(c) is not None])), 3) if any(x.get(c) is not None for x in ms) else None  # noqa: E731
    return {"kind": seed["type"], "album_key": first["album_key"] if first else None, "artist_key": first["artist_key"] if first else None,
            "album": first["album"] if first else None, "artist": first["artist"] if first else None,
            "tracks": len(keys), "bpm": avg("bpm"), "danceability": avg("danceability"), "aggressive": avg("aggressive"),
            "relaxed": avg("relaxed"), "loudness_lufs": avg("loudness_lufs"),
            "plays": sum(history.plays_of(x, hist) for x in ms)}
