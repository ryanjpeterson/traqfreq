"""T31: the play log (jimbo-dj's Last.fm API and Plex history imports, dedupe and rematch, vendored), MusicBrainz
(jimbo-dj's enricher, vendored) and the nightly run, writing only library.sqlite and only once the plex cut-over is
owned. Plex is test_plexsync's stand-in (httpx.MockTransport); Last.fm and MusicBrainz are stand-ins for
``requests``. Only against the fixture from scripts/make_fixture.py (invented rows)."""

import datetime as dt
import hashlib
import json
import sqlite3
import time
from dataclasses import replace
from zoneinfo import ZoneInfo

import pytest
import requests
from fastapi.testclient import TestClient

from test_plexsync import TOKEN, FakePlex
from traqfreq import nightly, own, playlog, plexsync, scheduler, sources
from traqfreq.app import create_app
from traqfreq.settings import Settings, parse_nightly
from traqfreq.vendor import musicbrainz

LASTFM_KEY = "invented-lastfm-key-7731"
PATH_MAP = ",".join(f"/music/{a}=/srv/music/{a}" for a in ("Kollektiv Nord", "The Paper Lanterns", "Former Band"))
LAST_SCROBBLE = int(dt.datetime(2026, 11, 4, 19, 5, tzinfo=dt.timezone.utc).timestamp())  # the fixture's newest


def _digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _ro(data_dir):
    c = sqlite3.connect(f"file:{own.path(data_dir)}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


class Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


class FakeWeb:
    """Last.fm's user.getrecenttracks and MusicBrainz's lookups, in place of ``requests.Session.request``."""

    def __init__(self, scrobbles=(), lastfm_error=None, raise_with_url=False):
        self.calls: list[dict] = []
        self.scrobbles = list(scrobbles)
        self.lastfm_error = lastfm_error
        self.raise_with_url = raise_with_url

    def __call__(self, session, method, url, params=None, **kw):
        self.calls.append({"method": method, "url": url, "params": dict(params or {}),
                           "headers": dict(session.headers)})
        assert method == "GET"
        if url.startswith("https://ws.audioscrobbler.com/"):
            if self.raise_with_url:
                raise requests.ConnectionError(f"Max retries exceeded with url: /2.0/?api_key={params['api_key']}")
            if self.lastfm_error:
                return Resp(200, {"error": 10, "message": self.lastfm_error})
            since = int(params.get("from", 0))
            tracks = [{"artist": {"#text": a}, "name": t, "album": {"#text": al}, "mbid": "",
                       "date": {"uts": str(at)}} for at, a, t, al in self.scrobbles if at >= since]
            tracks.insert(0, {"artist": {"#text": "Kollektiv Nord"}, "name": "Now Playing", "album": {"#text": ""},
                              "@attr": {"nowplaying": "true"}})
            return Resp(200, {"recenttracks": {"track": tracks, "@attr": {"totalPages": "1"}}})
        if url.startswith("https://musicbrainz.org/ws/2/"):
            kind, mbid = url.rsplit("/", 2)[-2:]
            if mbid.endswith("404"):
                return Resp(404, {})
            if kind == "artist":
                return Resp(200, {"name": f"Artist {mbid[-3:]}", "type": "Group", "country": "DE",
                                  "genres": [{"name": "Black Metal", "count": 5}], "life-span": {"begin": "2015"}})
            return Resp(200, {"title": f"Release {mbid[-3:]}", "date": "2024-03-01", "country": "DE",
                              "label-info": [{"label": {"name": "Spree Tonträger"}}],
                              "release-group": {"id": f"rg-{mbid[-3:]}", "first-release-date": "2024-03-01",
                                                "primary-type": "Album", "genres": [{"name": "black metal", "count": 3}]}})
        raise AssertionError(f"unexpected {url}")


@pytest.fixture
def settings(legacy_db, tmp_path):
    return Settings(data_dir=tmp_path / "data", legacy_db=legacy_db, port=4492, host="127.0.0.1",
                    plex_url="http://plex.test:32400", plex_token=TOKEN, plex_section="Music", plex_path_map=PATH_MAP,
                    lastfm_user="invented-user", lastfm_api_key=LASTFM_KEY)


@pytest.fixture
def owned(settings):
    own.copy(settings.legacy_db, settings.data_dir, "plex", "T31 test")
    return settings


@pytest.fixture
def web(monkeypatch):
    w = FakeWeb()
    monkeypatch.setattr(requests.Session, "request", lambda self, method, url, *a, **kw: w(self, method, url, **kw))
    monkeypatch.setattr(time, "sleep", lambda s: None)  # Last.fm's 0.25 s between pages
    monkeypatch.setattr(musicbrainz, "INTERVAL", 0)
    return w


def test_refused_before_the_copy(settings, web):
    plex = FakePlex()
    with pytest.raises(playlog.StepRefused, match="isn't owned by traqfreq"):
        playlog.import_plex_history(settings, "T31 test", plex.transport())
    with pytest.raises(playlog.StepRefused, match="isn't owned by traqfreq"):
        playlog.import_lastfm(settings, "T31 test")
    with pytest.raises(playlog.StepRefused, match="isn't owned by traqfreq"):
        playlog.enrich(settings, "T31 test")
    out = plexsync.run_all(settings, "T31 test", plex.transport())
    assert out["ok"] is False and "history" not in out  # nothing to import against
    assert not plex.requests and not web.calls  # neither Plex nor the internet is asked
    assert not own.path(settings.data_dir).exists()  # a refusal never creates library.sqlite


def test_plex_history(owned, web):
    before = _digest(owned.legacy_db)
    plex = FakePlex()
    r = playlog.import_plex_history(owned, "T31 test", plex.transport())
    # The fixture's two Plex listens are read again and kept out; 104 and 107 are new; the audiobook isn't read.
    assert (r["rows"], r["added"], r["first_id"], r["last_id"]) == (4, 2, 10, 11)
    hist = [req for req in plex.requests if req.url.path == "/status/sessions/history/all"]
    assert hist and all(req.url.params["librarySectionID"] == "5" for req in hist)
    # from the last Plex listen minus a day, as jimbo-dj asks
    assert int(hist[0].url.params["viewedAt>"]) == 1793564460 - 86400
    assert all(req.method == "GET" and TOKEN not in str(req.url) for req in plex.requests)
    assert _digest(owned.legacy_db) == before  # jimbo-dj's file is never written
    with _ro(owned.data_dir) as c:
        new = [dict(x) for x in c.execute("SELECT source, uri, rating_key, counted, album FROM listens WHERE id >= 10")]
        assert new == [{"source": "plex", "uri": "plex:107", "rating_key": 107, "counted": 1, "album": "Ringbahn II"},
                       {"source": "plex", "uri": "plex:104", "rating_key": 104, "counted": 1, "album": "Low Tide Radio"}]
        imp = dict(c.execute("SELECT * FROM history_imports ORDER BY id DESC LIMIT 1").fetchone())
        assert (imp["id"], imp["source"], imp["rows"], imp["added"]) == (4, "plex", 4, 2)
    run = own.runs(owned.data_dir, job=playlog.JOB_PLEX)[0]
    assert run["ok"] and run["reason"] == "T31 test" and run["counts"]["import_id"] == 4
    assert "ids 10–11" in run["undo"] and "Import 4" in run["undo"]
    # Read again: nothing counts twice.
    again = playlog.import_plex_history(owned, "T31 test again", FakePlex().transport())
    assert again["added"] == 0 and again["first_id"] is None and "added no listens" in own.runs(owned.data_dir)[0]["undo"]
    # The pages see it through the reading connection; jimbo-dj's own file still has its 9 listens.
    conn = own.reader(owned.legacy_db, owned.data_dir)
    try:
        assert conn.execute("SELECT COUNT(*) FROM listens").fetchone()[0] == 11
        assert conn.execute("SELECT COUNT(*) FROM main.listens").fetchone()[0] == 9
    finally:
        conn.close()
    # The switch-off check stays clean: traqfreq's imports write only its own copy.
    assert own.status(owned.data_dir, legacy_db=owned.legacy_db)["cutovers"][0]["switch_off"]["clean"]


def test_plex_wins_over_lastfm_counts_once(owned, web):
    # C1b: a scrobble of the new Plex play of Static Gulls, 2 minutes apart: Plex wins (it's local), the scrobble is
    # kept, not counted. Last.fm is read only when asked (the manual import); the sync doesn't read it.
    web.scrobbles = [(LAST_SCROBBLE, "Nobody Known", "Ghost Song (Live)", ""),  # the newest we have: kept out
                     (1794300120, "The Paper Lanterns", "Static Gulls", "Low Tide Radio"),
                     (1794400000, "Ada Vey", "Coil", "Quiet Engines")]
    lfm = playlog.import_lastfm(owned, "T31 test")
    lf = [c for c in web.calls if "audioscrobbler" in c["url"]]
    assert lf[0]["params"]["from"] == LAST_SCROBBLE + 1 and lf[0]["params"]["user"] == "invented-user"
    assert (lfm["rows"], lfm["added"]) == (2, 2)  # the now-playing row isn't a scrobble
    calls = len(web.calls)
    out = playlog.after_sync(owned, "T31 test", FakePlex().transport())
    assert [s["step"] for s in out] == ["order", "plex"] and all(s["ok"] for s in out)
    assert not [c for c in web.calls[calls:] if "audioscrobbler" in c["url"]]
    with _ro(owned.data_dir) as c:
        gulls = [dict(x) for x in c.execute(
            "SELECT source, counted, dup_of FROM listens WHERE match_key = 'paperlanterns|staticgulls' "
            "AND started_at > 1794000000 ORDER BY source")]
        assert gulls == [{"source": "lastfm", "counted": 0, "dup_of": "plex"},
                         {"source": "plex", "counted": 1, "dup_of": None}]
        assert [r[0] for r in c.execute("SELECT source FROM history_imports WHERE id > 3 ORDER BY id")] == ["lastfm", "plex"]
        assert c.execute("SELECT rating_key FROM listen_matches WHERE match_key = 'paperlanterns|staticgulls'").fetchone()[0] == 104
    runs = own.runs(owned.data_dir)
    assert [r["job"] for r in runs[:3]] == [playlog.JOB_PLEX, playlog.JOB_ORDER, playlog.JOB_LASTFM]
    assert LASTFM_KEY not in json.dumps(runs)


def test_reorder_once_logged(owned):
    # The copy was deduped by jimbo-dj's order (Last.fm first); the first sync counts every listen again by traqfreq's,
    # once, logged with the plays per source before and after. Nothing is added or deleted.
    with _ro(owned.data_dir) as c:
        ids = [r[0] for r in c.execute("SELECT id FROM listens ORDER BY id")]
    r = playlog.reorder(owned, "C1b test")
    assert r["ok"] and r["was"] == ",".join(sources.JIMBODJ_PRIORITY) and r["order"] == sources.order_key()
    assert "from 2025-08-01 Last.fm only where no other source has a listen within 3 h" in r["note"]
    assert sum(r["after"].values()) == r["plays_after"] and "Plex, Spotify, Apple Music, Last.fm" in r["note"]
    run = own.runs(owned.data_dir, job=playlog.JOB_ORDER)[0]
    assert run["ok"] and run["reason"] == "C1b test" and "Nothing was added or deleted" in run["undo"]
    with _ro(owned.data_dir) as c:
        assert [x[0] for x in c.execute("SELECT id FROM listens ORDER BY id")] == ids
        assert c.execute("SELECT value FROM meta WHERE key = 'dedupe_order'").fetchone()[0] == r["order"]
    assert playlog.reorder(owned, "C1b test") is None  # once
    assert len(own.runs(owned.data_dir, job=playlog.JOB_ORDER)) == 1



def test_copy_again_reorders_again(owned):
    # A second copy of plex (after a rollback) brings jimbo-dj's order back with its listens: the copy clears
    # traqfreq's dedupe_order mark, so the next sync dedupes them by traqfreq's order again, once.
    assert playlog.reorder(owned, "C1b test")["ok"]
    own.rollback(owned.data_dir, "plex", "test rollback")
    again = own.copy(owned.legacy_db, owned.data_dir, "plex", "test copy again")
    assert again["check"]["after_copy"] == {"dedupe_order_cleared": sources.order_key()}
    with _ro(owned.data_dir) as c:
        assert c.execute("SELECT value FROM meta WHERE key = 'dedupe_order'").fetchone() is None
    r = playlog.reorder(owned, "C1b test after the copy")
    assert r["ok"] and r["was"] == ",".join(sources.JIMBODJ_PRIORITY) and r["order"] == sources.order_key()
    assert playlog.reorder(owned, "C1b test") is None


def test_lastfm_errors_never_show_the_key(owned, web):
    web.lastfm_error = "Invalid API key - You must be granted a valid key by last.fm"
    with pytest.raises(playlog.StepFailed, match="Last.fm: Invalid API key"):
        playlog.import_lastfm(owned, "T31 test")
    web.lastfm_error, web.raise_with_url = None, True
    with pytest.raises(playlog.StepFailed) as e:
        playlog.import_lastfm(owned, "T31 test")
    assert LASTFM_KEY not in str(e.value)
    runs = own.runs(owned.data_dir, job=playlog.JOB_LASTFM)
    assert [r["ok"] for r in runs] == [False, False] and LASTFM_KEY not in json.dumps(runs)
    # after_sync never reads Last.fm (C1b); without it set up, the import asked for by itself is refused with the reason.
    bare = replace(owned, lastfm_user=None, lastfm_api_key=None)
    assert [s["step"] for s in playlog.after_sync(bare, "T31 test", FakePlex().transport())] == ["order", "plex"]
    with pytest.raises(playlog.StepRefused, match="TRAQFREQ_LASTFM_USER"):
        playlog.import_lastfm(bare, "T31 test")


def test_musicbrainz(owned, web, monkeypatch):
    with pytest.raises(playlog.StepRefused, match="MusicBrainz is off"):
        playlog.enrich(owned, "T31 test")
    monkeypatch.setenv("TRAQFREQ_MUSICBRAINZ", "1")
    plexsync.run(owned, "T31 test", FakePlex().transport())  # brings album 205 with its MusicBrainz release ID
    c = _ro(owned.data_dir)
    todo = musicbrainz.todo(c)
    c.close()
    assert "00000000-0000-4000-8000-000000000205" in todo["release"]
    n = sum(len(v) for v in todo.values())
    r = playlog.enrich(owned, "T31 test")
    assert (r["todo"], r["looked_up"], r["found"], r["left"], r["ok"]) == (n, n, n, 0, True)
    mb = [c for c in web.calls if "musicbrainz" in c["url"]]
    assert len(mb) == n and all(c["headers"]["User-Agent"].startswith("traqfreq/") for c in mb)
    with _ro(owned.data_dir) as c:
        row = dict(c.execute("SELECT * FROM mb_releases WHERE mbid = '00000000-0000-4000-8000-000000000205'").fetchone())
        assert (row["status"], row["title"], row["group_mbid"], json.loads(row["labels"])) == \
            ("ok", "Release 205", "rg-205", ["Spree Tonträger"])
        assert sum(len(v) for v in musicbrainz.todo(c).values()) == 0
    again = playlog.enrich(owned, "T31 test")
    assert again["todo"] == 0 and again["note"] == "Nothing new to look up"
    assert again["ok"] is True and again["found"] == 0  # nothing new isn't a failure (it read as one on the mini)
    assert [r["job"] for r in own.runs(owned.data_dir)[:2]] == [playlog.JOB_MB, playlog.JOB_MB]
    assert playlog.mb_status(owned)["status"]["remaining"] == 0


def test_run_all(owned, web, monkeypatch):
    monkeypatch.setenv("TRAQFREQ_MUSICBRAINZ", "1")
    out = plexsync.run_all(owned, "T31 test", FakePlex().transport())
    assert out["ok"] and out["sync"]["tracks"] == 5
    assert [s["step"] for s in out["history"]] == ["order", "plex"]
    assert out["musicbrainz"]["ok"]
    jobs = [r["job"] for r in reversed(own.runs(owned.data_dir))]
    assert jobs == [plexsync.JOB, playlog.JOB_ORDER, playlog.JOB_PLEX, playlog.JOB_MB]
    # Plex's play of the new track 107 is matched to it, now that the sync brought it in.
    with _ro(owned.data_dir) as c:
        assert c.execute("SELECT rating_key FROM listen_matches WHERE match_key = 'kollektivnord|neuelinie'").fetchone()[0] == 107
    # A failed import doesn't stop the rest, and run_all says so; the order step is done (once) and doesn't run again.
    s = replace(owned, listenbrainz_user="invented-lb")
    monkeypatch.setattr(playlog, "import_listenbrainz", lambda *a: (_ for _ in ()).throw(playlog.StepFailed("down")))
    out = plexsync.run_all(s, "T31 test", FakePlex().transport())
    assert [h["step"] for h in out["history"]] == ["listenbrainz", "plex"]
    assert out["sync"]["ok"] and out["history"][0]["ok"] is False and out["history"][1]["ok"] and out["ok"] is False


def test_nightly(owned, web):
    tz = ZoneInfo("America/Denver")
    at = lambda *a: dt.datetime(*a, tzinfo=tz).timestamp()  # noqa: E731
    assert nightly.next_after("02:00", at(2026, 12, 1, 1, 0), tz) == at(2026, 12, 1, 2, 0)
    assert nightly.next_after("02:00", at(2026, 12, 1, 2, 0), tz) == at(2026, 12, 2, 2, 0)
    assert nightly.next_after("02:00", at(2027, 3, 13, 23, 0), tz) == at(2027, 3, 14, 3, 0)  # 02:00 doesn't exist that night
    s = replace(owned, nightly="02:00")
    copied = own.record(s.data_dir, "plex")["copied_at"]
    first = nightly.next_after("02:00", copied, tz)  # the first 02:00 after the copy
    assert not scheduler.due(replace(s, nightly=None), "sync", first + 9 * 86400, copied)  # TRAQFREQ_NIGHTLY=off
    # First start: nothing overdue until the next 02:00.
    assert not scheduler.due(s, "sync", first - 60, since=copied)
    assert scheduler.due(s, "sync", first, since=copied)
    out = nightly.run_once(s, FakePlex().transport())
    assert out["ok"]
    reasons = {r["job"]: r["reason"] for r in own.runs(s.data_dir)}
    assert reasons == {plexsync.JOB: "Nightly (02:00)", playlog.JOB_ORDER: "Nightly (02:00)",
                       playlog.JOB_PLEX: "Nightly (02:00)"}
    # A missed night runs once when the app is back: before T42 the last nightly run is read from runs.
    with sqlite3.connect(own.path(s.data_dir)) as c:
        c.execute("UPDATE runs SET started_at = ?", (first,))
    assert scheduler.last_at(s, "sync") == first
    assert scheduler.due(s, "sync", first + 86400 + 7 * 3600, since=first + 86400 + 6 * 3600)
    assert not scheduler.due(s, "sync", first + 22 * 3600, since=copied)
    st = nightly.state(s)
    assert (st["at"], st["tz"], st["enabled"]) == ("02:00", "America/Denver", True)


def test_nightly_setting():
    assert parse_nightly(None) is None and parse_nightly("off") is None and parse_nightly("") is None
    assert parse_nightly("2:30") == "02:30"
    with pytest.raises(ValueError):
        parse_nightly("25:00")
    assert Settings.from_env({}).nightly == "02:00"  # jimbo-dj's sync time
    env = Settings.from_env({"TRAQFREQ_NIGHTLY": "off", "TRAQFREQ_LASTFM_USER": "u", "TRAQFREQ_LASTFM_API_KEY": LASTFM_KEY})
    assert env.nightly is None and env.lastfm_user == "u" and LASTFM_KEY not in repr(env)


def test_api_never_shows_the_lastfm_key(owned, web):
    body = TestClient(create_app(owned)).get("/api/cutovers").json()
    assert body["lastfm"] == {"user": "invented-user", "key_set": True,
                              "env": ["TRAQFREQ_LASTFM_USER", "TRAQFREQ_LASTFM_API_KEY"]}
    assert body["musicbrainz"]["enabled"] is False and isinstance(body["musicbrainz"]["status"]["remaining"], int)
    assert body["nightly"]["env"] == "TRAQFREQ_NIGHTLY" and body["nightly"]["enabled"] is False
    text = json.dumps(body)
    assert LASTFM_KEY not in text and TOKEN not in text


def test_commands(owned, web, capsys, monkeypatch):
    # The command reads the environment like the app. No Plex here (it would be a real request), so its step refuses.
    for k, v in {"TRAQFREQ_DATA_DIR": owned.data_dir, "TRAQFREQ_LEGACY_DB": owned.legacy_db,
                 "TRAQFREQ_LASTFM_USER": "invented-user", "TRAQFREQ_LASTFM_API_KEY": LASTFM_KEY}.items():
        monkeypatch.setenv(k, str(v))
    for k in ("TRAQFREQ_PLEX_URL", "TRAQFREQ_PLEX_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    assert own.main(["history", "--reason", "T31 test"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [(s["step"], s["ok"]) for s in out["history"]] == [("order", True), ("plex", False)]
    assert "TRAQFREQ_PLEX_URL" in out["history"][1]["note"] and LASTFM_KEY not in json.dumps(out)
    assert own.main(["musicbrainz", "--reason", "T31 test"]) == 1  # off in tests
    assert "MusicBrainz is off" in capsys.readouterr().out


def test_lastfm_only_fills_gaps_from_august_2025(owned):
    # C1c: from 2025-08-01 a Last.fm listen counts only when no source ahead of it has a listen within 3 h, whatever
    # the song or artist name (a scrobble of a Plex play under another artist name is covered, not counted twice).
    cut = sources._gaps_from_ts()
    plex_at = cut + 30 * 86400
    rows = [("plex", plex_at, 200000, "Chick Corea", "You're Everything", "chickcorea|youreeverything"),
            ("lastfm", plex_at + 2, None, "Return to Forever", "You're Everything", "returntoforever|youreeverything"),
            ("lastfm", plex_at + 2 * 3600, None, "Ada Vey", "Coil", "adavey|coil"),  # same session, other song
            ("lastfm", plex_at + 4 * 3600, None, "Ada Vey", "Quiet", "adavey|quiet"),  # 4 h on: a gap, counts
            ("lastfm", cut - 86400, None, "Ada Vey", "Before", "adavey|before")]  # before the cut: by the order only
    with sqlite3.connect(own.path(owned.data_dir)) as c:
        c.execute("INSERT INTO listens (source, started_at, ms_played, artist, title, match_key) VALUES "
                  "('plex', ?, 200000, 'Someone', 'Earlier', 'someone|earlier')", (cut - 86400 + 60,))
        c.executemany("INSERT INTO listens (source, started_at, ms_played, artist, title, match_key) VALUES (?,?,?,?,?,?)",
                      rows)
        sources.dedupe(c)
        got = {r[0]: (r[1], r[2]) for r in c.execute(
            "SELECT title, counted, dup_of FROM listens WHERE source = 'lastfm' AND title IN "
            "('You''re Everything', 'Coil', 'Quiet', 'Before') AND started_at >= ? - 86400", (cut,))}
    assert got == {"You're Everything": (0, "covered"), "Coil": (0, "covered"), "Quiet": (1, None),
                   "Before": (1, None)}
    conn = own.reader(owned.legacy_db, owned.data_dir)
    try:
        from traqfreq import history

        o = history.overview(conn)
        assert o["not_plays"]["covered"] == 2 and o["adds_up"], o["not_plays"]
        assert {r["title"] for r in history.listens(conn, status="covered")["rows"]} == {"You're Everything", "Coil"}
    finally:
        conn.close()
