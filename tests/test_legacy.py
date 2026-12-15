import sqlite3

import pytest

from traqfreq import legacy


def test_reads(legacy_db):
    conn = legacy.connect(legacy_db)
    assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 6  # raw rows, one removed


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO meta VALUES ('x', 'y')",
        "UPDATE tracks SET title = 'nope'",
        "DELETE FROM listens",
        "CREATE TABLE evil (id INTEGER)",
        "DROP TABLE tracks",
    ],
)
def test_write_raises(legacy_db, sql):
    before = legacy_db.read_bytes()
    conn = legacy.connect(legacy_db)
    with pytest.raises(sqlite3.OperationalError, match="readonly|read-only|query_only|attempt to write"):
        conn.execute(sql)
        conn.commit()
    conn.close()
    assert legacy_db.read_bytes() == before


def test_missing_file(tmp_path):
    with pytest.raises(legacy.LegacyDBMissing):
        legacy.connect(tmp_path / "nope.sqlite")
    assert not (tmp_path / "nope.sqlite").exists()


def test_summary_raw_rows(legacy_db):
    s = legacy.summary(legacy.connect(legacy_db))
    assert s["counts"] == {"tracks": 6, "albums": 4, "artists": 4, "analysis": 4, "features": 3, "listens": 9,
                           "listen_matches": 6, "history_imports": 3}
    assert s["missing_tables"] == []
    assert s["times"] == {"last_sync": "1793844000"}
    assert "history_version" not in s["times"]


def test_summary_counts_like_jimbodj(legacy_db):
    """jimbo-dj's definitions (library.py stats, history.py counted): live tracks, distinct album_key and
    artist_key of live tracks, counted listens. The removed track and the three non-plays don't count."""
    m = {x["id"]: x for x in legacy.summary(legacy.connect(legacy_db))["measures"]}
    assert [x for x in m] == ["tracks", "albums", "artists", "plays"]
    assert {k: v["value"] for k, v in m.items()} == {"tracks": 5, "albums": 3, "artists": 3, "plays": 6}
    assert m["tracks"]["rule"] == "SELECT COUNT(*) FROM tracks WHERE removed_at IS NULL"
    assert m["albums"]["rule"] == "SELECT COUNT(DISTINCT album_key) FROM tracks WHERE removed_at IS NULL"
    assert m["plays"]["rule"] == "SELECT COUNT(*) FROM listens WHERE counted = 1"
    assert all(v["matches"] is True for v in m.values())
    assert m["tracks"]["jimbodj"] == {"value": 5, "built_at": "2026-11-05T02:01:00Z", "source": "stats.library.stats"}
    assert m["plays"]["jimbodj"]["source"] == "stats.history.overview"


def test_measures_disagree_and_missing(legacy_db, tmp_path):
    copy = tmp_path / "copy.sqlite"
    copy.write_bytes(legacy_db.read_bytes())
    w = sqlite3.connect(copy)  # a scratch copy of the fixture, never the legacy DB
    w.execute("UPDATE tracks SET removed_at = 1 WHERE rating_key = 105")
    w.execute("DELETE FROM stats WHERE name = 'history.overview'")
    w.commit()
    w.close()
    m = {x["id"]: x for x in legacy.measures(legacy.connect(copy))}
    assert m["tracks"]["value"] == 4 and m["tracks"]["matches"] is False
    assert m["plays"]["jimbodj"] is None and m["plays"]["matches"] is None


def test_measures_without_tables(tmp_path):
    db = tmp_path / "empty.sqlite"
    sqlite3.connect(db).close()
    s = legacy.summary(legacy.connect(db))
    assert s["measures"] == [] and s["counts"] == {}


# --- jimbo-dj idle: a WAL file with no -shm in a read-only folder (live, 2026-12-15) -------------------------------

@pytest.fixture
def idle_wal(tmp_path, legacy_db):
    """The fixture in WAL mode in its own folder, closed cleanly (no -wal, no -shm), the folder then read-only,
    as traqfreq's container sees jimbo-dj's data once jimbo-dj has no connection open."""
    d = tmp_path / "legacy"
    d.mkdir()
    p = d / "jimbodj.sqlite"
    p.write_bytes(legacy_db.read_bytes())
    c = sqlite3.connect(p)
    assert c.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    c.close()
    assert sorted(x.name for x in d.iterdir()) == ["jimbodj.sqlite"]
    d.chmod(0o555)
    if __import__("os").access(d, __import__("os").W_OK):  # root ignores the mode: nothing to test
        d.chmod(0o755)
        pytest.skip("the folder stays writable for this user")
    yield p
    d.chmod(0o755)


def test_plain_mode_ro_fails_without_shm(idle_wal):
    """Why: SQLite's own rule, what broke every read on the mini."""
    c = sqlite3.connect(f"file:{idle_wal}?mode=ro", uri=True)
    with pytest.raises(sqlite3.OperationalError):
        c.execute("SELECT COUNT(*) FROM tracks").fetchone()
    c.close()


def test_idle_wal_connect_reads_and_writes_nothing(idle_wal):
    before = idle_wal.read_bytes()
    assert legacy.immutable(idle_wal)
    conn = legacy.connect(idle_wal)
    assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 6
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM listens")
    conn.close()
    assert sorted(x.name for x in idle_wal.parent.iterdir()) == ["jimbodj.sqlite"]
    assert idle_wal.read_bytes() == before


def test_idle_wal_attach(idle_wal, tmp_path):
    conn = sqlite3.connect(":memory:", uri=True)
    legacy.attach(conn, idle_wal, "jd")
    assert conn.execute("SELECT COUNT(*) FROM jd.tracks").fetchone()[0] == 6
    assert [r[1] for r in conn.execute("PRAGMA database_list")].count("jd") == 1
    conn.close()
    assert sorted(x.name for x in idle_wal.parent.iterdir()) == ["jimbodj.sqlite"]


def test_idle_wal_reader_with_own_tables(idle_wal, tmp_path):
    """The reading connection (own.reader): traqfreq's library.sqlite attached beside the immutable file."""
    lib = tmp_path / "library.sqlite"
    c = sqlite3.connect(lib)
    c.execute("CREATE TABLE tracks (x)")
    c.execute("CREATE TABLE meta (key TEXT, value TEXT)")
    c.commit()
    c.close()
    conn = legacy.connect(idle_wal, own=(lib, ("tracks",), ("last_sync",)))
    assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 0  # traqfreq's copy
    assert conn.execute("SELECT COUNT(*) FROM main.listens").fetchone()[0] > 0  # jimbo-dj's file
    conn.close()


def test_open_wal_stays_mode_ro(tmp_path, legacy_db):
    """While jimbo-dj has the file open (its -shm there), the plain mode=ro path is used: it sees jimbo-dj's
    newest writes, which immutable wouldn't promise."""
    c = sqlite3.connect(legacy_db)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("SELECT COUNT(*) FROM sqlite_master").fetchall()
    assert legacy_db.with_name(legacy_db.name + "-shm").exists()
    assert not legacy.immutable(legacy_db)
    assert "immutable" not in legacy._uri(legacy_db)
    conn = legacy.connect(legacy_db)
    c.execute("INSERT INTO meta VALUES ('seen_by_traqfreq', '1')")
    c.commit()
    assert conn.execute("SELECT value FROM meta WHERE key = 'seen_by_traqfreq'").fetchone()[0] == "1"
    conn.close()
    c.close()


def test_shm_gone_between_check_and_open(idle_wal, monkeypatch):
    """jimbo-dj closes its last connection between the check and the open: mode=ro fails, one retry immutable."""
    monkeypatch.setattr(legacy, "immutable", lambda p: False)
    conn = legacy.connect(idle_wal)
    assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 6
    conn.close()
    mem = sqlite3.connect(":memory:", uri=True)
    legacy.attach(mem, idle_wal, "jd")
    assert mem.execute("SELECT COUNT(*) FROM jd.tracks").fetchone()[0] == 6
    mem.close()
    assert sorted(x.name for x in idle_wal.parent.iterdir()) == ["jimbodj.sqlite"]
