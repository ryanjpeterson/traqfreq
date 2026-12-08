"""T34: cut-over 2's last session. The listening time zone (meta history_tz in library.sqlite, jimbo-dj's set_listen_tz
vendored), the API imports from the page (POST /api/imports/listenbrainz and /lastfm_api), each upload checked against
its files, and the gate (c2_gate, GET /api/imports/gate, scripts/c2_gate.py): every source imported, undone and redone
once on the fixture. Only against the fixture from scripts/make_fixture.py (invented rows); ListenBrainz and Last.fm
are stand-ins for ``requests``."""

import hashlib
import importlib.util
import json
import os
import sqlite3
import time
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from test_imports import LASTFM, SPOTIFY, apple_activity
from test_listenbrainz import LB_TOKEN, NEW, Resp, _listen, owned, settings, web  # noqa: F401 - fixtures
from test_listenbrainz import _state as _library
from traqfreq import c2_gate, imports, own, playlog
from traqfreq.app import create_app

ROOT = Path(__file__).resolve().parents[1]
DAY = 86400
APPLE = apple_activity(("2026-11-22T08:00:00Z", "Ada Vey", "Coil", "Quiet Engines", 240000),
                       ("2026-11-22T08:30:00Z", "Kollektiv Nord", "Westkreuz", "Ringbahn", 200000))


def _digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _meta(data_dir, key):
    with sqlite3.connect(f"file:{own.path(data_dir)}?mode=ro", uri=True) as c:
        r = c.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return r[0] if r else None


def _script():
    spec = importlib.util.spec_from_file_location("c2_gate_script", ROOT / "scripts/c2_gate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _lb(total, later=()):
    """ListenBrainz's listen-count and listens (from min_ts) for the gate; records each call and its headers."""
    calls = []

    def get(url, params=None, timeout=None):
        calls.append((url, params))
        if url.endswith("/listen-count"):
            return Resp(200, {"payload": {"count": total}})
        return Resp(200, {"payload": {"count": len(later), "listens": list(later)}})
    get.calls = calls
    return get


def _week(s, now):
    """The copy 9 days ago and every run since 8 days ago: a full week after the first upload."""
    with sqlite3.connect(own.path(s.data_dir)) as c:
        c.execute("UPDATE cutovers SET copied_at = ?", (now - 9 * DAY,))
        c.execute("UPDATE runs SET started_at = started_at - ?", (8 * DAY + 60,))


def test_before_the_copy(settings):  # noqa: F811
    with pytest.raises(LookupError, match="isn't owned yet"):
        c2_gate.check(settings)
    with pytest.raises(playlog.StepRefused, match="isn't owned by traqfreq"):
        imports.set_timezone(settings, "America/New_York", "T34 test")
    c = TestClient(create_app(settings))
    assert c.get("/api/imports/gate").status_code == 409
    assert c.put("/api/imports/timezone", json={"timezone": "UTC", "reason": "T34"}).status_code == 409
    tz = c.get("/api/imports").json()["time_zone"]  # read from jimbo-dj's meta before the copy (the fixture has none)
    assert tz["current"] is None and tz["effective"] == tz["default"] == "America/Denver" and tz["last"] is None
    assert tz["choices"]["America/New_York"] == "Eastern"
    assert not own.path(settings.data_dir).exists()  # nothing here creates library.sqlite


def test_time_zone(owned, capsys):  # noqa: F811
    legacy_before = _digest(owned.legacy_db)
    plays_before = _library(owned.data_dir)["listens"]
    version = _meta(owned.data_dir, "history_version")
    with pytest.raises(playlog.StepRefused, match="a reason is required"):
        imports.set_timezone(owned, "UTC", " ")
    with pytest.raises(playlog.StepRefused, match="unknown time zone: Mars/Olympus"):
        imports.set_timezone(owned, "Mars/Olympus", "T34 test")
    r = imports.set_timezone(owned, "America/New_York", "T34 test")
    assert (r["before"], r["after"], r["effective"]) == (None, "America/New_York", "America/New_York")
    assert _meta(owned.data_dir, "history_tz") == "America/New_York"
    assert _meta(owned.data_dir, "history_version") != version  # every history summary is worked out again
    assert _library(owned.data_dir)["listens"] == plays_before  # stored plays never change
    assert _digest(owned.legacy_db) == legacy_before
    run = own.runs(owned.data_dir, job=imports.JOB_TZ)[0]
    assert run["ok"] and run["reason"] == "T34 test" and '"timezone": ""' in run["undo"]
    assert "default (America/Denver)" in run["note"] or "default (TZ)" in run["note"]
    with pytest.raises(playlog.StepRefused, match="already"):
        imports.set_timezone(owned, "America/New_York", "T34 again")
    # The reading connection reads traqfreq's key (owned by plex), so HISTORY's hours follow it.
    with own.reader(owned.legacy_db, owned.data_dir) as conn:
        assert conn.execute("SELECT value FROM meta WHERE key = 'history_tz'").fetchone()[0] == "America/New_York"
    c = TestClient(create_app(owned))
    tz = c.get("/api/imports").json()["time_zone"]
    assert tz["current"] == tz["effective"] == "America/New_York"
    assert (tz["last"]["before"], tz["last"]["after"], tz["last"]["reason"]) == (None, "America/New_York", "T34 test")
    assert c.put("/api/imports/timezone", json={"timezone": "Nowhere/At_All", "reason": "T34"}).status_code == 409
    back = c.put("/api/imports/timezone", json={"timezone": "", "reason": "T34 set back"}).json()
    assert back["before"] == "America/New_York" and back["after"] is None and _meta(owned.data_dir, "history_tz") is None
    os.environ.update(TRAQFREQ_DATA_DIR=str(owned.data_dir), TRAQFREQ_LEGACY_DB=str(owned.legacy_db))
    try:
        assert own.main(["timezone", "UTC", "--reason", "T34 command"]) == 0
        assert json.loads(capsys.readouterr().out)["after"] == "UTC"
        assert own.main(["timezone", "default", "--reason", "T34 command"]) == 0
        assert json.loads(capsys.readouterr().out)["before"] == "UTC"
    finally:
        for k in ("TRAQFREQ_DATA_DIR", "TRAQFREQ_LEGACY_DB"):
            os.environ.pop(k, None)
    assert _digest(owned.legacy_db) == legacy_before


def test_api_imports_from_the_page(owned, web):  # noqa: F811
    c = TestClient(create_app(owned))
    got = c.get("/api/imports").json()
    assert got["total"] == 3 and len(got["imports"]) == 3  # jimbo-dj's three, copied
    assert got["api_sources"] == {"listenbrainz": {"label": "ListenBrainz", "set_up": True},
                                  "lastfm_api": {"label": "Last.fm", "set_up": True}}
    assert c.post("/api/imports/listenbrainz", json={}).status_code == 409  # a reason is required
    web.listens = [_listen(NEW + 40, "Ada Vey", "Coil", "Quiet Engines")]
    r = c.post("/api/imports/listenbrainz", json={"reason": "T34 page"}).json()
    assert r["job"] == playlog.JOB_LISTENBRAINZ and r["added"] == 1
    web.scrobbles = [(NEW, "Ada Vey", "Coil", "Quiet Engines")]
    r = c.post("/api/imports/lastfm_api", json={"reason": "T34 page"}).json()
    assert r["job"] == playlog.JOB_LASTFM and r["added"] == 1
    first = c.get("/api/imports").json()["imports"][:2]
    assert [(i["label"], i["can_undo"]) for i in first] == [("Last.fm", True), ("ListenBrainz", True)]
    assert LB_TOKEN not in json.dumps(c.get("/api/imports").json())
    # Not set up: refused with the reason, nothing read.
    bare = TestClient(create_app(replace(owned, listenbrainz_user=None, lastfm_user=None)))
    web.calls.clear()
    no = bare.post("/api/imports/listenbrainz", json={"reason": "T34 page"})
    assert no.status_code == 409 and "TRAQFREQ_LISTENBRAINZ_USER is not set" in no.json()["detail"]
    assert bare.post("/api/imports/lastfm_api", json={"reason": "T34 page"}).status_code == 409
    assert bare.get("/api/imports").json()["api_sources"]["listenbrainz"]["set_up"] is False
    assert not web.calls
    # A failed API import is 422, with ListenBrainz's words and never the token.
    web.lb_answers = [Resp(401, {"code": 401, "error": "Invalid authorization token."}, {})]
    bad = c.post("/api/imports/listenbrainz", json={"reason": "T34 page"})
    assert bad.status_code == 422 and "ListenBrainz: 401" in bad.json()["detail"] and LB_TOKEN not in bad.text


def test_every_source_undone_redone_and_the_gate(owned, web):  # noqa: F811
    legacy_before = _digest(owned.legacy_db)
    playlog.reorder(owned, "C1b: traqfreq's order")  # as the first sync after the copy does
    before = _library(owned.data_dir)
    out = {}
    for source, files in (("spotify", [SPOTIFY]), ("applemusic", [APPLE]), ("lastfm", [LASTFM])):
        r = imports.upload(owned, source, "T34 test", files)
        fc = r["file_check"]
        assert fc["rows"] == r["rows"] and fc["missing"] == 0, (source, fc)
        assert fc["present"] + fc["too_early"] + fc["summary_taken_out"] == fc["rows"]
        out[source] = r["import_id"]
    web.listens = [_listen(NEW + 40, "Ada Vey", "Coil", "Quiet Engines"),
                   _listen(NEW + 900, "Kollektiv Nord", "Westkreuz", "Ringbahn II")]
    out["listenbrainz"] = playlog.import_listenbrainz(owned, "T34 test")["import_id"]
    after = _library(owned.data_dir)
    # Every import undone and redone once: the library back exactly each time.
    for source, iid in out.items():
        imports.undo(owned, iid, f"T34 undo {source}")
        imports.redo(owned, iid, f"T34 redo {source}")
        now = _library(owned.data_dir)
        assert now["listens"] == after["listens"] and now["listen_matches"] == after["listen_matches"], source
    assert {i["id"]: i["state"] for i in imports.listing(owned)["imports"]}[out["spotify"]] == "redone"
    # The gate: a week after the first upload, ListenBrainz's own count equal to ours.
    now = time.time()
    _week(owned, now)
    lb = _lb(total=2)
    g = c2_gate.check(owned, lb, now)
    by = {c["id"]: c for c in g["checks"]}
    assert g["passed"] and by["week"]["passed"] and by["week"]["days"] >= 7, by["week"]
    assert [(r["source"], r["passed"]) for r in by["uploads"]["rows"]] == [
        ("spotify", True), ("applemusic", True), ("lastfm", True)]
    assert (by["listenbrainz"]["listenbrainz"], by["listenbrainz"]["traqfreq"]) == (2, 2)
    assert by["counted_once"] == {"id": "counted_once", "passed": True, "twice": 0, "twice_examples": [],
                                  "recorded_twice": 0}
    assert by["undo_redo"]["passed"] is None and len(by["undo_redo"]["live"]) == 8
    assert lb.calls[1][1]["min_ts"] < now and all("listenbrainz.org" in u for u, _ in lb.calls)
    report = _script().report(g)
    assert report.endswith("PASSED") and "NOT PASSED" not in report and "3. ListenBrainz: passed" in report
    # What fails: a count off by one, a play counted twice, an undone upload, jimbo-dj writing after the switch-off.
    assert not c2_gate.check(owned, _lb(total=3), now)["passed"]
    later = [_listen(int(now) + 10, "Ada Vey", "Later")]  # newer than the last import: left out of the count
    with sqlite3.connect(own.path(owned.data_dir)) as c:
        c.execute("UPDATE history_imports SET at = ? WHERE source = 'listenbrainz'", (now,))
    assert c2_gate.check(owned, _lb(total=3, later=later), now)["passed"]
    with sqlite3.connect(own.path(owned.data_dir)) as c:
        # Last.fm's export's Coil is Spotify's Coil 5 minutes later (C1b: Spotify wins): counting it too counts the
        # play twice.
        assert c.execute("UPDATE listens SET counted = 1, dup_of = NULL WHERE source = 'lastfm' AND title = 'Coil' "
                         "AND dup_of = 'spotify'").rowcount == 1
    g = c2_gate.check(owned, _lb(total=2), now)
    twice = {c["id"]: c for c in g["checks"]}["counted_once"]
    assert not g["passed"] and twice["twice"] == 1
    assert {twice["twice_examples"][0]["source"], twice["twice_examples"][0]["other_source"]} == {"spotify", "lastfm"}
    imports.undo(owned, out["lastfm"], "T34 undo")  # an undone upload doesn't count as imported
    g = c2_gate.check(owned, _lb(total=2), now)
    rows = {r["source"]: r for r in {c["id"]: c for c in g["checks"]}["uploads"]["rows"]}
    assert rows["lastfm"] == {"source": "lastfm", "label": "Last.fm", "passed": False, "note": "not uploaded yet"}
    assert "1. week: passed" in _script().report(g) and _script().report(g).endswith("NOT PASSED")
    # Nothing here wrote jimbo-dj's file; every undo put back the fixture's listens.
    for source in ("listenbrainz", "applemusic", "spotify"):
        imports.undo(owned, out[source], "T34 undo all")
    assert _library(owned.data_dir)["listens"] == before["listens"]
    assert _digest(owned.legacy_db) == legacy_before


def test_not_a_week_yet_and_no_listenbrainz(owned, web):  # noqa: F811
    s = replace(owned, listenbrainz_user=None)
    imports.upload(s, "spotify", "T34 test", [SPOTIFY])
    g = c2_gate.check(s)
    by = {c["id"]: c for c in g["checks"]}
    assert not g["passed"] and by["week"]["passed"] is False and by["week"]["days"] < 1
    assert by["listenbrainz"]["passed"] is None and "isn't set up" in by["listenbrainz"]["note"]
    assert not web.calls  # nothing sent to ListenBrainz


def test_endpoint_and_script(owned, web, monkeypatch, capsys):  # noqa: F811
    c = TestClient(create_app(replace(owned, listenbrainz_user=None)))
    g = c.get("/api/imports/gate").json()
    assert g["cutover"] == "imports" and [x["id"] for x in g["checks"]] == [
        "week", "uploads", "listenbrainz", "counted_once", "undo_redo"]
    mod = _script()
    monkeypatch.setattr(mod, "from_url", lambda url: g)
    assert mod.main(["--url", "http://traqfreq.test"]) == 1
    out = capsys.readouterr().out
    assert "Cut-over 2 gate" in out and "Spotify: not uploaded yet" in out and out.strip().endswith("NOT PASSED")
