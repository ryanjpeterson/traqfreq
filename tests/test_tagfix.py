"""T40, P6 cut-over 5: the tags copy and Fix in Plex for albums' genre fields (plan, apply, undo, rollback). Only against
the fixture from scripts/make_fixture.py (invented rows) and the stand-in Plex in push_fakes (httpx.MockTransport):
never a real server."""

import json
import sqlite3
import subprocess
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from traqfreq import own, push_clients, tagfix
from traqfreq.app import create_app
from traqfreq.playlog import StepRefused
from traqfreq.reading import ServerError
from traqfreq.settings import Settings
from traqfreq.vendor import tagwrite

from conftest import ROOT, _load_make_fixture
from push_fakes import FakePlexAlbums

REASON = "T40 test"
ENV = {"plex_url": "http://plex.test:32400", "plex_token": "plex-secret"}
ALL = "broad,spelling,case,split,junk"
# The fixture's albums as Plex has them (make_fixture.TAGS): 202 and 203 have fixes, 201 and 204 none.
PLEX = {201: ["Atmospheric Black Metal", "Black Metal", "Metal"], 202: ["Death-Doom Metal", "doom metal"],
        203: ["Lo-Fi Hip Hop", "Soundtrack", "2010s"], 204: ["Punk"]}


@pytest.fixture
def plex(monkeypatch):
    f = FakePlexAlbums(PLEX)
    monkeypatch.setattr(push_clients, "TRANSPORTS", {"plex": httpx.MockTransport(f.handler)})
    return f


@pytest.fixture
def base(tmp_path):
    db = _load_make_fixture().build(tmp_path / "jimbodj.sqlite")
    return Settings(data_dir=tmp_path / "data", legacy_db=db, port=4492, host="127.0.0.1", **ENV)


@pytest.fixture
def owned(base, plex):
    own.copy(base.legacy_db, base.data_dir, "plex", REASON)
    own.copy(base.legacy_db, base.data_dir, "tags", REASON)
    return base


def _lib(settings, sql, args=()):
    conn = sqlite3.connect(own.path(settings.data_dir))
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def _plan(s, kinds=ALL, albums=None):
    conn = own.reader(s.legacy_db, s.data_dir)
    try:
        return tagfix.plan(conn, s, kinds, albums)
    finally:
        conn.close()


def _apply(s, kinds=ALL, albums=None, reason=REASON):
    p = _plan(s, kinds, albums)
    return p, tagfix.apply(s, {"kinds": kinds, "albums": albums, "digest": p["digest"], "reason": reason})


def _writes(plex):
    return [(m, p, f) for m, p, f in plex.requests if m != "GET"]


def _jd_batch(db: Path, files: bool = False) -> None:
    """jimbo-dj's own Fix in Plex log in its database (invented): one batch on Ringbahn (201), as tagwrite.ensure makes
    the tables; with ``files``, one file changed too."""
    c = sqlite3.connect(db)
    c.executescript(tagwrite.SCHEMA)
    c.execute("INSERT INTO tag_edits (batch, album_key, title, artist, kinds, before, after, was_locked, applied_at) "
              "VALUES ('jd0001', 201, 'Ringbahn', 'Kollektiv Nord', '[\"broad\"]', '[\"Black Metal\"]', "
              "'[\"Atmospheric Black Metal\", \"Black Metal\", \"Metal\"]', 0, 1790000000)")
    if files:
        c.execute("INSERT INTO tag_file_edits (batch, album_key, rating_key, path, before, after, applied_at) VALUES "
                  "('jd0001', 201, 101, '/music/a.flac', '[\"Black Metal\"]', '[\"Black Metal\", \"Metal\"]', 1790000000)")
    c.commit()
    c.close()


# --- vendored unchanged ---------------------------------------------------------------------------------------------

def test_vendored_tagwrite_is_jimbodj_whole():
    """vendor/tagwrite.py is jimbo-dj's tagwrite.py at 1d8a7cb after its docstring, but for the one import line (checked
    against a copy beside the repo when there is one; jimbo-dj is private)."""
    for name in ("apply", "undo", "ensure", "batches", "plan", "proposal", "SCHEMA"):
        assert hasattr(tagwrite, name)
    jimbodj = ROOT.parent / "jimbo-dj"
    if not (jimbodj / ".git").exists():
        return
    theirs = subprocess.run(["git", "-C", str(jimbodj), "show", "1d8a7cb:src/jimbodj/tagwrite.py"],
                            capture_output=True, text=True, check=True).stdout
    mine = Path(tagwrite.__file__).read_text(encoding="utf-8")
    body = theirs[theirs.index('"""', 3) + 3:].replace("from .tags import KINDS, norm", "from .jimbodj_tags import KINDS, norm")
    mine_body = mine[mine.index('"""', 3) + 3:]
    mine_body = mine_body.replace('\nVENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/tagwrite.py (the whole file)"\n', "", 1)
    assert mine_body == body


# --- the copy ---------------------------------------------------------------------------------------------------------

def test_tags_copy_needs_plex_and_makes_the_logs(base, plex):
    with pytest.raises(own.CutoverError, match="needs the plex cut-over"):
        own.copy(base.legacy_db, base.data_dir, "tags", REASON)
    own.copy(base.legacy_db, base.data_dir, "plex", REASON)
    rec = own.copy(base.legacy_db, base.data_dir, "tags", REASON)
    assert rec["state"] == own.OWNED
    assert rec["check"]["tables"]["file_tags"]["jimbodj"] == 5 and rec["check"]["tables"]["file_tags"]["only_jimbodj"] == 0
    assert rec["check"]["after_copy"] == {"made": ["tag_edits", "tag_file_edits"], "copied": []}
    tables, _ = own.owned(base.data_dir)
    assert {"file_tags", "tag_edits", "tag_file_edits"} <= set(tables)
    conn = own.reader(base.legacy_db, base.data_dir)
    assert conn.execute("SELECT COUNT(*) FROM tag_edits").fetchone()[0] == 0  # traqfreq's (empty) log, not jimbo-dj's
    conn.close()
    sw = own.status(base.data_dir, legacy_db=base.legacy_db)
    tags_rec = next(c for c in sw["cutovers"] if c["name"] == "tags")
    assert tags_rec["switch_off"]["clean"]
    assert plex.requests == []  # the copy asks Plex nothing


def test_copy_of_jimbodj_batches_and_switch_off(base, plex):
    _jd_batch(base.legacy_db)
    own.copy(base.legacy_db, base.data_dir, "plex", REASON)
    rec = own.copy(base.legacy_db, base.data_dir, "tags", REASON)
    assert rec["check"]["tables"]["tag_edits"] == {"jimbodj": 1, "traqfreq": 1, "only_jimbodj": 0, "only_traqfreq": 0}
    assert rec["check"]["after_copy"] == {"made": [], "copied": ["tag_edits", "tag_file_edits"]}
    assert rec["stamp"]["last_tag_edit_at"] == 1790000000
    # jimbo-dj undoes its batch after the switch-off: only undone_at moves, the mark catches it
    c = sqlite3.connect(base.legacy_db)
    c.execute("UPDATE tag_edits SET undone_at = 1999999999")
    c.execute("INSERT INTO file_tags VALUES (106, NULL, NULL, '[\"Drone\"]', 1999999999, NULL)")
    c.commit()
    c.close()
    rec = next(r for r in own.status(base.data_dir, legacy_db=base.legacy_db)["cutovers"] if r["name"] == "tags")
    so = rec["switch_off"]
    assert not so["clean"] and so["marks"]["last_tag_edit_at"]["moved"]
    ft = next(t for t in so["tables"] if t["table"] == "file_tags")
    assert ft["new"] == 1 and ft["examples"][0]["rating_key"] == 106


# --- before the copy ------------------------------------------------------------------------------------------------

def test_refused_before_the_copy(base, plex):
    p = _plan(base)
    assert not p["owned"] and not p["can_apply"] and p["albums"] == 2 and p["digest"]
    with pytest.raises(StepRefused, match="isn't owned"):
        tagfix.apply(base, {"kinds": ALL, "digest": p["digest"], "reason": REASON})
    own.copy(base.legacy_db, base.data_dir, "plex", REASON)
    with pytest.raises(StepRefused, match="isn't owned"):
        tagfix.apply(base, {"kinds": ALL, "digest": p["digest"], "reason": REASON})
    with pytest.raises(StepRefused, match="isn't owned"):
        tagfix.undo(base, "x", REASON)
    assert _lib(base, "SELECT ok FROM runs WHERE job = 'tag_fix'")[-1][0] == 0
    assert plex.requests == []  # Plex was asked nothing
    c = TestClient(create_app(base))
    assert c.post("/api/tags/fix/apply", json={"kinds": ALL, "digest": p["digest"], "reason": "x"}).status_code == 409
    assert c.get("/api/tags/fix/batches").json()["owned"] is False
    assert c.get("/api/tags/proposals").json()["fix_in_plex"]["where"] == "jimbo-dj"


# --- plan and apply -----------------------------------------------------------------------------------------------

def test_apply_changes_only_album_genre_fields_and_locks(owned, plex):
    p, r = _apply(owned)
    assert r["applied"] == 2 and r["skipped"] == [] and r["failed"] == [] and r["batch"] and r["files"] == 0
    assert plex.albums[202]["genres"] == ["Death-Doom Metal", "Doom Metal", "Metal"] and plex.albums[202]["locked"]
    assert plex.albums[203]["genres"] == ["Lo-Fi Hip Hop", "Soundtrack", "Hip Hop"] and plex.albums[203]["locked"]
    assert plex.albums[201]["genres"] == PLEX[201] and not plex.albums[201]["locked"]  # not in the plan: untouched
    for method, path, fields in _writes(plex):  # every write: plexapi's album edit, the genre field only
        assert method == "PUT" and path == "/library/sections/3/all"
        assert fields["type"] == "9" and fields["id"] in ("202", "203")
        assert all(k in ("type", "id", "includeExternalMedia") or k.startswith("genre") for k in fields)
    # traqfreq's copy follows Plex, and the batch is logged with its reason and an undo
    got = dict(_lib(owned, "SELECT album_key, genres FROM albums WHERE album_key IN (202, 203)"))
    assert json.loads(got[202]) == ["Death-Doom Metal", "Doom Metal", "Metal"]
    edits = _lib(owned, "SELECT album_key, before, after, was_locked FROM tag_edits WHERE batch = ? ORDER BY album_key",
                 (r["batch"],))
    assert [(k, json.loads(b), w) for k, b, _a, w in edits] == [(202, PLEX[202], 0), (203, PLEX[203], 0)]
    log = _lib(owned, "SELECT action, reason, digest, run_id FROM tag_log")
    assert log == [("apply", REASON, p["digest"], r["run_id"])]
    run = _lib(owned, "SELECT ok, undo FROM runs WHERE id = ?", (r["run_id"],))[0]
    assert run[0] == 1 and f"/api/tags/fix/batches/{r['batch']}/undo" in run[1]
    # the audit sees the change at once: nothing left to fix
    assert _plan(owned)["albums"] == 0
    b = tagfix.batches(owned)["batches"]
    assert b[0]["batch"] == r["batch"] and b[0]["by"] == "traqfreq" and b[0]["reason"] == REASON and b[0]["standing"] == 2


def test_apply_some_albums_and_kinds(owned, plex):
    _, r = _apply(owned, "broad", [202])
    assert r["applied"] == 1
    assert plex.albums[202]["genres"] == ["Death-Doom Metal", "doom metal", "Metal"]
    assert plex.albums[203]["genres"] == PLEX[203]


def test_apply_refusals(owned, plex):
    p = _plan(owned)
    with pytest.raises(StepRefused, match="reason"):
        tagfix.apply(owned, {"kinds": ALL, "digest": p["digest"], "reason": " "})
    with pytest.raises(tagfix.BadRequest, match="digest"):
        tagfix.apply(owned, {"kinds": ALL, "reason": REASON})
    with pytest.raises(tagfix.BadRequest, match="not a kind"):
        tagfix.apply(owned, {"kinds": "niche", "digest": "x", "reason": REASON})
    with pytest.raises(StepRefused, match="changed since the preview"):
        tagfix.apply(owned, {"kinds": "broad", "digest": p["digest"], "reason": REASON})
    assert _writes(plex) == []


def test_album_changed_in_plex_since_is_skipped(owned, plex):
    plex.albums[203]["genres"] = ["Lo-Fi Hip Hop"]  # changed in Plex after the last sync
    _, r = _apply(owned)
    assert r["applied"] == 1 and [s["album_key"] for s in r["skipped"]] == [203]
    assert "sync, then look again" in r["skipped"][0]["why"]
    assert plex.albums[203]["genres"] == ["Lo-Fi Hip Hop"] and not plex.albums[203]["locked"]
    assert not any(f.get("id") == "203" for _, _, f in _writes(plex))


def test_plex_not_set_up(base, plex):
    s = Settings(data_dir=base.data_dir, legacy_db=base.legacy_db, port=4492, host="127.0.0.1")
    own.copy(s.legacy_db, s.data_dir, "plex", REASON)
    own.copy(s.legacy_db, s.data_dir, "tags", REASON)
    p = _plan(s)
    assert p["set_up"] == ["TRAQFREQ_PLEX_TOKEN"] and not p["can_apply"]
    with pytest.raises(StepRefused, match="TRAQFREQ_PLEX_TOKEN"):
        tagfix.apply(s, {"kinds": ALL, "digest": p["digest"], "reason": REASON})


# --- the writer can write nothing but album genre fields ------------------------------------------------------------

def test_writer_refuses_everything_but_album_genres(plex):
    w = push_clients.PlexAlbumGenres(ENV["plex_url"], ENV["plex_token"])
    with pytest.raises(ServerError, match="not an album"):
        w.fetchItem(101)  # a track
    album = w.fetchItem(202)
    with pytest.raises(ServerError, match="genre field"):
        album.editTags("mood", ["Calm"])
    with pytest.raises(ServerError, match="other fields"):
        w._send("PUT", "/library/sections/3/all", params={"type": "9", "id": "202", "title": "Renamed"})
    with pytest.raises(ServerError, match="isn't an album"):
        w._send("PUT", "/library/sections/3/all", params={"type": "10", "id": "101", "genre[0].tag.tag": "X"})
    with pytest.raises(ServerError, match="isn't one album"):
        w._send("PUT", "/library/sections/3/all", params={"type": "9", "id": "204", "genre[0].tag.tag": "X"})
    with pytest.raises(ServerError, match="refused to send"):
        w._send("PUT", "/library/metadata/202", params={"type": "9", "id": "202"})
    with pytest.raises(ServerError, match="refused to send"):
        w._send("DELETE", "/library/metadata/202")
    assert _writes(plex) == []
    album.addGenre(["Metal"], locked=True)
    assert plex.albums[202] == {"title": "Album 202", "genres": PLEX[202] + ["Metal"], "locked": True}
    album.reload()
    album.removeGenre(["doom metal"], locked=True)
    assert plex.albums[202]["genres"] == ["Death-Doom Metal", "Metal"]
    w.close()


def test_secrets_never_in_messages(owned, plex):
    plex.fail = "write"
    _, r = _apply(owned)
    assert r["applied"] == 0 and len(r["failed"]) == 2 and r["batch"] is None
    assert "plex-secret" not in json.dumps(r)
    assert _lib(owned, "SELECT ok FROM runs WHERE job = 'tag_fix'")[-1][0] == 0


# --- undo -----------------------------------------------------------------------------------------------------------

def test_undo_puts_genres_and_lock_back(owned, plex):
    plex.albums[202]["locked"] = True  # 202's field was locked before the fix: it stays locked after the undo
    _, r = _apply(owned)
    u = tagfix.undo(owned, r["batch"], "put it back")
    assert u["undone"] == 2 and u["failed"] == []
    assert plex.albums[202] == {"title": "Album 202", "genres": PLEX[202], "locked": True}
    assert plex.albums[203]["genres"] == PLEX[203] and not plex.albums[203]["locked"]
    assert json.loads(_lib(owned, "SELECT genres FROM albums WHERE album_key = 203")[0][0]) == PLEX[203]
    log = _lib(owned, "SELECT id, action, reason, undoes FROM tag_log ORDER BY id")
    assert [(a, why, und) for _i, a, why, und in log] == [("apply", REASON, None), ("undo", "put it back", log[0][0])]
    assert _plan(owned)["albums"] == 2  # the audit sees them again
    with pytest.raises(StepRefused, match="undone already"):
        tagfix.undo(owned, r["batch"], "again")
    with pytest.raises(tagfix.NotFound):
        tagfix.undo(owned, "nope", "x")
    b = tagfix.batches(owned)["batches"][0]
    assert b["standing"] == 0 and b["undo"] is None and [e["action"] for e in b["log"]] == ["apply", "undo"]


def test_undo_newest_first_per_album(owned, plex):
    _, first = _apply(owned, "case", [202])
    _, second = _apply(owned, "broad", [202])
    with pytest.raises(StepRefused, match=f"by batch {second['batch']}: undo that one first"):
        tagfix.undo(owned, first["batch"], "x")
    tagfix.undo(owned, second["batch"], "x")
    tagfix.undo(owned, first["batch"], "x")
    assert plex.albums[202]["genres"] == PLEX[202] and not plex.albums[202]["locked"]


def test_jimbodj_batch_with_files_isnt_undone_on_a_read_only_mount(base, plex):
    _jd_batch(base.legacy_db, files=True)
    own.copy(base.legacy_db, base.data_dir, "plex", REASON)
    own.copy(base.legacy_db, base.data_dir, "tags", REASON)
    with pytest.raises(StepRefused, match="MUSIC_MOUNT_MODE=ro"):
        tagfix.undo(base, "jd0001", REASON)
    b = tagfix.batches(base)["batches"]
    assert b[0]["by"] == "jimbo-dj" and b[0]["files"] == 1
    assert _writes(plex) == []


# --- rollback: every batch undone first -----------------------------------------------------------------------------

def _env(monkeypatch, s):
    for k, v in {"TRAQFREQ_DATA_DIR": str(s.data_dir), "TRAQFREQ_LEGACY_DB": str(s.legacy_db),
                 "TRAQFREQ_PLEX_URL": ENV["plex_url"], "TRAQFREQ_PLEX_TOKEN": ENV["plex_token"]}.items():
        monkeypatch.setenv(k, v)


def test_rollback_undoes_every_batch(owned, plex, monkeypatch, capsys):
    _apply(owned, "case", [202])
    _apply(owned, "broad")
    _env(monkeypatch, owned)
    assert own.main(["rollback", "tags", "--reason", "back to jimbo-dj"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert len(out["batches"]["undone"]) == 2 and out["batches"]["failed"] == [] and out["state"] == own.ROLLED_BACK
    assert {k: a["genres"] for k, a in plex.albums.items()} == PLEX
    assert not any(a["locked"] for a in plex.albums.values())
    assert "plex-secret" not in json.dumps(out)
    tables, _ = own.owned(owned.data_dir)
    assert "tag_edits" not in tables


def test_rollback_refuses_when_a_batch_cant_be_undone(owned, plex, monkeypatch, capsys):
    _apply(owned)
    plex.fail = "write"
    _env(monkeypatch, owned)
    assert own.main(["rollback", "tags", "--reason", "back"]) == 1
    assert "couldn't be undone" in capsys.readouterr().out
    assert own.record(owned.data_dir, "tags")["state"] == own.OWNED
    plex.fail = None
    assert own.main(["rollback", "tags", "--reason", "back", "--leave-batches"]) == 0
    assert own.record(owned.data_dir, "tags")["state"] == own.ROLLED_BACK


# --- the API ----------------------------------------------------------------------------------------------------------

def test_api(owned, plex):
    c = TestClient(create_app(owned))
    p = c.get("/api/tags/fix/plan", params={"kinds": ALL}).json()
    assert p["owned"] and p["can_apply"] and p["albums"] == 2 and p["files"]["writable"] is False
    assert c.get("/api/tags/fix/plan", params={"kinds": "niche"}).status_code == 400
    assert c.post("/api/tags/fix/apply", json={"kinds": ALL, "digest": "stale", "reason": "x"}).status_code == 409
    r = c.post("/api/tags/fix/apply", json={"kinds": ALL, "digest": p["digest"], "reason": "from the page"}).json()
    assert r["applied"] == 2
    b = c.get("/api/tags/fix/batches").json()
    assert b["owned"] and b["batches"][0]["reason"] == "from the page"
    assert c.post(f"/api/tags/fix/batches/{r['batch']}/undo", json={}).status_code == 409  # no reason
    assert c.post(f"/api/tags/fix/batches/{r['batch']}/undo", json={"reason": "x"}).json()["undone"] == 2
    assert c.post("/api/tags/fix/batches/nope/undo", json={"reason": "x"}).status_code == 404
    f = c.get("/api/tags/proposals").json()["fix_in_plex"]
    assert f["where"] == "traqfreq" and f["owned"] is True
