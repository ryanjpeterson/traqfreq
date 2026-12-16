"""T48, P7 DISCOVER: neighbours, the album of the day, the dig, and DISCOVER's gate (docs/specs/p7-new-modules.md,
"Built in T48").

Only against the fixture from scripts/make_fixture.py (invented rows): ``build(discover=True)`` has DISCOVER's caches,
an artist page with a member and a band, jimbo-dj's ``mb_related`` for The Paper Lanterns and the vectors of 101-103;
``add_day_album`` adds Tidal Atlas (an owned album never played, analysed whole) and a library dig. No request is made
(conftest's guard refuses every one).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import json
import sqlite3
import sys
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from test_discover import MF, REASON, base, jd, owned, plex  # noqa: F401 - fixtures
from traqfreq import d_gate, legacy, library, neighbours, own, wishlist
from traqfreq.app import create_app
from traqfreq.settings import Settings
from traqfreq.vendor import discover as vd
from traqfreq.vendor import history as vh
from traqfreq.vendor import jimbodj_vectors, similar

NOW = 1794200400.0  # 2026-11-08 in America/Denver (scripts/numbers_answers.py's)
ON = frozenset({"L", "H", "T", "D", "S"})
TZ = "America/Denver"


def _digest(p) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture
def day_db(tmp_path):
    return MF.add_day_album(MF.build(tmp_path / "jimbodj-day.sqlite", discover=True))


@pytest.fixture
def s(day_db, tmp_path):
    return Settings(data_dir=tmp_path / "data", legacy_db=day_db, port=4492, host="127.0.0.1", tz=TZ, modules=ON)


@pytest.fixture
def c(s):
    with mock.patch("time.time", lambda: NOW):
        yield TestClient(create_app(s))


def _num(c, metric: str, params: str = "") -> dict:
    r = c.get(f"/api/numbers/{metric}{params}")
    assert r.status_code == 200, r.text
    return r.json()


# --- vendored -------------------------------------------------------------------------------------------------------

def test_vendored_say_where_they_came_from():
    assert vd.VENDORED_FROM.startswith("jimbo-dj 1d8a7cb src/jimbodj/discover.py (the whole file")
    assert "album_of_the_day" in vd.VENDORED_FROM and callable(vd.album_of_the_day)
    assert "more_like" in similar.VENDORED_FROM and similar.CANDIDATES == 800
    assert jimbodj_vectors.VENDORED_FROM == "jimbo-dj 1d8a7cb src/jimbodj/vectors.py (Index)"


# --- neighbours by sound ----------------------------------------------------------------------------------------------

def test_sound_neighbours_are_radios_tracks_grouped(c, day_db):
    before = _digest(day_db)
    page = c.get("/api/discover/neighbours?artist_key=301").json()
    conn = legacy.connect(day_db)
    try:
        with mock.patch("time.time", lambda: NOW), vh.using(library.track_plays(conn, TZ)):
            radio = similar.more_like(conn, jimbodj_vectors.Index(conn), {"type": "artist", "key": 301}, n=50)
    finally:
        conn.close()
    keys = [t["rating_key"] for t in radio["tracks"]]
    assert page["seed"] == {"param": "artist_key", "value": 301, "kind": "artist", "name": "Kollektiv Nord",
                            "artist_key": 301}
    snd = page["sound"]
    assert snd["analysed"] and snd["tracks"] == len(keys) == 4 and snd["seed_tracks"] == 2 and snd["seed_analysed"] == 1
    assert {(a["artist_key"], a["tracks"]) for a in snd["artists"]} == {(306, 3), (302, 1)}
    assert all(a["of"] == 4 and a["closest"]["rating_key"] in keys for a in snd["artists"])
    assert {x["style"] for x in snd["styles"]} == {"Doom Metal", "Shoegaze"}  # 103's, the closest Paper Lanterns track
    assert not page["relations"]["mbid"] and page["relations"]["artists"] == []  # Kollektiv Nord: no MusicBrainz ID
    # PX: the neighbours and each one's closest tracks are numbers, each adding up
    n = _num(c, "discover.neighbours", "?artist_key=301")
    assert n["value"] == 4 and n["adds_up"] and {f["key"] for f in n["facets"]["by"]} >= {"sound", "styles"}
    assert _num(c, "discover.neighbours", "?artist_key=301&by=sound")["value"] == 2
    close = _num(c, "discover.close", "?artist_key=301")
    assert close["value"] == 4 and close["adds_up"]
    assert _num(c, "discover.close", "?artist_key=301&near_artist=306")["value"] == 3
    assert _num(c, "discover.close", "?artist_key=301&near_style=Shoegaze")["value"] == 1
    assert _digest(day_db) == before


def test_style_neighbours(c):
    page = c.get("/api/discover/neighbours?style=Black+Metal").json()
    assert page["seed"]["kind"] == "style" and page["seed"]["name"] == "Black Metal"
    assert "Black Metal" not in {x["style"] for x in page["sound"]["styles"]}  # the seed isn't its own neighbour
    assert page["relations"] == {"artists": [], "mbid": None, "page": False, "related": False, "applies": False}
    n = _num(c, "discover.neighbours", "?style=Black+Metal")
    assert n["adds_up"] and n["value"] == len(page["sound"]["artists"]) + len(page["sound"]["styles"])


def test_relations_where_cached(c):
    rel = c.get("/api/discover/neighbours?artist_key=302").json()["relations"]
    assert rel["page"] and rel["related"] and rel["mbid"] == MF.LANTERNS
    by = {a["name"]: a for a in rel["artists"]}
    assert set(by) == {"Ada Vey", "Kollektiv Nord", "Marram Grass"}
    assert by["Ada Vey"]["reasons"] == [{"code": "member", "text": None}, {"code": "related", "text": "A member"}]
    assert by["Ada Vey"]["artist_key"] == 303 and by["Ada Vey"]["story"] == {"artist_key": 303}
    assert by["Marram Grass"]["artist_key"] is None and by["Marram Grass"]["plays"] == 2  # only in the history
    assert by["Marram Grass"]["story"] == {"artist": "marramgrass"}
    assert by["Kollektiv Nord"]["reasons"] == [{"code": "related", "text": "Also on Harbour House"}]
    # each related artist's plays open its story's plays (discover.plays)
    for a in rel["artists"]:
        assert _num(c, "discover.plays", "?" + "&".join(f"{k}={v}" for k, v in a["story"].items()))["value"] == a["plays"]
    assert _num(c, "discover.neighbours", "?artist_key=302&by=relations")["value"] == 3


def test_neighbours_need_one_seed_and_a_real_one(c):
    assert c.get("/api/discover/neighbours").status_code == 400
    assert c.get("/api/discover/neighbours?artist_key=301&style=Shoegaze").status_code == 400
    assert c.get("/api/discover/neighbours?artist_key=999").status_code == 404
    assert c.get("/api/discover/neighbours?style=Polka").status_code == 404
    assert c.get("/api/numbers/discover.neighbours").status_code == 400
    assert c.get("/api/numbers/discover.neighbours?artist_key=301&by=taste").status_code == 400


def test_nothing_analysed_says_so(legacy_db, tmp_path):
    s = Settings(data_dir=tmp_path / "data", legacy_db=legacy_db, port=4492, host="127.0.0.1", tz=TZ, modules=ON)
    with mock.patch("time.time", lambda: NOW):
        c = TestClient(create_app(s))
        page = c.get("/api/discover/neighbours?artist_key=301").json()
        assert page["sound"]["analysed"] is False and page["sound"]["artists"] == []
        day = c.get("/api/discover/day").json()
        assert day["album"] is None and day["dig"] is None and day["analysed"] is False
        for m in ("discover.day", "discover.day_plays", "discover.dig"):
            n = _num(c, m)
            assert n["value"] == 0 and n["adds_up"], m
        assert _num(c, "discover.neighbours", "?artist_key=301")["value"] == 0


# --- the album of the day and the dig --------------------------------------------------------------------------------

def test_album_of_the_day_is_jimbodjs(c, day_db):
    day = c.get("/api/discover/day").json()
    conn = legacy.connect(day_db)
    try:
        with mock.patch("time.time", lambda: NOW):
            hist = library.track_plays(conn, TZ)
            with vh.using(hist):
                theirs = vd.album_of_the_day(conn, jimbodj_vectors.Index(conn), hist,
                                             today=dt.date.fromisoformat(day["today"]))
    finally:
        conn.close()
    assert day["today"] == "2026-11-08"
    assert day["album"] == theirs and day["album"]["album"] == "Tidal Atlas" and day["album"]["tracks"] == 4
    assert day["album"]["plays"] == 0 and day["album"]["added"] == "2026-08-01"
    assert day["album"]["like"]["rating_key"] in (101, 103)
    n = _num(c, "discover.day")
    assert n["value"] == 4 and n["adds_up"] and n["value_from"] == "page"
    p = _num(c, "discover.day_plays")
    assert p["value"] == 0 and p["adds_up"] and p["rows"]["total"] == 4
    assert c.get("/api/discover").json()["day"] == day


def test_the_dig_is_the_newest_dig_mix(c):
    dig = c.get("/api/discover/day").json()["dig"]
    assert dig["title"] == "Library dig" and dig["tracks"] == 3 and dig["period"] == "2026-W45"
    assert [t["rating_key"] for t in dig["preview"]] == [111, 113, 114]
    n = _num(c, "discover.dig")
    assert n["value"] == 3 and n["adds_up"]


def test_off_is_404(day_db, tmp_path):
    s = Settings(data_dir=tmp_path / "data", legacy_db=day_db, port=4492, host="127.0.0.1", tz=TZ)
    c = TestClient(create_app(s))
    for url in ("/api/discover/neighbours?artist_key=302", "/api/discover/day"):
        assert c.get(url).status_code == 404, url
    assert c.get("/api/discover/gate").status_code == 200  # SETUP's card answers whatever the switch


def test_home_has_the_day_and_neighbours(c, day_db):
    home = c.get("/api/discover").json()
    assert home["day"]["album"]["album"] == "Tidal Atlas"
    conn = legacy.connect(day_db)
    try:
        with mock.patch("time.time", lambda: NOW):
            seed = neighbours.home_seed(conn)
    finally:
        conn.close()
    assert seed is not None and home["neighbours"]["seed"]["artist_key"] == seed


# --- DISCOVER's gate ---------------------------------------------------------------------------------------------------

def test_gate_before_the_copy(base):
    with mock.patch("time.time", lambda: NOW):
        g = d_gate.check(base, NOW)
    same, week, acc = g["checks"]
    assert not g["passed"] and same["note"] == "not_copied" and not week["copied"]
    assert [r["job"] for r in week["rows"]] == ["releases", "journey", "stats", "release_tracks"]
    assert acc["passed"] and acc["numbers"]["checked"] > 10 and acc["numbers"]["fails_n"] == 0


def test_gate_after_the_copy_same_as_jimbodj(owned):
    with mock.patch("time.time", lambda: NOW):
        g = d_gate.check(owned, NOW)
    same, week, acc = g["checks"]
    assert same["passed"], same
    assert same["releases"]["equal"] == same["releases"]["jimbodj"] == same["releases"]["traqfreq"] > 0
    assert same["phases"]["compared"] == same["phases"]["equal"] > 0
    assert week["switch_off"]["clean"] and not week["passed"]  # no week of runs yet
    assert acc["passed"]


def test_gate_names_a_phase_that_differs(owned):
    con = sqlite3.connect(own.path(owned.data_dir))
    con.execute("UPDATE journey_events SET plays = plays + 1 WHERE id = 'phase|family|Rock|2025-03-03'")
    con.commit()
    con.close()
    with mock.patch("time.time", lambda: NOW):
        same = d_gate.check(owned, NOW)["checks"][0]
    assert not same["passed"] and same["phases"]["differ"][0]["fields"] == {"plays": [70, 71]}


def _write(s, sql, args=()):
    con = sqlite3.connect(own.path(s.data_dir))
    con.execute(sql, args)
    con.commit()
    con.close()


def _only(same) -> list[dict]:
    r = same["releases"]
    return r["only_jimbodj"] + r["only_traqfreq"]


def test_gate_explains_an_artist_plex_gave_another_id(owned):
    # traqfreq's Plex sync rewrote The Paper Lanterns' MusicBrainz ID; no page is cached for the new one yet, so
    # traqfreq follows them by an ID with no releases, and jimbo-dj's file still has the old one
    other = "00000000-0000-4000-8000-0000000003aa"
    _write(owned, "UPDATE artists SET mbid = ? WHERE artist_key = 302", (other,))
    with mock.patch("time.time", lambda: NOW):
        same = d_gate.check(owned, NOW)["checks"][0]
    only = _only(same)
    assert only and same["releases"]["only_traqfreq"] == []
    assert all(x["why"] == "artist_id" and x["explained"] for x in only), only
    assert only[0]["ids"] == {"jimbodj": MF.LANTERNS, "traqfreq": other}
    assert same["releases"]["explained"] == len(only) and same["passed"]


def test_gate_names_a_release_nothing_explains(owned):
    # the same artist, the same ID, its page not read since the copy: a release gone from traqfreq's answer fails
    page = dict(MF.LANTERNS_PAGE, discography=[g for g in MF.LANTERNS_PAGE["discography"] if g["title"] != "Night Ferry"])
    _write(owned, "UPDATE mb_artist_pages SET data = ? WHERE mbid = ?", (json.dumps(page), MF.LANTERNS))
    with mock.patch("time.time", lambda: NOW):
        same = d_gate.check(owned, NOW)["checks"][0]
    assert not same["passed"]
    assert [(x["title"], x["why"], x["explained"], x["ids"]) for x in _only(same)] == [
        ("Night Ferry", None, False, {"jimbodj": MF.LANTERNS, "traqfreq": MF.LANTERNS})]


def test_gate_counts_every_wishlist_change_and_its_undo(owned):
    item = {"kind": "artist", "artist": "Marram Grass", "origin": "unowned"}
    wishlist.add(owned, item, "want it")
    wishlist.remove(owned, "artist:marramgrass", "not now")
    wishlist.undo(owned, 2, "after all")
    w = d_gate.accounted(owned)["wishlist"]
    assert w["passed"] and w["changes"] == 3 and w["actions"] == {"add": 1, "remove": 1, "undo": 1} and w["undos"] == 1
    # a row changed behind the log's back is named
    con = sqlite3.connect(own.path(owned.data_dir))
    con.execute("UPDATE wishlist SET origin = 'gaps'")
    con.commit()
    con.close()
    w = d_gate.accounted(owned)["wishlist"]
    assert not w["passed"] and w["broken"] == [{"change": None, "what": "artist:marramgrass", "why": "now"}]


def test_gate_script_reports(monkeypatch, capsys, owned):
    spec = importlib.util.spec_from_file_location("d_gate_script", MF.__file__.replace("make_fixture.py", "d_gate.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, MF.__file__.rsplit("/", 1)[0])
    spec.loader.exec_module(mod)
    with mock.patch("time.time", lambda: NOW):
        g = d_gate.check(owned, NOW)
    monkeypatch.setattr(mod, "get", lambda url, path: (200, g))
    monkeypatch.setattr(mod, "numbers", lambda url: {"passed": True, "checked": 3, "absent": 0, "fails": []})
    assert mod.main(["--url", "http://x"]) == 1
    out = capsys.readouterr().out
    assert "DISCOVER's gate" in out and "1. the same as jimbo-dj on the copy day: passed" in out
    assert "jimbo-dj wrote none of the copied tables" in out and out.strip().endswith("NOT PASSED")
