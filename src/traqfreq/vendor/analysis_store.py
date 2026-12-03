"""jimbo-dj's analysis_store.py, for P6 cut-over 3 (T35, docs/specs/t29-cutovers.md): the server side of its native
analyzer, copied whole and unchanged at 1d8a7cb (``FEATURE_COLUMNS``, ``EMBEDDING_KINDS``, ``DTYPE_SIZE``, ``_NEEDS_WORK``,
``todo``, ``save``, ``status``). Never edit the copy; copy it again when jimbo-dj changes.

jimbo-dj's docstring: "hand out work to the native analyzer and store what it sends back. The web container is the
only writer of the database; the analyzer runs natively (for the GPU) and talks to it over HTTP." In traqfreq the
writer is traqfreq.analysis: it hands these functions only vendor/db.connect's library.sqlite, and only once the
``analysis`` cut-over is owned. Reads (``status``) get the reading connection.
"""
from __future__ import annotations

import base64
import json
import sqlite3
import time

FEATURE_COLUMNS = [
    "duration_s", "bpm", "bpm_confidence", "key", "scale", "key_strength", "camelot",
    "loudness_lufs", "loudness_range", "danceability", "happy", "sad", "aggressive", "relaxed",
    "party", "voice", "approachability", "engagement", "moods", "genres",
]
EMBEDDING_KINDS = {"clap", "effnet", "moodtheme", "genre400"}
DTYPE_SIZE = {"float32": 4, "float16": 2}

_NEEDS_WORK = """
    t.removed_at IS NULL AND t.plex_path IS NOT NULL AND (
        a.rating_key IS NULL
        OR a.version < :version
        OR a.plex_path IS NOT t.plex_path
        OR (a.file_size IS NOT t.file_size AND NOT EXISTS (SELECT 1 FROM retagged r WHERE r.rating_key = t.rating_key
            AND r.analysed_size = a.file_size AND r.new_size = t.file_size))
        OR (:retry AND a.status = 'error')
    )
"""


def todo(con: sqlite3.Connection, version: int, limit: int, order: str = "plays", retry_errors: bool = False) -> dict:
    """Tracks that need (re)analysis. order: plays (played, then recently added) | random | added."""
    order_by = {
        "plays": "(t.view_count > 0) DESC, t.last_viewed_at DESC, t.added_at DESC",
        "added": "t.added_at DESC",
        "random": "random()",
    }.get(order)
    if order_by is None:
        raise ValueError(f"unknown order {order!r}")
    args = {"version": version, "retry": int(retry_errors), "limit": limit}
    rows = con.execute(
        f"SELECT t.rating_key, t.plex_path, t.file_size, t.duration_ms, t.artist, t.title "
        f"FROM tracks t LEFT JOIN analysis a USING (rating_key) WHERE {_NEEDS_WORK} "
        f"ORDER BY {order_by} LIMIT :limit",
        args,
    ).fetchall()
    remaining = con.execute(
        f"SELECT COUNT(*) FROM tracks t LEFT JOIN analysis a USING (rating_key) WHERE {_NEEDS_WORK}", args
    ).fetchone()[0]
    return {"remaining": remaining, "tracks": [dict(r) for r in rows]}


def save(con: sqlite3.Connection, results: list[dict]) -> dict:
    """Store a batch of analyzer results. Each: rating_key, version, plex_path, file_size, status,
    error?, seconds?, host?, features?, embeddings? {kind: {dim, dtype, b64}}."""
    now = int(time.time())
    ok = err = 0
    with con:
        for r in results:
            key = int(r["rating_key"])
            status = r.get("status", "ok")
            con.execute(
                "INSERT INTO analysis (rating_key, version, plex_path, file_size, status, error, analyzed_at, seconds, host) "
                "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(rating_key) DO UPDATE SET version=excluded.version, "
                "plex_path=excluded.plex_path, file_size=excluded.file_size, status=excluded.status, "
                "error=excluded.error, analyzed_at=excluded.analyzed_at, seconds=excluded.seconds, host=excluded.host",
                (key, int(r["version"]), r.get("plex_path"), r.get("file_size"), status,
                 (r.get("error") or "")[:2000] or None, now, r.get("seconds"), r.get("host")),
            )
            if status != "ok":
                err += 1
                continue
            f = r.get("features") or {}
            vals = [json.dumps(f[c]) if c in ("moods", "genres") and f.get(c) is not None else f.get(c)
                    for c in FEATURE_COLUMNS]
            cols = ", ".join(FEATURE_COLUMNS)
            con.execute(
                f"INSERT OR REPLACE INTO features (rating_key, {cols}) VALUES (?, {', '.join('?' * len(FEATURE_COLUMNS))})",
                [key, *vals],
            )
            for kind, e in (r.get("embeddings") or {}).items():
                if kind not in EMBEDDING_KINDS:
                    raise ValueError(f"unknown embedding kind {kind!r}")
                blob = base64.b64decode(e["b64"])
                if len(blob) != int(e["dim"]) * DTYPE_SIZE[e["dtype"]]:
                    raise ValueError(f"{key}/{kind}: {len(blob)} bytes doesn't match dim {e['dim']} {e['dtype']}")
                con.execute("INSERT OR REPLACE INTO embeddings VALUES (?,?,?,?,?)",
                            (key, kind, int(e["dim"]), e["dtype"], blob))
            ok += 1
    return {"saved": ok, "errors": err}


def status(con: sqlite3.Connection, version: int | None = None) -> dict:
    q = lambda sql, *a: con.execute(sql, a).fetchone()  # noqa: E731
    total = q("SELECT COUNT(*) FROM tracks WHERE removed_at IS NULL")[0]
    by_status = {r[0]: r[1] for r in con.execute(
        "SELECT a.status, COUNT(*) FROM analysis a JOIN tracks t USING (rating_key) "
        "WHERE t.removed_at IS NULL GROUP BY a.status")}
    out = {
        "tracks": total,
        "analysed": by_status.get("ok", 0),
        "errors": by_status.get("error", 0),
        "versions": {str(r[0]): r[1] for r in con.execute("SELECT version, COUNT(*) FROM analysis GROUP BY version")},
        "avg_seconds_per_track": q("SELECT ROUND(AVG(seconds), 2) FROM analysis WHERE status='ok'")[0],
        "last_analyzed_at": q("SELECT MAX(analyzed_at) FROM analysis")[0],
        "recent_errors": [dict(r) for r in con.execute(
            "SELECT a.rating_key, t.artist, t.title, a.error FROM analysis a JOIN tracks t USING (rating_key) "
            "WHERE a.status='error' ORDER BY a.analyzed_at DESC LIMIT 25")],
    }
    if version is not None:
        out["remaining"] = todo(con, version, 0)["remaining"]
    return out


# --- traqfreq, not vendored -------------------------------------------------------------------------------
VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/analysis_store.py (whole)"
