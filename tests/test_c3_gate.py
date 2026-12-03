"""T35: the gate of cut-over 3 (c3_gate, GET /api/analysis/gate, scripts/c3_gate.py), on the fixture with
``analyzer=True`` (invented rows): a week of nights simulated with a pinned clock, a track new since cut-over 1, and the
Analysis numbers explained by the logged results."""

import datetime as dt
import importlib.util
import sqlite3
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from conftest import ROOT, _load_make_fixture
from test_analysis import REASON, _result
from traqfreq import analysis, c3_gate, own
from traqfreq.app import create_app
from traqfreq.settings import Settings
from traqfreq.vendor import analyzer_control

DENVER = ZoneInfo("America/Denver")


def _script():
    spec = importlib.util.spec_from_file_location("c3_gate_script", ROOT / "scripts/c3_gate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def owned(tmp_path):
    db = _load_make_fixture().build(tmp_path / "jimbodj.sqlite", analyzer=True)
    s = Settings(data_dir=tmp_path / "data", legacy_db=db, port=4492, host="127.0.0.1", tz="America/Denver")
    own.copy(db, s.data_dir, "plex", REASON)
    own.copy(db, s.data_dir, "analysis", REASON)
    lib = sqlite3.connect(own.path(s.data_dir))
    with lib:  # traqfreq's sync found a track jimbo-dj never saw (new since cut-over 1)
        cols = ", ".join(r[1] for r in lib.execute("PRAGMA table_info(tracks)") if r[1] not in ("rating_key", "plex_path"))
        lib.execute(f"INSERT INTO tracks (rating_key, plex_path, {cols}) SELECT 107, '/music/new/107.flac', {cols} "
                    f"FROM tracks WHERE rating_key = 104")
    return s


def _gate_now(s):
    return own.record(s.data_dir, "analysis")["copied_at"] + 8.5 * 86400


def _week_of_nights(s, monkeypatch):
    """Seven nights at 03:00 Denver: the first analyses the queue (102, 104 and the new 107), the rest find nothing."""
    today = dt.datetime.fromtimestamp(_gate_now(s), DENVER).date()
    for i in range(7, 0, -1):
        d = today - dt.timedelta(days=i)
        night = dt.datetime(d.year, d.month, d.day, 3, 0, tzinfo=DENVER).timestamp()
        monkeypatch.setattr(analyzer_control.time, "time", lambda night=night: night)
        r = analysis.agent(s, {"host": "mini", "cpus": 8, "running": False})
        if r["start"]:
            queue = analysis.todo(s, 2, 100)["tracks"]  # the analyzer sends back the path and size it was given
            assert sorted(t["rating_key"] for t in queue) == [102, 104, 107]
            analysis.results(s, [_result(t["rating_key"], plex_path=t["plex_path"], file_size=t["file_size"])
                                 for t in queue])
            analysis.agent(s, {"host": "mini", "running": False,
                               "last_run": {"exit": 0, "started_at": night, "ended_at": night + 600, "tail": []}})
    monkeypatch.undo()


def test_refused_before_the_copy(client):
    r = client.get("/api/analysis/gate")
    assert r.status_code == 409 and "isn't owned yet" in r.json()["detail"]


def test_a_week_passes(owned, monkeypatch):
    _week_of_nights(owned, monkeypatch)
    g = c3_gate.check(owned, now=_gate_now(owned))
    by = {c["id"]: c for c in g["checks"]}
    assert g["passed"] and g["week"], [c for c in g["checks"] if c["passed"] is False]
    assert [r["passed"] for r in by["nights"]["rows"]] == [True] * 7
    assert "started a run for 3 tracks" in by["nights"]["rows"][-1]["note"]  # the oldest night, last in the list
    assert by["nights"]["rows"][0]["note"].endswith("nothing to analyse.")
    assert by["new_tracks"] == {**by["new_tracks"], "new": 1, "analysed": 1, "waiting": 0, "remaining_all": 0}
    n = by["numbers"]
    assert n["at_copy"]["analysed"] == 3 and n["now"]["analysed"] == 5 and n["now"]["versions"] == "2:6"
    assert n["changed"] == 3 and n["logged_tracks"] == 3 and n["new_rows"] == 2 and n["unexplained"] == n["gone"] == 0
    assert by["p5"]["passed"] is None and "p5_gate.py" in by["p5"]["note"]
    text = _script().report(g)
    assert text.startswith("Cut-over 3 gate: analysis copied") and text.endswith("PASSED")
    assert "3. new tracks analysed: passed" in text and "   versions: at the copy 1:1 2:3, now 2:6" in text


def test_what_fails(owned, monkeypatch):
    g = c3_gate.check(owned, now=_gate_now(owned))  # no nights at all: the agent never polled
    by = {c["id"]: c for c in g["checks"]}
    assert not g["passed"] and by["week"]["passed"]
    assert not by["nights"]["passed"] and "wasn't looked at" in by["nights"]["rows"][0]["note"]
    assert by["new_tracks"]["waiting"] == 1 and by["new_tracks"]["waiting_examples"][0]["rating_key"] == 107
    _week_of_nights(owned, monkeypatch)
    lib = sqlite3.connect(own.path(owned.data_dir))
    with lib:  # written past traqfreq.analysis: no logged batch names it
        lib.execute("UPDATE analysis SET seconds = 9.9 WHERE rating_key = 101")
    src = sqlite3.connect(owned.legacy_db)
    with src:  # jimbo-dj's Analyzer left on
        src.execute("INSERT INTO analysis (rating_key, version, status, analyzed_at) VALUES (104, 2, 'ok', 1893456000)")
    g = c3_gate.check(owned, now=_gate_now(owned))
    by = {c["id"]: c for c in g["checks"]}
    assert not g["passed"] and not by["week"]["passed"] and "analysis" in by["week"]["moved"]
    assert by["numbers"]["unexplained_examples"] == [101]
    assert "NOT PASSED" in _script().report(g)
    assert not c3_gate.check(owned, now=own.record(owned.data_dir, "analysis")["copied_at"] + 86400)["week"]


def test_the_route(owned, monkeypatch):
    _week_of_nights(owned, monkeypatch)
    body = TestClient(create_app(owned)).get("/api/analysis/gate").json()
    assert body["cutover"] == "analysis" and [c["id"] for c in body["checks"]] == \
        ["week", "nights", "new_tracks", "numbers", "p5"]
    assert body["week"] is False  # today is less than a week after the copy
