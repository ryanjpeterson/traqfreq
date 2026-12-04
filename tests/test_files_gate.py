"""T41, P6 cut-over 5: the files' genre tags (only with MUSIC_MOUNT_MODE=rw), the file_tags read and cut-over 5's gate.
Only against the fixture from scripts/make_fixture.py (invented rows), the stand-in Plex in push_fakes
(httpx.MockTransport) and audio files made here in a temporary folder (tiny FLAC files with no audio): never real
music, never a real server."""

import dataclasses
import datetime as dt
import json
import sqlite3
import struct
import subprocess
import time
from dataclasses import replace
from pathlib import Path

import httpx
import mutagen
import pytest
from fastapi.testclient import TestClient

from traqfreq import c5_gate, file_tags, own, push_clients, scheduler, tagfix
from traqfreq.app import create_app
from traqfreq.playlog import StepRefused
from traqfreq.settings import Settings
from traqfreq.vendor import filetags, schedule

from conftest import ROOT, _load_make_fixture
from push_fakes import FakePlexAlbums

REASON = "T41 test"
ENV = {"plex_url": "http://plex.test:32400", "plex_token": "plex-secret"}
ALL = "broad,spelling,case,split,junk"
PLEX = {201: ["Atmospheric Black Metal", "Black Metal", "Metal"], 202: ["Death-Doom Metal", "doom metal"],
        203: ["Lo-Fi Hip Hop", "Soundtrack", "2010s"], 204: ["Punk"]}
# The files made here: the fixture's live tracks of albums 201–203, with their genres (make_fixture.FILE_TAGS, and 105,
# unreadable there, readable here).
FILES = {101: ["Black Metal", "Ambient"], 102: ["Black Metal", "Atmospheric Black Metal"], 103: ["Doom Metal"],
         104: ["Doom Metal", "Drone"], 105: ["Lo-Fi Hip Hop"]}


def make_flac(path: Path, genres: list[str], title: str = "A title") -> None:
    """A tiny valid FLAC file (STREAMINFO only, no audio frames) with a title, an artist and these genres."""
    v = (44100 << 44) | (1 << 41) | (15 << 36)  # 44.1 kHz, stereo, 16 bit, 0 samples
    info = struct.pack(">HH", 4096, 4096) + b"\0" * 6 + v.to_bytes(8, "big") + b"\0" * 16
    path.write_bytes(b"fLaC" + bytes([0x80]) + len(info).to_bytes(3, "big") + info)
    f = mutagen.File(path, easy=True)
    f.add_tags()
    f["title"], f["artist"] = [title], ["Invented Artist"]
    if genres:
        f["genre"] = genres
    f.save()


def genres_of(path: Path) -> list[str]:
    return list((mutagen.File(path, easy=True).tags or {}).get("genre") or [])


@pytest.fixture
def plex(monkeypatch):
    f = FakePlexAlbums(PLEX)
    monkeypatch.setattr(push_clients, "TRANSPORTS", {"plex": httpx.MockTransport(f.handler)})
    return f


@pytest.fixture
def base(tmp_path):
    db = _load_make_fixture().build(tmp_path / "jimbodj.sqlite", analyzer=True)
    return Settings(data_dir=tmp_path / "data", legacy_db=db, port=4492, host="127.0.0.1", **ENV)


def _lib(settings, sql, args=(), write=False):
    conn = sqlite3.connect(own.path(settings.data_dir))
    try:
        out = conn.execute(sql, args).fetchall()
        if write:
            conn.commit()
        return out
    finally:
        conn.close()


@pytest.fixture
def music(tmp_path) -> dict[int, Path]:
    d = tmp_path / "music" / "1"
    d.mkdir(parents=True)
    out = {}
    for rk, g in FILES.items():
        out[rk] = d / f"{rk}.flac"
        make_flac(out[rk], g, title=f"Track {rk}")
    return out


def _point_tracks(s: Settings, music: dict[int, Path]) -> None:
    """traqfreq's copy of tracks (library.sqlite only) pointed at the files made here."""
    conn = sqlite3.connect(own.path(s.data_dir))
    conn.executemany("UPDATE tracks SET local_path = ? WHERE rating_key = ?", [(str(p), rk) for rk, p in music.items()])
    conn.commit()
    conn.close()


@pytest.fixture
def owned(base, plex, music):
    """plex, analysis and tags copied; the tracks' paths at the files made here; the files read once."""
    for name in ("plex", "analysis", "tags"):
        own.copy(base.legacy_db, base.data_dir, name, REASON)
    _point_tracks(base, music)
    file_tags.run(base, "first read")
    return base


def rw(s: Settings) -> Settings:
    return dataclasses.replace(s, music_mount_mode="rw")


def _plan(s, kinds=ALL, albums=None, files=True):
    conn = own.reader(s.legacy_db, s.data_dir)
    try:
        return tagfix.plan(conn, s, kinds, albums, files)
    finally:
        conn.close()


def _apply(s, kinds=ALL, albums=None, files=True, reason=REASON):
    p = _plan(s, kinds, albums, files)
    return p, tagfix.apply(s, {"kinds": kinds, "albums": albums, "files": files, "digest": p["digest"],
                               "reason": reason})


def _writes(plex):
    return [(m, p, f) for m, p, f in plex.requests if m != "GET"]


def _bytes(music):
    return {rk: p.read_bytes() for rk, p in music.items()}


# --- vendored unchanged ---------------------------------------------------------------------------------------------

def test_vendored_filetags_is_jimbodj_whole():
    """vendor/filetags.py is jimbo-dj's filetags.py at 1d8a7cb after its docstring (checked against a copy beside the
    repo when there is one; jimbo-dj is private)."""
    for name in ("scan", "read_genres", "write_genres", "remember", "ensure", "by_album", "stamp", "status", "SCHEMA"):
        assert hasattr(filetags, name)
    jimbodj = ROOT.parent / "jimbo-dj"
    if not (jimbodj / ".git").exists():
        return
    theirs = subprocess.run(["git", "-C", str(jimbodj), "show", "1d8a7cb:src/jimbodj/filetags.py"],
                            capture_output=True, text=True, check=True).stdout
    mine = Path(filetags.__file__).read_text(encoding="utf-8")
    body = theirs[theirs.index('"""', 3) + 3:]
    mine_body = mine[mine.index('"""', 3) + 3:]
    mine_body = mine_body.replace('VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/filetags.py (the whole file)"\n\n', "", 1)
    assert mine_body == body


def test_settings_from_env():
    s = Settings.from_env({})
    assert s.music_mount_mode == "ro" and s.file_tags is True
    s = Settings.from_env({"MUSIC_MOUNT_MODE": "RW", "TRAQFREQ_FILE_TAGS": "off"})
    assert s.music_mount_mode == "rw" and s.file_tags is False
    assert Settings(data_dir=Path("x"), legacy_db=None, port=1, host="h").music_mount_mode == "ro"


# --- the file_tags read -------------------------------------------------------------------------------------------

def test_read_refused_before_the_copy(base, plex, music):
    with pytest.raises(StepRefused, match="isn't owned"):
        file_tags.run(base, REASON)
    own.copy(base.legacy_db, base.data_dir, "plex", REASON)
    with pytest.raises(StepRefused, match="file_tags job is still the one"):
        file_tags.run(base, REASON)
    assert _lib(base, "SELECT ok, reason FROM runs WHERE job = 'file_tags'") == [(0, REASON)]
    with pytest.raises(StepRefused, match="reason"):
        file_tags.run(base, " ")


def test_read_fills_file_tags_and_never_writes_a_file(base, plex, music):
    for name in ("plex", "tags"):
        own.copy(base.legacy_db, base.data_dir, name, REASON)
    _point_tracks(base, music)
    before = _bytes(music)
    r = file_tags.run(rw(base), "read now")  # even with the mount read and write, the read writes no file
    assert r["counts"]["read"] == 5 and r["counts"]["failed"] == 0 and r["counts"]["files"] == 5
    assert _bytes(music) == before
    got = {rk: json.loads(g) for rk, g, e in _lib(base, "SELECT rating_key, genres, error FROM file_tags") if e is None}
    assert got == FILES
    # what the reading connection sees is traqfreq's copy (the audit's source)
    conn = own.reader(base.legacy_db, base.data_dir)
    assert conn.execute("SELECT genres FROM file_tags WHERE rating_key = 105").fetchone()[0] == '["Lo-Fi Hip Hop"]'
    conn.close()
    # jimbo-dj's side is untouched (it's read-only to traqfreq anyway)
    jd = sqlite3.connect(base.legacy_db)
    assert jd.execute("SELECT error FROM file_tags WHERE rating_key = 105").fetchone()[0] == "unreadable"
    jd.close()
    # again: nothing changed, nothing read; a file changed is read again
    assert file_tags.run(base, "again")["counts"]["read"] == 0
    time.sleep(1.1)
    make_flac(music[104], ["Drone"])
    r = file_tags.run(base, "again")
    assert r["counts"]["read"] == 1
    assert json.loads(_lib(base, "SELECT genres FROM file_tags WHERE rating_key = 104")[0][0]) == ["Drone"]
    run = own.runs(base.data_dir, 1, job="file_tags")[0]
    assert run["ok"] and run["reason"] == "again" and "Nothing to undo" in run["undo"]


def test_read_refused_when_the_music_isnt_mounted(base, plex, music, tmp_path):
    for name in ("plex", "tags"):
        own.copy(base.legacy_db, base.data_dir, name, REASON)
    _point_tracks(base, {rk: tmp_path / "nowhere" / p.name for rk, p in music.items()})
    rows = _lib(base, "SELECT * FROM file_tags ORDER BY rating_key")
    with pytest.raises(StepRefused, match="aren't mounted.*MUSIC_DIR_1"):
        file_tags.run(base, REASON)
    assert _lib(base, "SELECT * FROM file_tags ORDER BY rating_key") == rows  # nothing overwritten as "missing"
    assert own.runs(base.data_dir, 1, job="file_tags")[0]["ok"] is False
    # one file missing of five is jimbo-dj's "missing" row, not a refusal
    _point_tracks(base, music)
    music[101].unlink()
    r = file_tags.run(base, REASON)
    assert r["counts"]["failed"] == 1
    assert _lib(base, "SELECT error FROM file_tags WHERE rating_key = 101")[0][0].startswith("missing")


def test_read_schedule_and_thread_switch(owned, monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    monkeypatch.delenv("SCHEDULE_FILE_TAGS", raising=False)
    copied = own.record(owned.data_dir, "tags")["copied_at"]
    nxt = schedule.next_after("file_tags", copied)
    assert dt.datetime.fromtimestamp(nxt, dt.timezone.utc).strftime("%H:%M") == "02:45"
    on = replace(owned, file_tags=True)
    assert not scheduler.due(owned, "file_tags", nxt + 1, copied)  # TRAQFREQ_FILE_TAGS=off
    assert not scheduler.due(on, "file_tags", nxt - 1, copied)
    assert scheduler.due(on, "file_tags", nxt + 1, copied)
    r = scheduler.run_due(on, nxt + 1, copied)
    assert [x["job"] for x in r] == ["file_tags"] and r[0]["ok"]
    assert own.runs(owned.data_dir, 1, job="file_tags")[0]["reason"].startswith("Scheduled")
    assert scheduler.last_at(on, "file_tags") == nxt + 1
    assert not scheduler.due(on, "file_tags", nxt + 60, copied)  # ran: next is tomorrow
    assert scheduler.due(on, "file_tags", nxt + 86400 + 1, copied)  # missed while down: runs once
    assert scheduler.start(on) is False  # the scheduler off for a Settings made in code: no thread
    st = file_tags.state(owned)
    assert st["owned"] and st["when"] == "Every day at 02:45" and st["status"]["read"] == 5 and st["files"]["mode"] == "ro"


# --- Fix in Plex with the files too ---------------------------------------------------------------------------------

def test_plan_lists_the_files(owned):
    p = _plan(owned)
    assert p["files_asked"] and p["file_count"] == 3 and p["files_unread"] == 0
    by = {f["rating_key"]: f for it in p["items"] for f in it["files"]}
    assert by[103]["before"] == ["Doom Metal"] and by[103]["after"] == ["Doom Metal", "Metal"]
    assert by[104]["after"] == ["Doom Metal", "Drone", "Metal"]
    assert by[105]["before"] == ["Lo-Fi Hip Hop"] and by[105]["after"] == ["Lo-Fi Hip Hop", "Hip Hop"]
    assert not p["can_apply"] and "MUSIC_MOUNT_MODE=ro" in p["files"]["why"]
    assert _plan(rw(owned))["can_apply"]
    # Files too changes the digest; without it the digest is T40's
    assert p["digest"] != _plan(owned, files=False)["digest"]
    assert _plan(owned, files=False)["files_note"]


def test_read_only_mount_refuses_every_file_write(owned, plex, music):
    before = _bytes(music)
    with pytest.raises(StepRefused, match="MUSIC_MOUNT_MODE=ro"):
        _apply(owned)
    assert _bytes(music) == before and _writes(plex) == []  # nothing written anywhere, Plex included
    run = own.runs(owned.data_dir, 1, job="tag_fix")[0]
    assert not run["ok"] and "MUSIC_MOUNT_MODE=ro" in run["note"]
    # without the files, Plex can still be fixed and no file is touched
    _, r = _apply(owned, files=False)
    assert r["applied"] == 2 and r["files"] == 0 and _bytes(music) == before


def test_files_need_the_analysis_cutover(base, plex, music):
    for name in ("plex", "tags"):
        own.copy(base.legacy_db, base.data_dir, name, REASON)
    _point_tracks(base, music)
    file_tags.run(base, REASON)
    with pytest.raises(StepRefused, match="analysis cut-over"):
        _apply(rw(base))
    assert _writes(plex) == []


def test_apply_writes_only_the_genre_tag_and_keeps_the_analysis(owned, plex, music):
    s = rw(owned)
    _lib(s, "UPDATE analysis SET file_size = 1 WHERE rating_key = 103", write=True)  # so the retag is recorded
    p, r = _apply(s)
    assert r["applied"] == 2 and r["files"] == 3 and r["failed"] == [] and r["files_error"] is None
    assert genres_of(music[103]) == ["Doom Metal", "Metal"]
    assert genres_of(music[104]) == ["Doom Metal", "Drone", "Metal"]
    assert genres_of(music[105]) == ["Lo-Fi Hip Hop", "Hip Hop"]
    assert genres_of(music[101]) == FILES[101] and genres_of(music[102]) == FILES[102]  # album 201: not in the plan
    for rk in (103, 104, 105):  # every other tag stays
        tg = mutagen.File(music[rk], easy=True)
        assert tg["title"] == [f"Track {rk}"] and tg["artist"] == ["Invented Artist"]
    edits = _lib(s, "SELECT rating_key, before, after FROM tag_file_edits WHERE batch = ? ORDER BY rating_key",
                 (r["batch"],))
    assert [(k, json.loads(b), json.loads(a)) for k, b, a in edits] == [
        (103, ["Doom Metal"], ["Doom Metal", "Metal"]), (104, ["Doom Metal", "Drone"], ["Doom Metal", "Drone", "Metal"]),
        (105, ["Lo-Fi Hip Hop"], ["Lo-Fi Hip Hop", "Hip Hop"])]
    # remembered, so the next read doesn't read them again; the retag isn't analysed again
    assert json.loads(_lib(s, "SELECT genres FROM file_tags WHERE rating_key = 103")[0][0]) == ["Doom Metal", "Metal"]
    assert file_tags.run(owned, "after the fix")["counts"]["read"] == 0
    assert _lib(s, "SELECT rating_key FROM retagged WHERE rating_key = 103")
    log = _lib(s, "SELECT counts, digest FROM tag_log WHERE action = 'apply'")[0]
    assert json.loads(log[0])["files"] == 3 and log[1] == p["digest"]
    assert plex.albums[202]["genres"] == ["Death-Doom Metal", "Doom Metal", "Metal"]
    b = tagfix.batches(s)["batches"][0]
    assert b["files"] == 3 and b["files_standing"] == 3 and b["undo"]


def test_a_file_changed_since_the_preview_refuses_the_batch(owned, plex, music):
    s = rw(owned)
    p = _plan(s)
    make_flac(music[104], ["Shoegaze"])
    before = _bytes(music)
    with pytest.raises(StepRefused, match="1 files changed since.*104.flac has Shoegaze now"):
        tagfix.apply(s, {"kinds": ALL, "files": True, "digest": p["digest"], "reason": REASON})
    assert _bytes(music) == before and _writes(plex) == []
    # read again: the plan follows (its digest changed), and the batch goes through
    file_tags.run(s, REASON)
    with pytest.raises(StepRefused, match="preview again"):
        tagfix.apply(s, {"kinds": ALL, "files": True, "digest": p["digest"], "reason": REASON})
    _, r = _apply(s)
    assert r["files"] == 3 and genres_of(music[104]) == ["Shoegaze", "Metal"]


def test_unread_files_refuse_the_batch(owned, plex, music):
    s = rw(owned)
    _lib(s, "DELETE FROM file_tags WHERE rating_key = 105", write=True)
    p = _plan(s)
    assert p["files_unread"] == 1 and not p["can_apply"]
    with pytest.raises(StepRefused, match="1 of the batch's files haven't been read"):
        tagfix.apply(s, {"kinds": ALL, "files": True, "digest": p["digest"], "reason": REASON})
    assert _writes(plex) == []


def test_the_guarded_writer_refuses_anything_unpreviewed(owned, music):
    s = rw(owned)
    w = tagfix._guarded(s, {str(music[103]): ["Doom Metal", "Metal"]})
    before = _bytes(music)
    with pytest.raises(PermissionError, match="isn't a file this batch previewed"):
        w(str(music[104]), ["Doom Metal", "Metal"])
    with pytest.raises(PermissionError, match="isn't what the preview said"):
        w(str(music[103]), ["Something Else"])
    with pytest.raises(PermissionError, match="read-only"):
        tagfix._guarded(owned, {str(music[103]): ["Doom Metal", "Metal"]})(str(music[103]), ["Doom Metal", "Metal"])
    assert _bytes(music) == before
    w(str(music[103]), ["Doom Metal", "Metal"])
    assert genres_of(music[103]) == ["Doom Metal", "Metal"]


def test_undo_puts_files_and_plex_back_and_says_so(owned, plex, music):
    s = rw(owned)
    _, r = _apply(s)
    with pytest.raises(StepRefused, match="can't be put back now"):  # mount back to read-only: refused, nothing undone
        tagfix.undo(owned, r["batch"], REASON)
    u = tagfix.undo(s, r["batch"], "put back")
    assert u["undone"] == 2 and u["files"] == 3 and u["failed"] == []
    assert {rk: genres_of(p) for rk, p in music.items()} == FILES
    assert {k: a["genres"] for k, a in plex.albums.items()} == PLEX and not any(a["locked"] for a in plex.albums.values())
    assert u["afterwards"]["same"] and u["counts"]["files_same"] == 3 and u["counts"]["albums_same"] == 2
    b = tagfix.batches(s)["batches"][0]
    assert b["files_standing"] == 0 and b["standing"] == 0 and b["undo"] is None


def test_undo_says_when_plex_differs_afterwards(owned, plex, music):
    s = rw(owned)
    _, r = _apply(s, files=False)
    plex.albums[203]["genres"].append("Jazz")  # changed in Plex by hand since: the undo keeps it, and says so
    u = tagfix.undo(s, r["batch"], "put back")
    assert not u["afterwards"]["same"]
    assert u["afterwards"]["albums_differ"][0]["album_key"] == 203


def test_jimbodj_batch_with_files_undone_with_rw(base, plex, music):
    jd = sqlite3.connect(base.legacy_db)
    from traqfreq.vendor import tagwrite
    jd.executescript(tagwrite.SCHEMA)
    jd.execute("INSERT INTO tag_edits (batch, album_key, title, artist, kinds, before, after, was_locked, applied_at) "
               "VALUES ('jd0001', 201, 'Ringbahn', 'Kollektiv Nord', '[\"broad\"]', "
               "'[\"Atmospheric Black Metal\", \"Black Metal\"]', '[\"Atmospheric Black Metal\", \"Black Metal\", "
               "\"Metal\"]', 0, 1790000000)")
    jd.execute("INSERT INTO tag_file_edits (batch, album_key, rating_key, path, before, after, applied_at) VALUES "
               "('jd0001', 201, 101, ?, '[\"Black Metal\"]', '[\"Black Metal\", \"Ambient\"]', 1790000000)",
               (str(music[101]),))
    jd.commit()
    jd.close()
    for name in ("plex", "analysis", "tags"):
        own.copy(base.legacy_db, base.data_dir, name, REASON)
    _point_tracks(base, music)
    u = tagfix.undo(rw(base), "jd0001", "undo jimbo-dj's")
    assert u["files"] == 1 and genres_of(music[101]) == ["Black Metal"]
    assert plex.albums[201]["genres"] == ["Atmospheric Black Metal", "Black Metal"]


def test_rollback_undoes_file_batches_first(owned, plex, music, monkeypatch, capsys):
    s = rw(owned)
    _apply(s)
    for k, v in {"TRAQFREQ_DATA_DIR": str(s.data_dir), "TRAQFREQ_LEGACY_DB": str(s.legacy_db),
                 "TRAQFREQ_PLEX_URL": ENV["plex_url"], "TRAQFREQ_PLEX_TOKEN": ENV["plex_token"]}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("MUSIC_MOUNT_MODE", "ro")
    assert own.main(["rollback", "tags", "--reason", "back"]) == 1  # files can't be put back on a read-only mount
    assert "couldn't be undone" in capsys.readouterr().out and own.record(s.data_dir, "tags")["state"] == own.OWNED
    monkeypatch.setenv("MUSIC_MOUNT_MODE", "rw")
    assert own.main(["rollback", "tags", "--reason", "back"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["batches"]["undone"][0]["files"] == 3 and out["state"] == own.ROLLED_BACK
    assert {rk: genres_of(p) for rk, p in music.items()} == FILES
    assert {k: a["genres"] for k, a in plex.albums.items()} == PLEX


def test_file_tags_command(owned, monkeypatch, capsys):
    monkeypatch.setenv("TRAQFREQ_DATA_DIR", str(owned.data_dir))
    monkeypatch.setenv("TRAQFREQ_LEGACY_DB", str(owned.legacy_db))
    assert own.main(["file-tags", "--reason", "by hand"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True


# --- the gate -------------------------------------------------------------------------------------------------------

P4_OK = {"passed": True, "checks": [{"check": c, "passed": True} for c in ("ladder", "tracks", "audit")]}


def _week_of_reads(s, now, skip=()):
    copied = own.record(s.data_dir, "tags")["copied_at"]
    conn = sqlite3.connect(own.path(s.data_dir))
    for i in range(1, 8):
        if i in skip:
            continue
        conn.execute("INSERT INTO runs (job, started_at, seconds, ok, counts, note, reason, undo) VALUES "
                     "('file_tags', ?, 1, 1, '{}', 'read', 'Scheduled', 'none')", (max(now - i * 86400, copied + i),))
    conn.commit()
    conn.close()


def _backdate(s, days=8):
    conn = sqlite3.connect(own.path(s.data_dir))
    conn.execute("UPDATE cutovers SET copied_at = copied_at - ? WHERE name = 'tags'", (days * 86400,))
    conn.commit()
    conn.close()


def test_gate_passes_on_a_simulated_week(owned, plex, music):
    s = dataclasses.replace(rw(owned), tz="UTC")
    _backdate(s)
    now = time.time()
    _week_of_reads(s, now)
    _, r = _apply(s)
    tagfix.undo(s, r["batch"], "the gate's undo")
    g = c5_gate.check(s, now, P4_OK)
    assert g["passed"], g
    b = next(c for c in g["checks"] if c["id"] == "batch")
    assert b["rows"][0]["same"] and b["rows"][0]["files"] == 3 and b["with_files"] == 1


def test_gate_names_what_fails(owned, plex):
    s = dataclasses.replace(owned, tz="UTC")
    now = time.time()
    _week_of_reads(s, now, skip=(3,))
    _apply(s, files=False)  # applied, never undone
    jd = sqlite3.connect(s.legacy_db)  # jimbo-dj's file_tags job left on
    jd.execute("UPDATE file_tags SET read_at = ? WHERE rating_key = 101", (int(now) + 5,))
    jd.commit()
    jd.close()
    g = c5_gate.check(s, now, {"passed": False, "checks": [{"check": "audit", "passed": False}]})
    by = {c["id"]: c for c in g["checks"]}
    assert not g["passed"] and not by["week"]["passed"] and "file_tags" in by["week"]["moved"]
    assert not by["file_tags"]["passed"] and len(by["file_tags"]["missing"]) >= 1
    assert not by["batch"]["passed"] and by["batch"]["not_undone"] == 1
    assert not by["p4"]["passed"] and by["p4"]["failed"] == ["audit"]
    assert c5_gate.check(s, now, None)["passed"] is False  # P4 not checked: not passed


def test_gate_script_report():
    import importlib.util
    spec = importlib.util.spec_from_file_location("c5_gate_script", ROOT / "scripts" / "c5_gate.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    g = {"copied_at": "2026-12-01T00:00:00+00:00", "week": False, "passed": False, "checks": [
        {"id": "week", "passed": False, "state": "owned", "moved": [], "missed": 0, "days": 2.0},
        {"id": "file_tags", "passed": False, "ok_days": ["2026-12-02"], "missing": ["2026-12-01"], "failed": [], "runs": 1,
         "last": None},
        {"id": "batch", "passed": True, "applied": 1, "undone": 1, "not_undone": 0, "with_files": 0,
         "rows": [{"batch": "abc", "albums": 2, "files": 0, "same": True, "passed": True, "albums_differ": [],
                   "files_differ": []}]},
        {"id": "p4", "passed": True, "failed": [], "checks": []}]}
    out = m.report(g)
    assert "Cut-over 5 gate" in out and "1 of 7 days" in out and "batch abc" in out and out.endswith("NOT PASSED")


# --- the API ----------------------------------------------------------------------------------------------------------

def test_api(owned, plex, music, base):
    c = TestClient(create_app(rw(owned)))
    st = c.get("/api/tags/files").json()
    assert st["owned"] and st["files"]["writable"] and st["status"]["read"] == 5
    assert c.post("/api/tags/files/run", json={}).status_code == 409  # no reason
    assert c.post("/api/tags/files/run", json={"reason": "from the page"}).json()["ok"]
    p = c.get("/api/tags/fix/plan", params={"kinds": ALL, "files": "1"}).json()
    assert p["file_count"] == 3 and p["can_apply"]
    r = c.post("/api/tags/fix/apply", json={"kinds": ALL, "files": True, "digest": p["digest"], "reason": "x"}).json()
    assert r["files"] == 3
    assert c.post(f"/api/tags/fix/batches/{r['batch']}/undo", json={"reason": "x"}).json()["files"] == 3
    g = c.get("/api/tags/gate").json()
    assert {x["id"] for x in g["checks"]} == {"week", "file_tags", "batch", "p4"}
    assert next(x for x in g["checks"] if x["id"] == "batch")["passed"]
    assert next(x for x in g["checks"] if x["id"] == "p4")["passed"] is not None  # run here, through the reading connection
    assert "plex-secret" not in json.dumps(g) + json.dumps(st)


def test_api_before_the_copy(base, plex):
    c = TestClient(create_app(base))
    assert c.get("/api/tags/gate").status_code == 409
    assert c.post("/api/tags/files/run", json={"reason": "x"}).status_code == 409
    assert c.get("/api/tags/files").json()["owned"] is False
