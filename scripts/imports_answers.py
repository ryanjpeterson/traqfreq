"""Writes web/src/pages/imports.answers.json (T34): HISTORY's imports page on the fixture (invented rows). GET
/api/imports and /api/imports/gate before the copy and after it with a Spotify upload, a ListenBrainz import (the stand-in
in tests/test_listenbrainz.py), the Spotify upload undone and the listening time zone set; and the answers to a step
done and a step refused. Times pinned so the file doesn't move. Run: uv run python scripts/imports_answers.py"""
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from fastapi.testclient import TestClient  # noqa: E402

import requests  # noqa: E402

from traqfreq import own  # noqa: E402
from traqfreq.app import create_app  # noqa: E402
from traqfreq.settings import Settings  # noqa: E402
from test_plexsync import PATH_MAP, TOKEN  # noqa: E402
from test_playlog import LASTFM_KEY  # noqa: E402
from test_listenbrainz import LB_TOKEN, FakeWeb, Resp, _listen  # noqa: E402
from test_imports import SPOTIFY  # noqa: E402

spec = importlib.util.spec_from_file_location("make_fixture", ROOT / "scripts/make_fixture.py")
mf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mf)

NOW = 1794200400.0


class Web(FakeWeb):
    """test_listenbrainz's stand-in, with ListenBrainz's listen-count for the gate."""

    def __call__(self, session, method, url, params=None, **kw):
        if url.endswith("/listen-count"):
            return Resp(200, {"payload": {"count": len(self.listens)}})
        return super().__call__(session, method, url, params=params, **kw)


web = Web()
web.listens = [_listen(1794150020, "Ada Vey", "Coil", "Quiet Engines")]
with tempfile.TemporaryDirectory() as d, mock.patch("time.time", lambda: NOW), mock.patch("time.sleep", lambda s: None), \
        mock.patch.object(requests.Session, "request", lambda self, m, url, *a, **kw: web(self, m, url, **kw)):
    legacy_db = mf.build(Path(d) / "jimbodj.sqlite")
    s = Settings(data_dir=Path(d) / "data", legacy_db=legacy_db, port=4492, host="127.0.0.1",
                 plex_url="http://plex.test:32400", plex_token=TOKEN, plex_section="Music", plex_path_map=PATH_MAP,
                 lastfm_user="invented-user", lastfm_api_key=LASTFM_KEY, nightly="02:00", tz="America/Denver",
                 listenbrainz_user="invented lb", listenbrainz_token=LB_TOKEN)
    c = TestClient(create_app(s))
    out = {"before": c.get("/api/imports").json(), "gate_before": c.get("/api/imports/gate").json()}
    own.copy(legacy_db, s.data_dir, "plex", "Cut-over 1 at deploy")
    c.put("/api/imports/files/spotify/Streaming_History_Audio_2026.json", content=SPOTIFY[1])
    out["waiting"] = c.get("/api/imports").json()
    sp = c.post("/api/imports/spotify", json={"reason": "My Spotify export"}).json()
    c.post("/api/imports/listenbrainz", json={"reason": "First ListenBrainz import"})
    out["undone"] = c.post(f"/api/imports/{sp['import_id']}/undo", json={"reason": "Wrong account"}).json()
    out["refused"] = c.post("/api/imports/1/undo", json={"reason": "Try"}).json()
    c.put("/api/imports/timezone", json={"timezone": "America/New_York", "reason": "Moved east"})
    out["after"] = c.get("/api/imports").json()
    out["gate"] = c.get("/api/imports/gate").json()
text = json.dumps(out, indent=2, ensure_ascii=False)
assert TOKEN not in text and LASTFM_KEY not in text and LB_TOKEN not in text
(ROOT / "web/src/pages/imports.answers.json").write_text(text + "\n")
print("wrote web/src/pages/imports.answers.json")
