"""T45, P7 DISCOVER: cut-over 8 (DISCOVER's caches), its three jobs on the scheduler and the DISCOVER module switch
(docs/specs/p7-new-modules.md, "Built in T45").

Only against the fixture from scripts/make_fixture.py (invented rows; ``build(discover=True)`` adds DISCOVER's caches).
MusicBrainz is a stand-in (``FakeMB``): the autouse guard in conftest refuses every other request, and MusicBrainz is
off unless a test turns it on.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import json
import sqlite3
import time
from dataclasses import replace

import pytest
import requests
from fastapi.testclient import TestClient

from conftest import ROOT
from traqfreq import discover, modules, own, scheduler, store
from traqfreq.app import create_app
from traqfreq.playlog import StepRefused
from traqfreq.settings import Settings
from traqfreq.vendor import journey, musicbrainz, releases, schedule, story
from traqfreq.vendor import history as vh

REASON = "T45 test"
DAY = 86400
LANTERNS = "00000000-0000-4000-8000-000000000302"


def _fixture():
    spec = importlib.util.spec_from_file_location("make_fixture", ROOT / "scripts/make_fixture.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MF = _fixture()


@pytest.fixture
def jd(tmp_path):
    """jimbo-dj's database with DISCOVER's caches in it (invented)."""
    return MF.build(tmp_path / "jimbodj-discover.sqlite", discover=True)


@pytest.fixture
def base(jd, tmp_path, monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    for j in schedule.JOBS:
        monkeypatch.delenv(schedule.JOBS[j][1], raising=False)
    return Settings(data_dir=tmp_path / "data", legacy_db=jd, port=4492, host="127.0.0.1", tz="UTC", discover_jobs=True)


@pytest.fixture
def plex(base):
    own.copy(base.legacy_db, base.data_dir, "plex", REASON)
    return base


@pytest.fixture
def owned(plex):
    own.copy(plex.legacy_db, plex.data_dir, "discover", REASON)
    return plex


def _lib(s, sql, args=()):
    con = sqlite3.connect(own.path(s.data_dir))
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def _jd(path, sql, args=()):
    """The fixture is jimbo-dj's stand-in: a test may write it as jimbo-dj would (traqfreq never does)."""
    con = sqlite3.connect(path)
    con.execute(sql, args)
    con.commit()
    con.close()


def _digest(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Resp:
    def __init__(self, status: int, body: dict):
        self.status_code, self._body = status, body

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


class FakeMB:
    """MusicBrainz's artist lookup, release-group browse and artist search (T47: and a release's track list), answered
    from invented data."""

    def __init__(self):
        self.calls: list[dict] = []

    def __call__(self, session, method, url, params=None, **kw):
        assert method == "GET" and url.startswith("https://musicbrainz.org/ws/2/"), url
        self.calls.append({"url": url, "params": dict(params or {}), "agent": session.headers.get("User-Agent")})
        path = url.removeprefix("https://musicbrainz.org/ws/2/")
        if path == "artist":  # the name search (find_artist)
            q = params["query"]
            if "Ada Vey" in q:
                return Resp(200, {"artists": [{"id": "00000000-0000-4000-8000-000000000303", "name": "Ada Vey",
                                               "sort-name": "Vey, Ada", "score": 100}]})
            return Resp(200, {"artists": []})
        if path.startswith("artist/"):
            mbid = path.split("/")[1]
            return Resp(200, {"name": "The Paper Lanterns" if mbid == LANTERNS else "Ada Vey", "type": "Group",
                              "relations": [], "life-span": {"begin": "2016"}})
        if path.startswith("release/"):  # T47: a release's track list (release_tracks)
            got = MF.MB_RELEASE_TRACKS.get(path.split("/")[1], "error")
            if got == "error":
                return Resp(500, {})
            return Resp(404, {}) if got is None else Resp(200, got)
        if path == "release-group":
            artist = params["artist"]
            groups = [{"id": f"rg-{artist[-3:]}-1", "title": "Night Ferry", "first-release-date": "2026-10-02",
                       "primary-type": "Album"},
                      {"id": f"rg-{artist[-3:]}-2", "title": "Spring Tide", "first-release-date": "2027-04-16",
                       "primary-type": "EP"}]
            return Resp(200, {"release-groups": groups, "release-group-count": len(groups)})
        raise AssertionError(f"unexpected {url}")


@pytest.fixture
def mb(monkeypatch):
    fake = FakeMB()
    monkeypatch.setattr(requests.Session, "request", lambda self, method, url, *a, **kw: fake(self, method, url, **kw))
    monkeypatch.setattr(musicbrainz, "INTERVAL", 0)
    monkeypatch.setenv("TRAQFREQ_MUSICBRAINZ", "1")
    return fake


def _plays(s, artist: str, n: int, at: float, every: float = 3600):
    """Invented counted plays in traqfreq's copy of the play log (cut-over 1's, so the jobs have artists to follow)."""
    con = sqlite3.connect(own.path(s.data_dir))
    first = con.execute("SELECT MAX(id) FROM listens").fetchone()[0]
    for i in range(n):
        mk = f"{''.join(ch for ch in artist.lower() if ch.isalnum()).removeprefix('the')}|song{i}"
        con.execute("INSERT INTO listens (id, source, started_at, ms_played, artist, title, album, counted, match_key) "
                    "VALUES (?, 'plex', ?, 200000, ?, ?, 'Some Album', 1, ?)", (first + 1 + i, at + i * every, artist,
                                                                               f"Song {i}", mk))
    # as an import does: a newer history_version, so the play caches keyed on it (history.cache_key) are rebuilt
    con.execute("UPDATE meta SET value = CAST(CAST(value AS REAL) + ? AS TEXT) WHERE key = 'history_version'", (n,))
    con.commit()
    con.close()


# --- vendored unchanged -----------------------------------------------------------------------------------------------

def test_vendored_files_say_where_they_came_from():
    for mod in (releases, journey, story):
        assert mod.VENDORED_FROM.startswith("jimbo-dj 1d8a7cb src/jimbodj/") and "whole file" in mod.VENDORED_FROM
    assert "artist pages" in musicbrainz.VENDORED_FROM and callable(musicbrainz.artist_page)
    assert callable(musicbrainz.find_artist) and musicbrainz.PAGE_VERSION == 2
    assert callable(vh.names) and callable(vh._cached) and vh.SOURCES["plex"] == "Plex"
    assert journey.SCHEMA.strip().startswith("CREATE TABLE IF NOT EXISTS journey_events")
    assert releases.MIN_PLAYS == 3 and releases.MAX_FOLLOWED == 2000
    assert story.MILESTONES[0] == 10  # pure: nothing to set up


# --- cut-over 8: the copy ----------------------------------------------------------------------------------------------

def test_copy_needs_plex_and_a_reason(base):
    with pytest.raises(own.CutoverError, match="plex cut-over owned first"):
        own.copy(base.legacy_db, base.data_dir, "discover", REASON)
    own.copy(base.legacy_db, base.data_dir, "plex", REASON)
    with pytest.raises(own.CutoverError, match="reason"):
        own.copy(base.legacy_db, base.data_dir, "discover", " ")
    assert own.record(base.data_dir, "discover")["state"] == "not_copied"


def test_copy_checks_every_table_and_the_meta(plex):
    before = _digest(plex.legacy_db)
    rec = own.copy(plex.legacy_db, plex.data_dir, "discover", REASON)
    assert rec["state"] == own.OWNED and rec["title"] == "DISCOVER's caches"
    t = rec["check"]["tables"]
    assert set(t) == {"mb_artist_pages", "journey_events", "setlist_cache", "stats"}
    assert {k: v["traqfreq"] for k, v in t.items()} == {
        "mb_artist_pages": 2, "journey_events": len(MF.JOURNEY), "setlist_cache": 1, "stats": len(MF.STATS) + 2 + len(MF.WRAPPED_STATS)}
    assert all(v["jimbodj"] == v["traqfreq"] and not v["only_jimbodj"] and not v["only_traqfreq"] for v in t.values())
    assert rec["check"]["meta"]["journey_state"]["traqfreq"] == MF.JOURNEY_STATE
    assert rec["check"]["after_copy"] == {"made": [], "copied": ["mb_artist_pages", "mb_artist_names", "journey_events"]}
    assert _digest(plex.legacy_db) == before  # jimbo-dj's file untouched
    con = own.reader(plex.legacy_db, plex.data_dir)  # the pages read the copy now
    try:
        assert con.execute("SELECT COUNT(*) FROM journey_events").fetchone()[0] == len(MF.JOURNEY)
        assert con.execute("SELECT value FROM meta WHERE key = 'journey_state'").fetchone()[0] == MF.JOURNEY_STATE
    finally:
        con.close()
    tables, keys = own.owned(plex.data_dir)
    assert {"mb_artist_pages", "journey_events", "setlist_cache", "stats"} <= set(tables) and "journey_state" in keys
    log = own.status(plex.data_dir)["log"][0]
    assert log["action"] == "copied" and log["name"] == "discover" and "rollback discover" in log["detail"]["undo"]
    with pytest.raises(own.CutoverError, match="already owned"):
        own.copy(plex.legacy_db, plex.data_dir, "discover", REASON)


def test_copy_makes_the_tables_jimbodj_never_made(legacy_db, tmp_path):
    s = Settings(data_dir=tmp_path / "data", legacy_db=legacy_db, port=4492, host="127.0.0.1")
    own.copy(s.legacy_db, s.data_dir, "plex", REASON)
    rec = own.copy(s.legacy_db, s.data_dir, "discover", REASON)
    assert set(rec["check"]["tables"]) == {"stats"}  # the plain fixture has jimbo-dj's stats rows only
    assert rec["check"]["after_copy"]["made"] == ["mb_artist_pages", "mb_artist_names", "journey_events"]
    have = {r[0] for r in _lib(s, "SELECT name FROM sqlite_master WHERE type IN ('table', 'index')")}
    assert {"mb_artist_pages", "mb_artist_names", "journey_events", "journey_start", "stats"} <= have
    assert "setlist_cache" not in have  # nothing writes it: copied only when there


def test_rollback_hands_it_back(owned):
    out = own.rollback(owned.data_dir, "discover", "Back to jimbo-dj")
    assert out["state"] == own.ROLLED_BACK
    have = {r[0] for r in _lib(owned, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert not have & {"mb_artist_pages", "journey_events", "setlist_cache", "stats"}
    assert any(t.startswith("journey_events__rolled_back_") for t in have)
    assert _lib(owned, "SELECT COUNT(*) FROM meta WHERE key = 'journey_state'")[0][0] == 0
    assert "mb_artist_names" in have  # cut-over 1's, not rolled back with DISCOVER's
    with pytest.raises(StepRefused, match="discover cut-over isn't owned"):
        discover.run(owned, "journey", REASON)


def test_switch_off_check_names_what_jimbodj_wrote_since(owned):
    rec = own.record(owned.data_dir, "discover")
    assert own.switch_off(owned.legacy_db, rec)["clean"]
    later = int(time.time()) + 60
    _jd(owned.legacy_db, "UPDATE journey_events SET updated_at = ?", (later,))  # jimbo-dj restarted: _warm rebuilt it
    _jd(owned.legacy_db, "UPDATE stats SET built_at = ? WHERE name = 'library.stats'", (later,))
    _jd(owned.legacy_db, "INSERT INTO mb_artist_pages VALUES ('x', ?, 'ok', '{}')", (later,))
    so = own.switch_off(owned.legacy_db, rec)
    by = {t["table"]: t for t in so["tables"]}
    assert not so["clean"] and so["missed"] == len(MF.JOURNEY) + 1 + 1
    assert by["journey_events"]["new"] == len(MF.JOURNEY) and by["stats"]["new"] == 1 and by["mb_artist_pages"]["new"] == 1
    assert by["mb_artist_pages"]["examples"][0]["mbid"] == "x" and by["setlist_cache"]["new"] == 0
    card = next(c for c in own.status(owned.data_dir, legacy_db=owned.legacy_db)["cutovers"] if c["name"] == "discover")
    assert card["switch_off"]["clean"] is False and card["optional"] == ["mb_artist_pages", "journey_events",
                                                                          "setlist_cache", "stats"]


# --- the three jobs ----------------------------------------------------------------------------------------------------

def test_jobs_are_refused_and_logged_before_the_copy(plex):
    for j in discover.JOBS:
        with pytest.raises(StepRefused, match="discover cut-over isn't owned"):
            discover.run(plex, j, REASON)
    rows = _lib(plex, "SELECT job, ok, reason, note, undo FROM runs WHERE job IN ('releases', 'journey', 'stats')")
    assert [r[:3] for r in rows] == [("releases", 0, REASON), ("journey", 0, REASON), ("stats", 0, REASON)]
    assert all(r[3].startswith("Refused: the discover cut-over") and r[4] == discover.NOTHING for r in rows)
    with pytest.raises(StepRefused, match="reason"):
        discover.run(plex, "journey", "")
    with pytest.raises(StepRefused, match="no DISCOVER job"):
        discover.run(plex, "stats_page", REASON)
    assert not any(scheduler.due(plex, j, time.time() + 30 * DAY, 0) for j in scheduler.DISCOVER)  # doesn't even try


def test_releases_with_musicbrainz_off_is_refused(owned):
    with pytest.raises(StepRefused, match="MusicBrainz is off"):
        discover.run(owned, "releases", REASON)
    assert own.runs(owned.data_dir, 1, job="releases")[0]["note"] == "Refused: MusicBrainz is off (TRAQFREQ_MUSICBRAINZ=0)"


def test_releases_checks_the_artists_you_play(owned, mb):
    before = _digest(owned.legacy_db)
    _plays(owned, "The Paper Lanterns", 5, MF.SYNC - 20 * DAY)  # Plex has its MusicBrainz ID (ARTIST_INFO)
    _plays(owned, "Ada Vey", 3, MF.SYNC - 10 * DAY)  # only in the history: matched by name
    con = sqlite3.connect(own.path(owned.data_dir))
    con.execute("UPDATE mb_artist_pages SET fetched_at = 0 WHERE mbid = ?", (LANTERNS,))  # the copy's page: due again
    con.commit()
    con.close()
    out = discover.run(owned, "releases", REASON)
    assert out["ok"] and out["counts"]["checked"] == 2 and out["counts"]["matched"] == 1 and out["counts"]["left"] == 0
    assert out["note"] == "2 discographies checked, 1 matched by name"
    assert out["counts"]["pages_before"] == 2 and out["counts"]["pages"] == 3
    assert out["counts"]["names_before"] == 1 and out["counts"]["names"] == 2
    assert all(c["agent"].startswith("traqfreq/") for c in mb.calls)
    assert {c["url"].split("/ws/2/")[1].split("/")[0] for c in mb.calls} == {"artist", "release-group"}
    run = own.runs(owned.data_dir, 1, job="releases")[0]
    assert run["ok"] and run["reason"] == REASON and run["undo"] == discover.UNDO["releases"]
    assert _digest(owned.legacy_db) == before  # traqfreq wrote only its copy
    assert _lib(owned, "SELECT mbid FROM mb_artist_names WHERE name = 'adavey'")[0][0].endswith("303")
    con = own.reader(owned.legacy_db, owned.data_dir)
    try:
        new = releases.new_releases(con, today=dt.date(2026, 11, 5))
    finally:
        con.close()
    assert [(r["artist"], r["title"]) for r in new["out_now"]] == [("The Paper Lanterns", "Night Ferry"),
                                                                    ("Ada Vey", "Night Ferry")]
    assert [r["title"] for r in new["coming_up"]] == ["Spring Tide", "Spring Tide"]


def test_journey_rebuilds_into_the_copy(owned):
    before = _digest(owned.legacy_db)
    _plays(owned, "Ada Vey", 400, MF.SYNC - 200 * DAY, every=DAY / 2)  # a steady background: two a day
    _plays(owned, "The Paper Lanterns", 60, MF.SYNC - 30 * DAY, every=DAY / 3)  # then three weeks of one band
    out = discover.run(owned, "journey", REASON)
    assert out["ok"] and out["counts"]["rebuilt"] is True and out["counts"]["tz"] == "UTC"
    assert out["note"].endswith("s)") and "phases" in out["note"]
    events = _lib(owned, "SELECT event, kind, key FROM journey_events")
    assert ("phase", "artist", "paperlanterns") in events and len(events) == out["counts"]["events"]
    state = json.loads(_lib(owned, "SELECT value FROM meta WHERE key = 'journey_state'")[0][0])
    assert state["events"] == out["counts"]["events"] and state["stamp"][-1] == dt.date.today().isoformat()
    assert _digest(owned.legacy_db) == before
    con = own.reader(owned.legacy_db, owned.data_dir)
    try:
        page = journey.load(con)
    finally:
        con.close()
    assert len(page["events"]) == out["counts"]["events"]


def test_stats_builds_traqfreqs_summaries_and_keeps_jimbodjs_rows(owned):
    copied = _lib(owned, "SELECT name, params, value, built_at FROM stats ORDER BY name, params")
    out = discover.run(owned, "stats", REASON)
    assert out["ok"] and out["counts"]["built"] == list(discover.SUMMARIES) and out["note"] == "3 rebuilt"
    again = discover.run(owned, "stats", REASON)
    assert again["counts"]["current"] == list(discover.SUMMARIES) and again["note"] == "all current"
    con = store.connect(owned.data_dir)
    try:
        names = {r[0] for r in con.execute("SELECT name FROM stats")}
    finally:
        con.close()
    assert set(discover.SUMMARIES) <= names
    assert _lib(owned, "SELECT name, params, value, built_at FROM stats ORDER BY name, params") == copied  # as copied


def test_one_discover_job_at_a_time(owned):
    assert discover._lock.acquire(blocking=False)
    try:
        with pytest.raises(StepRefused, match="already running"):
            discover.run(owned, "stats", REASON)
    finally:
        discover._lock.release()


# --- on the scheduler --------------------------------------------------------------------------------------------------

def test_the_scheduler_runs_them_at_jimbodjs_times(owned):
    assert [scheduler.when(owned, j) for j in scheduler.DISCOVER] == ["Every day at 03:30", "Every day at 04:30",
                                                                      "Every hour at :05"]
    assert scheduler.scheduled_reason(owned, "stats") == "Scheduled: Rebuild the stats (Every hour at :05)"
    copied = own.record(owned.data_dir, "discover")["copied_at"]
    nxt = schedule.next_after("stats", copied)
    assert scheduler.due(owned, "stats", nxt + 1, copied)
    assert not scheduler.due(replace(owned, discover_jobs=False), "stats", nxt + 1, copied)
    st = scheduler.job_state(owned, "journey")
    assert st["owned"] and st["cutover"] == "discover" and st["env"] == "TRAQFREQ_DISCOVER_JOBS" and st["next"]
    out = scheduler.run_now(owned, "stats", REASON, wait=True)
    assert out["result"]["ok"] and out["result"]["note"] == "3 rebuilt"
    switched = scheduler.set_enabled(owned, "releases", False, "No MusicBrainz this week")
    assert switched["note"] == "Check for new releases: switched off."


def test_settings_env():
    assert Settings.from_env({}).discover_jobs is True
    assert Settings.from_env({"TRAQFREQ_DISCOVER_JOBS": "off"}).discover_jobs is False


# --- the DISCOVER module switch ------------------------------------------------------------------------------------------

def test_discover_switch_is_off_by_default_and_logged(base):
    assert "D" not in modules.on(base)
    assert not own.path(base.data_dir).exists()  # reading creates nothing
    with pytest.raises(modules.Refused, match="reason"):
        modules.switch(base, "D", True, " ")
    with pytest.raises(modules.Refused, match="always on"):
        modules.switch(base, "L", False, REASON)
    with pytest.raises(modules.Refused, match="TRAQFREQ_MODULES decides"):
        modules.switch(base, "H", True, REASON)
    out = modules.switch(base, "DISCOVER", True, "Trying DISCOVER")
    assert out["module"] == "D" and out["on"] and out["was"] is False and out["note"] == "DISCOVER: switched on."
    assert "D" in modules.on(base)
    run = own.runs(base.data_dir, 1, job=modules.JOB)[0]
    assert run["reason"] == "Trying DISCOVER" and "Switch it off again" in run["undo"]
    env_on = replace(base, modules=base.modules | {"D"})
    modules.switch(env_on, "D", False, "Not yet")
    assert "D" not in modules.on(env_on)  # the switch, once set, decides


def test_modules_api(base):
    c = TestClient(create_app(base))
    d = next(m for m in c.get("/api/modules").json()["modules"] if m["id"] == "D")
    assert d == {"id": "D", "on": False, "core": False, "switchable": True, "env": False, "set_at": None,
                 "set_reason": None}
    assert c.post("/api/modules/D", json={"reason": REASON}).status_code == 400  # on missing
    assert c.post("/api/modules/D", json={"on": True}).status_code == 400  # no reason
    assert c.post("/api/modules/M", json={"on": True, "reason": REASON}).status_code == 400
    r = c.post("/api/modules/D", json={"on": True, "reason": REASON})
    assert r.status_code == 200 and r.json()["on"] is True
    d = next(m for m in c.get("/api/modules").json()["modules"] if m["id"] == "D")
    assert d["on"] and d["set_reason"] == REASON
