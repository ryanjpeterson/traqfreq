"""Writes web/src/pages/tagFix.answers.json (T40): Fix in Plex on the fixture (invented rows) against the stand-in Plex
in tests/push_fakes.py (httpx.MockTransport, never a real server). The preview before cut-over 5's copy (refused to
apply), the preview after it for the default kind (broad) and for every kind, the apply of every kind, the batches and
the preview after it, the undo, and the batches after the undo. The clock is pinned.
Run: uv run python scripts/tag_fix_answers.py"""
import datetime as dt
import json
import sys
import tempfile
from itertools import count
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from fastapi.testclient import TestClient  # noqa: E402

from conftest import _load_make_fixture  # noqa: E402
from push_fakes import FakePlexAlbums  # noqa: E402
from test_tagfix import PLEX  # noqa: E402
from traqfreq import own, push_clients  # noqa: E402
from traqfreq.app import create_app  # noqa: E402
from traqfreq.settings import Settings  # noqa: E402

NOON = dt.datetime(2026, 11, 6, 12, 0, tzinfo=ZoneInfo("America/Denver")).timestamp()
ALL = "broad,spelling,case,split,junk"
REASON = "Broad tags for the map"
tick = count()


def clock() -> float:
    return NOON + next(tick)


plex = FakePlexAlbums(PLEX)
push_clients.TRANSPORTS["plex"] = httpx.MockTransport(plex.handler)
with tempfile.TemporaryDirectory() as d, mock.patch("time.time", clock):
    db = _load_make_fixture().build(Path(d) / "jimbodj.sqlite")
    s = Settings(data_dir=Path(d) / "data", legacy_db=db, port=4492, host="127.0.0.1", tz="America/Denver",
                 plex_url="http://plex.test:32400", plex_token="plex-secret")
    c = TestClient(create_app(s))
    out = {"plan_before": c.get("/api/tags/fix/plan", params={"kinds": "broad"}).json(),
           "batches_before": c.get("/api/tags/fix/batches").json()}
    own.copy(db, s.data_dir, "plex", "Cut-over 1 at deploy")
    own.copy(db, s.data_dir, "tags", "Cut-over 5 at deploy")
    out["plan_broad"] = c.get("/api/tags/fix/plan", params={"kinds": "broad"}).json()
    out["plan_all"] = c.get("/api/tags/fix/plan", params={"kinds": ALL}).json()
    out["batches_empty"] = c.get("/api/tags/fix/batches").json()
    out["applied"] = c.post("/api/tags/fix/apply", json={"kinds": ALL, "digest": out["plan_all"]["digest"],
                                                         "reason": REASON}).json()
    out["batches_after"] = c.get("/api/tags/fix/batches").json()
    out["plan_all_after"] = c.get("/api/tags/fix/plan", params={"kinds": ALL}).json()
    out["undone"] = c.post(f"/api/tags/fix/batches/{out['applied']['batch']}/undo",
                           json={"reason": "Back as it was"}).json()
    out["batches_undone"] = c.get("/api/tags/fix/batches").json()
text = json.dumps(out, indent=2, ensure_ascii=False)
assert "secret" not in text
(ROOT / "web/src/pages/tagFix.answers.json").write_text(text + "\n")
print("wrote web/src/pages/tagFix.answers.json")
