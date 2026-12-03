"""Writes web/src/pages/playlistWrites.answers.json (T37): PLAYLISTS' writes on the fixture (invented rows). The daily
mix's page (GET /api/playlists/daily-mix and its log) before cut-over 4's copy (jimbo-dj's switches, read-only) and after
it (traqfreq's, settable); the answer to turning its Navidrome switch on, and the page and log after; the Junction's
preview and reach for a tree, the save of it and a save refused before the copy. The clock is pinned (noon in Denver,
a second a call) so the file doesn't move.
Run: uv run python scripts/playlist_writes_answers.py"""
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
from traqfreq import own  # noqa: E402
from traqfreq.app import create_app  # noqa: E402
from traqfreq.settings import Settings  # noqa: E402

NOON = dt.datetime(2026, 11, 6, 12, 0, tzinfo=ZoneInfo("America/Denver")).timestamp()
TREE = "b=decade:2010s~10&b=decade:2020s~10&n=8"
SLUG = "daily-mix"
tick = count()


def clock() -> float:
    return NOON + next(tick)


def page(c: TestClient) -> dict:
    return {"page": c.get(f"/api/playlists/{SLUG}?limit=50").json(),
            "log": c.get(f"/api/playlists/{SLUG}/log?limit=20").json()}


with tempfile.TemporaryDirectory() as d, mock.patch("time.time", clock):
    db = _load_make_fixture().build(Path(d) / "jimbodj.sqlite")
    s = Settings(data_dir=Path(d) / "data", legacy_db=db, port=4492, host="127.0.0.1", tz="America/Denver")
    c = TestClient(create_app(s))
    out = {"_tree": TREE, "_slug": SLUG, "before": page(c),
           "junction": c.get(f"/api/junction?{TREE}").json(),
           "reach": c.get(f"/api/junction/reach?{TREE}").json(),
           "log_before": c.get("/api/playlists/log?limit=1").json()}
    own.copy(db, s.data_dir, "plex", "Cut-over 1 at deploy")
    out["save_refused"] = c.post("/api/junction/save", json={"query": TREE, "reason": "Too early"}).json()
    own.copy(db, s.data_dir, "playlists", "Cut-over 4 at deploy")
    out["owned"] = page(c)
    out["log_owned"] = c.get("/api/playlists/log?limit=1").json()
    out["switched"] = c.put(f"/api/playlists/{SLUG}/servers/navidrome",
                            json={"on": True, "reason": "For NaviBeat on the run"}).json()
    out["after"] = page(c)
    out["saved"] = c.post("/api/junction/save", json={"query": TREE, "name": "Teens", "reason": "Two decades",
                                                      "from": f"/library/junction?{TREE}"}).json()
text = json.dumps(out, indent=2, ensure_ascii=False)
(ROOT / "web/src/pages/playlistWrites.answers.json").write_text(text + "\n")
print("wrote web/src/pages/playlistWrites.answers.json")
