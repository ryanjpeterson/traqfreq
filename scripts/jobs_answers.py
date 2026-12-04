"""Writes web/src/pages/jobs.answers.json (T42): traqfreq's scheduler, the log page and cut-over 6's gate on the fixture
(invented rows), never a real server.

Before any copy: the scheduler (every job waiting for its cut-over), the log (empty), the gate. Then plex, playlists and
tags copied ten days back, jimbo-dj's last scheduled job nine days back (its meta in the fixture, as jimbo-dj would
leave it), a week of runs as the scheduler logs them (each job at its time), Re-cluster switched off with a reason, and
the clock pinned to 2026-11-16 09:00 in America/Denver: the scheduler, the log's first page, the failed-only page and
the gate. Run: uv run python scripts/jobs_answers.py"""
import datetime as dt
import json
import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from fastapi.testclient import TestClient  # noqa: E402

from conftest import _load_make_fixture  # noqa: E402
from traqfreq import c6_gate, own, scheduler  # noqa: E402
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
                 nightly="02:00", playlist_jobs=True, file_tags=True)
    c = TestClient(create_app(s))
    out = {"before": {"jobs": c.get("/api/jobs").json(), "runs": c.get("/api/runs").json(),
                      "gate": c.get("/api/jobs/gate").json()}}
    for name in ("plex", "playlists", "tags"):
        own.copy(db, s.data_dir, name, f"Cut-over at deploy ({name})")
    con = sqlite3.connect(own.path(s.data_dir))
    con.execute("UPDATE cutovers SET copied_at = ?", (NOW - 10 * DAY,))
    con.execute("UPDATE cutover_log SET at = ?", (NOW - 10 * DAY,))
    con.commit()
    con.close()
    jd = sqlite3.connect(db)  # the fixture stands in for jimbo-dj: its own meta, as its scheduler left it
    jd.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('schedule_last', ?)",
               (json.dumps({"sync": {"at": NOW - 9 * DAY - 7 * 3600, "ok": True, "note": "Synced 12 tracks", "seconds": 40},
                            "stats": {"at": NOW - 9 * DAY, "ok": True, "note": "Rebuilt 3 rows", "seconds": 2}}),))
    jd.commit()
    jd.close()
    con = sqlite3.connect(own.path(s.data_dir))
    for j in scheduler.ORDER:
        job = scheduler.TAKEN[j]
        for t in c6_gate._dues(s, j, NOW - 7 * DAY - 3600, NOW - c6_gate.GRACE):
            note = {"sync": "Synced: 3 tracks new, 1 changed.", "file_tags": "Read the files' genre tags: 4 files read."}.get(
                j, f"{scheduler.label(j)}: saved 1 playlist. Pushed 1.")
            undo = ("Nothing to undo: a sync only mirrors Plex." if j == "sync" else
                    "Nothing to undo: the run only records what the files hold." if j == "file_tags" else
                    "traqfreq-cutover job-undo <run> --reason …")
            con.execute("INSERT INTO runs (job, started_at, seconds, ok, counts, note, reason, undo) "
                        "VALUES (?, ?, 12.5, 1, '{\"saved\": 1}', ?, ?, ?)",
                        (job.logs, t + 4, note, scheduler.scheduled_reason(s, j), undo))
    con.execute("INSERT INTO runs (job, started_at, seconds, ok, counts, note, reason, undo) VALUES "
                "('playlist_job_refresh', ?, 3.1, 0, '{}', 'Refresh kept-fresh playlists: Jellyfin refused the push.', "
                "'Run now: after the server came back', 'Nothing was saved: nothing to undo.')", (NOW - 2 * 3600,))
    con.commit()
    con.close()
    now[0] = NOW - 3600
    scheduler.set_enabled(s, "recluster", False, "Not enough of the library analysed yet")
    now[0] = NOW
    out["after"] = {"jobs": c.get("/api/jobs").json(), "runs": c.get("/api/runs", params={"limit": 20}).json(),
                    "failed": c.get("/api/runs", params={"failed": "true"}).json(),
                    "gate": c.get("/api/jobs/gate").json()}
    text = json.dumps(out, indent=2, ensure_ascii=False)
assert "secret" not in text and "/tmp" not in text and "/var/folders" not in text
(ROOT / "web/src/pages/jobs.answers.json").write_text(text + "\n")
print("wrote web/src/pages/jobs.answers.json")
