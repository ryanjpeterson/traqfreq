"""T46, P7 DISCOVER: the DISCOVER page (docs/specs/p7-new-modules.md, "Built in T46"): new releases, the journey and a
story per artist, album, song and style, every number a page of its own (PX). Read-only.

Only against the fixture from scripts/make_fixture.py (invented rows; ``build(discover=True)`` adds DISCOVER's caches and
three more plays of The Paper Lanterns). "Today" is pinned (``time.time``) to 2026-11-08 in the listening time zone.
"""
from __future__ import annotations

import hashlib
import importlib.util
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from conftest import ROOT
from traqfreq import own
from traqfreq.app import create_app
from traqfreq.settings import Settings

NOW = 1794200400.0  # 2026-11-08 in America/Denver (scripts/numbers_answers.py's)
ON = frozenset({"L", "H", "T", "D", "S"})


def _fixture():
    spec = importlib.util.spec_from_file_location("make_fixture", ROOT / "scripts/make_fixture.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MF = _fixture()


def _digest(p) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture
def jd(tmp_path):
    return MF.build(tmp_path / "jimbodj-discover.sqlite", discover=True)


def _client(jd, tmp_path, modules=ON) -> TestClient:
    s = Settings(data_dir=tmp_path / "data", legacy_db=jd, port=4492, host="127.0.0.1", tz="America/Denver",
                 modules=modules)
    return TestClient(create_app(s))


@pytest.fixture
def c(jd, tmp_path):
    with mock.patch("time.time", lambda: NOW):
        yield _client(jd, tmp_path)


def _num(c, metric: str, params: str = "") -> dict:
    r = c.get(f"/api/numbers/{metric}{params}")
    assert r.status_code == 200, r.text
    return r.json()


# --- shown only while DISCOVER is on ------------------------------------------------------------------------------

def test_discover_answers_only_while_switched_on(jd, tmp_path):
    off = _client(jd, tmp_path, modules=frozenset())
    for url in ("/api/discover", "/api/discover/story?artist_key=302", "/api/discover/rows/releases"):
        r = off.get(url)
        assert r.status_code == 404 and "switched off" in r.json()["detail"]
    on = _client(jd, tmp_path)
    assert on.get("/api/discover").status_code == 200


def test_reading_writes_nothing(c, jd, tmp_path):
    before = _digest(jd)
    for url in ("/api/discover", "/api/discover/story?artist_key=302", "/api/discover/story?style=Dark+Ambient",
                "/api/discover/rows/events", "/api/numbers/discover.followed?due=true"):
        assert c.get(url).status_code == 200, url
    assert _digest(jd) == before
    assert not own.path(tmp_path / "data").exists()  # no library.sqlite made by reading


def test_before_the_caches_each_part_says_so(tmp_path):
    db = MF.build(tmp_path / "jimbodj.sqlite")  # no DISCOVER caches
    c = _client(db, tmp_path)
    d = c.get("/api/discover").json()
    assert d["ready"] == {"releases": False, "journey": False} and d["releases"] is None and d["journey"] is None
    s = c.get("/api/discover/story?artist_key=301").json()  # a story needs only the plays
    assert s["plays"] == 2 and s["phases"] == []
    for mid in ("discover.releases", "discover.followed", "discover.events"):  # counted as none yet, adding up
        a = c.get(f"/api/numbers/{mid}").json()
        assert a["value"] == 0 and a["adds_up"] and a["rows"]["total"] == 0


# --- new releases --------------------------------------------------------------------------------------------------

def test_new_releases_out_now_coming_soon_and_owned(c):
    r = c.get("/api/discover").json()["releases"]
    assert [(x["title"], x["artist"]) for x in r["out_now"]] == [("Night Ferry", "The Paper Lanterns")]
    assert [x["title"] for x in r["coming_up"]] == ["Spring Tide"]
    assert [(x["title"], x["album_key"]) for x in r["owned"]] == [("Low Tide Radio (Deluxe Edition)", 202)]
    assert r["today"] == "2026-11-08" and r["out_now_days"] == 120 and r["ahead_days"] == 365
    assert all(x["story"] == {"artist_key": 302} and x["artist_norm"] == "paperlanterns" for x in r["out_now"])
    assert r["status"] | {"enabled": None} == {"followed": 1, "matched": 1, "checked": 1, "due": 0, "min_plays": 3,
                                              "enabled": None}
    assert "Year Only" not in {x["title"] for k in ("out_now", "coming_up", "owned") for x in r[k]}  # dated by year


def test_a_releases_plays_are_its_artists_plays(c):
    x = c.get("/api/discover").json()["releases"]["out_now"][0]
    n = _num(c, "discover.plays", "?artist=paperlanterns")
    assert n["value"] == x["artist_plays"] == 5 and n["adds_up"] and n["rows"]["kind"] == "listen"


def test_release_and_followed_numbers_add_up(c):
    r = c.get("/api/discover").json()["releases"]
    for k in ("out_now", "coming_up", "owned"):
        n = _num(c, "discover.releases", f"?list={k}")
        assert n["value"] == len(r[k]) and n["adds_up"] and n["rows"]["href"] == f"/discover/rows/releases?list={k}"
    for k in ("matched", "checked", "due"):
        n = _num(c, "discover.followed", f"?{k}=true")
        assert n["value"] == r["status"][k] and n["value_from"] == "page" and n["adds_up"]
    assert _num(c, "discover.followed")["value"] == r["status"]["followed"]


# --- the journey ---------------------------------------------------------------------------------------------------

def test_the_journey_and_whose_story_each_event_opens(c):
    j = c.get("/api/discover").json()["journey"]
    assert j["counts"] == {"phases": 5, "eras": 1, "firsts": 1, "now": 1}
    story = {e["kind"]: e["story"] for e in j["events"]}
    assert story["album"] == {"album_key": 202}
    assert story["track"] == {"artist": "nobodyknown"}  # a song only in the history: its artist's story
    assert story["style"] == {"style": "Dark Ambient"} and story["family"] is None
    assert {e["story"]["artist_key"] for e in j["events"] if e["kind"] == "artist"} == {301, 302}
    assert [e["start"] for e in j["events"]] == sorted((e["start"] for e in j["events"]), reverse=True)
    for p, n in (("?event=phase", 5), ("?scale=era", 1), ("?event=first", 1), ("?ongoing=true", 1),
                 ("?event=phase&kind=family&key=Rock", 1)):
        got = _num(c, "discover.events", p)
        assert got["value"] == n and got["adds_up"], p


# --- a story -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("subject", ["artist_key=302", "artist_key=301", "artist=nobodyknown", "album_key=202",
                                     "track=104", "style=Dark+Ambient"])
def test_every_moment_opens_its_own_plays(c, subject):
    s = c.get(f"/api/discover/story?{subject}").json()
    assert s["plays"] == _num(c, "discover.plays", f"?{subject}")["value"] > 0
    assert s["moments"], subject
    for m in s["moments"]:
        q = "&".join(f"{k}={v}" for k, v in m["plays"].items()).replace(" ", "+")
        n = _num(c, "discover.plays", f"?{q}")
        assert n["value"] == m["value"] and n["adds_up"], (subject, m["id"])


def test_a_storys_plays_are_its_library_pages(c):
    s = c.get("/api/discover/story?artist_key=302").json()
    assert s["plays"] == _num(c, "library.listens", "?artist=302")["value"]
    assert s["subject"] == {"param": "artist_key", "value": 302, "kind": "artist", "name": "The Paper Lanterns",
                            "sub": None, "page": {"artist": 302}}
    streak = next(m for m in s["moments"] if m["type"] == "streak")
    assert streak["title"] == "3 days in a row" and streak["value"] == 3 and set(streak["plays"]) == {"artist_key", "start", "end"}
    assert {e["kind"] for e in s["phases"]} == {"artist", "album"}  # the artist's and its album's (journey.for_item)
    album = c.get("/api/discover/story?album_key=202").json()
    assert album["plays"] == _num(c, "library.listens", "?album=202")["value"]
    song = c.get("/api/discover/story?track=104").json()
    assert song["plays"] == _num(c, "library.listens", "?track=104&song=true")["value"]


def test_story_and_plays_refuse_what_isnt_there(c):
    assert c.get("/api/discover/story?album_key=9999").status_code == 404
    assert c.get("/api/discover/story?artist=nobodyatall").status_code == 404
    assert c.get("/api/discover/story?style=Not+A+Style").status_code == 404
    assert c.get("/api/discover/story").status_code == 400
    assert c.get("/api/discover/story?artist_key=302&album_key=202").status_code == 400
    assert c.get("/api/numbers/discover.plays").status_code == 400
    assert c.get("/api/numbers/discover.plays?artist=paperlanterns&period=20").status_code == 400
    assert c.get("/api/numbers/discover.releases?list=soon").status_code == 400
    assert c.get("/api/numbers/discover.events?kind=planet").status_code == 400


# --- the rows behind a number ---------------------------------------------------------------------------------------

def test_rows_pages_list_every_row_a_page_at_a_time(c):
    r = c.get("/api/discover/rows/plays?artist=paperlanterns&limit=2").json()
    assert r["total"] == 5 and len(r["items"]) == 2 and r["number"] == "/discover/n/plays?artist=paperlanterns"
    assert r["items"][0]["started_at"] >= r["items"][1]["started_at"] and r["timezone"] == "America/Denver"
    r2 = c.get("/api/discover/rows/plays?artist=paperlanterns&limit=2&offset=4").json()
    assert len(r2["items"]) == 1
    ev = c.get("/api/discover/rows/events").json()
    assert ev["total"] == 6 and len(ev["lines"]) == 6 and ev["lines"][0]["fact"] in ("phase", "era", "first")
    rel = c.get("/api/discover/rows/releases?list=owned").json()
    assert rel["lines"] == [{"title": "Low Tide Radio (Deluxe Edition)", "sub": "The Paper Lanterns · 2026-09-18 · Album",
                             "link": "album", "key": 202, "fact": "owned"}]
    assert c.get("/api/discover/rows/nothing").status_code == 404
