"""Writes web/src/pages/playlistJobs.answers.json (T39): cut-over 4's playlist jobs and gate on the fixture (invented
rows, ``analyzer=True``) with the stand-in servers in tests/push_fakes.py (httpx.MockTransport, never a real server).
Before the copy (jimbo-dj runs the jobs, the gate waits); then a week with the clock pinned to each day: the daily mix,
On this day and Keep fresh every day, the weekly mix, the dig and re-clustering once, the daily mix switched on for all
three servers, one push undone and redone; then the jobs and the gate on the day after.
Run: uv run python scripts/playlist_jobs_answers.py"""
import datetime as dt
import json
import sys
import tempfile
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from fastapi.testclient import TestClient  # noqa: E402

from conftest import _load_make_fixture  # noqa: E402
from push_fakes import FakeJellyfin, FakeNavidrome, FakePlex  # noqa: E402
from traqfreq import own, playlist_jobs, playlist_push, playlist_writes, push_clients  # noqa: E402
from traqfreq.app import create_app  # noqa: E402
from traqfreq.settings import Settings  # noqa: E402

DENVER = ZoneInfo("America/Denver")
START = dt.date(2026, 11, 6)
now = [dt.datetime(2026, 11, 6, 12, 0, tzinfo=DENVER).timestamp()]


def clock() -> float:
    now[0] += 0.5
    return now[0]


fakes = {"plex": FakePlex(), "jellyfin": FakeJellyfin(), "navidrome": FakeNavidrome()}
fakes["navidrome"].lists.clear()
push_clients.TRANSPORTS.update({s: httpx.MockTransport(f.handler) for s, f in fakes.items()})
with tempfile.TemporaryDirectory() as d, mock.patch("time.time", clock):
    mf = _load_make_fixture()
    db = mf.build(Path(d) / "jimbodj.sqlite", analyzer=True)
    mf.load_snapshots(Path(d) / "data")
    s = Settings(data_dir=Path(d) / "data", legacy_db=db, port=4492, host="127.0.0.1", tz="America/Denver",
                 plex_url="http://plex.test:32400", plex_token="plex-secret", jellyfin_url="http://jf.test",
                 jellyfin_key="jf-secret", jellyfin_user="listener", navidrome_url="http://nd.test",
                 navidrome_user="listener", navidrome_password="nd-secret", playlist_jobs=True)
    with mock.patch.object(playlist_jobs, "start", lambda _s: None):  # the scheduler on, its thread not started
        c = TestClient(create_app(s))
    out = {"before": {"jobs": c.get("/api/playlists/jobs").json(),
                      "gate": {"status": c.get("/api/playlists/gate").status_code}}}
    own.copy(db, s.data_dir, "plex", "Cut-over 1 at deploy")
    own.copy(db, s.data_dir, "playlists", "Cut-over 4 at deploy")
    for server in ("jellyfin", "navidrome"):
        playlist_writes.set_switch(s, "daily-mix", server, True, "The daily mix everywhere")
    for i in range(1, 8):
        day = START + dt.timedelta(days=i)
        now[0] = dt.datetime(day.year, day.month, day.day, 5, 30, tzinfo=DENVER).timestamp()
        jobs = ["refresh", "this_day", "daily_mix"] + (["weekly_mix", "dig_mix", "recluster"] if i == 1 else [])
        for j in jobs:
            playlist_jobs.run(s, j, playlist_jobs.SCHEDULED.format(label=playlist_jobs.LABEL[j], when="at its time"),
                              today=day)
        if i == 5:
            e = next(x for x in playlist_writes.log(s, "daily-mix")["entries"] if x["action"] == "push"
                     and x["server"] == "jellyfin")
            playlist_writes.undo(s, e["id"], "Gate: undo one push")
            p = playlist_push.preview(s, "daily-mix", "jellyfin")
            playlist_push.push(s, "daily-mix", "jellyfin", "Gate: push it again", p["digest"])
    end = START + dt.timedelta(days=8)
    now[0] = dt.datetime(end.year, end.month, end.day, 20, 0, tzinfo=DENVER).timestamp()
    out["after"] = {"jobs": c.get("/api/playlists/jobs").json(), "gate": c.get("/api/playlists/gate").json()}
assert out["after"]["gate"]["passed"], json.dumps(out["after"]["gate"], indent=1)
text = json.dumps(out, indent=2, ensure_ascii=False)
assert "secret" not in text
(ROOT / "web/src/pages/playlistJobs.answers.json").write_text(text + "\n")
print("wrote web/src/pages/playlistJobs.answers.json")
