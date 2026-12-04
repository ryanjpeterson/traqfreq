"""Writes web/src/pages/tagFiles.answers.json (T41): Fix in Plex with the files too, the file_tags read and cut-over 5's
gate on the fixture (invented rows, ``analyzer=True``) against the stand-in Plex in tests/push_fakes.py
(httpx.MockTransport, never a real server) and tiny FLAC files made here in a temporary folder (never real music).

Before the copy: the read (jimbo-dj's), the gate (409). Then plex, analysis and tags copied, the tracks pointed at the
files, a week of file_tags reads with the clock pinned to each day at 02:45; the preview with Files too on a read-only
mount (refused, with the reason), then with MUSIC_MOUNT_MODE=rw: the preview, the apply, the batches, the undo; then the
read and the gate on the day after. The temporary folder is written as /music/1 in the answers.
Run: uv run python scripts/tag_files_answers.py"""
import dataclasses
import datetime as dt
import json
import sqlite3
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
from push_fakes import FakePlexAlbums  # noqa: E402
from test_files_gate import FILES, PLEX, make_flac  # noqa: E402
from traqfreq import file_tags, own, push_clients  # noqa: E402
from traqfreq.app import create_app  # noqa: E402
from traqfreq.settings import Settings  # noqa: E402

DENVER = ZoneInfo("America/Denver")
START = dt.date(2026, 11, 6)
ALL = "broad,spelling,case,split,junk"
REASON = "Broad tags, in Plex and the files"
now = [dt.datetime(2026, 11, 6, 12, 0, tzinfo=DENVER).timestamp()]


def clock() -> float:
    now[0] += 0.5
    return now[0]


def at(day: dt.date, h: int, m: int) -> float:
    return dt.datetime(day.year, day.month, day.day, h, m, tzinfo=DENVER).timestamp()


plex = FakePlexAlbums(PLEX)
push_clients.TRANSPORTS["plex"] = httpx.MockTransport(plex.handler)
with tempfile.TemporaryDirectory() as d, mock.patch("time.time", clock), mock.patch.dict("os.environ", {"TZ": "America/Denver"}):
    music = Path(d) / "music"
    music.mkdir()
    paths = {}
    for rk, g in FILES.items():
        paths[rk] = music / f"{rk}.flac"
        make_flac(paths[rk], g, title=f"Track {rk}")
    db = _load_make_fixture().build(Path(d) / "jimbodj.sqlite", analyzer=True)
    ro = Settings(data_dir=Path(d) / "data", legacy_db=db, port=4492, host="127.0.0.1", tz="America/Denver",
                  plex_url="http://plex.test:32400", plex_token="plex-secret", file_tags=True)
    rw = dataclasses.replace(ro, music_mount_mode="rw")
    with mock.patch.object(file_tags, "start", lambda _s: None):  # the read switched on, its thread not started
        c, crw = TestClient(create_app(ro)), TestClient(create_app(rw))
    out = {"before": {"files": c.get("/api/tags/files").json(), "gate": {"status": c.get("/api/tags/gate").status_code}}}
    for name, why in (("plex", "Cut-over 1 at deploy"), ("analysis", "Cut-over 3 at deploy"), ("tags", "Cut-over 5 at deploy")):
        own.copy(db, ro.data_dir, name, why)
    con = sqlite3.connect(own.path(ro.data_dir))
    con.executemany("UPDATE tracks SET local_path = ? WHERE rating_key = ?", [(str(p), rk) for rk, p in paths.items()])
    con.commit()
    con.close()
    for i in range(1, 8):
        day = START + dt.timedelta(days=i)
        now[0] = at(day, 2, 45)
        file_tags.run_due(ro, now[0] + 1, at(START, 12, 0))
        if i == 7:
            now[0] = at(day, 12, 0)
            out["plan_ro"] = c.get("/api/tags/fix/plan", params={"kinds": ALL, "files": "1"}).json()
            plan = crw.get("/api/tags/fix/plan", params={"kinds": ALL, "files": "1"}).json()
            out["plan_rw"] = plan
            out["batches_empty"] = crw.get("/api/tags/fix/batches").json()
            out["applied"] = crw.post("/api/tags/fix/apply", json={"kinds": ALL, "files": True, "digest": plan["digest"],
                                                                   "reason": REASON}).json()
            out["batches_after"] = crw.get("/api/tags/fix/batches").json()
            out["plan_rw_after"] = crw.get("/api/tags/fix/plan", params={"kinds": ALL, "files": "1"}).json()
            out["undone"] = crw.post(f"/api/tags/fix/batches/{out['applied']['batch']}/undo",
                                     json={"reason": "The gate's undo"}).json()
            out["batches_undone"] = crw.get("/api/tags/fix/batches").json()
    now[0] = at(START + dt.timedelta(days=8), 9, 0)
    out["after"] = {"files": c.get("/api/tags/files").json(), "files_rw": crw.get("/api/tags/files").json(),
                    "gate": c.get("/api/tags/gate").json()}
    text = json.dumps(out, indent=2, ensure_ascii=False).replace(str(music), "/music/1")
assert "secret" not in text and "/tmp" not in text and "/var/folders" not in text
(ROOT / "web/src/pages/tagFiles.answers.json").write_text(text + "\n")
print("wrote web/src/pages/tagFiles.answers.json")
