"""T76 (P8): traqfreq without jimbo-dj, end to end (docs/specs/p8-retire-jimbodj.md, "Sessions").

Every URL the PX crawl's pages and number pages ask for (the keys of web/src/pages/numbers.answers.json: every route in
px-routes.json, every number page and the links one step down) is asked twice on the same fixture data: once with
jimbo-dj's file behind the reading connection (every cut-over copied), once after the retirement with
TRAQFREQ_LEGACY_DB unset. Each answers with the same status and, modulo cache times, the same JSON. The only exceptions
are the answers about jimbo-dj itself (EXPECTED_TO_DIFFER), each with its reason.

Only against the fixture from scripts/make_fixture.py (invented rows).
"""
from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import ROOT, _load_make_fixture
from traqfreq import own, retire
from traqfreq.app import create_app
from traqfreq.settings import Settings

ANSWERS = ROOT / "web/src/pages/numbers.answers.json"
# Cache times, plus: retired (the flag itself), stamp (the cache key names the file read, jimbodj.sqlite then
# library.sqlite) and age_s (a snapshot's age in whole seconds, round(now - read_at): the two asks are a moment apart,
# so it can tick over between them).
VOLATILE = {"seconds", "built_at", "hit", "cache", "took", "read_at", "elapsed", "checked_at", "at_now", "now",
            "stamp", "retired", "age_s"}
# Answers worded for after (SETUP's and SERVERS' copy, T76): the same apart from these keys.
WORDED = {"/api/servers": {"source"}}
# Answers that are about jimbo-dj or the cut-overs themselves, so they differ once it's retired, and why.
EXPECTED_TO_DIFFER = {
    "/api/cutovers": "the switch-off checks frozen and the retirement named",
    "/api/jobs": "jimbo-dj's scheduler: retired, not read",
    "/api/runs": "the retire run is in the log",
    "/api/numbers/setup.runs": "the retire run is in the log",
}
GATES = ("/api/cutovers/gate", "/api/imports/gate", "/api/analysis/gate", "/api/playlists/gate", "/api/tags/gate",
         "/api/jobs/gate", "/api/backups/gate", "/api/discover/gate")


def _strip(v, drop=frozenset()):
    if isinstance(v, dict):
        return {k: _strip(x, drop) for k, x in v.items() if k not in VOLATILE and k not in drop}
    if isinstance(v, list):
        return [_strip(x, drop) for x in v]
    return v


def test_strip_leaves_out_a_snapshot_age():
    # CI on 2026-12-17: /api/servers/matches?server=jellyfin differed only by snapshots[0].age_s, a second apart
    before = {"snapshots": [{"server": "jellyfin", "age_s": 352800, "items": 9}]}
    after = {"snapshots": [{"server": "jellyfin", "age_s": 352801, "items": 9}]}
    assert _strip(before) == _strip(after) == {"snapshots": [{"server": "jellyfin", "items": 9}]}


def _differs(path: str) -> str | None:
    base = path.split("?")[0]
    if base in EXPECTED_TO_DIFFER:
        return EXPECTED_TO_DIFFER[base]
    if base.startswith("/api/runs") or base.startswith("/api/numbers/setup.runs"):
        return "the retire run is in the log"
    return None


@pytest.fixture(scope="module")
def pair(tmp_path_factory):
    """(before, after): two clients on copies of the same data, every cut-over owned; ``after`` retired and without
    TRAQFREQ_LEGACY_DB."""
    d = tmp_path_factory.mktemp("crawl")
    os.environ["TRAQFREQ_MUSICBRAINZ"] = "0"
    mf = _load_make_fixture()
    db = mf.add_day_album(mf.build(d / "jimbodj.sqlite", analyzer=True, discover=True))
    s = Settings(data_dir=d / "a", legacy_db=db, port=4492, host="127.0.0.1", tz="America/Denver",
                 modules=frozenset({"L", "H", "T", "D", "S"}))
    for name in ("plex", "analysis", "playlists", "tags", "discover"):
        own.copy(db, s.data_dir, name, "T76 crawl")
    mf.load_snapshots(s.data_dir)
    mf.load_release_tracks(s.data_dir)
    b = d / "b"
    shutil.copytree(s.data_dir, b)
    sb = replace(s, data_dir=b)
    t = time.time() - 8 * 86400
    os.utime(db, (t, t))
    retire.record_gate(sb, "p5", "T76 crawl", {"passed": True})
    retire.retire(sb, "T76 crawl", {g: {"passed": True} for g, *_ in retire.GATES})
    before = TestClient(create_app(s), raise_server_exceptions=False)
    after = TestClient(create_app(replace(sb, legacy_db=None)), raise_server_exceptions=False)
    return before, after


def test_every_crawled_url_answers_the_same_without_jimbodj(pair):
    before, after = pair
    urls = sorted(json.loads(ANSWERS.read_text()))
    assert len(urls) > 400
    asked, bad = 0, []
    for url in urls:
        if url.split("?")[0] in GATES:
            continue  # frozen: test_gates_answer_frozen
        a, b = before.get(url), after.get(url)
        asked += 1
        if b.status_code >= 500:
            bad.append((url, "server error", b.text[:200]))
            continue
        if a.status_code != b.status_code:
            bad.append((url, f"{a.status_code} before, {b.status_code} after", b.text[:200]))
            continue
        if _differs(url) or a.status_code != 200 or not a.headers.get("content-type", "").startswith("application/json"):
            continue
        drop = WORDED.get(url.split("?")[0], frozenset())
        if _strip(a.json(), drop) != _strip(b.json(), drop):
            bad.append((url, "differs", ""))
    assert asked > 400
    assert not bad, bad[:20]


def test_setup_worded_for_after(pair):
    """SETUP's database and scan cards and SERVERS' Plex say what they read: jimbo-dj's file before, traqfreq's after."""
    before, after = pair
    for url in ("/api/legacy/summary", "/api/legacy/activity"):
        assert before.get(url).json()["retired"] is False
        assert after.get(url).json()["retired"] is True
    plex = [s for s in after.get("/api/servers").json()["servers"] if s["server"] == "plex"][0]
    assert plex["retired"] is True and plex["source"].startswith("traqfreq's library.sqlite")
    plex = [s for s in before.get("/api/servers").json()["servers"] if s["server"] == "plex"][0]
    assert plex["retired"] is False and plex["source"].startswith("jimbo-dj's database")
    assert after.get("/api/legacy/activity").json()["last_scan"] == before.get("/api/legacy/activity").json()["last_scan"]


def test_gates_answer_frozen(pair):
    _before, after = pair
    for url in GATES:
        r = after.get(url)
        assert r.status_code == 200, url
        assert r.json()["frozen"] is True, url


def test_every_get_route_after(pair):
    """Every GET route without a path parameter: no server error without jimbo-dj (the routes the crawl doesn't
    reach as well)."""
    _before, after = pair
    bad = []
    for r in after.app.routes:
        path = getattr(r, "path", "")
        if path.startswith("/api/") and "{" not in path and "GET" in (getattr(r, "methods", None) or ()):
            res = after.get(path)
            if res.status_code >= 500:
                bad.append((path, res.status_code, res.text[:200]))
    assert not bad, bad
