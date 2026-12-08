"""PX TX1: the numbers registry and number pages (HISTORY), on the fixture only."""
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
    mid = {"history": "history"}[module] + "." + name
    return f"/api/numbers/{mid}" + (f"?{parts.query}" if parts.query else "")


def test_listing_names_every_metric(client):
    out = client.get("/api/numbers").json()["numbers"]
    ids = {n["id"] for n in out}
    assert {"history.plays", "history.listens", "history.too_short", "history.repeats", "history.duplicates"} <= ids
    for n in out:
        assert n["module"] and n["label"].startswith("px.metric.") and n["kind"] and n["shown_on"]
        assert all(p["name"] in numbers.PARAM_TYPES for p in n["params"])


@pytest.mark.parametrize("metric", sorted(numbers.REGISTRY))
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
    for metric in numbers.REGISTRY:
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
        client.get(f"/api/numbers/{metric}")
    assert legacy_db.read_bytes() == before


def _crawl_params() -> list[tuple[str, str]]:
    """Each number and params pair the pages link to, as the crawl (web/src/test/px-crawl.test.tsx) wrote them."""
    import json
    from pathlib import Path

    f = Path(__file__).resolve().parents[1] / "web/src/test/px-params.json"
    return [(mid, q) for mid, qs in json.loads(f.read_text()).items() for q in qs]


@pytest.mark.parametrize("metric,query", _crawl_params())
def test_every_number_the_pages_link_to_adds_up(client, metric, query):
    """Gate check 2 with the params the crawl saw: the number page answers, its rule isn't empty, its value equals
    its rows' total."""
    r = client.get(f"/api/numbers/{metric}{query}")
    assert r.status_code == 200, (query, r.text)
    j = r.json()
    assert j["rule"] and j["adds_up"], query
