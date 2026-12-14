"""T47, P7 DISCOVER: played not owned, missing tracks and the wishlist (docs/specs/p7-new-modules.md, "Built in T47").

Only against the fixture from scripts/make_fixture.py (invented rows; ``build(discover=True)`` adds DISCOVER's caches,
plays of an artist and an album the library hasn't got, and an album whose release MusicBrainz doesn't know).
MusicBrainz is test_discover's stand-in (``FakeMB``): the autouse guard in conftest refuses every other request.
"""
from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import replace
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from test_discover import MF, REASON, FakeMB, _lib, mb, owned, plex, base, jd  # noqa: F401 - fixtures
from traqfreq import discover, legacy, own, release_tracks, scheduler, wishlist
from traqfreq.app import create_app
from traqfreq.playlog import StepRefused
from traqfreq.settings import Settings
from traqfreq.vendor import missing as vmissing
from traqfreq.vendor import musicbrainz

NOW = 1794200400.0  # 2026-11-08 in America/Denver (scripts/numbers_answers.py's)
ON = frozenset({"L", "H", "T", "D", "S"})
LOW_TIDE = "00000000-0000-4000-8000-000000000202"


def _digest(p) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _settings(jd, tmp_path, modules=ON) -> Settings:
    return Settings(data_dir=tmp_path / "data", legacy_db=jd, port=4492, host="127.0.0.1", tz="America/Denver",
                    modules=modules)


@pytest.fixture
def s(jd, tmp_path):
    return _settings(jd, tmp_path)


@pytest.fixture
def c(s):
    with mock.patch("time.time", lambda: NOW):
        yield TestClient(create_app(s))


def _num(c, metric: str, params: str = "") -> dict:
    r = c.get(f"/api/numbers/{metric}{params}")
    assert r.status_code == 200, r.text
    return r.json()


# --- played not owned -------------------------------------------------------------------------------------------------

def test_vendored_missing_is_jimbodjs():
    assert vmissing.VENDORED_FROM == "jimbo-dj 1d8a7cb src/jimbodj/pages.py (missing)"


def test_played_not_owned_is_jimbodjs_list_item_for_item(c, jd):
    conn = legacy.connect(jd)
    try:
        theirs = vmissing.missing(conn)
    finally:
        conn.close()
    u = c.get("/api/discover/unowned").json()
    assert u["totals"] == theirs["totals"] == {"artists": 2, "albums": 2, "tracks": 4, "plays": 4}
    assert [{"name": a["name"], "plays": a["plays"], "first": a["first"], "last": a["last"]} for a in u["artists"]] \
        == theirs["artists"]
    assert [{"artist": a["artist"], "album": a["name"], "plays": a["plays"], "artist_in_library": a["artist_in_library"]}
            for a in u["albums"]] == theirs["albums"]
    assert [{"artist": t["artist"], "title": t["name"], "plays": t["plays"], "artist_in_library": t["artist_in_library"]}
            for t in u["tracks"]] == theirs["tracks"]
    assert [a["name"] for a in u["artists"]] == ["Marram Grass", "Nobody Known"]
    assert u["albums"][1] | {"plays": None} == {
        "kind": "album", "key": "adavey|liveatthehall", "name": "Live at the Hall", "artist": "Ada Vey", "plays": None,
        "artist_in_library": True, "params": {"album": "adavey|liveatthehall"}, "wish": "album:adavey|liveatthehall"}


def test_each_unowned_items_plays_open_its_listens(c):
    u = c.get("/api/discover/unowned").json()
    for part in ("artists", "albums", "tracks"):
        for item in u[part]:
            qs = "&".join(f"{k}={v}" for k, v in item["params"].items())
            n = _num(c, "discover.unowned_plays", f"?{qs}")
            assert n["value"] == item["plays"] and n["adds_up"] and n["rows"]["kind"] == "listen", (part, item)
    every = _num(c, "discover.unowned_plays")
    assert every["value"] == u["totals"]["plays"] == 4
    for kind, total in (("artist", 2), ("album", 2), ("track", 4)):
        assert _num(c, "discover.unowned", f"?kind={kind}")["value"] == total
    assert c.get("/api/numbers/discover.unowned").status_code == 400  # needs a kind
    assert c.get("/api/numbers/discover.unowned_plays?artist=a&song=b").status_code == 400


# --- missing tracks ---------------------------------------------------------------------------------------------------

def test_every_album_says_where_it_stands_before_the_job(c):
    t = c.get("/api/discover/tracks").json()
    assert {a["album"]: a["state"] for a in t["albums"]} == {
        "Low Tide Radio": "not_checked", "Ringbahn": "no_match", "Quiet Engines": "not_checked"}
    assert t["counts"]["missing"] == 0 and t["job"]["id"] == "release_tracks" and not t["job"]["owned"]
    assert _num(c, "discover.gaps")["value"] == 0


def test_missing_tracks_against_the_release(c, s):
    MF.load_release_tracks(s.data_dir)
    t = c.get("/api/discover/tracks").json()
    states = {a["album"]: (a["state"], a["missing"], a["tracks_release"]) for a in t["albums"]}
    assert states == {"Low Tide Radio": ("gaps", 2, 4), "Ringbahn": ("no_match", 0, None),
                      "Quiet Engines": ("not_found", 0, None)}
    low = t["albums"][0]
    assert [(x["title"], x["owned_by"], x["how"]) for x in low["tracks"]] == [
        ("Harbour Lights", 103, "title"), ("Static Gulls (Remastered 2024)", 104, "title"),
        ("Paper Boats", None, None), ("Lighthouse (Reprise)", None, None)]
    assert [g["wish"] for g in low["gaps"]] == ["track:paperlanterns|paperboats", "track:paperlanterns|lighthouse"]
    assert t["counts"] == {"albums": 3, "gaps": 1, "complete": 0, "no_match": 1, "not_found": 1, "not_checked": 0,
                           "missing": 2}
    for state, n in (("gaps", 1), ("no_match", 1), ("not_found", 1), ("complete", 0)):
        a = _num(c, "discover.albums", f"?state={state}")
        assert a["value"] == n and a["adds_up"]
    g = _num(c, "discover.gaps", "?album_key=202")
    assert g["value"] == 2 and g["name"] == "Low Tide Radio" and g["rows"]["href"] == "/discover/rows/gaps?album_key=202"
    assert c.get("/api/discover/rows/gaps?album_key=202").json()["total"] == 2


def test_a_track_matches_by_disc_and_number_when_its_title_doesnt():
    release = [{"disc": 1, "position": 1, "title": "One"}, {"disc": 1, "position": 2, "title": "Two"}]
    owned_ = [{"rating_key": 9, "title": "Track 02", "disc": None, "track_no": 2},
              {"rating_key": 8, "title": "One", "disc": 1, "track_no": 7}]
    tracks, gaps = release_tracks._compare(release, owned_)
    assert [(t["owned_by"], t["how"]) for t in tracks] == [(8, "title"), (9, "position")] and gaps == []


def test_the_job_is_refused_before_the_copy_and_with_musicbrainz_off(plex, monkeypatch):
    with pytest.raises(StepRefused, match="discover cut-over isn't owned"):
        discover.run(plex, "release_tracks", REASON)
    own.copy(plex.legacy_db, plex.data_dir, "discover", REASON)
    monkeypatch.setenv("TRAQFREQ_MUSICBRAINZ", "0")
    with pytest.raises(StepRefused, match="MusicBrainz is off"):
        discover.run(plex, "release_tracks", REASON)
    assert [r["note"] for r in own.runs(plex.data_dir, 2, job="release_tracks")] == [
        "Refused: MusicBrainz is off (TRAQFREQ_MUSICBRAINZ=0)",
        "Refused: the discover cut-over isn't owned by traqfreq (not copied), so jimbo-dj still writes DISCOVER's "
        "caches. Run traqfreq-cutover copy discover once jimbo-dj's scheduler is off (JIMBODJ_SCHEDULER=off, cut-over 6)."]


def test_the_job_reads_each_release_once_throttled_and_logged(owned, mb, monkeypatch):
    waits = []
    monkeypatch.setattr(musicbrainz, "throttle", lambda: waits.append(1))
    before = _digest(owned.legacy_db)
    out = discover.run(owned, "release_tracks", REASON)
    assert out["counts"] | {"releases": None} == {"looked_up": 2, "ok": 1, "missing": 1, "errors": 0, "left": 0,
                                                  "releases_before": 0, "releases": None}
    assert out["note"] == "1 track lists read, 1 not in MusicBrainz"
    calls = [x["url"].rsplit("/", 1)[1] for x in mb.calls]
    assert sorted(calls) == sorted([LOW_TIDE, MF.QUIET_ENGINES_MBID]) and len(waits) == 2  # through the throttle
    assert all(x["params"] == {"inc": "recordings", "fmt": "json"} and x["agent"].startswith("traqfreq/") for x in mb.calls)
    assert _lib(owned, "SELECT mbid, status FROM mb_release_tracks ORDER BY mbid") == [
        (LOW_TIDE, "ok"), (MF.QUIET_ENGINES_MBID, "missing")]
    assert _digest(owned.legacy_db) == before  # jimbo-dj's file untouched
    run = own.runs(owned.data_dir, 1, job="release_tracks")[0]
    assert run["ok"] and run["reason"] == REASON and run["undo"].startswith("Nothing to undo")
    again = discover.run(owned, "release_tracks", REASON)  # nothing due: each is read again after 120 days
    assert again["note"] == "every album's track list is current" and len(mb.calls) == 2


def test_a_failed_read_keeps_what_was_cached(owned, mb, monkeypatch):
    discover.run(owned, "release_tracks", REASON)
    con = sqlite3.connect(own.path(owned.data_dir))
    con.execute("UPDATE mb_release_tracks SET fetched_at = 0")  # due again
    con.commit()
    con.close()
    monkeypatch.setitem(MF.MB_RELEASE_TRACKS, LOW_TIDE, "error")
    out = discover.run(owned, "release_tracks", REASON)
    assert out["counts"]["errors"] == 1
    assert _lib(owned, "SELECT status FROM mb_release_tracks WHERE mbid = ?", (LOW_TIDE,)) == [("ok",)]


def test_the_scheduler_runs_it_once_owned(owned, monkeypatch):
    on = replace(owned, release_tracks="05:30")
    assert "release_tracks" in scheduler.ORDER and scheduler.label("release_tracks") == "Read albums' track lists"
    assert scheduler.when(on, "release_tracks") == "Every day at 05:30"
    assert scheduler.when_env("release_tracks") == "TRAQFREQ_RELEASE_TRACKS"
    assert not scheduler.due(owned, "release_tracks", NOW + 86400 * 3, 0)  # off in code (no time set)
    copied = own.record(on.data_dir, "discover")["copied_at"]
    assert scheduler.due(on, "release_tracks", copied + 2 * 86400, 0)
    assert Settings.from_env({}).release_tracks == "05:30"
    assert Settings.from_env({"TRAQFREQ_RELEASE_TRACKS": "off"}).release_tracks is None


# --- the wishlist -----------------------------------------------------------------------------------------------------

def test_reading_the_parts_writes_nothing(c, jd, s):
    before = _digest(jd)
    for url in ("/api/discover", "/api/discover/unowned", "/api/discover/tracks", "/api/discover/wishlist",
                "/api/numbers/discover.wishlist", "/api/numbers/discover.gaps", "/api/discover/rows/wishlist_changes"):
        assert c.get(url).status_code == 200, url
    assert _digest(jd) == before and not own.path(s.data_dir).exists()


def test_the_parts_answer_only_while_discover_is_on(jd, tmp_path):
    off = TestClient(create_app(_settings(jd, tmp_path, frozenset())))
    for url in ("/api/discover/unowned", "/api/discover/tracks", "/api/discover/wishlist"):
        assert off.get(url).status_code == 404
    r = off.post("/api/discover/wishlist", json={"kind": "artist", "artist": "Marram Grass", "origin": "unowned",
                                                 "reason": REASON})
    assert r.status_code == 404 and not own.path(tmp_path / "data").exists()


def test_add_remove_and_undo_each_logged_with_its_reason(c, s, jd):
    before = _digest(jd)
    add = c.post("/api/discover/wishlist", json={"kind": "album", "artist": "Marram Grass", "title": "Shore Lines",
                                                 "origin": "unowned", "reason": "Two plays, worth owning"})
    assert add.status_code == 200 and add.json()["note"] == "Added Shore Lines by Marram Grass to the wishlist."
    assert c.get("/api/discover/unowned").json()["wished"] == ["album:marramgrass|shorelines"]
    # the same album from another list is the same item
    again = c.post("/api/discover/wishlist", json={"kind": "album", "artist": "marram grass", "title": "Shore Lines (Deluxe)",
                                                   "origin": "releases", "reason": "again"})
    assert again.status_code == 409 and "on the wishlist already" in again.json()["detail"]
    gone = c.post("/api/discover/wishlist/remove", json={"key": "album:marramgrass|shorelines", "reason": "Bought it"})
    assert gone.status_code == 200 and c.get("/api/discover/wishlist").json()["total"] == 0
    # undo the add: refused, the remove came after it; undo the remove: it's back as it was
    assert c.post("/api/discover/wishlist/undo/1", json={"reason": "oops"}).status_code == 409
    back = c.post("/api/discover/wishlist/undo/2", json={"reason": "Not bought after all"}).json()
    assert back["note"] == "Undid #2: Shore Lines by Marram Grass is back on the wishlist."
    w = c.get("/api/discover/wishlist").json()
    assert [(i["key"], i["reason"], i["origin"]) for i in w["items"]] == [
        ("album:marramgrass|shorelines", "Two plays, worth owning", "unowned")]
    assert [(x["id"], x["action"], x["reason"], x["undoes"], x["undone_by"]) for x in w["changes"]] == [
        (3, "undo", "Not bought after all", 2, None), (2, "remove", "Bought it", None, 3),
        (1, "add", "Two plays, worth owning", None, None)]
    assert c.post("/api/discover/wishlist/undo/2", json={"reason": "twice"}).status_code == 409  # undone already
    # every change is a run in SETUP's log with its reason and how to undo it
    runs = own.runs(s.data_dir, 10, job="wishlist")
    assert [(r["reason"], r["counts"]["change"]) for r in runs] == [
        ("Not bought after all", 3), ("Bought it", 2), ("Two plays, worth owning", 1)]
    assert runs[0]["undo"].startswith("Undo it: DISCOVER → Wishlist → Changes, change #3")
    # undo the undo, then the add: never on the list
    assert c.post("/api/discover/wishlist/undo/3", json={"reason": "r"}).status_code == 200
    assert c.post("/api/discover/wishlist/undo/1", json={"reason": "r"}).status_code == 409  # the remove is back first
    assert _digest(jd) == before


def test_undoing_an_add_takes_it_off_and_leaves_no_row(c, s):
    c.post("/api/discover/wishlist", json={"kind": "track", "artist": "The Paper Lanterns", "title": "Paper Boats",
                                           "album": "Low Tide Radio", "origin": "gaps", "reason": "missing"})
    r = c.post("/api/discover/wishlist/undo/1", json={"reason": "wrong one"}).json()
    assert r["note"] == "Undid #1: Paper Boats by The Paper Lanterns is off the wishlist (never on it before)."
    assert wishlist.current(s, "track:paperlanterns|paperboats") is None


def test_wishlist_refuses_bad_items_and_no_reason(c):
    ok = {"kind": "release", "artist": "X", "title": "Y", "origin": "releases", "reason": REASON}
    assert c.post("/api/discover/wishlist", json=ok).status_code == 400
    assert c.post("/api/discover/wishlist", json={**ok, "kind": "album", "title": ""}).status_code == 400
    assert c.post("/api/discover/wishlist", json={**ok, "kind": "album", "origin": "web"}).status_code == 400
    assert c.post("/api/discover/wishlist", json={**ok, "kind": "album", "reason": " "}).status_code == 409
    assert c.post("/api/discover/wishlist/remove", json={"key": "artist:nobody", "reason": REASON}).status_code == 409
    assert c.post("/api/discover/wishlist/undo/9", json={"reason": REASON}).status_code == 400


def test_wishlist_numbers_add_up(c):
    for item in ({"kind": "artist", "artist": "Marram Grass", "origin": "unowned"},
                 {"kind": "album", "artist": "The Paper Lanterns", "title": "Night Ferry", "origin": "releases",
                  "mbid": "00000000-0000-4000-9000-000000000402"},
                 {"kind": "track", "artist": "The Paper Lanterns", "title": "Paper Boats", "origin": "gaps"}):
        assert c.post("/api/discover/wishlist", json={**item, "reason": REASON}).status_code == 200
    c.post("/api/discover/wishlist/remove", json={"key": "artist:marramgrass", "reason": REASON})
    w = _num(c, "discover.wishlist")
    assert w["value"] == 2 and w["adds_up"] and {f["key"] for f in w["facets"]["origin"]} == {"releases", "gaps"}
    assert _num(c, "discover.wishlist", "?kind=album")["value"] == 1
    ch = _num(c, "discover.wishlist_changes")
    assert ch["value"] == 4 and _num(c, "discover.wishlist_changes", "?action=remove")["value"] == 1
    assert c.get("/api/discover").json()["parts"]["wishlist"] == 2
    rows = c.get("/api/discover/rows/wishlist").json()
    assert rows["total"] == 2 and rows["lines"][0]["fact"] in ("album", "track")
