"""jimbo-dj's analyzer_control.py, for P6 cut-over 3 (T35, docs/specs/t29-cutovers.md): Start and Stop, the native
agent's poll, the nightly window and the analyzer's settings, copied whole and unchanged at 1d8a7cb. Never edit the
copy; copy it again when jimbo-dj changes.

jimbo-dj's docstring, in short: the analyzer needs the mini's GPU, so a small native agent (launchd) asks the web app
every 20 s whether to start a run and with what settings; Start asks it to start now, Stop tells a running analyzer to
finish the tracks it's on and exit; one nightly run inside a window (02:30 to 08:00 by default) when there's work.
State lives in meta: ``analyzer_settings``, ``analyzer_command``, ``analyzer_agent``, ``analyzer_nightly``,
``analyzer_last_start``, ``analyzer_last_run`` (the ``analysis`` cut-over's keys, own.CUTOVERS).

What it calls: ``db.get_meta``/``set_meta`` (vendor/db.py, copies), ``pause`` (vendor/pause.py, a copy) and
``config.load().host_dir`` (vendor/config.py's stand-in; only ``install_command`` reads it). traqfreq.analysis hands
it library.sqlite to write, and the reading connection to read.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import shlex
import time

from . import config, db, pause

PRIORITIES = ("normal", "low", "background")
DEFAULTS = {"workers": None, "priority": "low", "clap": True, "nightly": True, "start": "02:30", "stop": "08:00"}
POLL_SECONDS = 20
ONLINE_WITHIN = 75
KILL_AFTER = 10 * 60
TAIL_KEEP = 40
# jimbodj-analyze's exit codes (analyzer/run.py), for a run that left no ERROR line to quote
EXIT_REASONS = {
    0: "finished",
    1: "crashed",
    2: "couldn't read the music folders",
    3: "kept finding files missing, so it stopped",
}
_LOG_LINE = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+ (?P<level>[A-Z]+) (?P<msg>.*)$")
CATCH_UP_HOURS = 6  # a nightly run with no stop time can still start this long after its time (the app was down)


def _get(con, key: str) -> dict:
    raw = db.get_meta(con, key)
    return json.loads(raw) if raw else {}


def _set(con, key: str, value: dict) -> None:
    with con:
        db.set_meta(con, key, json.dumps(value))


def _hhmm(v) -> str:
    h, m = str(v).split(":")
    h, m = int(h), int(m)
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError("times are HH:MM")
    return f"{h:02d}:{m:02d}"


def settings(con) -> dict:
    return {**DEFAULTS, **_get(con, "analyzer_settings")}


def update_settings(con, body: dict) -> dict:
    s = settings(con)
    for k, v in body.items():
        if k == "workers":
            if v is not None and not (isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 64):
                raise ValueError("workers is 1 to 64, or null for automatic")
            s[k] = v
        elif k == "priority":
            if v not in PRIORITIES:
                raise ValueError(f"priority is one of {', '.join(PRIORITIES)}")
            s[k] = v
        elif k in ("clap", "nightly"):
            s[k] = bool(v)
        elif k == "start":
            s[k] = _hhmm(v)
        elif k == "stop":
            s[k] = _hhmm(v) if v else ""
        else:
            raise ValueError(f"unknown setting {k!r}")
    if s["stop"] and s["stop"] == s["start"]:
        raise ValueError("the nightly window needs a stop time different from its start")
    _set(con, "analyzer_settings", s)
    return s


def window(now: dt.datetime, start: str, stop: str) -> tuple[dt.datetime, dt.datetime | None] | None:
    """The nightly window `now` is in, as (its start, its end or None), or None outside one. A window can
    cross midnight (22:00–06:00). Without a stop time it's open for CATCH_UP_HOURS after the start, for
    starting; the run itself then goes on until it's done."""
    sh, sm = map(int, start.split(":"))
    for back in (0, 1):
        s = (now - dt.timedelta(days=back)).replace(hour=sh, minute=sm, second=0, microsecond=0)
        if stop:
            eh, em = map(int, stop.split(":"))
            e = s.replace(hour=eh, minute=em)
            if e <= s:
                e += dt.timedelta(days=1)
            if s <= now < e:
                return s, e
        elif s <= now < s + dt.timedelta(hours=CATCH_UP_HOURS):
            return s, None
    return None


def next_start(now: dt.datetime, start: str) -> dt.datetime:
    sh, sm = map(int, start.split(":"))
    t = now.replace(hour=sh, minute=sm, second=0, microsecond=0)
    return t if t > now else t + dt.timedelta(days=1)


def start(con, now: float | None = None) -> dict:
    """Start a run now (the agent picks it up within POLL_SECONDS). Also ends a pause: Start means start."""
    pause.set_paused(con, False)
    _set(con, "analyzer_command", {"start_at": now or time.time(), "stop_at": None})
    return state(con)


def stop(con, now: float | None = None) -> dict:
    """Stop the running analyzer (it finishes the tracks it's on), and drop a start that hasn't happened."""
    _set(con, "analyzer_command", {"start_at": None, "stop_at": now or time.time()})
    return state(con)


def stop_for(con, run_started_at: float | None) -> bool:
    """Whether a run that started at `run_started_at` has been told to stop."""
    stop_at = _get(con, "analyzer_command").get("stop_at")
    return bool(stop_at and (run_started_at or 0) <= stop_at)


def poll(con, body: dict, now: float | None = None, tz=None, remaining=None) -> dict:
    """The agent's question, every POLL_SECONDS: should I start a run, stop the one I have, or wait?
    `body`: {host, cpus, running, run_started_at, external}. `remaining()` counts the tracks left to analyse."""
    now = now or time.time()
    running = bool(body.get("running"))
    if isinstance(body.get("last_run"), dict):
        record_run(con, body["last_run"], now)
    _set(con, "analyzer_agent", {"host": body.get("host"), "cpus": body.get("cpus"), "seen_at": now,
                                  "running": running, "run_started_at": body.get("run_started_at") if running else None,
                                  "external": bool(body.get("external"))})
    cmd = _get(con, "analyzer_command")
    s = settings(con)
    if running:
        if cmd.get("start_at"):  # already running: nothing to start
            _set(con, "analyzer_command", {**cmd, "start_at": None})
        stop_now = stop_for(con, body.get("run_started_at"))
        return {"start": False, "stop": stop_now,
                "kill": stop_now and now - cmd["stop_at"] > KILL_AFTER, "poll": POLL_SECONDS}
    reason, stop_at = None, None
    if cmd.get("start_at"):
        _set(con, "analyzer_command", {**cmd, "start_at": None})
        reason = "manual"
    elif s["nightly"] and not pause.get(con)["paused"]:
        local = dt.datetime.fromtimestamp(now, tz)
        w = window(local, s["start"], s["stop"])
        if w and _get(con, "analyzer_nightly").get("window") != w[0].isoformat():
            left = remaining() if remaining else 1
            _set(con, "analyzer_nightly", {"window": w[0].isoformat(), "at": now, "started": bool(left),
                                           "note": None if left else "nothing to analyse"})
            if left:
                reason, stop_at = "nightly", (w[1].timestamp() if w[1] else None)
    if not reason:
        return {"start": False, "stop": False, "kill": False, "poll": POLL_SECONDS}
    _set(con, "analyzer_last_start", {"reason": reason, "at": now})
    _set(con, "analyzer_agent", {**_get(con, "analyzer_agent"), "running": True, "run_started_at": now})  # until its next poll
    return {"start": True, "reason": reason, "stop": False, "kill": False, "poll": POLL_SECONDS,
            "args": run_args(s, stop_at), "priority": s["priority"]}


def headline(tail: list[str]) -> str | None:
    """The line that says what went wrong: the last ERROR (or CRITICAL) log line, else the exception at the
    end of a traceback, else nothing."""
    for ln in reversed(tail):
        m = _LOG_LINE.match(ln)
        if m and m["level"] in ("ERROR", "CRITICAL"):
            return m["msg"]
    if any(ln.startswith("Traceback") for ln in tail):
        for ln in reversed(tail):
            if re.match(r"^[A-Za-z_][\w.]*(Error|Exception|Exit|Interrupt)\b", ln):
                return ln
    if tail and tail[-1].startswith("couldn't start"):
        return tail[-1]
    return None


def record_run(con, run: dict, now: float | None = None) -> dict:
    """Keep how the agent's last run ended (it sends it once, with the poll after it ends)."""
    tail = [str(ln)[:400] for ln in (run.get("tail") or [])][-TAIL_KEEP:]
    code = run.get("exit")
    code = int(code) if isinstance(code, (int, float)) else None
    out = {
        "exit": code,
        "ok": code == 0,
        "started_at": run.get("started_at"),
        "ended_at": run.get("ended_at") or now or time.time(),
        "reason": (_get(con, "analyzer_last_start") or {}).get("reason"),
        "headline": headline(tail),
        "meaning": ("couldn't start" if code is None else
                    f"was stopped (signal {-code})" if code < 0 else EXIT_REASONS.get(code, f"exited with code {code}")),
        "tail": tail,
    }
    _set(con, "analyzer_last_run", out)
    return out


def run_args(s: dict, stop_at: float | None = None) -> list[str]:
    """jimbodj-analyze's arguments for these settings."""
    args = ["--follow-settings"]
    if s.get("workers"):
        args += ["--workers", str(s["workers"])]
    if not s.get("clap", True):
        args.append("--no-clap")
    if stop_at:
        args += ["--stop-at", str(int(stop_at))]
    return args


def heartbeat_reply(con, data: dict) -> dict:
    """What the analyzer reads from each heartbeat reply: pause, stop, and the workers to use from its next
    chunk (only a run started with --follow-settings uses that)."""
    return {"paused": pause.get(con)["paused"], "stop": stop_for(con, data.get("started_at")),
            "workers": settings(con)["workers"]}


def install_command(host_dir: str = "") -> dict:
    """What to run on the host to install (or update) the analyzer, its text server and agent. The web app
    can't run it: it's in a container, with no way into the host's user account, launchd or Python. So the
    UI shows it to copy. `host_dir` is this checkout on the host (JIMBODJ_HOST_DIR; scripts/deploy.sh sets it)."""
    where = shlex.quote(host_dir) if host_dir else "<your jimbo-dj checkout>"
    return {"dir": host_dir or None, "command": f"cd {where} && scripts/install-analyzer.sh"}


def state(con, now: float | None = None, tz=None) -> dict:
    """For the UI: the settings, whether the agent is there and running something, and what's coming."""
    now = now or time.time()
    s = settings(con)
    agent = _get(con, "analyzer_agent")
    cmd = _get(con, "analyzer_command")
    online = bool(agent.get("seen_at") and now - agent["seen_at"] <= ONLINE_WITHIN)
    nxt = None
    if s["nightly"]:
        local = dt.datetime.fromtimestamp(now, tz)
        w = window(local, s["start"], s["stop"])
        last = _get(con, "analyzer_nightly").get("window")
        nxt = w[0] if w and last != w[0].isoformat() else next_start(local, s["start"])
    return {
        "settings": s,
        "agent": {"online": online, "host": agent.get("host"), "cpus": agent.get("cpus"), "seen_at": agent.get("seen_at"),
                  "running": online and bool(agent.get("running"))},
        "start_requested": bool(cmd.get("start_at")),
        "stop_requested": bool(cmd.get("stop_at") and agent.get("running") and stop_for(con, agent.get("run_started_at"))),
        "next_nightly": nxt.timestamp() if nxt else None,
        "last_nightly": _get(con, "analyzer_nightly") or None,
        "last_start": _get(con, "analyzer_last_start") or None,
        "last_run": _get(con, "analyzer_last_run") or None,
        "auto_workers": max(1, (agent.get("cpus") or 4) - 2),
        "install": install_command(config.load().host_dir),
    }


# --- traqfreq, not vendored -------------------------------------------------------------------------------
VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/analyzer_control.py (whole)"
