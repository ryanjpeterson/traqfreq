"""Writes web/src/pages/analyzer.answers.json (T36): SETUP's analyzer card and cut-over 3's gate card on the fixture with
``analyzer=True`` (invented rows). GET /api/analysis/control, /status, /log and /gate before the copy (jimbo-dj's
copy, the gate 409), after the copy with nothing running, during a run (Start, the agent's poll, a heartbeat, a batch
of results) and after it (Stop, the run ended, the workers changed, a pause for two hours); and the answers to a step
done and a step refused. The clock is pinned (noon in Denver, a second a call) so the file doesn't move.
Run: uv run python scripts/analyzer_answers.py"""
import datetime as dt
import json
import sys
import tempfile
from itertools import count
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from fastapi.testclient import TestClient  # noqa: E402

from conftest import _load_make_fixture  # noqa: E402
from test_analysis import _result  # noqa: E402
from traqfreq import own  # noqa: E402
from traqfreq.app import create_app  # noqa: E402
from traqfreq.settings import Settings  # noqa: E402

NOON = dt.datetime(2026, 11, 6, 12, 0, tzinfo=ZoneInfo("America/Denver")).timestamp()
tick = count()


def clock() -> float:
    return NOON + next(tick)


def reads(c: TestClient) -> dict:
    out = {"control": c.get("/api/analysis/control").json(), "status": c.get("/api/analysis/status").json(),
           "log": c.get("/api/analysis/log").json()}
    g = c.get("/api/analysis/gate")
    out["gate"] = g.json()
    return out


with tempfile.TemporaryDirectory() as d, mock.patch("time.time", clock):
    db = _load_make_fixture().build(Path(d) / "jimbodj.sqlite", analyzer=True)
    s = Settings(data_dir=Path(d) / "data", legacy_db=db, port=4492, host="127.0.0.1", tz="America/Denver")
    c = TestClient(create_app(s))
    out = {"before": reads(c)}
    own.copy(db, s.data_dir, "plex", "Cut-over 1 at deploy")
    own.copy(db, s.data_dir, "analysis", "Cut-over 3 at deploy")
    out["idle"] = reads(c)
    out["refused"] = c.post("/api/analysis/start", json={"reason": ""}).json()
    out["started"] = c.post("/api/analysis/start", json={"reason": "New albums"}).json()
    c.post("/api/analysis/agent", json={"host": "mini", "cpus": 8, "running": False})
    started = clock()
    c.post("/api/analysis/heartbeat", json={"run_id": "r1", "host": "mini", "state": "running", "done": 1, "total": 2,
                                            "errors": 0, "rate": 0.5, "eta_seconds": 2, "workers": 2, "clap": True,
                                            "started_at": started, "now": clock()})
    c.post("/api/analysis/results", json=[_result(104)])
    c.post("/api/analysis/agent", json={"host": "mini", "cpus": 8, "running": True, "run_started_at": started})
    out["running"] = reads(c)
    c.post("/api/analysis/stop", json={"reason": "Done for today"})
    c.post("/api/analysis/agent", json={"host": "mini", "cpus": 8, "running": False, "last_run": {
        "exit": 0, "started_at": started, "ended_at": clock(), "tail": ["analysed 1 track"]}})
    c.put("/api/analysis/settings", json={"workers": 4, "reason": "The mini is idle at night"})
    c.put("/api/analysis/pause", json={"paused": True, "hours": 2, "reason": "Recording tonight"})
    out["after"] = reads(c)
text = json.dumps(out, indent=2, ensure_ascii=False)
(ROOT / "web/src/pages/analyzer.answers.json").write_text(text + "\n")
print("wrote web/src/pages/analyzer.answers.json")
