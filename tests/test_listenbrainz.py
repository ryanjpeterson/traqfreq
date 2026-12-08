"""T33: ListenBrainz's listens into library.sqlite (traqfreq.listenbrainz, traqfreq's own code), counted once with
Last.fm (ListenBrainz last in traqfreq.sources' priority), through playlog._import with T32's undo. ListenBrainz and
Last.fm are stand-ins for ``requests``; Plex is test_plexsync's. Only against the fixture from scripts/make_fixture.py
(invented rows)."""

import hashlib
import json
import sqlite3
import time
from dataclasses import replace

import pytest
import requests
from fastapi.testclient import TestClient

import test_playlog
from test_playlog import LAST_SCROBBLE, LASTFM_KEY, PATH_MAP
from test_plexsync import TOKEN, FakePlex
from traqfreq import imports, listenbrainz, own, playlog, sources
from traqfreq.app import create_app
from traqfreq.settings import Settings
from traqfreq.vendor import jimbodj_history as jd
from traqfreq.vendor import playlog as vplaylog

LB_TOKEN = "invented-listenbrainz-token-5c1e"
LB_URL = "https://api.listenbrainz.org/1/user/invented%20lb/listens"
NEW = 1794400000  # after everything in the fixture


def _digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _ro(data_dir):
    c = sqlite3.connect(f"file:{own.path(data_dir)}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def _state(data_dir) -> dict:
    with _ro(data_dir) as c:
        return {t: sorted(tuple(r) for r in c.execute(f"SELECT * FROM {t}"))
                for t in ("listens", "listen_matches", "history_imports")}


def _listen(at, artist, title, album="", msid=None, mbid=None):
    return {"listened_at": at, "recording_msid": msid or f"msid-{at}-{title}",
            "track_metadata": {"artist_name": artist, "track_name": title, "release_name": album,
                               "additional_info": {"duration_ms": 200000},
                               **({"mbid_mapping": {"recording_mbid": mbid}} if mbid else {})}}


class Resp(test_playlog.Resp):
    def __init__(self, status, body, headers=None):
        super().__init__(status, body)
        self.headers = headers or {"X-RateLimit-Remaining": "20", "X-RateLimit-Reset-In": "9"}


class FakeWeb(test_playlog.FakeWeb):
    """ListenBrainz's ``GET /1/user/<user>/listens`` (newest ``count`` before ``max_ts``, newest first), then Last.fm
    and MusicBrainz as in test_playlog."""

    def __init__(self):
        super().__init__()
        self.listens: list[dict] = []
        self.lb_answers: list[Resp] = []  # answered first, in order, before the listens (429s, errors)
        self.lb_raise = None

    def __call__(self, session, method, url, params=None, **kw):
        if not url.startswith("https://api.listenbrainz.org/"):
            return super().__call__(session, method, url, params=params, **kw)
        self.calls.append({"method": method, "url": url, "params": dict(params or {}), "headers": dict(session.headers)})
        assert method == "GET" and url == LB_URL
        if self.lb_raise:
            raise self.lb_raise
        if self.lb_answers:
            return self.lb_answers.pop(0)
        max_ts = params.get("max_ts")
        page = sorted((x for x in self.listens if max_ts is None or x["listened_at"] < max_ts),
                      key=lambda x: -x["listened_at"])[:params["count"]]
        return Resp(200, {"payload": {"count": len(page), "listens": page, "user_id": "invented lb"}})


@pytest.fixture
def settings(legacy_db, tmp_path):
    return Settings(data_dir=tmp_path / "data", legacy_db=legacy_db, port=4492, host="127.0.0.1",
                    plex_url="http://plex.test:32400", plex_token=TOKEN, plex_section="Music", plex_path_map=PATH_MAP,
                    lastfm_user="invented-user", lastfm_api_key=LASTFM_KEY,
                    listenbrainz_user="invented lb", listenbrainz_token=LB_TOKEN)


@pytest.fixture
def owned(settings):
    own.copy(settings.legacy_db, settings.data_dir, "plex", "T33 test")
    return settings


@pytest.fixture
def web(monkeypatch):
    w = FakeWeb()
    w.sleeps = []
    monkeypatch.setattr(requests.Session, "request", lambda self, method, url, *a, **kw: w(self, method, url, **kw))
    monkeypatch.setattr(time, "sleep", w.sleeps.append)
    return w


def _lb_calls(web):
    return [c for c in web.calls if "listenbrainz" in c["url"]]


def test_priority_extension():
    # The vendored constants stay as jimbo-dj has them; traqfreq's order (C1b) puts Plex first and Last.fm, then
    # ListenBrainz (with Last.fm's window), last, and the vendored dedupe reads it through its module global.
    assert jd.PRIORITY == ("lastfm", "plex", "spotify", "applemusic") and "listenbrainz" not in jd.DEDUPE_SECONDS
    assert sources.JIMBODJ_PRIORITY == (*jd.PRIORITY, "listenbrainz")
    assert sources.PRIORITY == ("plex", "spotify", "applemusic", "lastfm", "listenbrainz")
    assert vplaylog.PRIORITY is sources.PRIORITY and set(sources.PRIORITY) == set(sources.JIMBODJ_PRIORITY)
    assert sources.DEDUPE_SECONDS["listenbrainz"] == sources.DEDUPE_SECONDS["lastfm"] == int(jd.window_sql("listenbrainz"))
    assert {k: v for k, v in sources.DEDUPE_SECONDS.items() if k != "listenbrainz"} == jd.DEDUPE_SECONDS
    assert sources.SOURCES["listenbrainz"] == "ListenBrainz"


def test_refused_before_the_copy(settings, web):
    with pytest.raises(playlog.StepRefused, match="isn't owned by traqfreq"):
        playlog.import_listenbrainz(settings, "T33 test")
    assert not web.calls and not own.path(settings.data_dir).exists()


def test_paging_from_the_newest_and_the_token_only_in_the_header(owned, web, monkeypatch):
    monkeypatch.setattr(listenbrainz, "COUNT", 3)
    legacy_before = _digest(owned.legacy_db)
    # Two listens in the same second fall across a page boundary; one is older than the import (never read twice).
    web.listens = [_listen(NEW + 500, "Ada Vey", "Coil", "Quiet Engines", mbid="rec-1"),
                   _listen(NEW + 400, "Kollektiv Nord", "Westkreuz", "Ringbahn II"),
                   _listen(NEW + 300, "Nobody Known", "First Of Two"),
                   _listen(NEW + 300, "Nobody Known", "Second Of Two"),
                   _listen(NEW + 200, "The Paper Lanterns", "Static Gulls", "Low Tide Radio"),
                   _listen(NEW + 100, "Nobody Known", "Oldest")]
    r = playlog.import_listenbrainz(owned, "T33 test")
    assert (r["rows"], r["added"], r["import_id"], r["first_id"], r["last_id"]) == (6, 6, 4, 10, 15)
    calls = _lb_calls(web)
    assert [c["params"].get("max_ts") for c in calls] == [None, NEW + 301, NEW + 201, NEW + 101, NEW + 100]
    assert all(c["params"]["count"] == 3 for c in calls)
    for c in calls:  # the token is in the Authorization header and nowhere else
        assert c["headers"]["Authorization"] == f"Token {LB_TOKEN}" and LB_TOKEN not in c["url"] + json.dumps(c["params"])
        assert c["headers"]["User-Agent"] == listenbrainz.USER_AGENT
    assert web.sleeps and all(s >= listenbrainz.INTERVAL for s in web.sleeps)  # one request a second at most
    with _ro(owned.data_dir) as c:
        rows = [dict(x) for x in c.execute("SELECT source, started_at, title, album, uri, ms_played, counted FROM listens "
                                           "WHERE id >= 10 ORDER BY id")]
        assert [x["started_at"] for x in rows] == [NEW + 100, NEW + 200, NEW + 300, NEW + 300, NEW + 400, NEW + 500]
        assert rows[-1] == {"source": "listenbrainz", "started_at": NEW + 500, "title": "Coil", "album": "Quiet Engines",
                            "uri": "rec-1", "ms_played": None, "counted": 1}  # a scrobble: no length played
        imp = dict(c.execute("SELECT * FROM history_imports WHERE id = 4").fetchone())
        assert (imp["source"], imp["rows"], imp["added"], imp["note"]) == ("listenbrainz", 6, 6, "user invented lb")
    assert _digest(owned.legacy_db) == legacy_before
    run = own.runs(owned.data_dir, job=playlog.JOB_LISTENBRAINZ)[0]
    assert run["ok"] and "traqfreq-cutover undo 4" in run["undo"] and LB_TOKEN not in json.dumps(run)
    # Again, with one new listen: read from the newest ListenBrainz listen on, one page, nothing counted twice.
    web.calls.clear()
    web.listens.insert(0, _listen(NEW + 600, "Ada Vey", "Coil", "Quiet Engines"))
    again = playlog.import_listenbrainz(owned, "T33 again")
    assert (again["rows"], again["added"]) == (1, 1) and len(_lb_calls(web)) == 1
    assert own.status(owned.data_dir, legacy_db=owned.legacy_db)["cutovers"][0]["switch_off"]["clean"]


def test_rate_limit_headers(owned, web):
    web.listens = [_listen(NEW, "Ada Vey", "Coil")]
    web.lb_answers = [Resp(429, {"code": 429, "error": "Too many requests"}, {"X-RateLimit-Reset-In": "7"}),
                      Resp(503, {}, {}),
                      Resp(200, {"payload": {"listens": web.listens}},
                           {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset-In": "3"})]
    r = playlog.import_listenbrainz(owned, "T33 test")
    assert r["added"] == 1
    assert web.sleeps[:3] == [7.0, 4, 3.0]  # the wait it asks for, a 5xx back-off, then none left: wait for the reset


def test_counted_once_with_lastfm_and_undo_redo_exact(owned, web):
    playlog.reorder(owned, "C1b: traqfreq's order")
    before = _state(owned.data_dir)
    # Last.fm (its manual import) and ListenBrainz scrobble the same play of Coil (40 s apart); Westkreuz only
    # ListenBrainz has.
    web.scrobbles = [(NEW, "Ada Vey", "Coil", "Quiet Engines")]
    web.listens = [_listen(NEW + 40, "Ada Vey", "Coil", "Quiet Engines"),
                   _listen(NEW + 900, "Kollektiv Nord", "Westkreuz", "Ringbahn II")]
    lfm = playlog.import_lastfm(owned, "T33 test")
    out = playlog.after_sync(owned, "T33 test", FakePlex().transport())
    assert [s["step"] for s in out] == ["listenbrainz", "plex"] and all(s["ok"] for s in out)
    lb_import = out[0]["import_id"]
    out = [lfm, *out]
    coil = "SELECT source, counted, dup_of FROM listens WHERE match_key = ? AND started_at >= ? ORDER BY source"
    with _ro(owned.data_dir) as c:
        mk = c.execute("SELECT match_key FROM listens WHERE source = 'listenbrainz' AND title = 'Coil'").fetchone()[0]
        assert [dict(x) for x in c.execute(coil, (mk, NEW))] == [
            {"source": "lastfm", "counted": 1, "dup_of": None},
            {"source": "listenbrainz", "counted": 0, "dup_of": "lastfm"}]
        assert c.execute("SELECT counted FROM listens WHERE source = 'listenbrainz' AND title = 'Westkreuz'").fetchone()[0] == 1
    after = _state(owned.data_dir)
    # Undo the ListenBrainz import: exactly its two listens go; Last.fm's Coil still counts once.
    u = imports.undo(owned, lb_import, "T33 undo")
    assert (u["removed"], u["put_back"]) == (2, 0)
    with _ro(owned.data_dir) as c:
        assert c.execute("SELECT COUNT(*) FROM listens WHERE source = 'listenbrainz'").fetchone()[0] == 0
        assert [dict(x) for x in c.execute(coil, (mk, NEW))] == [{"source": "lastfm", "counted": 1, "dup_of": None}]
    # Redo: back exactly as after the imports.
    d = imports.redo(owned, lb_import, "T33 redo")
    assert (d["put_back"], d["skipped"]) == (2, 0)
    now = _state(owned.data_dir)
    assert now["listens"] == after["listens"] and now["listen_matches"] == after["listen_matches"]
    assert {i["id"]: i for i in imports.listing(owned)["imports"]}[lb_import]["state"] == "redone"
    # Undo all three imports, newest first: the fixture's listens and matches as they were.
    for i in sorted((s["import_id"] for s in out), reverse=True):
        imports.undo(owned, i, "T33 undo all")
    now = _state(owned.data_dir)
    assert now["listens"] == before["listens"] and now["listen_matches"] == before["listen_matches"]


def test_errors_never_show_the_token(owned, web):
    web.lb_answers = [Resp(401, {"code": 401, "error": "Invalid authorization token."}, {})]
    with pytest.raises(playlog.StepFailed, match="ListenBrainz: 401 Invalid authorization token"):
        playlog.import_listenbrainz(owned, "T33 test")
    web.lb_raise = requests.ConnectionError(f"headers {{'Authorization': 'Token {LB_TOKEN}'}}")
    with pytest.raises(playlog.StepFailed) as e:
        playlog.import_listenbrainz(owned, "T33 test")
    assert LB_TOKEN not in str(e.value)
    runs = own.runs(owned.data_dir, job=playlog.JOB_LISTENBRAINZ)
    assert [r["ok"] for r in runs] == [False, False] and LB_TOKEN not in json.dumps(runs)
    # Without a token only public listens are read: no Authorization header at all.
    web.lb_raise, web.calls = None, []
    web.listens = [_listen(NEW, "Ada Vey", "Coil")]
    assert playlog.import_listenbrainz(replace(owned, listenbrainz_token=None), "T33 public")["added"] == 1
    assert "Authorization" not in _lb_calls(web)[0]["headers"]
    # Without a user the chain skips it; asked for by itself, it's refused with the reason.
    bare = replace(owned, listenbrainz_user=None, lastfm_user=None)
    assert [s["step"] for s in playlog.after_sync(bare, "T33 test", FakePlex().transport())] == ["order", "plex"]
    with pytest.raises(playlog.StepRefused, match="TRAQFREQ_LISTENBRAINZ_USER"):
        playlog.import_listenbrainz(bare, "T33 test")


def test_settings_and_api_never_show_the_token(owned, web):
    env = Settings.from_env({"TRAQFREQ_LISTENBRAINZ_USER": " lb ", "TRAQFREQ_LISTENBRAINZ_TOKEN": LB_TOKEN})
    assert env.listenbrainz_user == "lb" and env.listenbrainz_token == LB_TOKEN and LB_TOKEN not in repr(env)
    assert Settings.from_env({}).listenbrainz_user is None
    web.listens = [_listen(NEW, "Ada Vey", "Coil")]
    playlog.import_listenbrainz(owned, "T33 test")
    c = TestClient(create_app(owned))
    body = c.get("/api/cutovers").json()
    assert body["listenbrainz"] == {"user": "invented lb", "token_set": True,
                                    "env": ["TRAQFREQ_LISTENBRAINZ_USER", "TRAQFREQ_LISTENBRAINZ_TOKEN"]}
    listing = c.get("/api/imports").json()
    assert listing["imports"][0]["source"] == "listenbrainz" and listing["imports"][0]["label"] == "ListenBrainz"
    for text in (json.dumps(body), json.dumps(listing)):
        assert LB_TOKEN not in text and LASTFM_KEY not in text and TOKEN not in text


def test_command(owned, web, capsys, monkeypatch):
    for k, v in {"TRAQFREQ_DATA_DIR": owned.data_dir, "TRAQFREQ_LEGACY_DB": owned.legacy_db,
                 "TRAQFREQ_LISTENBRAINZ_USER": "invented lb", "TRAQFREQ_LISTENBRAINZ_TOKEN": LB_TOKEN}.items():
        monkeypatch.setenv(k, str(v))
    web.listens = [_listen(NEW, "Ada Vey", "Coil")]
    assert own.main(["listenbrainz", "--reason", "T33 test"]) == 0
    out = capsys.readouterr().out
    assert json.loads(out)["added"] == 1 and LB_TOKEN not in out
    assert own.main(["listenbrainz", "--reason", " "]) == 1
    assert "a reason is required" in capsys.readouterr().out
