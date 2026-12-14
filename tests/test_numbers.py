"""PX TX1–TX3: the numbers registry and number pages (HISTORY, LIBRARY, TAGS, SETUP), on the fixture only."""
from urllib.parse import urlsplit

import pytest

from traqfreq import numbers, own

PARAMS = [
    {}, {"period": "2026"}, {"period": "2026-11"}, {"period": "2026-11-01"}, {"year": "2025"}, {"source": "plex"},
    {"source": "lastfm"}, {"artist": "kollektivnord"}, {"matched": "true"}, {"matched": "false"},
    {"artist": "kollektivnord", "period": "2026-11"}, {"hour": "13"}, {"weekday": "6"},
]


def _api(href: str) -> str:
    """A number page's href (/history/n/plays?…) as its API URL."""
    parts = urlsplit(href)
    module, _, name = parts.path.strip("/").split("/")
    mid = module + "." + name
    return f"/api/numbers/{mid}" + (f"?{parts.query}" if parts.query else "")


def test_listing_names_every_metric(client):
    out = client.get("/api/numbers").json()["numbers"]
    ids = {n["id"] for n in out}
    assert {"history.plays", "history.listens", "history.too_short", "history.repeats", "history.duplicates"} <= ids
    for n in out:
        assert n["module"] and n["label"].startswith("px.metric.") and n["kind"] and n["shown_on"]
        assert all(p["name"] in numbers.PARAM_TYPES for p in n["params"])


HISTORY = sorted(m for m in numbers.REGISTRY if m.startswith("history."))
LIBRARY = sorted(m for m in numbers.REGISTRY if m.startswith("library."))


@pytest.mark.parametrize("metric", HISTORY)
@pytest.mark.parametrize("params", PARAMS, ids=lambda p: "&".join(f"{k}={v}" for k, v in p.items()) or "none")
def test_every_number_equals_its_rows(client, metric, params):
    """Gate check 2 on the fixture: the value equals its rows' total, the rule isn't empty, the rows page lists the
    same rows."""
    r = client.get(f"/api/numbers/{metric}", params=params)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["adds_up"] and j["value"] == j["rows"]["total"]
    assert j["rule"] and j["query"].startswith("listens WHERE")
    rows = client.get(j["rows"]["api"]).json()
    assert rows["total"] == j["rows"]["total"]
    assert [x["id"] for x in rows["rows"][:numbers.FIRST]] == [x["id"] for x in j["rows"]["first"]]


def test_the_value_is_the_pages_own(client):
    """Where a page shows the number, the registry takes it from that page's answer (the HISTORY summary)."""
    o = client.get("/api/history/overview").json()
    assert client.get("/api/numbers/history.plays").json()["value"] == o["plays"]
    assert client.get("/api/numbers/history.plays").json()["value_from"] == "page"
    assert client.get("/api/numbers/history.listens").json()["value"] == o["listens"]
    for k, mid in (("too_short", "too_short"), ("repeat", "repeats"), ("duplicate", "duplicates")):
        assert client.get(f"/api/numbers/history.{mid}").json()["value"] == o["not_plays"][k]
    for y in o["years"]:
        j = client.get("/api/numbers/history.plays", params={"year": y["year"]}).json()
        assert j["value"] == y["plays"] and j["value_from"] == "page"
    for s in o["sources"]:
        assert client.get("/api/numbers/history.plays", params={"source": s["source"]}).json()["value"] == s["play"]
        assert client.get("/api/numbers/history.listens", params={"source": s["source"]}).json()["value"] == s["listens"]
    j = client.get("/api/numbers/history.plays", params={"hour": 13}).json()
    assert j["value_from"] == "rows"


def test_periods_and_facets_open_numbers_that_add_up(client):
    """Each bar over time and each facet opens the same number narrowed, and that number's value is the one shown."""
    for metric in HISTORY:
        j = client.get(f"/api/numbers/{metric}").json()
        assert sum(p["value"] for p in j["periods"]) == j["value"]
        links = [(p["href"], p["value"]) for p in j["periods"]]
        for items in j["facets"].values():
            assert items == sorted(items, key=lambda x: (-x["value"], x["name"].lower()))
            links += [(x["href"], x["value"]) for x in items]
        for href, value in links:
            inner = client.get(_api(href))
            assert inner.status_code == 200, (href, inner.text)
            assert inner.json()["value"] == value and inner.json()["adds_up"], href
    # A month splits by day, a day doesn't split.
    assert all(len(p["period"]) == 10 for p in client.get("/api/numbers/history.plays?period=2026-11").json()["periods"])
    assert client.get("/api/numbers/history.plays?period=2026-11-01").json()["periods"] is None
    # A facet the params already fix isn't offered.
    assert "source" not in client.get("/api/numbers/history.plays?source=plex").json()["facets"]


def test_bad_params_and_unknown_numbers(client):
    assert client.get("/api/numbers/history.nope").status_code == 404
    assert client.get("/api/numbers/history.plays?colour=red").status_code == 400
    assert client.get("/api/numbers/history.plays?year=twenty").status_code == 400
    assert client.get("/api/numbers/history.plays?matched=yes").status_code == 400
    assert client.get("/api/numbers/history.plays?year=2026&period=2026").status_code == 400
    assert client.get("/api/numbers/history.plays?gap=0-10").status_code == 400  # plays have no gap
    assert client.get("/api/numbers/history.repeats?gap=0-10").status_code == 200


def test_listens_any_status_and_the_import_filter(client, legacy_db, tmp_path):
    every = client.get("/api/history/listens?status=any").json()
    assert every["total"] == client.get("/api/history/overview").json()["listens"]
    assert client.get("/api/history/listens?import=1").status_code == 400  # before the copy: no record of imports
    own.copy(legacy_db, tmp_path / "data", "plex", "PX test")
    r = client.get("/api/numbers/history.listens?import=999")
    assert r.status_code == 200 and r.json()["value"] == 0 and r.json()["adds_up"]


def test_number_pages_only_read(client, legacy_db):
    before = legacy_db.read_bytes()
    for metric in numbers.REGISTRY:
        q = {"library.source_plays": "?source=plex", "library.listens": "?album=201",
             "library.playlist_tracks": "?ref=night-lines&which=picked",
             "library.playlist_copies": "?ref=night-lines&server=plex",
             "tags.albums": "?tag=metal", "tags.artists": "?tag=metal", "tags.tracks": "?tag=metal",
             "tags.plays": "?tag=metal", "setup.table_rows": "?table=tracks",
             "setup.compared": "?gate=history", "tags.sound_tracks": "?style=Black%20Metal",
             "tags.sound_plays": "?mood=happy", "tags.spelling": "?raw=2010s",
             "discover.plays": "?artist_key=301", "discover.unowned": "?kind=artist",
             "discover.neighbours": "?artist_key=301", "discover.close": "?style=Black%20Metal"}.get(metric, "")
        assert client.get(f"/api/numbers/{metric}{q}").status_code == 200
    assert legacy_db.read_bytes() == before


def _crawl_params() -> list[tuple[str, str]]:
    """Each number and params pair the pages link to, as the crawl (web/src/test/px-crawl.test.tsx) wrote them."""
    import json
    from pathlib import Path

    f = Path(__file__).resolve().parents[1] / "web/src/test/px-params.json"
    return [(mid, q) for mid, qs in json.loads(f.read_text()).items() for q in qs]


@pytest.fixture
def d_client(tmp_path):
    """T46: DISCOVER's numbers on the fixture with its caches (make_fixture.build(discover=True)), DISCOVER on."""
    from conftest import _load_make_fixture
    from fastapi.testclient import TestClient
    from traqfreq.app import create_app
    from traqfreq.settings import Settings

    db = _load_make_fixture().build(tmp_path / "jimbodj-discover.sqlite", discover=True)
    s = Settings(data_dir=tmp_path / "data-discover", legacy_db=db, port=4492, host="127.0.0.1",
                 modules=frozenset({"L", "H", "T", "D", "S"}))
    return TestClient(create_app(s))


@pytest.mark.parametrize("metric,query", _crawl_params())
def test_every_number_the_pages_link_to_adds_up(client, request, metric, query):
    """Gate check 2 with the params the crawl saw: the number page answers, its rule isn't empty, its value equals
    its rows' total. DISCOVER's (T46) on the fixture with DISCOVER's caches."""
    c = request.getfixturevalue("d_client") if metric.startswith("discover.") else client
    r = c.get(f"/api/numbers/{metric}{query}")
    assert r.status_code == 200, (query, r.text)
    j = r.json()
    assert j["rule"] and j["adds_up"], query


# --- LIBRARY (TX2) ---------------------------------------------------------------------------------------------

LIB_PARAMS = {
    "library.tracks": [{}, {"codec": "flac"}, {"container": "?"}, {"bitrate": "320k"}, {"played": "true"},
                       {"rated": "true"}, {"sonic": "true"}, {"analysis": "ok"}, {"analysis": "error"},
                       {"mapped": "true"}, {"mapped": "false"}, {"multi_part": "true"}, {"removed": "true"},
                       {"heard": "true"}, {"source": "lastfm"}, {"album_key": "201"}, {"artist_key": "301"},
                       {"artist": "301"}, {"track": "101"}, {"decade": "2010"}],
    "library.plays": [{}, {"heard": "true"}, {"album_key": "201"}, {"artist": "301"}, {"track": "101"},
                      {"artist_key": "301", "heard": "true"}, {"decade": "2020"}],
    "library.plex_plays": [{}, {"played": "true"}, {"track": "101"}, {"artist_key": "301", "played": "true"}],
    "library.hours": [{}, {"artist_key": "301"}],
    "library.size_gb": [{}],
    "library.source_plays": [{"source": "plex"}, {"source": "lastfm"}],
    "library.albums": [{}, {"artist_key": "302"}, {"decade": "2020"}],
    "library.artists": [{}],
    "library.listens": [{"album": "201"}, {"artist": "301"}, {"track": "101"}, {"track": "101", "song": "true"},
                        {"album": "202", "source": "lastfm"}, {"artist": "301", "year": "2026"}],
    "library.playlist_tracks": [{"ref": "night-lines", "line": "a"}, {"ref": "night-lines", "line": "b", "which": "got"},
                                {"ref": "night-lines", "line": "b", "which": "available"},
                                {"ref": "night-lines", "line": "a", "which": "banned"},
                                {"ref": "night-lines", "which": "picked"}, {"ref": "night-lines", "which": "total"},
                                {"ref": "night-lines", "line": "b", "path": "all.0"}],
    "library.playlist_copies": [{"ref": "night-lines", "server": "plex"},
                                {"ref": "night-lines", "server": "plex", "missing": "false"},
                                {"ref": "night-lines", "server": "navidrome", "missing": "true"}],
}


@pytest.mark.parametrize("metric,params", [(m, p) for m, ps in LIB_PARAMS.items() for p in ps],
                         ids=lambda x: x if isinstance(x, str) else "&".join(f"{k}={v}" for k, v in x.items()) or "none")
def test_every_library_number_equals_its_rows(client, metric, params):
    """Gate check 2 on LIBRARY: the value (the page's own where a page shows it) equals its rows' count or sum, and
    the rows page lists the same rows."""
    r = client.get(f"/api/numbers/{metric}", params=params)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["adds_up"], j
    assert j["rule"] and j["rows"]["href"]
    total = j["rows"]["sum"] if j["rows"]["sum"] is not None else j["rows"]["total"]
    assert j["value"] == total
    rows = client.get(j["rows"]["api"]).json()
    assert rows.get("total", rows.get("count")) == j["rows"]["total"]
    key = "items" if j["kind"] in ("album", "artist") else "rows"
    assert rows[key][:numbers.FIRST] == j["rows"]["first"]


def test_library_values_are_the_pages_own(client):
    s = client.get("/api/library/stats").json()
    v = lambda mid, **p: client.get(f"/api/numbers/{mid}", params=p).json()  # noqa: E731
    assert v("library.tracks")["value"] == s["tracks"] and v("library.tracks")["value_from"] == "page"
    assert v("library.albums")["value"] == s["albums"] and v("library.artists")["value"] == s["artists"]
    assert v("library.hours")["value"] == s["hours"] and v("library.size_gb")["value"] == s["size_gb"]
    assert v("library.plays")["value"] == s["plays_all"]["plays"]
    assert v("library.plex_plays")["value"] == s["play_history"]["total_plays"]
    for c, n in s["codecs"].items():
        assert v("library.tracks", codec=c)["value"] == n
    for src, n in s["plays_all"]["by_source"].items():
        assert v("library.source_plays", source=src)["value"] == n
    a = client.get("/api/library/album/201").json()
    assert v("library.plays", album_key=201)["value"] == a["plays"]
    assert v("library.listens", album=201)["value"] == a["history"]["plays"]
    t = client.get("/api/library/track/101").json()
    assert v("library.plex_plays", track=101)["value"] == t["plays"]["plex"]
    assert v("library.listens", track=101)["value"] == t["plays"]["history"]
    ar = client.get("/api/library/artist/301").json()
    assert v("library.tracks", artist=301)["value"] == ar["tracks"]


def test_library_facets_and_periods_open_numbers_that_add_up(client):
    for metric, ps in LIB_PARAMS.items():
        j = client.get(f"/api/numbers/{metric}", params=ps[0]).json()
        links = [(p["href"], p["value"]) for p in j["periods"] or []]
        if j["periods"]:
            assert sum(p["value"] for p in j["periods"]) == j["value"]
        for items in j["facets"].values():
            links += [(x["href"], x["value"]) for x in items]
        for href, value in links:
            inner = client.get(_api(href))
            assert inner.status_code == 200, (href, inner.text)
            assert inner.json()["value"] == value and inner.json()["adds_up"], href
    assert set(client.get("/api/numbers/library.tracks").json()["facets"]) == {"artist", "album", "decade"}
    assert set(client.get("/api/numbers/library.albums").json()["facets"]) == {"artist", "decade"}


def test_elsewhere_pairs_for_plays(client):
    def pairs(mid, **p):
        return {e["id"]: e for e in client.get(f"/api/numbers/{mid}", params=p).json()["elsewhere"]}
    h = pairs("history.plays")
    assert h["library.plays"]["value"] == client.get("/api/numbers/library.plays").json()["value"]
    assert h["library.plays"]["differs"]
    assert set(pairs("library.plays")) == {"history.plays", "library.plex_plays"}
    t = pairs("library.listens", track=101)
    assert set(t) == {"library.plex_plays", "library.plays"}
    assert t["library.plex_plays"]["href"] == "/library/n/plex_plays?track=101"
    assert pairs("library.listens", artist=301)["history.plays"]["href"] == "/history/n/plays?artist=kollektivnord"
    assert pairs("history.plays", period="2026") == {}  # a pair only for params both answer for
    line = pairs("library.playlist_tracks", ref="night-lines", line="a")
    assert line["library.playlist_tracks"]["href"].endswith("which=got")


def test_library_bad_params(client):
    assert client.get("/api/numbers/library.source_plays").status_code == 400  # source is required
    assert client.get("/api/numbers/library.listens").status_code == 400  # one of track, album, artist
    assert client.get("/api/numbers/library.listens?album=201&artist=301").status_code == 400
    assert client.get("/api/numbers/library.tracks?decade=1995").status_code == 400
    assert client.get("/api/numbers/library.tracks?bitrate=loud").status_code == 400
    assert client.get("/api/numbers/library.albums?codec=flac").status_code == 400
    assert client.get("/api/numbers/library.listens?album=999").status_code == 404
    listing = {n["id"]: n for n in client.get("/api/numbers").json()["numbers"]}
    src = {p["name"]: p for p in listing["library.source_plays"]["params"]}
    assert src["source"]["required"] and src["artist"]["type"] == "int"


# --- TAGS and SETUP (TX3) --------------------------------------------------------------------------------------

@pytest.fixture
def ts_client(legacy_db, tmp_path):
    """The fixture with its invented snapshots (SERVERS' matches) and three runs in the log."""
    import importlib.util
    from pathlib import Path

    from fastapi.testclient import TestClient

    from traqfreq.app import create_app
    from traqfreq.settings import Settings

    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("make_fixture", root / "scripts/make_fixture.py")
    mf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mf)
    d = tmp_path / "data"
    mf.load_snapshots(d)
    for i, (job, ok) in enumerate((("backup", True), ("backup", False), ("sync", True))):
        own.log_run(d, job, 1794000000.0 + i, ok, {"rows": i}, "", f"run {i}", "")
    s = Settings(data_dir=d, legacy_db=legacy_db, port=4492, host="127.0.0.1")
    return TestClient(create_app(s))


TS_PARAMS = {
    "tags.albums": [{"tag": "metal"}, {"tag": "metal", "set": "under"}, {"tag": "metal", "set": "missing"},
                    {"tag": "metal", "also": "black metal"},
                    {"tag": "black metal", "set": "sound"}, {"tag": "metal", "set": "under", "decade": "2010"}],
    "tags.artists": [{"tag": "black metal"}, {"tag": "rock"}],
    "tags.tracks": [{"tag": "metal"}, {"tag": "doom metal"}],
    "tags.plays": [{"tag": "metal"}, {"tag": "doom metal"}],
    "tags.tags": [{}, {"show": "roots"}, {"show": "shared"}, {"show": "alone"}, {"show": "deepest"},
                  {"show": "tags", "broad": "Metal"}],
    "tags.sound_tracks": [{"style": "Black Metal"}, {"style": "Dark Ambient"}, {"mood": "happy"},
                          {"mood": "happy", "artist_key": "301"}, {"mood": "sad", "also": "relaxed"}],
    "tags.sound_plays": [{"style": "Black Metal"}, {"mood": "happy", "album_key": "202"}],
    "tags.spelling": [{"raw": "2010s"}, {"raw": "2010s", "of": "tracks"}, {"raw": "Hip-Hop", "of": "artists"}],
    "tags.proposals": [{}, {"group": "kind", "value": "broad"}, {"group": "suggest", "value": "drone"},
                       {"group": "ladder", "value": "death metal"}],
    "setup.copies": [{}, {"has_file": "true"}, {"issue": "multi_part"}, {"issue": "no_path"}, {"versions": "true"}],
    "setup.files": [{"has_file": "true"}],
    "setup.songs": [{}, {"versions": "true"}],
    "setup.match_keys": [{}],
    "setup.matches": [{"server": "jellyfin", "side": "both"}, {"server": "navidrome", "tier": "tags"},
                      {"server": "navidrome", "reason": "hidden_path"}, {"server": "navidrome", "side": "left"},
                      {"server": "jellyfin-navidrome", "side": "right"}, {"rating_key": "101"}],
    "setup.runs": [{}, {"job": "backup"}, {"job": "backup", "failed": "true"}],
    "setup.compared": [{"gate": "history"}, {"gate": "history", "matches": "true"}, {"gate": "library"}],
}


@pytest.mark.parametrize("metric,params", [(m, p) for m, ps in TS_PARAMS.items() for p in ps],
                         ids=lambda x: x if isinstance(x, str) else "&".join(f"{k}={v}" for k, v in x.items()) or "none")
def test_every_tags_and_setup_number_equals_its_rows(ts_client, metric, params):
    """Gate check 2 on TAGS and SETUP: the value (the page's own where a page shows it) equals its rows' count, sum
    or count of distinct keys, and the rows page lists the same rows."""
    r = ts_client.get(f"/api/numbers/{metric}", params=params)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["adds_up"] and j["rule"] and j["rows"]["href"], j
    total = j["rows"]["sum"] if j["rows"]["sum"] is not None else j["rows"]["total"]
    assert j["value"] == total
    assert len(j["rows"]["lines"]) == len(j["rows"]["first"]) == min(j["rows"]["total"], numbers.FIRST)
    rows = ts_client.get(j["rows"]["api"]).json()
    if metric.startswith("tags.") and metric != "tags.tags":
        assert rows["total"] == j["rows"]["total"]
    elif metric == "setup.copies":
        assert rows["total"] == j["rows"]["total"]
    elif metric == "setup.matches":
        assert rows["rows"]["total"] == j["rows"]["total"]
    elif metric == "setup.runs":
        assert rows["total"] == j["rows"]["total"]


def test_tags_and_setup_values_are_the_pages_own(ts_client):
    v = lambda mid, **p: ts_client.get(f"/api/numbers/{mid}", params=p).json()  # noqa: E731
    lad = ts_client.get("/api/tags/ladder").json()
    m = lad["nodes"]["metal"]
    assert v("tags.albums", tag="metal")["value"] == m["albums"]
    assert v("tags.albums", tag="metal", set="under")["value_from"] == "page"
    assert v("tags.albums", tag="metal", set="missing")["value"] == m["missing"]
    for show in ("tags", "roots", "shared", "alone"):
        assert v("tags.tags", show=show)["value"] == lad["summary"][show]
    box = ts_client.get("/api/tags/proposals").json()
    assert v("tags.proposals")["value"] == box["summary"]["proposed"]
    idn = ts_client.get("/api/servers/identity").json()
    assert v("setup.copies")["value"] == idn["counts"]["copies"]
    assert v("setup.files", has_file="true")["value"] == idn["counts"]["files"]
    assert v("setup.songs", versions="true")["value"] == idn["counts"]["songs_with_versions"]
    assert v("setup.copies", issue="multi_part")["value"] == idn["issues"]["multi_part"]
    rep = ts_client.get("/api/servers/matches").json()
    nd = next(p for p in rep["pairs"] if p["pair"] == "navidrome")
    assert v("setup.matches", server="navidrome", side="both")["value"] == nd["counts"]["matched"]
    assert v("setup.matches", server="navidrome", tier="tags")["value"] == nd["tiers"]["tags"]
    log = ts_client.get("/api/runs").json()
    assert v("setup.runs")["value"] == log["total"] == 3
    assert v("setup.runs", job="backup", failed="true")["value"] == 1
    hc = ts_client.get("/api/history/compare").json()
    assert v("setup.compared", gate="history")["value"] == hc["stored"]
    assert v("setup.compared", gate="history", matches="true")["value"] == hc["matching"]


def test_rowless_table_rows_say_why(ts_client):
    j = ts_client.get("/api/numbers/setup.table_rows?table=tracks").json()
    assert j["rows"] is None and j["why"] and j["rule"]
    assert j["value"] == ts_client.get("/api/legacy/summary").json()["counts"]["tracks"]
    listing = {n["id"]: n for n in ts_client.get("/api/numbers").json()["numbers"]}
    assert [m for m, n in listing.items() if n["rowless"]] == ["setup.table_rows"]
    assert ts_client.get("/api/numbers/setup.table_rows?table=nope").status_code == 400
    assert ts_client.get("/api/numbers/setup.table_rows").status_code == 400  # table is required


def test_tags_and_setup_facets_open_numbers_that_add_up(ts_client):
    for metric, ps in TS_PARAMS.items():
        j = ts_client.get(f"/api/numbers/{metric}", params=ps[0]).json()
        for items in j["facets"].values():
            for x in items:
                inner = ts_client.get(_api(x["href"]))
                assert inner.status_code == 200, (x["href"], inner.text)
                assert inner.json()["value"] == x["value"] and inner.json()["adds_up"], x["href"]
    assert set(ts_client.get("/api/numbers/tags.albums?tag=metal&set=under").json()["facets"]) == {"artist", "decade"}
    assert set(ts_client.get("/api/numbers/setup.runs").json()["facets"]) == {"job", "failed"}


def test_p3_copies_per_server(ts_client):
    """The elsewhere pair "P3's copies per server": every live Plex copy, and the ones matched on each server."""
    e = {x["href"]: x for x in ts_client.get("/api/numbers/setup.copies").json()["elsewhere"]}
    assert set(e) == {"/setup/n/matches?server=jellyfin&side=both", "/setup/n/matches?server=navidrome&side=both"}
    for href, x in e.items():
        assert x["value"] == ts_client.get(_api(href)).json()["value"] and x["differs"]
    back = ts_client.get("/api/numbers/setup.matches?server=navidrome&side=both").json()["elsewhere"]
    assert [x["id"] for x in back] == ["setup.copies"]


def test_tags_and_setup_bad_params(ts_client):
    assert ts_client.get("/api/numbers/tags.albums").status_code == 400  # tag is required
    assert ts_client.get("/api/numbers/tags.albums?tag=nope").status_code == 404
    assert ts_client.get("/api/numbers/tags.albums?tag=black%20metal&set=missing").status_code == 400
    assert ts_client.get("/api/numbers/tags.tags?show=all").status_code == 400
    assert ts_client.get("/api/numbers/setup.copies?issue=loud").status_code == 400
    assert ts_client.get("/api/numbers/setup.matches?server=plex").status_code == 400
    assert ts_client.get("/api/numbers/setup.matches?tier=file&reason=no_path").status_code == 400
    assert ts_client.get("/api/numbers/setup.compared?gate=p3").status_code == 400
    assert ts_client.get("/api/numbers/setup.runs?failed=maybe").status_code == 400
