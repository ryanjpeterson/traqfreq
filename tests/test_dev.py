"""scripts/dev.py: the local dev seed and run environment, on the fixture only (never real data)."""

import hashlib
import importlib.util
import sqlite3

from conftest import ROOT


def _dev():
    spec = importlib.util.spec_from_file_location("dev", ROOT / "scripts/dev.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _rows(path, sql):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_seed_samples_consistently_and_reads_only(legacy_db, tmp_path):
    dev = _dev()
    before = hashlib.sha256(legacy_db.read_bytes()).hexdigest()
    out = tmp_path / "dev" / "jimbodj.sqlite"
    counts = dev.seed(snapshot=legacy_db, out=out, tracks=2, rng_seed=1)
    assert hashlib.sha256(legacy_db.read_bytes()).hexdigest() == before  # the snapshot is never written
    # Same schema: every table and index of the snapshot.
    names = "SELECT type, name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY 1, 2"
    assert _rows(out, names) == _rows(legacy_db, names)
    live = _rows(out, "SELECT COUNT(*) FROM tracks WHERE removed_at IS NULL")[0][0]
    assert live == 2 and counts["tracks"] >= 2
    # Albums and artists only those of the sampled tracks, none missing.
    assert _rows(out, "SELECT COUNT(*) FROM tracks WHERE album_key NOT IN (SELECT album_key FROM albums)")[0][0] == 0
    assert _rows(out, "SELECT COUNT(*) FROM albums WHERE album_key NOT IN (SELECT album_key FROM tracks)")[0][0] == 0
    # Track-keyed tables only hold sampled tracks.
    for t in ("features", "analysis", "listen_matches", "file_tags"):
        assert _rows(out, f"SELECT COUNT(*) FROM {t} WHERE rating_key NOT IN (SELECT rating_key FROM tracks)")[0][0] == 0
    # Songs come whole: every listen of a kept song is kept (so a repeat or duplicate keeps the listen it is of).
    kept = {r[0] for r in _rows(out, "SELECT DISTINCT match_key FROM listens WHERE match_key IS NOT NULL")}
    assert kept
    for k in kept:
        n = "SELECT COUNT(*) FROM listens WHERE match_key = '%s'" % k.replace("'", "''")
        assert _rows(out, n) == _rows(legacy_db, n)
    # Small tables without a track key come whole.
    assert _rows(out, "SELECT COUNT(*) FROM meta") == _rows(legacy_db, "SELECT COUNT(*) FROM meta")


def test_seed_full_copies_everything(legacy_db, tmp_path):
    out = tmp_path / "full.sqlite"
    _dev().seed(snapshot=legacy_db, out=out, full=True)
    assert _rows(out, "SELECT COUNT(*) FROM listens") == _rows(legacy_db, "SELECT COUNT(*) FROM listens")


def test_dev_env_turns_off_writers_and_outside_calls(tmp_path):
    env = _dev().dev_env(
        base={"PATH": "/bin", "TRAQFREQ_PLEX_TOKEN": "x", "TRAQFREQ_LASTFM_API_KEY": "y", "TRAQFREQ_JELLYFIN_URL": "z"},
        db=tmp_path / "j.sqlite", data=tmp_path / "d",
    )
    assert env["PATH"] == "/bin"
    for k in ("TRAQFREQ_PLEX_TOKEN", "TRAQFREQ_LASTFM_API_KEY", "TRAQFREQ_JELLYFIN_URL"):
        assert k not in env
    assert env["TRAQFREQ_WATCH"] == "off" and env["TRAQFREQ_NIGHTLY"] == "off" and env["TRAQFREQ_MUSICBRAINZ"] == "0"
    assert env["TRAQFREQ_HOST"] == "127.0.0.1"
    from traqfreq.settings import Settings
    s = Settings.from_env(env)  # T76: every job off
    assert not (s.scheduler or s.playlist_jobs or s.file_tags or s.discover_jobs or s.backup or s.release_tracks)


def test_retired_copy_runs_without_jimbodj(tmp_path, monkeypatch):
    """T76 (P8): `scripts/dev.py retired` (here on the fixture as the seed): every cut-over copied, jimbo-dj retired, the
    seed untouched, and the run's environment has no TRAQFREQ_LEGACY_DB."""
    from fastapi.testclient import TestClient
    from traqfreq.app import create_app
    from traqfreq.settings import Settings
    from conftest import _load_make_fixture
    monkeypatch.setenv("TRAQFREQ_MUSICBRAINZ", "0")
    legacy_db = _load_make_fixture().build(tmp_path / "seed.sqlite", analyzer=True, discover=True)
    dev = _dev()
    before = hashlib.sha256(legacy_db.read_bytes()).hexdigest()
    st = dev.retired_copy(seed_db=legacy_db, out=tmp_path / "retired")
    assert st["retired"] is True and st["reads"] == "traqfreq"
    assert hashlib.sha256(legacy_db.read_bytes()).hexdigest() == before
    env = dev.dev_env(db=None, data=tmp_path / "retired" / "data")
    assert "TRAQFREQ_LEGACY_DB" not in env
    s = Settings.from_env(env)
    assert s.legacy_db is None
    c = TestClient(create_app(s))
    assert c.get("/api/health").json()["jimbodj_retired"] is True
    assert c.get("/api/legacy/summary").json()["retired"] is True
    again = dev.retired_copy(seed_db=legacy_db, out=tmp_path / "retired")  # fresh each time
    assert again["retired"] is True
