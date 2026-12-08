"""T31: the cut-over 1 gate (c1_gate, GET /api/cutovers/gate, scripts/c1_gate.py). Fixture only; Plex is
test_plexsync's stand-in; Last.fm isn't checked since C1b (historical only). A week is made by moving the copy's time and the runs'
times back in a scratch library.sqlite."""

import importlib.util
import json
import sqlite3
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from test_playlog import LASTFM_KEY, Resp, owned, settings, web  # noqa: F401 - fixtures
from test_plexsync import TOKEN, FakePlex
from traqfreq import c1_gate, own, plexsync
from traqfreq.app import create_app

ROOT = Path(__file__).resolve().parents[1]
DAY = 86400


def _script():
    spec = importlib.util.spec_from_file_location("c1_gate_script", ROOT / "scripts/c1_gate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _week(s, now):
    """The copy 8 days ago, and the one nightly chain's runs copied onto each of the 8 nights since."""
    with sqlite3.connect(own.path(s.data_dir)) as c:
        c.execute("UPDATE cutovers SET copied_at = ?", (now - 8 * DAY,))
        rows = c.execute("SELECT job, seconds, ok, counts, note, reason, undo FROM runs WHERE ok = 1").fetchall()
        c.execute("DELETE FROM runs")
        for d in range(8, 0, -1):
            # 02:10 in America/Denver each night: the runs' times only need to fall in their night
            night = c1_gate.nightly.next_after("02:10", now - d * DAY, c1_gate.nightly.zone(s))
            c.executemany("INSERT INTO runs (job, started_at, seconds, ok, counts, note, reason, undo) "
                          "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [(r[0], night, *r[1:]) for r in rows])


def _lastfm(total):
    calls = []

    def get(url, params=None, timeout=None):
        calls.append(params)
        return Resp(200, {"recenttracks": {"@attr": {"total": str(total)}, "track": []}})
    get.calls = calls
    return get


@pytest.fixture
def week(owned, web):  # noqa: F811
    """Owned, with a Plex play and a scrobble two days ago, one nightly chain run, and a week made of it."""
    now = time.time()
    plex = FakePlex()
    plex.plays.append((104, int(now - 2 * DAY), "Static Gulls", "The Paper Lanterns", "Low Tide Radio"))
    web.scrobbles = [(int(now - 2 * DAY + 3600), "Ada Vey", "Coil", "Quiet Engines")]
    out = plexsync.run_all(owned, "Nightly (02:00)", plex.transport())
    assert out["ok"]
    _week(owned, now)
    return owned, plex, now


def test_before_the_copy(settings):  # noqa: F811
    with pytest.raises(LookupError, match="isn't owned yet"):
        c1_gate.check(settings)
    assert TestClient(create_app(settings)).get("/api/cutovers/gate").status_code == 409
    assert not own.path(settings.data_dir).exists()


def test_a_clean_week_passes(week):
    s, plex, now = week
    get = _lastfm(1)
    g = c1_gate.check(s, plex.transport(), lastfm_get=get, now=now)
    by = {c["id"]: c for c in g["checks"]}
    assert [c["id"] for c in g["checks"]] == ["switch_off", "tracks", "plex_plays", "lastfm", "measures", "runs"]
    assert {i: c["passed"] for i, c in by.items()} == {**dict.fromkeys(by, True), "lastfm": None}, json.dumps(g, indent=1)
    assert g["passed"] and g["week"] and g["days"] == 8.0
    assert (by["tracks"]["plex"], by["tracks"]["traqfreq"]) == (5, 5)
    assert (by["plex_plays"]["plays"], by["plex_plays"]["missing"]) == (1, 0)
    assert "historical" in by["lastfm"]["note"] and not get.calls  # C1b: Last.fm isn't read or checked
    m = {r["id"]: r for r in by["measures"]["rows"]}
    assert (m["tracks"]["jimbodj"], m["tracks"]["traqfreq"], m["tracks"]["new_examples"], m["tracks"]["gone_examples"]) \
        == (5, 5, [107], [105])
    assert m["plays"]["traqfreq"] == m["plays"]["jimbodj"] + m["plays"]["new"] and m["plays"]["unexplained"] == 0
    # C1b: the copied Westkreuz play (listens 1 and 2) moved from Last.fm to Plex by traqfreq's order: explained.
    assert (m["plays"]["changed"], m["plays"]["reordered"]) == (2, 2)
    assert len(by["runs"]["nights"]) == 7 and not any(n["missing"] for n in by["runs"]["nights"])
    assert all(r.method == "GET" for r in plex.requests)
    text = json.dumps(g)
    assert TOKEN not in text and LASTFM_KEY not in text
    report = _script().report(g)
    assert report.endswith("PASSED") and "NOT PASSED" not in report and "6. runs: passed" in report


def test_what_fails(week):
    s, plex, now = week
    # Plex has a play traqfreq never read, and a track it never synced.
    plex.plays.append((103, int(now - DAY), "Harbour Lights", "The Paper Lanterns", "Low Tide Radio"))
    plex.tracks.append((108, "Spätzug", 205, 301, "Kollektiv Nord", "Ringbahn II",
                        "/music/Kollektiv Nord/Ringbahn II/02 Spätzug.flac", 28000000))
    # A night without its Plex import.
    with sqlite3.connect(own.path(s.data_dir)) as c:
        c.execute("DELETE FROM runs WHERE id = (SELECT MAX(id) FROM runs WHERE job = 'plex_history')")
    g = c1_gate.check(s, plex.transport(), lastfm_get=_lastfm(2), now=now)
    by = {c["id"]: c for c in g["checks"]}
    assert not g["passed"]
    assert by["plex_plays"]["missing"] == 1 and by["plex_plays"]["missing_examples"][0]["rating_key"] == "103"
    assert by["tracks"]["missing_examples"] == [108] and not by["tracks"]["passed"]
    assert [n["missing"] for n in by["runs"]["nights"]][-1] == ["plex_history"]
    assert by["switch_off"]["passed"] and by["measures"]["passed"]
    # jimbo-dj writes after the switch-off: the switch-off check names it, and the plays it added aren't traqfreq's.
    with sqlite3.connect(s.legacy_db) as c:
        c.execute("INSERT INTO listens (source, started_at, ms_played, artist, title, match_key) "
                  "VALUES ('lastfm', ?, NULL, 'Ada Vey', 'Coil', 'adavey|coil')", (int(now - 3600),))
    g = c1_gate.check(s, plex.transport(), lastfm_get=_lastfm(2), now=now)
    so = g["checks"][0]
    assert not so["passed"] and so["missed"] == 1 and "listens" in so["moved"]
    report = _script().report(g)
    assert "1. switch-off: NOT PASSED" in report and report.endswith("NOT PASSED")


def test_order_explains_only_a_flip(week):
    s, plex, now = week
    assert c1_gate.flipped("plex", "lastfm") and c1_gate.flipped("lastfm", "plex")
    assert not c1_gate.flipped("plex", "spotify") and not c1_gate.flipped("spotify", "spotify")
    assert not c1_gate.flipped("plex", None)
    # A copied Plex play set aside as Spotify's duplicate: Plex is ahead of Spotify in both orders, so it's unexplained.
    with sqlite3.connect(own.path(s.data_dir)) as c:
        c.execute("UPDATE listens SET counted = 0, dup_of = 'spotify' WHERE id = 3")
        c.execute("UPDATE listens SET counted = 0, dup_of = 'covered' WHERE id = 9")  # C1c's gap rule: explained
    g = c1_gate.check(s, plex.transport(), now=now)
    m = {r["id"]: r for r in next(c for c in g["checks"] if c["id"] == "measures")["rows"]}
    assert (m["plays"]["unexplained"], m["plays"]["reordered"]) == (1, 3) and not m["plays"]["passed"]
    assert m["plays"]["unexplained_examples"][0]["id"] == 3


def test_not_a_week_yet_and_no_lastfm(owned, web):  # noqa: F811
    from dataclasses import replace

    plex = FakePlex()
    s = replace(owned, lastfm_user=None, lastfm_api_key=None)
    plexsync.run_all(s, "Nightly (02:00)", plex.transport())
    g = c1_gate.check(s, plex.transport())
    by = {c["id"]: c for c in g["checks"]}
    assert not g["week"] and not g["passed"]
    assert by["lastfm"]["passed"] is None and "historical" in by["lastfm"]["note"]
    assert by["runs"]["nights"] == [] and not by["runs"]["passed"]


def test_endpoint_and_script(week, monkeypatch, capsys):
    s, plex, now = week
    body = TestClient(create_app(s, server_transport=plex.transport())).get("/api/cutovers/gate").json()
    assert [c["id"] for c in body["checks"]][:3] == ["switch_off", "tracks", "plex_plays"]
    mod = _script()
    monkeypatch.setattr(mod, "from_url", lambda url: body)
    code = mod.main(["--url", "http://traqfreq.test"])
    out = capsys.readouterr().out
    assert out.startswith("Cut-over 1 gate: copied") and code == (0 if body["passed"] else 1)
