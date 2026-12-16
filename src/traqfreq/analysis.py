"""T35, P6 cut-over 3: the server side of jimbo-dj's analyzer (docs/specs/t29-cutovers.md, "3. Analyzer").

The analyzer itself and its agent stay native on the mini, as they are (Ryan, 2026-11-27): the agent asks
``POST /api/analysis/agent`` every 20 s whether to run, the analyzer takes work from ``GET /api/analysis/todo``, sends
results to ``POST /api/analysis/results`` and its progress to ``POST /api/analysis/heartbeat``, and reads
``GET /api/analysis/pause``. jimbo-dj's code does the work, vendored unchanged (vendor/analysis_store.py: the queue,
``_NEEDS_WORK`` against traqfreq's tracks, and ``save``; vendor/analyzer_control.py: the poll, Start, Stop, the
nightly window and the settings; vendor/pause.py; vendor/live.py ``progress``). This module is the only way in, with
traqfreq's rules:

- **One writer.** Every write goes to library.sqlite through ``vendor/db.connect``, and only once the ``analysis``
  cut-over is owned (which needs ``plex`` first): before that, each call is refused with the reason and writes
  nothing, and jimbo-dj stays the analyzer's server. Reads (the settings, the pause, the numbers) use the reading
  connection, so before the copy they show jimbo-dj's.
- **Logged with an undo.** Start, Stop, a pause and a settings change are ``runs`` rows with their reason and how to
  undo them; each run the agent reports as ended is one too (its reason: manual or nightly), with what it stored.
  Every batch of results is an ``analysis_log`` row naming its tracks and what each had before (version and status,
  or nothing), so every analysed number can show its rows. A result replaces the track's older analysis, as in
  jimbo-dj: the older one was out of date (an older analyzer, another file), so the way back is to analyse again;
  ``rollback analysis`` hands everything back to jimbo-dj's copy.
- The agent's and the analyzer's own calls (poll, todo, results, heartbeat) carry no reason: theirs is the agent's.
  A refused poll isn't logged in ``runs`` (it comes every 20 s); the people's calls are.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time

from . import nightly, own
from .playlog import StepRefused
from .settings import Settings
from .vendor import analysis_store, analyzer_control, db, live, pause

CUTOVER = "analysis"
JOB_START, JOB_STOP, JOB_SETTINGS, JOB_PAUSE, JOB_RUN, JOB_NIGHTLY = (
    "analysis_start", "analysis_stop", "analysis_settings", "analysis_pause", "analysis_run", "analysis_nightly")
JOBS = (JOB_START, JOB_STOP, JOB_SETTINGS, JOB_PAUSE, JOB_RUN, JOB_NIGHTLY)
NIGHTLY_UNDO = ("Nothing to undo: the night's window was only looked at. Settings → nightly off, or a different "
                "window: PUT /api/analysis/settings.")
NOTHING = "Nothing was written."
RUN_UNDO = ("Nothing to undo by itself: each result replaced its track's older analysis, which was out of date "
            "(analysis_log names the tracks and what each had). traqfreq-cutover rollback analysis hands back "
            "jimbo-dj's copy.")
HEARTBEAT_KEEP = ("run_id", "host", "state", "done", "total", "errors", "rate", "eta_seconds", "workers", "clap",
                  "started_at", "now")

_lock = threading.Lock()  # one writer in this process: a poll, a batch of results, Start…
_heartbeat: dict = {}  # the analyzer's newest heartbeat, in memory (jimbo-dj keeps it in its in-memory jobs)


class BadRequest(ValueError):
    """The request was refused for what it holds (an unknown order, a bad result, a bad setting). Nothing written."""


def is_owned(settings: Settings) -> bool:
    return own.record(settings.data_dir, CUTOVER)["state"] == own.OWNED


def _writer(settings: Settings, job: str | None = None, t0: float | None = None,
            reason: str = "") -> sqlite3.Connection:
    """library.sqlite to write, only once ``analysis`` is owned. A refused call of a person's (``job``) is logged."""
    state = own.record(settings.data_dir, CUTOVER)["state"]
    if state != own.OWNED:
        why = (f"the {CUTOVER} cut-over isn't owned by traqfreq ({state.replace('_', ' ')}), so jimbo-dj is still the "
               f"analyzer's server. Run traqfreq-cutover copy {CUTOVER} at deploy, after jimbo-dj's Analyzer is "
               f"stopped and the agent points at traqfreq.")
        if job and own.path(settings.data_dir).is_file():
            own.log_run(settings.data_dir, job, t0 or time.time(), False, {}, f"Refused: {why}", reason or "-",
                        NOTHING)
        raise StepRefused(why)
    return db.connect(own.path(settings.data_dir))


def _needs_reason(reason: str) -> None:
    if not (reason or "").strip():
        raise StepRefused("a reason is required")


# --- the analyzer's calls -----------------------------------------------------------------------------------------
def todo(settings: Settings, version: int, limit: int = 100, order: str = "plays", retry_errors: bool = False) -> dict:
    """The queue: tracks that need (re)analysis (jimbo-dj's ``_NEEDS_WORK`` against traqfreq's tracks), and how many."""
    con = _writer(settings)
    try:
        return analysis_store.todo(con, version, min(max(limit, 0), 5000), order, retry_errors)
    except ValueError as e:
        raise BadRequest(str(e)) from e
    finally:
        con.close()


def results(settings: Settings, batch: list[dict]) -> dict:
    """Store a batch of results with jimbo-dj's ``save`` (all of it or, on a bad result, none), then log it."""
    if not isinstance(batch, list):
        raise BadRequest("results are a list")
    with _lock:
        con = _writer(settings)
        try:
            keys = []
            for r in batch:
                try:
                    keys.append(int(r["rating_key"]))
                except (KeyError, TypeError, ValueError) as e:
                    raise BadRequest(f"bad result: {e}") from e
            before = {}
            for i in range(0, len(keys), 500):
                part = keys[i:i + 500]
                before.update({r[0]: (r[1], r[2]) for r in con.execute(
                    f"SELECT rating_key, version, status FROM analysis WHERE rating_key IN ({','.join('?' * len(part))})",
                    part)})
            try:
                out = analysis_store.save(con, batch)
            except (KeyError, ValueError, TypeError) as e:
                raise BadRequest(f"bad result: {e}") from e
            tracks = [[k, r.get("status", "ok"), int(r["version"]), *(before.get(k) or (None, None))]
                      for k, r in zip(keys, batch)]
            hosts = sorted({str(r["host"]) for r in batch if r.get("host")})
            with con:
                cur = con.execute(
                    "INSERT INTO analysis_log (at, saved, errors, host, tracks) VALUES (?, ?, ?, ?, ?)",
                    (time.time(), out["saved"], out["errors"], ", ".join(hosts) or None, json.dumps(tracks)))
            return {**out, "log_id": cur.lastrowid}
        finally:
            con.close()


def heartbeat(settings: Settings, data: dict) -> dict:
    """The analyzer's progress; the reply tells it whether to pause or stop, and the workers to use."""
    con = _writer(settings)
    try:
        reply = analyzer_control.heartbeat_reply(con, data if isinstance(data, dict) else {})
    finally:
        con.close()
    _heartbeat.clear()
    _heartbeat.update({k: data.get(k) for k in HEARTBEAT_KEEP if isinstance(data, dict) and k in data},
                      at=time.time(), stopping=reply["stop"], paused=reply["paused"])
    return {"ok": True, **reply}


def agent(settings: Settings, body: dict) -> dict:
    """The native agent's poll: start a run (and with what), stop the one it has, or wait. A run it reports as ended
    (``last_run``) is logged in ``runs`` with what it stored."""
    body = body if isinstance(body, dict) else {}
    with _lock:
        con = _writer(settings)
        try:
            night_before = analyzer_control._get(con, "analyzer_nightly").get("window")
            left: list[int] = []

            def remaining() -> int:
                left.append(live.progress(con)["remaining"])
                return left[-1]

            reply = analyzer_control.poll(con, body, tz=nightly.zone(settings), remaining=remaining)
            night = analyzer_control._get(con, "analyzer_nightly")
            ended = analyzer_control._get(con, "analyzer_last_run") if isinstance(body.get("last_run"), dict) else None
        finally:
            con.close()
    if ended:
        _log_ended(settings, ended)
    if night.get("window") and night["window"] != night_before:  # a nightly window looked at: once a night
        stop_at = next((reply["args"][i + 1] for i, a in enumerate(reply.get("args") or []) if a == "--stop-at"), None)
        note = (f"Nightly window {night['window']}: started a run for {left[-1] if left else '?'} tracks"
                + (f", to stop at {stop_at}." if stop_at else ".") if night.get("started")
                else f"Nightly window {night['window']}: {night.get('note') or 'no run'}.")
        own.log_run(settings.data_dir, JOB_NIGHTLY, night.get("at") or time.time(), True,
                    {"window": night["window"], "started": bool(night.get("started")),
                     "remaining": left[-1] if left else None}, note, "nightly", NIGHTLY_UNDO)
    return reply


def _log_ended(settings: Settings, run: dict) -> None:
    started = run.get("started_at") or run.get("ended_at") or time.time()
    ended_at = run.get("ended_at") or time.time()
    conn = own.connect(settings.data_dir)
    try:
        batches, saved, errors = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(saved), 0), COALESCE(SUM(errors), 0) FROM analysis_log WHERE at BETWEEN ? AND ?",
            (started, ended_at + 60)).fetchone()
    finally:
        conn.close()
    note = f"The analyzer {run.get('meaning') or 'ended'}"
    if run.get("headline"):
        note += f": {run['headline']}"
    note += f". Stored {saved} results and {errors} errors in {batches} batches (analysis_log)."
    own.log_run(settings.data_dir, JOB_RUN, started, bool(run.get("ok")),
                {"exit": run.get("exit"), "batches": batches, "saved": saved, "errors": errors,
                 "ended_at": ended_at}, note, run.get("reason") or "the analyzer's agent", RUN_UNDO)


# --- the people's calls (SETUP from T36; the command) -------------------------------------------------------------
def start(settings: Settings, reason: str) -> dict:
    """Start a run now: the agent picks it up within about 20 s (it also ends a pause, as in jimbo-dj)."""
    t0 = time.time()
    _needs_reason(reason)
    with _lock:
        con = _writer(settings, JOB_START, t0, reason)
        try:
            was = pause.get(con)
            analyzer_control.start(con)
        finally:
            con.close()
    note = "Asked the agent to start a run now" + (" and ended the pause." if was["paused"] else ".")
    own.log_run(settings.data_dir, JOB_START, t0, True, {"paused_before": was["paused"]}, note, reason,
                "Stop: POST /api/analysis/stop (the analyzer finishes the tracks it's on, posts them and exits)."
                + (" The pause was ended: PUT /api/analysis/pause to pause again." if was["paused"] else ""))
    return control_state(settings)


def stop(settings: Settings, reason: str) -> dict:
    """Stop the running analyzer: it finishes the tracks it's on, posts them and exits. A start not yet picked up
    is dropped."""
    t0 = time.time()
    _needs_reason(reason)
    with _lock:
        con = _writer(settings, JOB_STOP, t0, reason)
        try:
            analyzer_control.stop(con)
        finally:
            con.close()
    own.log_run(settings.data_dir, JOB_STOP, t0, True, {}, "Told the analyzer to stop after the tracks it's on.",
                reason, "Start: POST /api/analysis/start (it carries on with what's left).")
    return control_state(settings)


def set_settings(settings: Settings, body: dict, reason: str) -> dict:
    """The analyzer's settings and nightly window (jimbo-dj's ``update_settings``: workers, priority, clap, nightly,
    start, stop), logged with the settings before."""
    t0 = time.time()
    _needs_reason(reason)
    body = {k: v for k, v in (body or {}).items() if k != "reason"}
    with _lock:
        con = _writer(settings, JOB_SETTINGS, t0, reason)
        try:
            before = analyzer_control.settings(con)
            try:
                after = analyzer_control.update_settings(con, body)
            except (TypeError, ValueError) as e:
                raise BadRequest(str(e)) from e
        finally:
            con.close()
    changed = {k: {"before": before.get(k), "after": v} for k, v in after.items() if before.get(k) != v}
    own.log_run(settings.data_dir, JOB_SETTINGS, t0, True, {"changed": changed},
                "Changed " + (", ".join(sorted(changed)) or "nothing") + ".", reason,
                f"PUT /api/analysis/settings with {json.dumps({k: c['before'] for k, c in changed.items()})}.")
    return control_state(settings)


def set_pause(settings: Settings, paused: bool, hours: float | None, reason: str) -> dict:
    """Pause the analysis (for ``hours``, or until resumed) or resume it, as jimbo-dj's pause switch."""
    t0 = time.time()
    _needs_reason(reason)
    with _lock:
        con = _writer(settings, JOB_PAUSE, t0, reason)
        try:
            before = pause.get(con)
            try:
                after = pause.set_paused(con, bool(paused), hours)
            except (TypeError, ValueError) as e:
                raise BadRequest(str(e)) from e
        finally:
            con.close()
    own.log_run(settings.data_dir, JOB_PAUSE, t0, True, {"before": before, "after": after},
                ("Paused the analysis" + (f" for {hours} hours." if hours else " until it's resumed.")) if paused
                else "Resumed the analysis.", reason,
                "PUT /api/analysis/pause with " + json.dumps({"paused": before["paused"]}) + ".")
    return after


# --- reads (the reading connection: jimbo-dj's before the copy, traqfreq's after) ----------------------------------
def _reader(settings: Settings) -> sqlite3.Connection:
    if not own.can_read(settings.legacy_db, settings.data_dir):  # T75: or jimbo-dj retired
        raise LookupError("TRAQFREQ_LEGACY_DB is not set")
    return own.reader(settings.legacy_db, settings.data_dir)


def control_state(settings: Settings) -> dict:
    """jimbo-dj's ``state`` (settings, the agent, Start and Stop asked for, the nightly window, the last run), whose
    copy it is (``owner``), and the analyzer's newest heartbeat."""
    conn = _reader(settings)
    try:
        out = analyzer_control.state(conn, tz=nightly.zone(settings))
        out["pause"] = pause.get(conn)
    finally:
        conn.close()
    out["owner"] = "traqfreq" if is_owned(settings) else "jimbo-dj"
    out["heartbeat"] = dict(_heartbeat) or None
    out["point_agent"] = point_agent(settings)
    return out


AGENT_ENV = "JIMBODJ_API"


def point_agent(settings: Settings) -> dict:
    """T36: how the native agent is pointed at traqfreq, with jimbo-dj's install script unchanged. The agent and the
    analyzer it starts both find the web app through jimbo-dj's ``config.native_api_url()``: ``JIMBODJ_API`` from the
    environment or jimbo-dj's ``.env``, else ``http://localhost:4490`` (and the agent passes no ``--api`` to the
    analyzer). So one line in jimbo-dj's ``.env``, then ``scripts/install-analyzer.sh`` (which restarts the agent),
    points both here; taking the line out and running it again points them back. Nothing else reads the variable."""
    url = f"http://localhost:{settings.port}"
    return {"env": AGENT_ENV, "url": url, "line": f"{AGENT_ENV}={url}",
            "back": "http://localhost:4490", "log": "~/jimbo-dj-agent.log"}


def pause_state(settings: Settings) -> dict:
    conn = _reader(settings)
    try:
        return pause.get(conn)
    finally:
        conn.close()


def status(settings: Settings, version: int | None = None) -> dict:
    """jimbo-dj's Analysis numbers (``analysis_store.status``) and its progress (``live.progress``)."""
    conn = _reader(settings)
    try:
        out = analysis_store.status(conn, version)
        out["progress"] = live.progress(conn)
    finally:
        conn.close()
    out["owner"] = "traqfreq" if is_owned(settings) else "jimbo-dj"
    return out


def log(settings: Settings, limit: int = 20) -> list[dict]:
    """The newest batches of results, newest first (empty before any)."""
    if not own.path(settings.data_dir).is_file():
        return []
    conn = own.connect(settings.data_dir)
    try:
        return [{**dict(r), "tracks": json.loads(r["tracks"])}
                for r in conn.execute("SELECT * FROM analysis_log ORDER BY id DESC LIMIT ?", (limit,))]
    finally:
        conn.close()
