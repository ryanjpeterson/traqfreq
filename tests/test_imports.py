"""T32, cut-over 2: history uploads (jimbo-dj's Spotify, Apple Music and Last.fm export readers, vendored) and undo
per import, writing only library.sqlite and only once the plex cut-over is owned. Every export file here is invented
and made in the test; only against the fixture from scripts/make_fixture.py (invented rows)."""

import csv
import hashlib
import io
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from test_plexsync import TOKEN, FakePlex
from traqfreq import imports, own, playlog
from traqfreq.app import create_app
from traqfreq.settings import Settings
from traqfreq.vendor import uploads

PATH_MAP = ",".join(f"/music/{a}=/srv/music/{a}" for a in ("Kollektiv Nord", "The Paper Lanterns", "Former Band"))
IP = "203.0.113.77"  # an invented address (TEST-NET-3): must never reach library.sqlite


def _digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _ro(data_dir):
    c = sqlite3.connect(f"file:{own.path(data_dir)}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def _state(data_dir) -> dict:
    """What undo and redo must restore exactly: every listen, every match and every import row."""
    with _ro(data_dir) as c:
        return {t: sorted(tuple(r) for r in c.execute(f"SELECT * FROM {t}"))
                for t in ("listens", "listen_matches", "history_imports")}


def _listens(data_dir, where="1", args=()):
    with _ro(data_dir) as c:
        return [dict(r) for r in c.execute(f"SELECT * FROM listens WHERE {where} ORDER BY id", args)]


def spotify_file(*plays, video=False) -> tuple[str, bytes]:
    """Extended Streaming History: ts is when the play ended. Fields jimbo-dj never reads are in it on purpose."""
    rows = [{"ts": ts, "ms_played": ms, "master_metadata_track_name": title, "master_metadata_album_artist_name": artist,
             "master_metadata_album_album_name": album, "spotify_track_uri": uri, "ip_addr": IP,
             "platform": "invented-os", "conn_country": "DE"} for ts, ms, artist, title, album, uri in plays]
    rows.append({"ts": "2026-11-20T09:00:00Z", "ms_played": 600000, "master_metadata_track_name": None,
                 "episode_name": "An invented podcast", "ip_addr": IP})  # a podcast: no track name, skipped
    name = "Streaming_History_Video_2026.json" if video else "Streaming_History_Audio_2026.json"
    return name, json.dumps(rows).encode()


SPOTIFY = spotify_file(
    ("2026-11-02T08:14:05Z", 245000, "Paper Lanterns", "Static Gulls (Remastered 2024)", None, "spotify:track:a2"),  # had
    ("2026-11-21T10:04:00Z", 240000, "Ada Vey", "Coil", "Quiet Engines", "spotify:track:c1"),
    ("2026-11-21T10:30:00Z", 200000, "Kollektiv Nord", "Westkreuz", "Ringbahn", "spotify:track:w1"),
)


def lastfm_csv(*rows) -> tuple[str, bytes]:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["uts", "utc_time", "artist", "artist_mbid", "album", "album_mbid", "track", "track_mbid"])
    for uts, artist, album, track in rows:
        w.writerow([uts, "", artist, "", album, "", track, ""])
    return "lastfm-export.csv", out.getvalue().encode()


# 1795255800 = 2026-11-21T10:10:00Z: Spotify's Coil started at 10:00:00, 10 minutes apart: not the same play.
# 1795255500 = 10:05:00: 5 minutes from Spotify's Coil: the same play, and Last.fm wins.
LASTFM = lastfm_csv((1795255500, "Ada Vey", "Quiet Engines", "Coil"), (1795262400, "Static Choir", "", "Signal 9"))


def apple_activity(*plays) -> tuple[str, bytes]:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Song Name", "Artist Name", "Album Name", "Event Start Timestamp", "Event End Timestamp", "Event Type",
                "Media Type", "Play Duration Milliseconds", "IP Address", "Device Identifier"])
    for start, artist, title, album, ms in plays:
        w.writerow([title, artist, album, start, "", "PLAY_END", "AUDIO", ms, IP, "invented-device"])
    return "Apple Music Play Activity.csv", out.getvalue().encode()


def apple_daily(*rows) -> tuple[str, bytes]:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Country", "Track Identifier", "Media type", "Date Played", "Hours", "Play Duration Milliseconds",
                "Source Type", "Play Count", "Skip Count", "Track Description"])
    for day, hours, plays, desc in rows:
        w.writerow(["DE", "1", "AUDIO", day, hours, 400000 * plays, "IPHONE", plays, 0, desc])
    return "Apple Music - Play History Daily Tracks.csv", out.getvalue().encode()


@pytest.fixture
def settings(legacy_db, tmp_path):
    return Settings(data_dir=tmp_path / "data", legacy_db=legacy_db, port=4492, host="127.0.0.1",
                    plex_url="http://plex.test:32400", plex_token=TOKEN, plex_section="Music", plex_path_map=PATH_MAP)


@pytest.fixture
def owned(settings):
    own.copy(settings.legacy_db, settings.data_dir, "plex", "T32 test")
    playlog.reorder(settings, "C1b: traqfreq's order, as the first sync after the copy does")
    return settings


def test_refused_before_the_copy(settings):
    with pytest.raises(playlog.StepRefused, match="isn't owned by traqfreq"):
        imports.upload(settings, "spotify", "T32 test", [SPOTIFY])
    with pytest.raises(playlog.StepRefused, match="isn't owned by traqfreq"):
        imports.undo(settings, 1, "T32 test")
    assert not own.path(settings.data_dir).exists()  # a refusal never creates library.sqlite
    assert imports.listing(settings)["owned"] is False and imports.listing(settings)["imports"] == []


def test_spotify_upload_and_undo(owned):
    legacy_before = _digest(owned.legacy_db)
    before = _state(owned.data_dir)
    with pytest.raises(playlog.StepRefused, match="a reason is required"):
        imports.upload(owned, "spotify", " ", [SPOTIFY])
    r = imports.upload(owned, "spotify", "T32 test", [SPOTIFY, spotify_file(("2026-11-21T11:00:00Z", 90000, "X", "Y",
                                                                              None, "spotify:track:v"), video=True)])
    # jimbo-dj's rules: the podcast isn't a song, the video file isn't read, the play we had already is kept out.
    assert (r["rows"], r["added"], r["import_id"], r["first_id"], r["last_id"]) == (3, 2, 4, 10, 11)
    assert r["files"] == ["Streaming_History_Audio_2026.json", "Streaming_History_Video_2026.json"]
    new = _listens(owned.data_dir, "id >= 10")
    assert [(x["source"], x["title"], x["uri"], x["started_at"]) for x in new] == [
        ("spotify", "Coil", "spotify:track:c1", 1795255200), ("spotify", "Westkreuz", "spotify:track:w1", 1795256800)]
    assert IP.encode() not in own.path(owned.data_dir).read_bytes()  # only the fields jimbo-dj reads are kept
    assert _digest(owned.legacy_db) == legacy_before  # jimbo-dj's file is never written
    run = own.runs(owned.data_dir, job="spotify_upload")[0]
    assert run["ok"] and run["reason"] == "T32 test" and "traqfreq-cutover undo 4" in run["undo"]
    after = _state(owned.data_dir)
    # Read again: nothing counts twice.
    assert imports.upload(owned, "spotify", "T32 again", [SPOTIFY])["added"] == 0
    # Undo takes out exactly its two listens; the listens, matches and import rows are as before (bar the import rows).
    u = imports.undo(owned, 4, "T32 undo")
    assert (u["removed"], u["put_back"]) == (2, 0)
    now = _state(owned.data_dir)
    assert now["listens"] == before["listens"] and now["listen_matches"] == before["listen_matches"]
    assert [i[0] for i in now["history_imports"]] == [1, 2, 3, 4, 5]  # the import row stays, as jimbo-dj wrote it
    with pytest.raises(playlog.StepRefused, match="already undone"):
        imports.undo(owned, 4, "T32 undo twice")
    listing = {i["id"]: i for i in imports.listing(owned)["imports"]}
    assert listing[4]["state"] == "undone" and listing[4]["can_redo"] and listing[4]["aside"] == 2
    # Redo puts them back under their ids: as after the upload.
    d = imports.redo(owned, 4, "T32 redo")
    assert (d["put_back"], d["skipped"]) == (2, 0)
    assert _state(owned.data_dir)["listens"] == after["listens"]
    assert _state(owned.data_dir)["listen_matches"] == after["listen_matches"]
    assert {i["id"]: i for i in imports.listing(owned)["imports"]}[4]["state"] == "redone"
    with pytest.raises(playlog.StepRefused, match="isn't undone"):
        imports.redo(owned, 4, "T32 redo twice")
    assert own.status(owned.data_dir, legacy_db=owned.legacy_db)["cutovers"][0]["switch_off"]["clean"]


def test_lastfm_export_counts_once_and_undo_gives_it_back(owned):
    imports.upload(owned, "spotify", "T32 test", [SPOTIFY])
    coil = lambda: _listens(owned.data_dir, "source = 'spotify' AND uri = 'spotify:track:c1'")[0]  # noqa: E731
    assert (coil()["counted"], coil()["dup_of"]) == (1, None)
    r = imports.upload(owned, "lastfm", "T32 test", [LASTFM])
    assert (r["rows"], r["added"]) == (2, 2)
    # C1b: Spotify is ahead of Last.fm, so the Spotify play keeps counting and the scrobble is its duplicate.
    scrobble = lambda: _listens(owned.data_dir, "source = 'lastfm' AND title = 'Coil'")  # noqa: E731
    assert (coil()["counted"], coil()["dup_of"]) == (1, None)
    assert [(x["counted"], x["dup_of"]) for x in scrobble()] == [(0, "spotify")]
    imports.undo(owned, r["import_id"], "T32 undo")
    assert (coil()["counted"], coil()["dup_of"]) == (1, None) and scrobble() == []  # still counted, once
    imports.redo(owned, r["import_id"], "T32 redo")
    assert (coil()["counted"], coil()["dup_of"]) == (1, None)
    assert [(x["counted"], x["dup_of"]) for x in scrobble()] == [(0, "spotify")]
    with pytest.raises(playlog.StepFailed, match="no scrobbles found"):
        imports.upload(owned, "lastfm", "T32 test", [("empty.csv", b"uts,artist,track\n")])
    assert own.runs(owned.data_dir)[0]["note"].startswith("Failed: ValueError: no scrobbles found")


def test_applemusic_day_summary_then_play_activity(owned):
    before = _state(owned.data_dir)
    daily = imports.upload(owned, "applemusic", "T32 test",
                           [apple_daily(("20261122", "9, 10", 2, "Ada Vey - Coil"))])
    assert daily["added"] == 2 and daily["note"].startswith("2 new listens")
    assert {x["uri"] for x in _listens(owned.data_dir, "source = 'applemusic' AND id >= 10")} == {"daily:20261122"}
    mid = _state(owned.data_dir)
    # Play Activity covers that day: the summary's listens there are taken out (jimbo-dj's _drop_covered_daily).
    act = imports.upload(owned, "applemusic", "T32 test",
                         [apple_activity(("2026-11-22T09:01:00Z", "Ada Vey", "Coil", "Quiet Engines", 402000),
                                         ("2026-11-22T20:00:00Z", "", "Westkreuz", "Ringbahn", 312000))])
    assert act["taken_out"] == 2
    assert not _listens(owned.data_dir, "uri LIKE 'daily:%' AND started_at > 1795000000")
    assert _listens(owned.data_dir, "title = 'Westkreuz' AND source = 'applemusic'")[0]["artist"] == "Kollektiv Nord"
    assert IP.encode() not in own.path(owned.data_dir).read_bytes()
    # The summary's import can't be undone while the later one holds what it took out of it.
    with pytest.raises(playlog.StepRefused, match=f"undo import {act['import_id']} first"):
        imports.undo(owned, daily["import_id"], "T32 undo")
    u = imports.undo(owned, act["import_id"], "T32 undo")
    assert (u["removed"], u["put_back"]) == (2, 2)
    assert _state(owned.data_dir)["listens"] == mid["listens"]  # the summary's listens are back, exactly
    imports.undo(owned, daily["import_id"], "T32 undo")
    assert _state(owned.data_dir)["listens"] == before["listens"]
    # Redo the activity import: its listens back, the summary's (undone) not there to take out.
    r = imports.redo(owned, act["import_id"], "T32 redo")
    assert (r["put_back"], r["removed"]) == (2, 0)


def test_redo_after_the_ids_were_used_again(owned):
    a = imports.upload(owned, "spotify", "T32 test", [SPOTIFY])
    a_rows = {(x["source"], x["started_at"], x["match_key"]) for x in _listens(owned.data_dir, "id >= 10")}
    imports.undo(owned, a["import_id"], "T32 undo")
    b = imports.upload(owned, "lastfm", "T32 test", [LASTFM])
    assert (b["first_id"], b["last_id"]) == (10, 11)  # SQLite gives the freed ids to the next import
    r = imports.redo(owned, a["import_id"], "T32 redo")
    assert (r["put_back"], r["skipped"]) == (2, 0)
    by = {}
    with _ro(owned.data_dir) as c:
        for lid, iid in c.execute("SELECT listen_id, import_id FROM listens_import"):
            by.setdefault(iid, set()).add(lid)
    assert by[b["import_id"]] == {10, 11} and len(by[a["import_id"]]) == 2 and not by[a["import_id"]] & {10, 11}
    # Undo A again: exactly its two listens go; B's stay.
    imports.undo(owned, a["import_id"], "T32 undo again")
    left = {(x["source"], x["started_at"], x["match_key"]) for x in _listens(owned.data_dir)}
    assert not a_rows & left and len(_listens(owned.data_dir, "source = 'lastfm' AND id >= 10")) == 2


def test_jimbo_djs_imports_and_t31s(owned):
    # The fixture's import 1 (Last.fm, by jimbo-dj before the copy) has no record of its listens.
    with pytest.raises(playlog.StepRefused, match="before traqfreq kept a record"):
        imports.undo(owned, 1, "T32 undo")
    with pytest.raises(playlog.StepRefused, match="added no listens"):
        imports.undo(owned, 3, "T32 undo")
    with pytest.raises(playlog.StepRefused, match="no import 99"):
        imports.undo(owned, 99, "T32 undo")
    listing = {i["id"]: i for i in imports.listing(owned)["imports"]}
    assert not listing[1]["can_undo"] and "before traqfreq kept a record" in listing[1]["why_not"]
    # A T31 import (Plex history) made before listens_import existed: filled in from its run, then undone exactly.
    before = _state(owned.data_dir)
    p = playlog.import_plex_history(owned, "T31 import", FakePlex().transport())
    with own.connect(owned.data_dir) as c:
        c.execute("DELETE FROM listens_import")  # as a T31 run left it
    assert {i["id"]: i for i in imports.listing(owned)["imports"]}[p["import_id"]]["can_undo"]
    u = imports.undo(owned, p["import_id"], "T32 undo")
    assert u["removed"] == 2 and _state(owned.data_dir)["listens"] == before["listens"]


def test_vendored_readers_unchanged():
    assert uploads.VENDORED_FROM.startswith("jimbo-dj 1d8a7cb")
    assert uploads.applemusic_kind(["Song Name", "Event Start Timestamp"]) == "activity"
    assert uploads.applemusic_kind(["Track Description", "Date Played"]) == "daily"
    rows = uploads.lastfm_rows("x.csv", b"Band,Album,Song,06 Nov 2026 09:12\n")  # benjaminbenben's: no header
    assert rows == [{"started_at": 1793956320, "artist": "Band", "title": "Song", "album": "Album", "uri": None}]


def test_api_and_command(owned, capsys):
    c = TestClient(create_app(owned))
    assert c.put("/api/imports/files/spotify/Streaming_History_Audio_2026.json", content=SPOTIFY[1]).json() == {
        "stored": "Streaming_History_Audio_2026.json", "bytes": len(SPOTIFY[1])}
    assert c.put("/api/imports/files/spotify/notes.txt", content=b"x").status_code == 409
    assert c.put("/api/imports/files/nowhere/a.json", content=b"[]").status_code == 409
    got = c.get("/api/imports").json()
    assert got["owned"] and got["waiting"]["spotify"][0]["name"] == "Streaming_History_Audio_2026.json"
    assert c.post("/api/imports/spotify", json={}).status_code == 409  # a reason is required
    r = c.post("/api/imports/spotify", json={"reason": "T32 API"}).json()
    assert r["added"] == 2 and r["files"] == ["Streaming_History_Audio_2026.json"]
    assert c.get("/api/imports").json()["waiting"]["spotify"] == []  # the upload is deleted once it's in
    assert c.post("/api/imports/spotify", json={"reason": "T32 API"}).status_code == 409  # nothing waiting
    first = c.get("/api/imports").json()["imports"][0]
    assert (first["id"], first["label"], first["state"], first["listens"], first["can_undo"]) == (4, "Spotify", "done", 2, True)
    assert c.post("/api/imports/4/undo", json={"reason": "T32 API"}).json()["removed"] == 2
    assert c.get("/api/imports").json()["imports"][0]["state"] == "undone"
    assert c.post("/api/imports/1/undo", json={"reason": "T32 API"}).status_code == 409
    assert c.post("/api/imports/4/redo", json={"reason": "T32 API"}).json()["put_back"] == 2
    c.put("/api/imports/files/lastfm/a.csv", content=b"x")
    assert c.delete("/api/imports/files/lastfm").json() == {"cleared": 1}
    # The command (TRAQFREQ_DATA_DIR / TRAQFREQ_LEGACY_DB as the app).
    import os
    path = owned.data_dir / "lastfm-export.csv"
    path.write_bytes(LASTFM[1])
    os.environ.update(TRAQFREQ_DATA_DIR=str(owned.data_dir), TRAQFREQ_LEGACY_DB=str(owned.legacy_db))
    try:
        assert own.main(["upload", "lastfm", str(path), "--reason", "T32 command"]) == 0
        assert json.loads(capsys.readouterr().out)["added"] == 2
        assert own.main(["undo", "5", "--reason", "T32 command"]) == 0
        assert json.loads(capsys.readouterr().out)["removed"] == 2
        assert own.main(["imports"]) == 0
        assert json.loads(capsys.readouterr().out)["imports"][0]["state"] == "undone"
        assert own.main(["undo", "1", "--reason", "T32 command"]) == 1
        assert "refused: import 1" in capsys.readouterr().out
    finally:
        for k in ("TRAQFREQ_DATA_DIR", "TRAQFREQ_LEGACY_DB"):
            os.environ.pop(k, None)
