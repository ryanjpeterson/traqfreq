"""jimbo-dj's clusters.py, the lookups only: the current run and a cluster by its slug, copied unchanged at
1d8a7cb (``in:cluster:…``). Making clusters (UMAP and HDBSCAN) stays in jimbo-dj. ``ensure_schema`` is a stand-in.

T39 (cut-over 4's re-clustering) copies making clusters unchanged too (``SCHEMA`` … ``playlist``, below):
traqfreq.playlist_jobs runs ``run`` on traqfreq's copy and saves each cluster's ``playlist``. UMAP and HDBSCAN come from
umap-learn and scikit-learn (the ``cluster`` extra, in the image), imported only when a run starts."""
from __future__ import annotations

import json
import logging
import math
import re
import sqlite3
import time
from collections import Counter

import numpy as np

from . import flow
from .vectors import Index

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/clusters.py (current_run_id, slugs, resolve; T39: log, SCHEMA, MOOD_WORDS, RunRejected, MAX_SHARE, MIN_CLUSTERS, embed, group, collapsed, strategies, fit, _describe, _name, _title, distinctive_styles, run, _jaccard, _previous, runs, use_run, list_clusters, playlist)"

# --- src/jimbodj/clusters.py -----------------------------------------------------------------------------
def current_run_id(con: sqlite3.Connection) -> int | None:
    ensure_schema(con)
    r = con.execute("SELECT value FROM meta WHERE key='cluster_run'").fetchone()
    return int(r[0]) if r else None


def slugs(con: sqlite3.Connection, rid: int | None = None) -> dict[int, str]:
    """The current run's clusters by readable slug (/playlists/new/clusters/heavy-grindcore), unique within the run."""
    from .store import unique_slugs
    rid = rid if rid is not None else current_run_id(con)
    return unique_slugs([(r[0], r[1]) for r in con.execute("SELECT id, name FROM clusters WHERE run_id=?", (rid,))]) if rid else {}


def resolve(con: sqlite3.Connection, ref: str | int) -> int | None:
    """A current cluster's id from its slug (or an old numeric id)."""
    from .songs import squash
    ref = str(ref)
    want = squash(ref.lower())
    found = next((i for i, sl in slugs(con).items() if squash(sl) == want), None)
    return found if found is not None else (int(ref) if ref.isdigit() else None)


# --- src/jimbodj/clusters.py (T39: making clusters) -----------------------------------------------------------
log = logging.getLogger(__name__)


SCHEMA = """
CREATE TABLE IF NOT EXISTS cluster_runs (
    id INTEGER PRIMARY KEY, created_at INTEGER NOT NULL, tracks INTEGER, clusters INTEGER,
    noise INTEGER, params TEXT, seconds REAL
);
CREATE TABLE IF NOT EXISTS clusters (
    run_id INTEGER NOT NULL, id INTEGER NOT NULL, name TEXT NOT NULL, size INTEGER NOT NULL,
    stats TEXT, art TEXT, PRIMARY KEY (run_id, id)
);
CREATE TABLE IF NOT EXISTS cluster_members (
    run_id INTEGER NOT NULL, cluster_id INTEGER NOT NULL, rating_key INTEGER NOT NULL, prob REAL,
    PRIMARY KEY (run_id, rating_key)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS cluster_members_c ON cluster_members(run_id, cluster_id);
"""


MOOD_WORDS = {  # MTG-Jamendo tags → words that read well in a name
    "dark": "Dark", "energetic": "Energetic", "relaxing": "Relaxed", "calm": "Calm", "sad": "Melancholy",
    "melancholic": "Melancholy", "happy": "Bright", "uplifting": "Uplifting", "epic": "Epic", "dramatic": "Dramatic",
    "romantic": "Romantic", "love": "Tender", "meditative": "Meditative", "dream": "Dreamy", "space": "Spacey",
    "deep": "Deep", "groovy": "Groovy", "party": "Party", "heavy": "Heavy", "powerful": "Powerful",
    "soft": "Soft", "slow": "Slow", "fast": "Fast", "emotional": "Emotional", "hopeful": "Hopeful",
    "funny": "Playful", "fun": "Fun", "cool": "Cool", "sexy": "Sultry", "inspiring": "Inspiring",
    "nature": "Pastoral", "summer": "Summery", "christmas": "Festive", "melodic": "Melodic", "ballad": "Ballad",
    "action": "Driving", "adventure": "Adventurous", "retro": "Retro", "soundscape": "Ambient",
}


class RunRejected(ValueError):
    """The grouping collapsed (one cluster holding most of the library, or hardly any clusters): the
    current clusters and their Plex playlists are left as they are."""


MAX_SHARE = 0.35   # a cluster with more than this share of the library means the grouping collapsed


MIN_CLUSTERS = 4


def embed(index: Index, n_components: int = 10, n_neighbors: int = 30, seed: int = 42) -> np.ndarray:
    import umap

    x = np.concatenate([index.clap * 0.6, index.eff.astype(np.float32) * (0.4 * math.sqrt(512 / 1280))], axis=1)
    log.info("UMAP on %d tracks", len(x))
    return umap.UMAP(n_components=n_components, n_neighbors=n_neighbors, min_dist=0.0, metric="cosine",
                     random_state=seed, low_memory=True).fit_transform(x)


def group(emb: np.ndarray, min_cluster_size: int, min_samples: int = 10, method: str = "eom") -> tuple[np.ndarray, np.ndarray]:
    from sklearn.cluster import HDBSCAN

    log.info("HDBSCAN (%s, min size %d, min samples %d)", method, min_cluster_size, min_samples)
    hd = HDBSCAN(min_cluster_size=min_cluster_size, min_samples=min_samples, cluster_selection_method=method)
    return hd.fit_predict(emb), hd.probabilities_


def collapsed(labels: np.ndarray) -> str | None:
    """Why this grouping is no good, or None."""
    sizes = np.bincount(labels[labels >= 0]) if (labels >= 0).any() else np.array([], dtype=int)
    if len(sizes) < MIN_CLUSTERS:
        return f"only {len(sizes)} cluster{'s' if len(sizes) != 1 else ''}"
    share = sizes.max() / len(labels)
    if share > MAX_SHARE:
        return f"one cluster holds {share:.0%} of the library"
    return None


def strategies(n: int, min_cluster_size: int) -> list[tuple[int, int, str]]:
    """What to try, in order: the asked-for size, then sizes scaled to the library. On the full library
    (51k tracks, 2026-11-06) "excess of mass" at size 80 put 99% in one cluster; at n/250 (about 200)
    it gave 32 clusters, the biggest 8%. Leaf selection is the last resort (finer, similar noise)."""
    out = [(min_cluster_size, 10, "eom")]
    for mcs, ms, method in [(n // 250, 10, "eom"), (n // 170, 10, "eom"), (n // 170, 10, "leaf"), (n // 100, 15, "leaf")]:
        cand = (max(min_cluster_size, mcs), ms, method)
        if cand not in out:
            out.append(cand)
    return out


def fit(index: Index, min_cluster_size: int = 80, progress=None) -> tuple[np.ndarray, np.ndarray, dict]:
    """Cluster labels (-1 = belongs nowhere), membership strengths and the settings that worked. Raises
    RunRejected when every setting collapses."""
    emb = embed(index)
    tried = []
    for mcs, ms, method in strategies(len(index), min_cluster_size):
        labels, probs = group(emb, mcs, ms, method)
        why = collapsed(labels)
        if why is None:
            return labels, probs, {"min_cluster_size": mcs, "min_samples": ms, "method": method, "tried": tried}
        tried.append(f"{method} {mcs}: {why}")
        log.info("clustering collapsed (%s); trying the next setting", tried[-1])
        progress and progress(f"That grouping collapsed ({why}); trying finer settings…")
    raise RunRejected("every setting collapsed (" + "; ".join(tried) + "). The current clusters are kept.")


def _describe(members: list[dict]) -> dict:
    n = len(members)
    moods, genres, parents = Counter(), Counter(), Counter()
    for m in members:
        for tag, s in (m["moods"] or {}).items():
            moods[tag] += s
        for g, s in (m["genres"] or {}).items():
            genres[g] += s
            parents[g.split("---")[0]] += s
    avg = lambda k: (sum(m[k] for m in members if m[k] is not None) / max(1, sum(1 for m in members if m[k] is not None)))  # noqa: E731
    bpms = sorted(m["bpm"] for m in members if m["bpm"])
    artists = Counter(m["artist"] for m in members)
    return {
        "size": n,
        "moods": [t for t, _ in moods.most_common(4)],
        "genres": [g.split("---")[-1] for g, _ in genres.most_common(4)],
        "parent_genres": [g for g, _ in parents.most_common(2)],
        "bpm": round(bpms[len(bpms) // 2]) if bpms else None,
        "lufs": round(avg("loudness_lufs"), 1),
        "danceability": round(avg("danceability"), 2), "aggressive": round(avg("aggressive"), 2),
        "relaxed": round(avg("relaxed"), 2), "voice": round(avg("voice"), 2),
        "top_artists": [a for a, _ in artists.most_common(5)],
        "plays": sum(m["view_count"] or 0 for m in members),
    }


def _name(st: dict, style: str | None = None) -> str:
    mood = next((MOOD_WORDS[t] for t in st["moods"] if t in MOOD_WORDS), None)
    if mood is None:
        mood = "Heavy" if st["aggressive"] > 0.5 else "Relaxed" if st["relaxed"] > 0.6 else "Upbeat" if st["danceability"] > 0.6 else ""
    genre = style or (st["genres"][0] if st["genres"] else (st["parent_genres"][0] if st["parent_genres"] else "Mixed"))
    if mood and mood.lower() in genre.lower():
        mood = ""
    return f"{mood} {genre}".strip()


def _title(style: str) -> str:
    return re.sub(r"(^|[\s-])([a-z])", lambda m: m.group(1) + m.group(2).upper(), style)


def distinctive_styles(keys: list[int], scores: dict[int, dict[str, float]], library: Counter, n_library: int,
                       match: float, limit: int = 5) -> list[str]:
    """The styles that set a cluster apart: common inside it (a fifth of its tracks or more) and much more
    common than in the library as a whole. "Grindcore" over "Metal", "Cloud Rap" over "Hip Hop"."""
    inside = Counter(name for k in keys for name, v in scores.get(k, {}).items() if v >= match)
    n = len(keys) or 1
    ranked = []
    for name, c in inside.items():
        frac = c / n
        if frac < 0.2 or not library.get(name):
            continue
        lift = frac / (library[name] / n_library)
        ranked.append((frac * math.log(max(lift, 1.0001)), name))
    return [_title(name) for _, name in sorted(ranked, reverse=True)[:limit]]


def run(con: sqlite3.Connection, index: Index, min_cluster_size: int = 80, progress=None) -> dict:
    """Fit clusters, describe and name them, keep names from the previous run where the members match,
    and save the run as the current one."""
    ensure_schema(con)
    t0 = time.time()
    if len(index) < min_cluster_size * 3:
        raise ValueError(f"only {len(index)} tracks analysed so far; need at least {min_cluster_size * 3}")
    progress and progress("Mapping the library (UMAP)…")
    labels, probs, used = fit(index, min_cluster_size=min_cluster_size, progress=progress)
    progress and progress("Naming the clusters…")
    meta = []
    for k in index.keys:
        m = dict(index.meta[int(k)])
        m["moods"] = json.loads(m["moods"] or "{}") if isinstance(m["moods"], str) else m["moods"]
        m["genres"] = json.loads(m["genres"] or "{}") if isinstance(m["genres"], str) else m["genres"]
        meta.append(m)
    groups: dict[int, list[int]] = {}
    for i, lab in enumerate(labels):
        if lab >= 0:
            groups.setdefault(int(lab), []).append(i)

    prev = _previous(con)
    from . import genres  # granular styles (sound + MusicBrainz + Plex) name clusters better than Discogs parents
    try:
        st_all = genres.get(con)
        style_scores, style_counts, style_n = st_all.scores, st_all.count, len(st_all.scores) or 1
    except Exception as e:  # noqa: BLE001 - names fall back to the Discogs genres
        log.info("styles unavailable for naming: %s", e)
        style_scores, style_counts, style_n = {}, Counter(), 1
    out, used_names = [], Counter()
    for new_id, (lab, idx) in enumerate(sorted(groups.items(), key=lambda kv: -len(kv[1])), start=1):
        members = [meta[i] for i in idx]
        st = _describe(members)
        keys = {m["rating_key"] for m in members}
        match = max(prev, key=lambda p: _jaccard(keys, p["keys"]), default=None)
        styles = distinctive_styles(list(keys), style_scores, style_counts, style_n, genres.MATCH)
        st["styles"] = styles
        if match and _jaccard(keys, match["keys"]) >= 0.3 and match["name"] not in used_names:
            name = match["name"]
        else:  # the most distinctive style no other cluster has taken yet
            name = next((n for n in (_name(st, sty) for sty in styles) if n not in used_names), None) or _name(st)
        if name in used_names:  # two clusters land on the same name: tell them apart by tempo
            name = f"{name} · {st['bpm']} BPM" if st["bpm"] else f"{name} {used_names[name] + 1}"
        used_names[name] += 1
        # Album art: the most-played albums in the cluster
        albums = Counter()
        for m in members:
            albums[m["album_key"]] += 1 + (m["view_count"] or 0)
        out.append({"id": new_id, "name": name, "size": len(idx), "stats": st,
                    "art": [a for a, _ in albums.most_common(4)],
                    "members": [(meta[i]["rating_key"], float(probs[i])) for i in idx]})

    with con:
        cur = con.execute("INSERT INTO cluster_runs (created_at, tracks, clusters, noise, params, seconds) VALUES (?,?,?,?,?,?)",
                          (int(time.time()), len(index), len(out), int((labels < 0).sum()),
                           json.dumps({"asked_min_cluster_size": min_cluster_size, **used}), round(time.time() - t0, 1)))
        run_id = cur.lastrowid
        for c in out:
            con.execute("INSERT INTO clusters VALUES (?,?,?,?,?,?)",
                        (run_id, c["id"], c["name"], c["size"], json.dumps(c["stats"]), json.dumps(c["art"])))
            con.executemany("INSERT INTO cluster_members VALUES (?,?,?,?)",
                            [(run_id, c["id"], k, p) for k, p in c["members"]])
        con.execute("INSERT INTO meta VALUES ('cluster_run', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(run_id),))
        # Keep the last three runs (and never the current one, which is this run here)
        old = [r[0] for r in con.execute("SELECT id FROM cluster_runs WHERE id != ? ORDER BY id DESC LIMIT -1 OFFSET 2", (run_id,))]
        for rid in old:
            for tbl in ("cluster_members", "clusters"):
                con.execute(f"DELETE FROM {tbl} WHERE run_id=?", (rid,))
            con.execute("DELETE FROM cluster_runs WHERE id=?", (rid,))
    return {"run_id": run_id, "clusters": len(out), "tracks": len(index), "unclustered": int((labels < 0).sum()),
            "seconds": round(time.time() - t0, 1)}


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _previous(con: sqlite3.Connection) -> list[dict]:
    rid = current_run_id(con)
    if rid is None:
        return []
    out = []
    for cid, name in con.execute("SELECT id, name FROM clusters WHERE run_id=?", (rid,)):
        keys = {r[0] for r in con.execute("SELECT rating_key FROM cluster_members WHERE run_id=? AND cluster_id=?", (rid, cid))}
        out.append({"id": cid, "name": name, "keys": keys})
    return out


def runs(con: sqlite3.Connection) -> list[dict]:
    """The kept runs, newest first, with whether each is the current one and whether it collapsed."""
    ensure_schema(con)
    cur = current_run_id(con)
    out = []
    for r in con.execute("SELECT * FROM cluster_runs ORDER BY id DESC"):
        d = dict(r)
        sizes = [x[0] for x in con.execute("SELECT size FROM clusters WHERE run_id=?", (d["id"],))]
        d["current"] = d["id"] == cur
        d["biggest_share"] = round(max(sizes) / d["tracks"], 3) if sizes and d["tracks"] else None
        d["collapsed"] = len(sizes) < MIN_CLUSTERS or (d["biggest_share"] or 0) > MAX_SHARE
        d["params"] = json.loads(d["params"] or "{}")
        out.append(d)
    return out


def use_run(con: sqlite3.Connection, run_id: int) -> None:
    if not con.execute("SELECT 1 FROM cluster_runs WHERE id=?", (run_id,)).fetchone():
        raise KeyError(f"no cluster run {run_id}")
    with con:
        con.execute("INSERT INTO meta VALUES ('cluster_run', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(run_id),))


def list_clusters(con: sqlite3.Connection) -> dict:
    rid = current_run_id(con)
    if rid is None:
        return {"run": None, "clusters": []}
    run = dict(con.execute("SELECT * FROM cluster_runs WHERE id=?", (rid,)).fetchone())
    rows = con.execute("SELECT id, name, size, stats, art FROM clusters WHERE run_id=? ORDER BY size DESC", (rid,)).fetchall()
    sl = slugs(con, rid)
    return {"run": run, "clusters": [{"id": r["id"], "slug": sl.get(r["id"]), "name": r["name"], "size": r["size"],
                                      "stats": json.loads(r["stats"]), "art": json.loads(r["art"])} for r in rows]}


def playlist(con: sqlite3.Connection, index: Index, cluster_id: int, n: int = 100, per_artist: int = 4) -> dict:
    """A cluster's playlist: its most typical tracks (membership strength), nudged toward ones you
    play, a few per artist, ordered for flow."""
    from .similar import _norm_title, _public

    rid = current_run_id(con)
    c = con.execute("SELECT id, name, size, stats FROM clusters WHERE run_id=? AND id=?", (rid, cluster_id)).fetchone()
    if c is None:
        raise KeyError(f"no cluster {cluster_id}")
    rows = con.execute("SELECT rating_key, prob FROM cluster_members WHERE run_id=? AND cluster_id=?", (rid, cluster_id)).fetchall()
    max_views = max((m["view_count"] or 0) for m in index.meta.values()) or 1
    cands = []
    for k, prob in rows:
        m = index.meta.get(k)
        if not m:
            continue
        plays = math.log1p(m["view_count"] or 0) / math.log1p(max_views)
        cands.append({**_public(m), "score": round((prob or 0) + 0.15 * plays, 4), "similarity": round(prob or 0, 4)})
    cands.sort(key=lambda x: -x["score"])
    picked, per, seen = [], Counter(), set()
    for x in cands:
        t = ((x["artist"] or "").lower(), _norm_title(x["title"]))
        if t in seen or per[x["artist_key"]] >= per_artist:
            continue
        seen.add(t)
        per[x["artist_key"]] += 1
        picked.append(x)
        if len(picked) >= n:
            break
    ordered = flow.order(picked)
    prev = None
    for x in ordered:
        x["transition"] = flow.describe(prev, x)
        prev = x
    return {"cluster": {"id": c["id"], "slug": slugs(con, rid).get(c["id"]), "name": c["name"], "size": c["size"], "stats": json.loads(c["stats"])},
            "title": f"Cluster: {c['name']}", "tracks": ordered}


# --- traqfreq's stand-ins, not vendored -------------------------------------------------------------------
def ensure_schema(con: sqlite3.Connection) -> None:  # noqa: ARG001 - read-only
    return None
