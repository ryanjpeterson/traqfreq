"""Writes web/src/pages/playlistPush.answers.json (T38): pushing on the fixture (invented rows) to the stand-in
servers in tests/push_fakes.py (httpx.MockTransport, never a real server). Night lines' page after cut-over 4's copy
with its Navidrome switch on; the Navidrome preview (made new, one track with a hidden path missing), the push and
the page and log after it; the Plex preview (jimbo-dj's playlist taken over in place); and the daily mix's Navidrome
preview, refused because NaviBeat has a playlist of that title that traqfreq didn't make. The clock is pinned.
Run: uv run python scripts/playlist_push_answers.py"""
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
from push_fakes import FakeJellyfin, FakeNavidrome, FakePlex  # noqa: E402
from traqfreq import own, push_clients  # noqa: E402
from traqfreq.app import create_app  # noqa: E402
from traqfreq.settings import Settings  # noqa: E402

NOON = dt.datetime(2026, 11, 6, 12, 0, tzinfo=ZoneInfo("America/Denver")).timestamp()
SLUG = "night-lines"
tick = count()


def clock() -> float:
    return NOON + next(tick)


def page(c: TestClient, slug: str = SLUG) -> dict:
    return {"page": c.get(f"/api/playlists/{slug}?limit=50").json(),
            "log": c.get(f"/api/playlists/{slug}/log?limit=20").json()}


fakes = {"plex": FakePlex(), "jellyfin": FakeJellyfin(), "navidrome": FakeNavidrome()}
push_clients.TRANSPORTS.update({s: httpx.MockTransport(f.handler) for s, f in fakes.items()})
with tempfile.TemporaryDirectory() as d, mock.patch("time.time", clock):
    mf = _load_make_fixture()
    db = mf.build(Path(d) / "jimbodj.sqlite")
    mf.load_snapshots(Path(d) / "data")
    s = Settings(data_dir=Path(d) / "data", legacy_db=db, port=4492, host="127.0.0.1", tz="America/Denver",
                 plex_url="http://plex.test:32400", plex_token="plex-secret", jellyfin_url="http://jf.test",
                 jellyfin_key="jf-secret", jellyfin_user="listener", navidrome_url="http://nd.test",
                 navidrome_user="listener", navidrome_password="nd-secret")
    c = TestClient(create_app(s))
    own.copy(db, s.data_dir, "plex", "Cut-over 1 at deploy")
    own.copy(db, s.data_dir, "playlists", "Cut-over 4 at deploy")
    c.put(f"/api/playlists/{SLUG}/servers/navidrome", json={"on": True, "reason": "For NaviBeat on the run"})
    out = {"_slug": SLUG, "switched": page(c)}
    out["preview_navidrome"] = c.get(f"/api/playlists/{SLUG}/servers/navidrome/preview").json()
    out["pushed"] = c.post(f"/api/playlists/{SLUG}/servers/navidrome/push",
                           json={"digest": out["preview_navidrome"]["digest"], "reason": "For NaviBeat on the run"}).json()
    out["after"] = page(c)
    out["preview_plex"] = c.get(f"/api/playlists/{SLUG}/servers/plex/preview").json()
    c.put("/api/playlists/daily-mix/servers/navidrome", json={"on": True, "reason": "Try it"})
    out["preview_refused"] = c.get("/api/playlists/daily-mix/servers/navidrome/preview").json()
    out["due"] = c.get("/api/playlists/pushes/due").json()
text = json.dumps(out, indent=2, ensure_ascii=False)
assert "secret" not in text
(ROOT / "web/src/pages/playlistPush.answers.json").write_text(text + "\n")
print("wrote web/src/pages/playlistPush.answers.json")
