"""The gates' answers, built every hour so SETUP's cards load at once (``TRAQFREQ_GATE_CACHE``, on by default).

Asking a gate reads weeks of runs, both databases and sometimes Plex: on live data cut-over 1's gate takes about 30 s
and P8's about a minute, and SETUP asks all of them on load. So one background thread asks every gate once an hour
(the first a minute after the start) and keeps each answer, as it was, in traqfreq's own database (``gate_cache`` in
``traqfreq.sqlite``): the answer, when it was built and how long it took, or the refusal (409 before a copy).

- **Who reads it:** the gate endpoints, unless asked with ``?fresh=1``. The web's cards read it; every gate script
  (``scripts/cN_gate.py``, ``d_gate.py``, ``p8_gate.py``, ``c7_gate.py``) and the retirement (``retire.gate_answers``)
  ask fresh, so a decision is never taken on an hour-old answer. An answer served from here carries ``cached``
  (``built_at``, ``seconds``) beside its own ``checked_at``.
- **Never stale past a change:** a copy, a rollback, a gate recorded by hand, a laptop restore, the retirement and its
  undo clear it (``forget``), and an answer older than ``MAX_AGE`` isn't served: the endpoint asks the gate as before.
  Nothing else changes: the gates themselves, what they read and what they answer are as they were. Read-only like
  them; the thread writes only this table.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

from . import store

log = logging.getLogger(__name__)

EVERY = 3600.0  # once an hour
FIRST = 60.0  # the first build a minute after the start (the app is up and answering by then)
MAX_AGE = 2 * EVERY + 600  # a missed hour is still served; past that the endpoint asks the gate itself
P8 = ("p8", "/api/retire/gate")
SCHEMA = """
CREATE TABLE IF NOT EXISTS gate_cache (
    gate TEXT PRIMARY KEY, built_at REAL NOT NULL, seconds REAL NOT NULL, status INTEGER NOT NULL, value TEXT NOT NULL
);
"""
_state: dict = {"started": False, "last": None}
_start_lock = threading.Lock()


def _connect(data_dir: Path):
    conn = store.connect(data_dir)
    conn.executescript(SCHEMA)
    return conn


def gates() -> tuple[tuple[str, str], ...]:
    """Every gate the cache keeps: (id, endpoint), cut-overs 1–7 and DISCOVER's (``retire.GATES``) and P8's."""
    from . import retire

    return tuple((gid, url) for gid, _title, url in retire.GATES) + (P8,)


def forget(data_dir: Path) -> None:
    """Clear every kept answer (after anything that changes what a gate answers): the next read asks the gate."""
    if not store.path(data_dir).is_file():
        return
    conn = _connect(data_dir)
    try:
        with conn:
            conn.execute("DELETE FROM gate_cache")
    finally:
        conn.close()


def read(data_dir: Path, gid: str, now: float | None = None) -> dict | None:
    """The kept answer of ``gid``, younger than ``MAX_AGE``: ``{status, value, built_at, seconds}``, else None."""
    if not store.path(data_dir).is_file():
        return None
    conn = _connect(data_dir)
    try:
        row = conn.execute("SELECT built_at, seconds, status, value FROM gate_cache WHERE gate = ?", (gid,)).fetchone()
    finally:
        conn.close()
    if row is None or (now or time.time()) - row[0] > MAX_AGE:
        return None
    return {"built_at": row[0], "seconds": row[1], "status": row[2], "value": json.loads(row[3])}


def _when(ts: float) -> str:
    import datetime as dt

    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def served(hit: dict) -> dict:
    """A kept answer as the endpoint returns it: the gate's own answer with ``cached`` beside it."""
    return {**hit["value"], "cached": {"built_at": _when(hit["built_at"]), "seconds": hit["seconds"]}}


def build(app, settings) -> dict:
    """Ask every gate once (as ``?fresh=1`` would) and keep the answers. P8's is built from the others' answers, as
    ``retire.gate_answers`` would ask them. Returns {gate: seconds or the error}."""
    from fastapi import HTTPException

    from . import own, retire

    by_path = {getattr(r, "path", None): r for r in app.routes if "GET" in (getattr(r, "methods", None) or ())}
    rows, answers, out = [], {}, {}
    for gid, url in gates():
        t0 = time.perf_counter()
        try:
            if gid == P8[0]:
                retired = own.retired(settings.data_dir) is not None
                value, status = retire.gate(settings, {} if retired else answers), 200
            else:
                value, status = by_path[url].endpoint(fresh=True), 200
                answers[gid] = value
        except HTTPException as e:
            value, status = {"detail": e.detail}, e.status_code
            answers[gid] = {"passed": False, "error": str(e.detail)}
        except Exception as e:  # noqa: BLE001 - one gate failing isn't kept: its endpoint asks it, and says why
            log.warning("gate cache: %s failed: %s", gid, e)
            answers[gid] = {"passed": False, "error": f"{type(e).__name__}: {e}"}
            out[gid] = f"{type(e).__name__}: {e}"
            continue
        seconds = round(time.perf_counter() - t0, 3)
        rows.append((gid, time.time(), seconds, status, json.dumps(value, separators=(",", ":"), default=str)))
        out[gid] = seconds
    conn = _connect(settings.data_dir)
    try:
        with conn:
            conn.executemany("INSERT OR REPLACE INTO gate_cache VALUES (?, ?, ?, ?, ?)", rows)
    finally:
        conn.close()
    _state["last"] = {"at": time.time(), "gates": out}
    return out


def _loop(app, settings, first: float, every: float) -> None:
    time.sleep(first)
    while True:
        try:
            if own_file(settings):
                build(app, settings)
        except Exception:  # noqa: BLE001 - the thread never dies; the endpoints still answer by asking the gate
            log.exception("gate cache: the hourly build failed")
        time.sleep(every)


def own_file(settings) -> bool:
    """Only once traqfreq has its own library.sqlite: before any copy, every gate is a quick 409."""
    from . import own

    return own.path(settings.data_dir).is_file()


def start(app, settings, first: float = FIRST, every: float = EVERY) -> bool:
    """Start the hourly thread once (``settings.gate_cache``: on from the environment, off for a Settings made in
    code, so tests ask the gates as before). Returns whether it's on."""
    if not getattr(settings, "gate_cache", False):
        return False
    with _start_lock:
        if _state["started"]:
            return True
        _state["started"] = True
    threading.Thread(target=_loop, args=(app, settings, first, every), daemon=True, name="traqfreq-gate-cache").start()
    return True
