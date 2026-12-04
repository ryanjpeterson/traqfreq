"""Writes web/src/pages/backups.answers.json (T44): traqfreq's backups card and cut-over 7's gate on the fixture
(invented rows), never a real server.

Before any copy: the backups (nothing to back up yet) and the gate. Then plex copied, nine nights of backups at 01:30
in America/Denver as the scheduler makes them (the clock pinned to each night), a restore on the laptop recorded with
the P1–P5 numbers equal, and the clock at 2026-11-16 09:00: the backups and the gate. Run:
uv run python scripts/backups_answers.py"""
import datetime as dt
import json
import sys
import tempfile
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from fastapi.testclient import TestClient  # noqa: E402

from conftest import _load_make_fixture  # noqa: E402
from traqfreq import backups, c6_gate, c7_gate, own, scheduler, store  # noqa: E402
from traqfreq.app import create_app  # noqa: E402
from traqfreq.settings import Settings  # noqa: E402

DENVER = ZoneInfo("America/Denver")
NOW = dt.datetime(2026, 11, 16, 9, 0, tzinfo=DENVER).timestamp()
DAY = 86400
now = [NOW]


def clock() -> float:
    return now[0]


with tempfile.TemporaryDirectory() as d, mock.patch("time.time", clock), mock.patch.dict("os.environ", {"TZ": "America/Denver"}):
    db = _load_make_fixture().build(Path(d) / "jimbodj.sqlite")
    s = Settings(data_dir=Path(d) / "data", legacy_db=db, port=4492, host="127.0.0.1", tz="America/Denver",
                 backup="01:30")
    c = TestClient(create_app(s))
    out = {"before": {"backups": c.get("/api/backups").json(), "gate": c.get("/api/backups/gate").json()}}
    now[0] = NOW - 10 * DAY
    own.copy(db, s.data_dir, "plex", "Cut-over at deploy (plex)")
    store.connect(s.data_dir).close()
    for t in c6_gate._dues(s, "backup", NOW - 9 * DAY - 3600, NOW - c6_gate.GRACE):
        now[0] = t + 3
        backups.run(s, scheduler.scheduled_reason(s, "backup"), t + 3)
    newest = backups.ids(s.data_dir)[0]
    now[0] = NOW - 3600
    backups.record_restore(s, {"backup": newest, "reason": "Restore of last night's backup on the laptop (scripts/c7_gate.py)",
                               "host": "laptop", "restore": {"ok": True},
                               "gates": {k: {"equal": True, "numbers": 12, "differ": [], "differ_n": 0} for k in c7_gate.GATES}})
    now[0] = NOW
    out["after"] = {"backups": c.get("/api/backups").json(), "gate": c.get("/api/backups/gate").json()}
    text = json.dumps(out, indent=2, ensure_ascii=False)
assert "secret" not in text and "/tmp" not in text and "/var/folders" not in text
(ROOT / "web/src/pages/backups.answers.json").write_text(text + "\n")
print("wrote web/src/pages/backups.answers.json")
