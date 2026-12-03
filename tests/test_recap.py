"""The Years page's recap (recap.py, GET /api/history/period) and album covers (GET /api/history/art), on the fixture
(invented rows). Read-only: the legacy DB's bytes don't change."""

import datetime as dt
import hashlib

import httpx
import pytest
from fastapi.testclient import TestClient

from traqfreq import history, legacy, periods, recap
from traqfreq.app import create_app
from traqfreq.settings import Settings

LATER = dt.date(2027, 6, 1)  # every fixture period is over by then


def _sum(db, kind, at, today=LATER):
    conn = legacy.connect(db)
    try:
        return recap.summary(conn, history.listen_tz(conn), periods.Names(conn), kind, dt.date.fromisoformat(at), today)
    finally:
        conn.close()


def test_bounds_and_shift():
    d = dt.date(2026, 11, 4)  # a Wednesday
    assert recap.bounds("year", d) == (dt.date(2026, 1, 1), dt.date(2027, 1, 1))
    assert recap.bounds("month", dt.date(2026, 12, 9)) == (dt.date(2026, 12, 1), dt.date(2027, 1, 1))
    assert recap.bounds("week", d) == (dt.date(2026, 11, 2), dt.date(2026, 11, 9))  # Monday to Sunday
    assert recap.bounds("day", d) == (d, dt.date(2026, 11, 5))
    assert recap.shift("month", dt.date(2026, 1, 20), -1) == dt.date(2025, 12, 1)
    assert recap.shift("week", d, 1) == dt.date(2026, 11, 9)
    with pytest.raises(ValueError):
        recap.bounds("decade", d)


def test_year_against_the_one_before(legacy_db):
    s = _sum(legacy_db, "year", "2026-05-05")
    assert (s["period"], s["before"]["period"], s["running"]) == ("2026", "2025", False)
    n = s["numbers"]
    assert n["plays"] == {"now": 5, "before": 1} and n["artists"] == {"now": 4, "before": 1}
    assert n["new_artists"]["now"] == 3 and s["new_artist_names"] == ["Ada Vey", "Nobody Known", "The Paper Lanterns"]
    a = s["top"]["artists"]
    assert [(e["name"], e["plays"]) for e in a][:2] == [("The Paper Lanterns", 2), ("Ada Vey", 1)]
    assert a[0]["before"] is None and a[0]["album_key"] == 202  # the cover is its most played album's
    kn = next(e for e in a if e["name"] == "Kollektiv Nord")
    assert kn["before"] == {"plays": 1, "rank": 1}
    assert s["top"]["albums"][0]["key"] == "paperlanterns|lowtideradio"  # Top's album key, the rows filter
    assert len(s["parts"]) == 12 and s["peak"]["label"] == "Nov" and s["peak"]["plays"] == 5
    assert (s["prev_at"], s["next_at"]) == ("2025-01-01", "2027-01-01")


def test_week_month_day(legacy_db):
    w = _sum(legacy_db, "week", "2026-11-04")
    assert (w["period"], w["first"], w["last"]) == ("2026-W45", "2026-11-02", "2026-11-08")
    assert w["numbers"]["plays"] == {"now": 3, "before": 2} and [p["label"] for p in w["parts"]][0] == "Mon"
    m = _sum(legacy_db, "month", "2026-11-20")
    assert m["numbers"]["plays"] == {"now": 5, "before": 0} and len(m["parts"]) == 31  # the longer of Nov and Oct
    d = _sum(legacy_db, "day", "2026-11-01")
    assert d["numbers"]["plays"]["now"] == 2 and len(d["parts"]) == 24 and d["peak"]["label"] == "13"


def test_running_and_future(legacy_db):
    r = _sum(legacy_db, "day", "2026-11-01", today=dt.date(2026, 11, 1))
    assert r["running"] and r["before"]["so_far"] and r["next_at"] is None
    with pytest.raises(ValueError):
        _sum(legacy_db, "year", "2028-01-01")


def test_the_routes(client, legacy_db):
    before = hashlib.sha256(legacy_db.read_bytes()).hexdigest()
    r = client.get("/api/history/period", params={"kind": "month", "at": "2026-11-20"}).json()
    assert r["period"] == "2026-11" and r["numbers"]["plays"]["now"] == 5
    again = client.get("/api/history/period", params={"kind": "month", "at": "2026-11-03"}).json()
    assert again["cache"]["hit"] is True  # any day of the month is the same recap
    assert client.get("/api/history/period").json()["kind"] == "year"  # today's year by default
    for bad in ({"kind": "decade"}, {"at": "2026-13-01"}, {"kind": "year", "at": "2999-01-01"}):
        assert client.get("/api/history/period", params=bad).status_code == 400
    assert client.get("/api/history/art/202").status_code == 404  # no Plex: the cards show initials
    assert hashlib.sha256(legacy_db.read_bytes()).hexdigest() == before


def test_art_from_plex_kept(legacy_db, tmp_path):
    seen = []

    def plex(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if "/library/metadata/202/" in req.url.params.get("url", ""):
            return httpx.Response(200, content=b"\xff\xd8jpeg", headers={"content-type": "image/jpeg"})
        return httpx.Response(404)

    s = Settings(data_dir=tmp_path / "data", legacy_db=legacy_db, port=4492, host="127.0.0.1",
                 plex_url="http://plex.test:32400", plex_token="tok")
    c = TestClient(create_app(s, server_transport=httpx.MockTransport(plex)))
    r = c.get("/api/history/art/202")
    assert r.status_code == 200 and r.content == b"\xff\xd8jpeg" and r.headers["content-type"] == "image/jpeg"
    assert seen[0].method == "GET" and seen[0].headers["X-Plex-Token"] == "tok" and "tok" not in str(seen[0].url)
    assert c.get("/api/history/art/202").status_code == 200 and len(seen) == 1  # kept in the data folder
    assert c.get("/api/history/art/999").status_code == 404
    asked = len(seen)
    assert c.get("/api/history/art/999").status_code == 404 and len(seen) == asked  # "none" remembered for a day
    r = c.get("/api/history/art/301", params={"or": 202})  # an artist without a photo: its album's cover
    assert r.status_code == 200 and r.content == b"\xff\xd8jpeg"


def test_top_twenty(legacy_db):
    assert recap.TOP == 20
    s = _sum(legacy_db, "year", "2026-05-05")
    assert all(len(v) <= 20 for v in s["top"].values()) and s["top"]["artists"][0]["artist_key"]


def test_running_parts_stop_at_now(legacy_db):
    today = dt.date.today()
    r = _sum(legacy_db, "year", today.isoformat(), today=today)
    assert r["running"] and len(r["parts"]) == today.month  # no months still to come


def test_artist_tag_and_no_various_artists(legacy_db, tmp_path):
    """A compilation (album artist "Various Artists", Plex plays carrying it): its plays count for the track's artist
    tag, Various Artists is never an artist, and the card's rows (artist_tag) are exactly its plays."""
    import sqlite3

    db = sqlite3.connect(legacy_db)  # this test's own copy of the fixture
    with db:
        db.execute("UPDATE tracks SET artist = 'Various Artists', track_artist = 'Ada Vey' WHERE rating_key = 105")
        db.execute("UPDATE listens SET artist = 'Various Artists' WHERE match_key LIKE 'adavey|%'")
    db.close()
    s = _sum(legacy_db, "year", "2026-05-05")
    names = [e["name"] for e in s["top"]["artists"]]
    assert "Various Artists" not in names and "Ada Vey" in names
    assert s["numbers"]["artists"]["now"] == 4  # Various Artists not counted
    ada = next(e for e in s["top"]["artists"] if e["name"] == "Ada Vey")
    assert ada["artist_key"] is None  # Plex's key there is the album artist's: the card shows the album cover
    assert next(e for e in s["top"]["songs"] if e["name"] == "Coil")["sub"] == "Ada Vey"
    c = TestClient(create_app(Settings(data_dir=tmp_path / "data", legacy_db=legacy_db, port=4492, host="127.0.0.1")))
    rows = c.get("/api/history/listens", params={"artist_tag": ada["key"], "start": s["start"], "end": s["end"] - 1})
    assert rows.status_code == 200 and rows.json()["total"] == ada["plays"]
    assert c.get("/api/history/listens", params={"artist": ada["key"], "start": s["start"],
                                                 "end": s["end"] - 1}).json()["total"] == 0  # by the play's artist
