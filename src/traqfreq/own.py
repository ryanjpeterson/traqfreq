"""P6 cut-overs: traqfreq's own library database (``TRAQFREQ_DATA_DIR/library.sqlite``), docs/specs/t29-cutovers.md.

Each cut-over owns whole jimbo-dj tables (and some ``meta`` keys by name). ``copy`` copies them once from
jimbo-dj's database, read-only, with jimbo-dj's own ``CREATE`` statements, and checks the copy by count and
row by row in the same transaction; any failed check rolls it all back. From then on traqfreq reads its copy
(``reader``: the legacy connection with ``library.sqlite`` attached and a TEMP VIEW per owned table) and, from
the session that builds the cut-over's writer, writes it. ``rollback`` puts the tables aside and reads go back
to jimbo-dj's copy. Every copy, refusal and rollback goes to ``cutover_log`` with its reason.

Nothing here writes to jimbo-dj's database: it is only ever opened or attached with ``mode=ro``
(``legacy.connect`` / ``legacy.attach``).
"""

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import quote

from . import gatecache, legacy

FILE = "library.sqlite"
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS cutovers (
    name TEXT PRIMARY KEY, state TEXT NOT NULL, copied_at REAL NOT NULL, stamp TEXT NOT NULL, counts TEXT NOT NULL,
    note TEXT
);
CREATE TABLE IF NOT EXISTS cutover_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, name TEXT NOT NULL, action TEXT NOT NULL,
    reason TEXT NOT NULL, detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, job TEXT NOT NULL, started_at REAL NOT NULL, seconds REAL NOT NULL,
    ok INTEGER NOT NULL, counts TEXT NOT NULL, note TEXT NOT NULL, reason TEXT NOT NULL, undo TEXT NOT NULL
);
-- T32, cut-over 2: undo per import (traqfreq.imports). Which import added each listen (beside jimbo-dj's listens,
-- never a column in it), what an undo set aside or an import took out, and each undone or redone import's state.
CREATE TABLE IF NOT EXISTS listens_import (listen_id INTEGER PRIMARY KEY, import_id INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS listens_import_by ON listens_import(import_id);
CREATE TABLE IF NOT EXISTS import_aside (
    id INTEGER PRIMARY KEY AUTOINCREMENT, import_id INTEGER NOT NULL, kind TEXT NOT NULL, at REAL NOT NULL,
    row TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS import_aside_by ON import_aside(import_id, kind);
CREATE TABLE IF NOT EXISTS import_state (
    import_id INTEGER PRIMARY KEY, state TEXT NOT NULL, at REAL NOT NULL, reason TEXT NOT NULL
);
-- T35, cut-over 3: every batch of results the analyzer posted (traqfreq.analysis), with each track's analysis before
-- it (its version and status, or none), so every analysed number can show its rows.
CREATE TABLE IF NOT EXISTS analysis_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, saved INTEGER NOT NULL, errors INTEGER NOT NULL,
    host TEXT, tracks TEXT NOT NULL
);
-- T37, cut-over 4: every save and switch change (traqfreq.playlist_writes) with its reason and what the playlist (or
-- the switch) was before and after, so each can be undone; an undo is a row of its own, naming the row it undid.
CREATE TABLE IF NOT EXISTS playlist_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, playlist_id INTEGER NOT NULL, action TEXT NOT NULL,
    server TEXT, reason TEXT NOT NULL, before TEXT, after TEXT, undoes INTEGER, undone_by INTEGER
);
-- T40, cut-over 5: every Fix in Plex batch traqfreq applied or undid (traqfreq.tagfix), with its reason, the preview's
-- digest and its runs row; the albums' before and after are jimbo-dj's own tag_edits rows (by batch).
CREATE TABLE IF NOT EXISTS tag_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, batch TEXT, action TEXT NOT NULL, reason TEXT NOT NULL,
    kinds TEXT, digest TEXT, counts TEXT NOT NULL, run_id INTEGER, undoes INTEGER
);
CREATE INDEX IF NOT EXISTS tag_log_batch ON tag_log(batch);
-- T42, cut-over 6: each job's settings for traqfreq's one scheduler (traqfreq.scheduler): on or off (jimbo-dj's default
-- on, so a job without a row is on), when and why it was last switched, and when it last started on schedule (a missed
-- run runs once). Every run itself is in runs.
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 1, set_at REAL, reason TEXT, last_at REAL
);
-- T45: a module's switch on SETUP (traqfreq.modules; DISCOVER first): on or off, when and why. Without a row,
-- TRAQFREQ_MODULES decides. "on" is quoted: it's an SQL keyword.
CREATE TABLE IF NOT EXISTS modules (id TEXT PRIMARY KEY, "on" INTEGER NOT NULL, set_at REAL NOT NULL, reason TEXT NOT NULL);
"""
# T47 (P7 DISCOVER): traqfreq's own cache of each album's MusicBrainz release track list (traqfreq.release_tracks), filled
# by the release_tracks job: status ok, missing (MusicBrainz has no such release) or error; tracks is JSON.
SCHEMA_RELEASE_TRACKS = """
CREATE TABLE IF NOT EXISTS mb_release_tracks (
    mbid TEXT PRIMARY KEY, fetched_at INTEGER NOT NULL, status TEXT NOT NULL, title TEXT, tracks TEXT
);
"""
# T47: the wishlist (traqfreq.wishlist): one row per artist, album or track ever wished for (listed 1 while it's on the
# list), and every add, remove and undo with its reason and the row before and after, so each can be undone.
SCHEMA_WISHLIST = """
CREATE TABLE IF NOT EXISTS wishlist (
    key TEXT PRIMARY KEY, kind TEXT NOT NULL, artist TEXT NOT NULL, title TEXT, album TEXT, mbid TEXT,
    origin TEXT NOT NULL, listed INTEGER NOT NULL, added_at REAL NOT NULL, reason TEXT NOT NULL, changed_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS wishlist_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, key TEXT NOT NULL, action TEXT NOT NULL,
    reason TEXT NOT NULL, before TEXT, after TEXT, undoes INTEGER, undone_by INTEGER, run_id INTEGER
);
"""
# T75 (P8, docs/specs/p8-retire-jimbodj.md): jimbo-dj's retirement (traqfreq.retire). One row per retirement: when,
# why, its state (retired, or undone by unretire) and its record (the P8 gate and every cut-over gate's answer and
# switch-off check, frozen as they were with jimbo-dj's last file; the final archive; the leftover tables copied).
# gate_records: a gate's pass recorded by hand, for a gate traqfreq can't check itself (p5 needs jimbo-dj running);
# accepted: Ryan accepted it without its script passing, with the reason (2026-12-16: p5 can't pass once jimbo-dj's
# data is frozen and traqfreq's moves on).
SCHEMA_RETIRE = """
CREATE TABLE IF NOT EXISTS retirement (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, state TEXT NOT NULL, reason TEXT NOT NULL,
    record TEXT NOT NULL, undone_at REAL, undo_reason TEXT
);
CREATE TABLE IF NOT EXISTS gate_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT, gate TEXT NOT NULL, at REAL NOT NULL, passed INTEGER NOT NULL,
    reason TEXT NOT NULL, answer TEXT, accepted INTEGER NOT NULL DEFAULT 0
);
"""
SCHEMA += SCHEMA_RELEASE_TRACKS + SCHEMA_WISHLIST + SCHEMA_RETIRE
OWNED, ROLLED_BACK = "owned", "rolled_back"
RETIRED = "retired"
TRAQFREQ_TABLES = frozenset({"meta", "cutovers", "cutover_log", "runs", "listens_import", "import_aside",
                             "import_state", "analysis_log", "playlist_log", "tag_log", "jobs", "modules",
                             "mb_release_tracks", "wishlist", "wishlist_log", "retirement", "gate_records"})


@dataclass(frozen=True)
class Cutover:
    title: str
    tables: tuple[str, ...]  # must be in jimbo-dj's database
    optional: tuple[str, ...] = ()  # copied when present (a table jimbo-dj only makes once it's used)
    meta: tuple[str, ...] = ()  # meta keys this cut-over owns
    requires: tuple[str, ...] = ()  # cut-overs that must be owned first (T35: the analyzer's queue reads tracks)
    # T35: tables compared by (key column, blob column): EXCEPT both ways on every other column, then per key the
    # rows and the sum of length(blob), never EXCEPT on the blobs (embeddings: about 600 MB).
    blobs: dict[str, tuple[str, str]] = field(default_factory=dict)
    # T35: the cut-over's own numbers, compared on both sides like legacy.MEASURES: (id, table, SQL on that table).
    measures: tuple[tuple[str, str, str], ...] = ()
    # T37: traqfreq's own tables that belong to the cut-over (playlist_servers): made by ``after_copy`` in the copy's
    # transaction, read through the reading connection like the owned tables, put aside by a rollback with them.
    own_tables: tuple[str, ...] = ()
    # T37: run inside the copy's transaction after the check, before the commit (library.sqlite as ``main``, jimbo-dj
    # as ``legacy``); what it returns goes into the check. Raising CutoverError refuses the whole copy.
    after_copy: Callable[[sqlite3.Connection], dict] | None = None


# --- T37, cut-over 4: traqfreq's three switches per playlist and mix -----------------------------------------
# One row per (playlist, server) that has ever been set; a server without a row is off. Plex's rows are taken from
# jimbo-dj's one switch at the copy (in_plex, plex_key, pushed_at, plex_error), so its emoji playlists in Plex are
# taken over as they are, by plex_key. "on" is quoted: it's an SQL keyword. T38's push (playlist_push) reads it and keeps
# pushed_at, server_key and error.
PLAYLIST_SERVERS = """
CREATE TABLE playlist_servers (
    playlist_id INTEGER NOT NULL, server TEXT NOT NULL, "on" INTEGER NOT NULL DEFAULT 0, pushed_at REAL,
    server_key TEXT, error TEXT, set_at REAL NOT NULL, set_by TEXT NOT NULL,
    PRIMARY KEY (playlist_id, server)
)"""
PLAYLIST_SERVER_NAMES = ("plex", "jellyfin", "navidrome")


def _seed_playlist_servers(conn: sqlite3.Connection) -> dict:
    """playlist_servers from jimbo-dj's in_plex: one plex row per saved playlist, as jimbo-dj left it. Checked: as many
    rows as playlists, the same number on, and every plex_key carried over."""
    conn.execute(PLAYLIST_SERVERS)
    now = time.time()
    conn.execute('INSERT INTO main.playlist_servers (playlist_id, server, "on", pushed_at, server_key, error, set_at, '
                 "set_by) SELECT id, 'plex', in_plex, pushed_at, CAST(plex_key AS TEXT), plex_error, ?, 'jimbo-dj' "
                 "FROM main.saved_playlists", (now,))
    one = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
    out = {"rows": one("SELECT COUNT(*) FROM main.playlist_servers"),
           "playlists": one("SELECT COUNT(*) FROM legacy.saved_playlists"),
           "on": one('SELECT COUNT(*) FROM main.playlist_servers WHERE "on" = 1'),
           "in_plex": one("SELECT COUNT(*) FROM legacy.saved_playlists WHERE in_plex = 1"),
           "keys": one("SELECT COUNT(*) FROM main.playlist_servers WHERE server_key IS NOT NULL"),
           "plex_keys": one("SELECT COUNT(*) FROM legacy.saved_playlists WHERE plex_key IS NOT NULL")}
    if out["rows"] != out["playlists"] or out["on"] != out["in_plex"] or out["keys"] != out["plex_keys"]:
        raise CutoverError(f"playlist_servers doesn't match jimbo-dj's in_plex: {out}")
    return out


# --- T40, cut-over 5: Fix in Plex's logs ----------------------------------------------------------------------
TAG_TABLES = ("tag_edits", "tag_file_edits")


def _ensure_tag_tables(conn: sqlite3.Connection) -> dict:
    """jimbo-dj makes tag_edits and tag_file_edits only the first time Fix in Plex runs (``tagwrite.ensure``). When
    its database has none, they're made here with its own schema (vendor/tagwrite.py ``SCHEMA``, one statement at a
    time: ``executescript`` would commit the copy halfway), so traqfreq's first batch has its log."""
    from .vendor import tagwrite

    have = _tables_in(conn, "main")
    made = [t for t in TAG_TABLES if t not in have]
    if made:
        for stmt in (x.strip() for x in tagwrite.SCHEMA.split(";")):
            if stmt:
                conn.execute(stmt)
    return {"made": made, "copied": [t for t in TAG_TABLES if t not in made]}


# --- C1b: a copy of plex brings jimbo-dj's dedupe order ----------------------------------------------------------
ORDER_META = "dedupe_order"  # playlog.ORDER_META: the source order the listens were last deduped by


def _clear_dedupe_order(conn: sqlite3.Connection) -> dict:
    """The copied listens are deduped by jimbo-dj's source order, so traqfreq's mark of the order it last deduped by
    (meta ``dedupe_order``, left from an earlier copy that was rolled back) is cleared: the next sync counts every
    listen again by traqfreq's order (``playlog.reorder``, C1b), once, logged. Without this a second copy of plex
    would keep jimbo-dj's order for good."""
    row = conn.execute("SELECT value FROM main.meta WHERE key = ?", (ORDER_META,)).fetchone()
    if row:
        conn.execute("DELETE FROM main.meta WHERE key = ?", (ORDER_META,))
    return {"dedupe_order_cleared": row[0] if row else None}


# --- T45, cut-over 8: DISCOVER's caches ------------------------------------------------------------------------
DISCOVER_MADE = ("mb_artist_pages", "mb_artist_names", "journey_events")


def _ensure_discover_tables(conn: sqlite3.Connection) -> dict:
    """jimbo-dj makes mb_artist_pages (and mb_artist_names) the first time an artist page opens or the releases job runs,
    and journey_events the first time the journey is built. When its database has none, they're made here with its own
    schema (vendor/musicbrainz.py ``PAGE_SCHEMA``, vendor/journey.py ``SCHEMA``, one statement at a time: ``executescript``
    would commit the copy halfway), so traqfreq's first releases and journey runs have their tables. mb_artist_names
    stays cut-over 1's (``plex``), as before. setlist_cache and stats are copied only when there: nothing in traqfreq
    writes them."""
    from .vendor import journey, musicbrainz

    have = _tables_in(conn, "main")
    made = []
    for script in (musicbrainz.PAGE_SCHEMA, journey.SCHEMA):
        for stmt in (x.strip() for x in script.split(";")):
            if not stmt:
                continue
            name = stmt.split("EXISTS", 1)[1].split()[0]
            if stmt.upper().startswith("CREATE TABLE") and name in have:
                continue
            if stmt.upper().startswith("CREATE INDEX") and name in {
                    r[0] for r in conn.execute("SELECT name FROM main.sqlite_master WHERE type = 'index'")}:
                continue
            conn.execute(stmt)
            if stmt.upper().startswith("CREATE TABLE"):
                made.append(name)
    return {"made": made, "copied": [t for t in DISCOVER_MADE if t not in made]}


# The registry. Later sessions add theirs (analysis T35, playlists T37, tags T40) when their writer is built,
# so nothing can be copied before traqfreq can write it.
CUTOVERS: dict[str, Cutover] = {
    "plex": Cutover(
        title="Plex scan and play log",
        tables=("tracks", "albums", "artists", "listens", "listen_matches", "history_imports",
                "mb_artists", "mb_releases"),
        optional=("mb_artist_names",),
        meta=("last_sync", "server", "history_version", "match_version", "plex_history_version", "history_tz",
              "applemusic_utc", "watch_fingerprint"),  # watch_fingerprint: the watcher's (T30)
        after_copy=_clear_dedupe_order,  # C1b: the next sync dedupes the copy again by traqfreq's order
    ),
    # T35, cut-over 3: the server side of jimbo-dj's analyzer (traqfreq.analysis). meta: analyzer_control's state
    # and settings, and pause's switch. After plex: the queue is _NEEDS_WORK against traqfreq's tracks.
    "analysis": Cutover(
        title="Analyzer",
        tables=("analysis", "features", "embeddings", "retagged"),
        meta=("analyzer_settings", "analyzer_command", "analyzer_agent", "analyzer_nightly", "analyzer_last_start",
              "analyzer_last_run", "analysis_pause"),
        requires=("plex",),
        blobs={"embeddings": ("kind", "vec")},
        measures=(
            ("analysed", "analysis", "SELECT COUNT(*) FROM analysis WHERE status = 'ok'"),
            ("errors", "analysis", "SELECT COUNT(*) FROM analysis WHERE status = 'error'"),
            ("versions", "analysis", "SELECT group_concat(v || ':' || n, ' ') FROM (SELECT version AS v, COUNT(*) AS n "
                                     "FROM analysis GROUP BY version ORDER BY version)"),
            ("features", "features", "SELECT COUNT(*) FROM features"),
            ("embedded", "embeddings", "SELECT COUNT(DISTINCT rating_key) FROM embeddings"),
        ),
    ),
    # T37, cut-over 4: jimbo-dj's saved playlists (mixes are saved playlists too, kind mix), its mixes, cluster runs
    # and Never in mixes (traqfreq.playlist_writes). saved_playlists is required; the others are made by jimbo-dj
    # the first time they're used, so they're copied when there. meta: the current cluster run, the bans' version,
    # when jimbo-dj adopted Plex's playlists and the cover style. The per-playlist ``poster:<key>`` digests stay
    # behind: they belong to jimbo-dj's cover images, and T38's push uploads no cover (a later cover writer uploads
    # once). After plex: saving picks from tracks.
    "playlists": Cutover(
        title="Playlists",
        tables=("saved_playlists",),
        optional=("mixes", "cluster_runs", "clusters", "cluster_members", "bans"),
        meta=("cluster_run", "bans_version", "store_adopted", "cover_style"),
        requires=("plex",),
        measures=(
            ("saved", "saved_playlists", "SELECT COUNT(*) FROM saved_playlists"),
            ("in_plex", "saved_playlists", "SELECT COUNT(*) FROM saved_playlists WHERE in_plex = 1"),
            ("stale", "saved_playlists", "SELECT COUNT(*) FROM saved_playlists WHERE stale = 1"),
            ("stored_tracks", "saved_playlists", "SELECT COALESCE(SUM(json_array_length(keys)), 0) FROM saved_playlists"),
        ),
        own_tables=("playlist_servers",),
        after_copy=_seed_playlist_servers,
    ),
    # T40, cut-over 5: Fix in Plex (traqfreq.tagfix). jimbo-dj's batch logs (tag_edits for the albums, tag_file_edits
    # for the files) and the file_tags job's table; each is made by jimbo-dj only once used, so all are optional, and
    # the two logs are made with jimbo-dj's schema when its database has neither (_ensure_tag_tables). retagged is
    # already traqfreq's (analysis). After plex: a Fix writes albums.genres beside Plex, as jimbo-dj's does.
    "tags": Cutover(
        title="Fix in Plex",
        tables=(),
        optional=("tag_edits", "tag_file_edits", "file_tags"),
        requires=("plex",),
        after_copy=_ensure_tag_tables,
    ),
    # T45, cut-over 8 (P7): DISCOVER's caches (traqfreq.discover). jimbo-dj's releases job's artist pages, the journey's
    # events and its state, setlist.fm's cache and jimbo-dj's stats rows (statcache.py, what its stats job writes; P1's
    # and P2's compare pages read them). Each is made by jimbo-dj only once used, so all are optional; the two the jobs
    # write are made with jimbo-dj's schema when its database has neither (_ensure_discover_tables). After plex: the
    # jobs read the play log, and mb_artist_names is cut-over 1's.
    "discover": Cutover(
        title="DISCOVER's caches",
        tables=(),
        optional=("mb_artist_pages", "journey_events", "setlist_cache", "stats"),
        meta=("journey_state",),
        requires=("plex",),
        after_copy=_ensure_discover_tables,
    ),
}


class CutoverError(RuntimeError):
    """A copy or rollback refused, with the reason (also in cutover_log)."""


def path(data_dir: Path) -> Path:
    return Path(data_dir) / FILE


def connect(data_dir: Path) -> sqlite3.Connection:
    """traqfreq's library database, writable (it's traqfreq's own file). WAL, no memory-mapped reads (as jimbo-dj's
    db.connect), autocommit so the copy controls its own transaction."""
    p = path(data_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(f"file:{quote(str(p.resolve()))}", uri=True, timeout=30, check_same_thread=False,
                           isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA mmap_size = 0")
    conn.executescript(SCHEMA)
    _add_columns(conn)
    return conn


# Columns added to traqfreq's own tables after they were first made (CREATE TABLE IF NOT EXISTS doesn't add them).
ADDED_COLUMNS = {"gate_records": (("accepted", "INTEGER NOT NULL DEFAULT 0"),)}


def _add_columns(conn: sqlite3.Connection) -> None:
    for table, cols in ADDED_COLUMNS.items():
        have = {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}
        for name, decl in cols:
            if name not in have:
                conn.execute(f'ALTER TABLE "{table}" ADD COLUMN {name} {decl}')


def _log(conn: sqlite3.Connection, name: str, action: str, reason: str, detail: dict) -> None:
    conn.execute("INSERT INTO cutover_log (at, name, action, reason, detail) VALUES (?, ?, ?, ?, ?)",
                 (time.time(), name, action, reason, json.dumps(detail, sort_keys=True)))


def _refuse_if_retired(conn: sqlite3.Connection, name: str, reason: str, what: str) -> None:
    """T75: after jimbo-dj's retirement there's no jimbo-dj to copy from or hand back to."""
    r = conn.execute("SELECT at FROM retirement WHERE state = ? ORDER BY id DESC LIMIT 1", (RETIRED,)).fetchone()
    if r:
        msg = (f"jimbo-dj is retired (since {time.strftime('%Y-%m-%d', time.gmtime(r[0]))}), so {name} can't be {what}: "
               f"undo the retirement first (traqfreq-cutover unretire --reason …)")
        _log(conn, name, "refused", reason, {"why": msg})
        raise CutoverError(msg)


def _tables_in(conn: sqlite3.Connection, schema: str) -> set[str]:
    return {r[0] for r in conn.execute(f"SELECT name FROM {schema}.sqlite_master WHERE type = 'table'")}


def owned(data_dir: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(tables, meta keys) of every owned cut-over, as recorded in library.sqlite. Empty when there's no file.
    Opened read-only: reading never creates the file."""
    p = path(data_dir)
    if not p.is_file():
        return (), ()
    conn = sqlite3.connect(f"file:{quote(str(p.resolve()))}?mode=ro", uri=True)
    try:
        if "cutovers" not in _tables_in(conn, "main"):
            return (), ()
        have = _tables_in(conn, "main")
        tables: list[str] = []
        keys: list[str] = []
        for (name,) in conn.execute("SELECT name FROM cutovers WHERE state = ? ORDER BY name", (OWNED,)):
            c = CUTOVERS.get(name)
            if c is None:
                continue
            tables += [t for t in c.tables + c.optional + c.own_tables if t in have]
            keys += list(c.meta)
        return tuple(tables), tuple(keys)
    finally:
        conn.close()


def _ro_own(data_dir: Path) -> sqlite3.Connection | None:
    p = path(data_dir)
    if not p.is_file():
        return None
    return sqlite3.connect(f"file:{quote(str(p.resolve()))}?mode=ro", uri=True, check_same_thread=False)


def retired(data_dir: Path) -> dict | None:
    """T75 (P8): jimbo-dj's retirement, if it's in force: ``{id, at, reason, record}`` (the record frozen at
    retirement: the gates, the switch-off checks, the archive), else None. Opened read-only: reading creates nothing."""
    conn = _ro_own(data_dir)
    if conn is None:
        return None
    try:
        if "retirement" not in _tables_in(conn, "main"):
            return None
        r = conn.execute("SELECT id, at, reason, record FROM retirement WHERE state = ? ORDER BY id DESC LIMIT 1",
                         (RETIRED,)).fetchone()
    finally:
        conn.close()
    if r is None:
        return None
    return {"id": r[0], "at": r[1], "reason": r[2], "record": json.loads(r[3])}


def frozen_gate(data_dir: Path, gate: str) -> dict | None:
    """T75: once jimbo-dj is retired, a cut-over gate's answer as it was at retirement (``frozen``), since its checks
    compare against jimbo-dj's file, which traqfreq no longer reads. None while jimbo-dj isn't retired."""
    ret = retired(data_dir)
    if ret is None:
        return None
    answer = (ret["record"].get("answers") or {}).get(gate)
    out = dict(answer) if isinstance(answer, dict) else {"passed": None, "note": "not checked at retirement"}
    return out | {"frozen": True, "frozen_at": ret["at"], "retired_reason": ret["reason"]}


def can_read(legacy_db: Path | None, data_dir: Path) -> bool:
    """Whether ``reader`` can open: jimbo-dj is retired (traqfreq's own file only), or its file is there."""
    return retired(data_dir) is not None or bool(legacy_db and Path(legacy_db).is_file())


def _own_reader(data_dir: Path) -> sqlite3.Connection:
    """T75: the reading connection once jimbo-dj is retired: library.sqlite alone, read-only (``mode=ro`` and
    ``query_only``), with every table every page reads under its own name (each cut-over's copy, the leftovers the
    retirement copied). The same file is attached read-only as ``own`` too, so a reader that names traqfreq's own
    tables there (``own.listens_import``) reads them as before."""
    conn = _ro_own(data_dir)
    if conn is None:
        raise legacy.LegacyDBMissing(str(path(data_dir)))
    conn.row_factory = sqlite3.Row
    conn.execute("ATTACH DATABASE ? AS own", (f"file:{quote(str(path(data_dir).resolve()))}?mode=ro",))
    conn.execute("PRAGMA query_only = ON")
    return conn


def reader(legacy_db: Path | None, data_dir: Path) -> sqlite3.Connection:
    """The reading connection every page uses: jimbo-dj's database read-only, with traqfreq's copy of every
    owned table in front of it (legacy.connect's ``own``). Before any copy it is exactly legacy.connect().
    T75: once jimbo-dj is retired, traqfreq's library.sqlite alone (``_own_reader``), with or without
    TRAQFREQ_LEGACY_DB. Raises LegacyDBMissing when neither is there."""
    if retired(data_dir) is not None:
        return _own_reader(data_dir)
    if legacy_db is None:
        raise legacy.LegacyDBMissing("TRAQFREQ_LEGACY_DB is not set")
    tables, keys = owned(data_dir)
    if not tables and not keys:
        return legacy.connect(legacy_db)
    return legacy.connect(legacy_db, own=(path(data_dir), tables, keys))


def _measure_sql(sql: str, table: str, schema: str) -> str:
    return sql.replace(f"FROM {table}", f"FROM {schema}.{table}")


def _stamp(conn: sqlite3.Connection, schema: str, tables: list[str]) -> dict:
    """What a copy was taken from (or what jimbo-dj's side holds now): each table's rows and the marks of the
    cut-over's tables: the highest listen id, jimbo-dj's newest history import and last sync (plex); its newest
    analysis (analysis, T35)."""
    def one(sql):
        r = conn.execute(sql).fetchone()
        return r[0] if r else None

    have = _tables_in(conn, schema)
    out: dict = {"rows": {t: one(f'SELECT COUNT(*) FROM {schema}."{t}"') for t in tables if t in have}}
    if "listens" in have and "listens" in tables:
        out["max_listen_id"] = one(f"SELECT MAX(id) FROM {schema}.listens")
    if "history_imports" in have and "history_imports" in tables:
        out["last_import_at"] = one(f"SELECT MAX(at) FROM {schema}.history_imports")
    if "meta" in have and "tracks" in tables:
        out["last_sync"] = one(f"SELECT value FROM {schema}.meta WHERE key = 'last_sync'")
    if "analysis" in have and "analysis" in tables:
        out["last_analyzed_at"] = one(f"SELECT MAX(analyzed_at) FROM {schema}.analysis")
    if "saved_playlists" in have and "saved_playlists" in tables:  # T37: a save or a push (pushed_at alone moves)
        out["last_playlist_at"] = one(f"SELECT MAX(MAX(updated_at), COALESCE(MAX(pushed_at), 0)) "
                                      f"FROM {schema}.saved_playlists")
    if "tag_edits" in have and "tag_edits" in tables:  # T40: an undo in jimbo-dj moves only undone_at
        out["last_tag_edit_at"] = one(f"SELECT MAX(MAX(applied_at), COALESCE(MAX(undone_at), 0)) "
                                      f"FROM {schema}.tag_edits")
    return out


def copy(legacy_db: Path, data_dir: Path, name: str, reason: str) -> dict:
    """The one-time copy of cut-over ``name`` into library.sqlite, checked before it commits:
    - per table, the same row count and no row different either way (EXCEPT both ways);
    - jimbo-dj's numbers (legacy.MEASURES) the same on the copy as on jimbo-dj's side;
    - every owned meta key the same.
    Read from jimbo-dj in one transaction (one snapshot). Refused when already owned. Returns the record."""
    if name not in CUTOVERS:
        raise CutoverError(f"no cut-over named {name!r} (known: {', '.join(sorted(CUTOVERS))})")
    if not reason.strip():
        raise CutoverError("a reason is required")
    c = CUTOVERS[name]
    conn = connect(data_dir)
    try:
        _refuse_if_retired(conn, name, reason, "copied")
        row = conn.execute("SELECT state FROM cutovers WHERE name = ?", (name,)).fetchone()
        if row and row["state"] == OWNED:
            msg = f"{name} is already owned by traqfreq: a second copy would overwrite traqfreq's own writes"
            _log(conn, name, "refused", reason, {"why": msg})
            raise CutoverError(msg)
        for need in c.requires:
            r = conn.execute("SELECT state FROM cutovers WHERE name = ?", (need,)).fetchone()
            if not r or r["state"] != OWNED:
                state = (r["state"] if r else "not_copied").replace("_", " ")
                msg = f"{name} needs the {need} cut-over owned first ({state}): run traqfreq-cutover copy {need} first"
                _log(conn, name, "refused", reason, {"why": msg})
                raise CutoverError(msg)
        legacy.attach(conn, legacy_db, "legacy")
        t0 = time.time()
        problems: list[str] = []
        conn.execute("BEGIN IMMEDIATE")
        try:
            in_legacy = _tables_in(conn, "legacy")
            in_own = _tables_in(conn, "main")
            missing = [t for t in c.tables if t not in in_legacy]
            if missing:
                raise CutoverError(f"not in jimbo-dj's database: {', '.join(missing)}")
            tables = list(c.tables) + [t for t in c.optional if t in in_legacy]
            clash = [t for t in tables + list(c.own_tables) if t in in_own or t in TRAQFREQ_TABLES]
            if clash:
                raise CutoverError(f"already in library.sqlite: {', '.join(clash)}")
            counts: dict[str, dict] = {}
            for t in tables:
                sql = conn.execute("SELECT sql FROM legacy.sqlite_master WHERE type = 'table' AND name = ?",
                                   (t,)).fetchone()[0]
                conn.execute(sql)  # unqualified CREATE: main, i.e. library.sqlite
                for (isql,) in conn.execute("SELECT sql FROM legacy.sqlite_master WHERE type = 'index' "
                                            "AND tbl_name = ? AND sql IS NOT NULL", (t,)).fetchall():
                    conn.execute(isql)
                conn.execute(f'INSERT INTO main."{t}" SELECT * FROM legacy."{t}"')
                n_legacy = conn.execute(f'SELECT COUNT(*) FROM legacy."{t}"').fetchone()[0]
                n_own = conn.execute(f'SELECT COUNT(*) FROM main."{t}"').fetchone()[0]
                cols = "*"
                if t in c.blobs:  # every column but the blob, then the blobs by their lengths per key (_blob_check)
                    cols = ", ".join(f'"{r[1]}"' for r in conn.execute(f'PRAGMA legacy.table_info("{t}")')
                                     if r[1] != c.blobs[t][1])
                only_legacy = conn.execute(
                    f'SELECT COUNT(*) FROM (SELECT {cols} FROM legacy."{t}" EXCEPT SELECT {cols} FROM main."{t}")'
                ).fetchone()[0]
                only_own = conn.execute(
                    f'SELECT COUNT(*) FROM (SELECT {cols} FROM main."{t}" EXCEPT SELECT {cols} FROM legacy."{t}")'
                ).fetchone()[0]
                counts[t] = {"jimbodj": n_legacy, "traqfreq": n_own, "only_jimbodj": only_legacy,
                             "only_traqfreq": only_own}
                if n_legacy != n_own or only_legacy or only_own:
                    problems.append(f"{t}: {n_legacy} rows in jimbo-dj, {n_own} copied, "
                                    f"{only_legacy} only in jimbo-dj, {only_own} only in the copy")
                if t in c.blobs:
                    counts[t]["by"] = by = _blob_check(conn, t, *c.blobs[t])
                    problems += [f"{t} {k}: {v['jimbodj']} in jimbo-dj, {v['traqfreq']} in the copy"
                                 for k, v in by.items() if v["jimbodj"] != v["traqfreq"]]
            meta: dict[str, dict] = {}
            if "meta" in in_legacy:
                for k in c.meta:
                    r = conn.execute("SELECT value FROM legacy.meta WHERE key = ?", (k,)).fetchone()
                    if r is not None:
                        conn.execute("INSERT INTO main.meta (key, value) VALUES (?, ?) "
                                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (k, r[0]))
                    mine = conn.execute("SELECT value FROM main.meta WHERE key = ?", (k,)).fetchone()
                    meta[k] = {"jimbodj": r[0] if r else None, "traqfreq": mine[0] if mine else None}
                    if (r[0] if r else None) != (mine[0] if mine else None):
                        problems.append(f"meta {k}: differs")
            measures: dict[str, dict] = {}
            for mid, table, sql, _stored in legacy.MEASURES:
                if table not in tables:
                    continue
                a = conn.execute(_measure_sql(sql, table, "legacy")).fetchone()[0]
                b = conn.execute(_measure_sql(sql, table, "main")).fetchone()[0]
                measures[mid] = {"jimbodj": a, "traqfreq": b}
                if a != b:
                    problems.append(f"{mid}: jimbo-dj counts {a}, the copy {b}")
            for mid, table, sql in c.measures:
                a = conn.execute(_measure_sql(sql, table, "legacy")).fetchone()[0]
                b = conn.execute(_measure_sql(sql, table, "main")).fetchone()[0]
                measures[mid] = {"jimbodj": a, "traqfreq": b}
                if a != b:
                    problems.append(f"{mid}: jimbo-dj counts {a}, the copy {b}")
            stamp = _stamp(conn, "legacy", tables)
            check = {"tables": counts, "meta": meta, "measures": measures}
            if problems:
                raise CutoverError("the copy doesn't match jimbo-dj: " + "; ".join(problems))
            if c.after_copy is not None:
                check["after_copy"] = c.after_copy(conn)
            now = time.time()
            conn.execute("INSERT INTO cutovers (name, state, copied_at, stamp, counts, note) VALUES (?, ?, ?, ?, ?, ?) "
                         "ON CONFLICT(name) DO UPDATE SET state = excluded.state, copied_at = excluded.copied_at, "
                         "stamp = excluded.stamp, counts = excluded.counts, note = excluded.note",
                         (name, OWNED, now, json.dumps(stamp, sort_keys=True), json.dumps(check, sort_keys=True),
                          reason))
            _log(conn, name, "copied", reason, {"tables": tables, "check": check, "stamp": stamp,
                                                 "seconds": round(time.time() - t0, 2),
                                                 "undo": f"traqfreq-cutover rollback {name} --reason …"})
            conn.execute("COMMIT")
        except BaseException as e:
            conn.execute("ROLLBACK")
            why = str(e) if isinstance(e, CutoverError) else f"{type(e).__name__}: {e}"
            _log(conn, name, "refused", reason, {"why": why})
            if isinstance(e, CutoverError):
                raise
            raise CutoverError(why) from e
        conn.execute("DETACH DATABASE legacy")
    finally:
        conn.close()
    _check_reader(legacy_db, data_dir, name, check)
    gatecache.forget(data_dir)  # the gates answer differently now: asked again on the next read
    return record(data_dir, name)


def _blob_check(conn: sqlite3.Connection, table: str, key: str, blob: str) -> dict:
    """Per ``key`` (embeddings: each kind), the rows and the sum of ``length(blob)`` on both sides: how the copy of a
    table of blobs is checked, instead of EXCEPT on the blobs themselves."""
    def side(schema):
        return {str(k): {"rows": n, "bytes": b} for k, n, b in conn.execute(
            f'SELECT "{key}", COUNT(*), COALESCE(SUM(length("{blob}")), 0) FROM {schema}."{table}" GROUP BY "{key}"')}

    a, b = side("legacy"), side("main")
    return {k: {"jimbodj": a.get(k), "traqfreq": b.get(k)} for k in sorted(set(a) | set(b))}


def _check_reader(legacy_db: Path, data_dir: Path, name: str, check: dict) -> None:
    """After the commit: the reading connection must show the copy, not jimbo-dj's side (which may already have
    moved on, so the copy's own numbers are the yardstick). If it doesn't, the cut-over is rolled back."""
    conn = reader(legacy_db, data_dir)
    try:
        bad = []
        for t, n in check["tables"].items():
            got = conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            if got != n["traqfreq"]:
                bad.append(f"{t}: the reading connection sees {got}, the copy has {n['traqfreq']}")
        for mid, sql in [(m[0], m[2]) for m in legacy.MEASURES] + [(m[0], m[2]) for m in CUTOVERS[name].measures]:
            if mid in check["measures"]:
                got = conn.execute(sql).fetchone()[0]
                if got != check["measures"][mid]["traqfreq"]:
                    bad.append(f"{mid}: the reading connection counts {got}")
    finally:
        conn.close()
    if bad:
        rollback(data_dir, name, "the reading connection didn't show the copy: " + "; ".join(bad))
        raise CutoverError("rolled back: " + "; ".join(bad))


def rollback(data_dir: Path, name: str, reason: str) -> dict:
    """Hand cut-over ``name`` back to jimbo-dj's copy: its tables renamed ``<table>__rolled_back_<unix time>``
    (their indexes dropped, so a later copy can make them again), its meta keys removed (their values kept in
    the log), state ``rolled_back``. Reads go back to jimbo-dj's copy at once; nothing traqfreq wrote is lost."""
    if not reason.strip():
        raise CutoverError("a reason is required")
    conn = connect(data_dir)
    try:
        _refuse_if_retired(conn, name, reason, "rolled back")
        row = conn.execute("SELECT state FROM cutovers WHERE name = ?", (name,)).fetchone()
        if not row or row["state"] != OWNED:
            msg = f"{name} isn't owned by traqfreq, so there's nothing to roll back"
            _log(conn, name, "refused", reason, {"why": msg})
            raise CutoverError(msg)
        c = CUTOVERS[name]
        suffix = f"__rolled_back_{int(time.time())}"
        conn.execute("BEGIN IMMEDIATE")
        try:
            have = _tables_in(conn, "main")
            moved = {}
            for t in c.tables + c.optional + c.own_tables:
                if t not in have:
                    continue
                for (idx,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = ? "
                                           "AND sql IS NOT NULL", (t,)).fetchall():
                    conn.execute(f'DROP INDEX "{idx}"')
                conn.execute(f'ALTER TABLE "{t}" RENAME TO "{t}{suffix}"')
                moved[t] = t + suffix
            keys = {k: v for k, v in conn.execute(
                f"SELECT key, value FROM meta WHERE key IN ({','.join('?' * len(c.meta))})", c.meta)} if c.meta else {}
            if keys:
                conn.execute(f"DELETE FROM meta WHERE key IN ({','.join('?' * len(keys))})", tuple(keys))
            conn.execute("UPDATE cutovers SET state = ?, note = ? WHERE name = ?", (ROLLED_BACK, reason, name))
            _log(conn, name, "rolled_back", reason, {"tables": moved, "meta": keys,
                                                      "undo": f"traqfreq-cutover copy {name} --reason …"})
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    gatecache.forget(data_dir)  # the gates answer differently now: asked again on the next read
    return record(data_dir, name)


# --- the switch-off check (T30): has jimbo-dj written an owned table since the copy? -------------------------
# Per table, which of jimbo-dj's rows are new since the copy: (rule, the stamp mark it compares with, columns named).
# A table without a rule is compared by count alone (listen_matches: rematch rewrites it whole).
NEW_ROWS: dict[str, tuple[str, str, str]] = {
    "listens": ("id > ?", "max_listen_id", "id, source, started_at, artist, title"),
    "history_imports": ("at > ?", "last_import_at", "id, source, at, rows, added, note"),
    "tracks": ("seen_at > ?", "last_sync", "rating_key, artist, title, seen_at, removed_at"),
    "albums": ("seen_at > ?", "last_sync", "album_key, title, seen_at"),
    "artists": ("seen_at > ?", "last_sync", "artist_key, title, seen_at"),
    "mb_artists": ("fetched_at > ?", "copied_at", "mbid, name, fetched_at"),
    "mb_releases": ("fetched_at > ?", "copied_at", "mbid, title, fetched_at"),
    "mb_artist_names": ("fetched_at > ?", "copied_at", "name, mbid, fetched_at"),
    # T35, cut-over 3: jimbo-dj's analyzer stores a result with analyzed_at (embeddings and features with it, so
    # they're compared by count); retagged rows carry their own time.
    "analysis": ("analyzed_at > ?", "last_analyzed_at", "rating_key, version, status, analyzed_at, host"),
    "retagged": ("at > ?", "copied_at", "rating_key, analysed_size, new_size, at"),
    # T37, cut-over 4: a save or rename moves updated_at (a push alone moves pushed_at: the last_playlist_at mark);
    # mixes, cluster runs and bans are added with their time (clusters and members come with a run: by count).
    "saved_playlists": ("updated_at > ?", "copied_at", "id, kind, title, updated_at, pushed_at, in_plex"),
    "mixes": ("created_at > ?", "copied_at", "id, kind, period, title, created_at"),
    "cluster_runs": ("created_at > ?", "copied_at", "id, created_at, clusters, tracks"),
    "bans": ("created_at > ?", "copied_at", "id, kind, ref, label, created_at"),
    # T40, cut-over 5: a Fix in jimbo-dj adds tag_edits (and with the files, tag_file_edits) rows with applied_at (its
    # undo moves only undone_at: the last_tag_edit_at mark); the file_tags job stamps each file it reads.
    "tag_edits": ("applied_at > ?", "copied_at", "id, batch, album_key, title, artist, applied_at, undone_at"),
    "tag_file_edits": ("applied_at > ?", "copied_at", "id, batch, album_key, rating_key, path, applied_at, undone_at"),
    "file_tags": ("read_at > ?", "copied_at", "rating_key, genres, read_at, error"),
    # T45, cut-over 8: an artist page or a setlist is stamped when fetched, a journey event when the journey is rebuilt
    # (jimbo-dj rebuilds it when it starts, too), a stats row when built (also when jimbo-dj starts or a page reads a
    # stale row).
    "mb_artist_pages": ("fetched_at > ?", "copied_at", "mbid, status, fetched_at"),
    "journey_events": ("updated_at > ?", "copied_at", "id, event, kind, name, updated_at"),
    "setlist_cache": ("fetched_at > ?", "copied_at", "id, fetched_at"),
    "stats": ("built_at > ?", "copied_at", "name, params, version, built_at"),
}
MARKS = ("last_sync", "max_listen_id", "last_import_at", "last_analyzed_at", "last_playlist_at", "last_tag_edit_at")
EXAMPLES = 10


def _num(v) -> float:
    """A stamp mark as a number to compare with (None: nothing was there, so any row is new)."""
    try:
        return float(v)
    except (TypeError, ValueError):
        return float("-inf")


def switch_off(legacy_db: Path, rec: dict, limit: int = EXAMPLES) -> dict:
    """For an owned cut-over: jimbo-dj's side now against the stamp taken at the copy. Each table's rows then and
    now, and the rows new on jimbo-dj's side by its rule (``NEW_ROWS``, up to ``limit`` named, newest first); the
    marks (last_sync, highest listen id, newest import) then and now. ``clean`` when nothing moved. Rows found here
    were missed by traqfreq: they're never merged by themselves (docs/specs/t29-cutovers.md)."""
    stamp = rec.get("stamp") or {}
    copied_rows = stamp.get("rows") or {}
    conn = legacy.connect(legacy_db)  # jimbo-dj's own file, not the reading connection's views
    try:
        now = _stamp(conn, "main", list(copied_rows))
        have = _tables_in(conn, "main")
        tables = []
        for t, then in copied_rows.items():
            entry = {"table": t, "copied": then, "now": now["rows"].get(t), "new": None, "rule": None,
                     "examples": []}
            rule = NEW_ROWS.get(t)
            if rule and t in have:
                where, mark, cols = rule
                since = rec.get("copied_at") if mark == "copied_at" else stamp.get(mark)
                arg = _num(since)
                entry["rule"] = {"where": where.replace("?", "…"), "mark": mark, "since": since}
                entry["new"] = conn.execute(f'SELECT COUNT(*) FROM "{t}" WHERE {where}', (arg,)).fetchone()[0]
                if entry["new"]:
                    order = cols.split(",")[0].strip() if mark == "max_listen_id" else where.split()[0]
                    entry["examples"] = [dict(r) for r in conn.execute(
                        f'SELECT {cols} FROM "{t}" WHERE {where} ORDER BY {order} DESC LIMIT ?', (arg, limit))]
            entry["moved"] = entry["now"] != entry["copied"] or bool(entry["new"])
            tables.append(entry)
        marks = {m: {"copied": stamp.get(m), "now": now.get(m), "moved": stamp.get(m) != now.get(m)}
                 for m in MARKS if m in stamp or m in now}
    finally:
        conn.close()
    missed = sum(e["new"] or 0 for e in tables)
    clean = not any(e["moved"] for e in tables) and not any(m["moved"] for m in marks.values())
    return {"checked_at": time.time(), "clean": clean, "missed": missed, "tables": tables, "marks": marks}


# --- the run log (T30; cut-over 6's log page shows it: scheduler.runs_log) ---------------------------------------------------------------
def log_run(data_dir: Path, job: str, started_at: float, ok: bool, counts: dict, note: str, reason: str,
            undo: str) -> int:
    """One run (a sync now; imports and other jobs later) into ``runs``: when, how long, ok or not, its counts, note,
    reason and how to undo it."""
    conn = connect(data_dir)
    try:
        cur = conn.execute("INSERT INTO runs (job, started_at, seconds, ok, counts, note, reason, undo) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                           (job, started_at, round(time.time() - started_at, 2), int(bool(ok)),
                            json.dumps(counts, sort_keys=True), note, reason, undo))
        return cur.lastrowid
    finally:
        conn.close()


def runs(data_dir: Path, limit: int = 20, job: str | None = None) -> list[dict]:
    """The newest runs, newest first. Empty when there's no file (reading never creates it)."""
    p = path(data_dir)
    if not p.is_file():
        return []
    conn = sqlite3.connect(f"file:{quote(str(p.resolve()))}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        if "runs" not in _tables_in(conn, "main"):
            return []
        q = "SELECT * FROM runs" + (" WHERE job = ?" if job else "") + " ORDER BY id DESC LIMIT ?"
        return [{**dict(r), "ok": bool(r["ok"]), "counts": json.loads(r["counts"])}
                for r in conn.execute(q, ((job,) if job else ()) + (limit,))]
    finally:
        conn.close()


def record(data_dir: Path, name: str) -> dict:
    """One cut-over: its registry entry, state and copy record (or ``state: not_copied``)."""
    c = CUTOVERS[name]
    out = {"name": name, "title": c.title, "tables": list(c.tables), "optional": list(c.optional),
           "own_tables": list(c.own_tables),
           "meta": list(c.meta), "state": "not_copied", "copied_at": None, "stamp": None, "check": None, "note": None}
    if not path(data_dir).is_file():
        return out
    conn = connect(data_dir)
    try:
        r = conn.execute("SELECT * FROM cutovers WHERE name = ?", (name,)).fetchone()
    finally:
        conn.close()
    if r:
        out.update(state=r["state"], copied_at=r["copied_at"], stamp=json.loads(r["stamp"]),
                   check=json.loads(r["counts"]), note=r["note"])
    return out


def status(data_dir: Path, log_limit: int = 20, legacy_db: Path | None = None) -> dict:
    """Every cut-over's record and the newest log entries, and the newest runs. With ``legacy_db``, each owned
    cut-over also gets its switch-off check (``switch_off``; ``None`` for one not owned)."""
    log: list[dict] = []
    if path(data_dir).is_file():
        conn = connect(data_dir)
        try:
            log = [{"id": r["id"], "at": r["at"], "name": r["name"], "action": r["action"], "reason": r["reason"],
                    "detail": json.loads(r["detail"])}
                   for r in conn.execute("SELECT * FROM cutover_log ORDER BY id DESC LIMIT ?", (log_limit,))]
        finally:
            conn.close()
    cutovers = [record(data_dir, n) for n in CUTOVERS]
    ret = retired(data_dir)
    for rec in cutovers:
        rec["switch_off"] = None
        if ret is not None:  # T75: frozen at retirement (jimbo-dj's file isn't read any more)
            so = (ret["record"].get("switch_off") or {}).get(rec["name"])
            rec["switch_off"] = so and {**so, "frozen": True, "frozen_at": ret["at"]}
        elif legacy_db is not None and rec["state"] == OWNED:
            try:
                rec["switch_off"] = switch_off(legacy_db, rec)
            except (legacy.LegacyDBMissing, sqlite3.Error) as e:
                rec["switch_off"] = {"error": f"{type(e).__name__}: {e}"}
    return {"file": str(path(data_dir)), "cutovers": cutovers, "log": log, "runs": runs(data_dir, 10),
            "retired": ret and {"at": ret["at"], "reason": ret["reason"]}}


def main(argv: list[str] | None = None) -> int:
    """``traqfreq-cutover status | copy <name> --reason … | rollback <name> --reason … [--leave-pushes | --leave-batches] | sync --reason … [--no-musicbrainz]
    | history --reason … | musicbrainz --reason … [--limit N] | upload <source> FILE… --reason … | imports
    | undo <import> --reason … | redo <import> --reason … | listenbrainz --reason … | timezone <zone|default> --reason … | job <name> --reason … [--force]
    | job-undo <run id> --reason … | jobs | file-tags --reason … | schedule | schedule-run <job> --reason …
    | schedule-switch <job> on|off --reason … | backup --reason … | backups | backup-check <day>
    | backup-restore <backup folder> <empty folder> | retire-gate | retire --reason … | unretire --reason …
    | gate-record p5 --answer FILE --reason …`` (or ``gate-record c7 --reason … --accept``). Uses TRAQFREQ_DATA_DIR
    and TRAQFREQ_LEGACY_DB like the app. Run on the mini at deploy, never against real data in tests."""
    import argparse

    from .settings import Settings

    ap = argparse.ArgumentParser(prog="traqfreq-cutover", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sync = sub.add_parser("sync", help="T30/T31: a Plex sync into library.sqlite, then the Last.fm and Plex history "
                                       "imports and MusicBrainz (only once plex is owned)")
    sync.add_argument("--reason", required=True)
    sync.add_argument("--no-musicbrainz", action="store_true", help="leave the MusicBrainz lookups to the next run")
    hist = sub.add_parser("history", help="T31: the Last.fm and Plex history imports only")
    hist.add_argument("--reason", required=True)
    mb = sub.add_parser("musicbrainz", help="T31: the MusicBrainz lookups only")
    mb.add_argument("--reason", required=True)
    mb.add_argument("--limit", type=int, default=None)
    up = sub.add_parser("upload", help="T32: import Spotify, Apple Music or Last.fm export files into library.sqlite")
    up.add_argument("source", choices=("spotify", "applemusic", "lastfm"))
    up.add_argument("files", nargs="+", type=Path)
    up.add_argument("--reason", required=True)
    sub.add_parser("imports", help="T32: every import, its state and whether it can be undone")
    lb = sub.add_parser("listenbrainz", help="T33: new ListenBrainz listens into library.sqlite (from the newest one on)")
    lb.add_argument("--reason", required=True)
    tzp = sub.add_parser("timezone", help="T34: the listening time zone (meta history_tz); 'default' goes back to TZ")
    tzp.add_argument("zone")
    tzp.add_argument("--reason", required=True)
    jb = sub.add_parser("job", help="T39: run one playlist job now (daily_mix, weekly_mix, dig_mix, this_day, refresh, "
                                    "recluster), then push what it saved as the switches say (only once playlists is owned)")
    jb.add_argument("job", choices=("daily_mix", "weekly_mix", "dig_mix", "this_day", "refresh", "recluster"))
    jb.add_argument("--reason", required=True)
    jb.add_argument("--force", action="store_true", help="recluster only: don't wait for 95%% of the library analysed")
    ju = sub.add_parser("job-undo", help="T39: undo one playlist job run (its runs id): saves, switches and pushes")
    ju.add_argument("run_id", type=int)
    ju.add_argument("--reason", required=True)
    sub.add_parser("jobs", help="T39: the playlist jobs, their times and last runs")
    ft = sub.add_parser("file-tags", help="T41: read the files' genre tags into file_tags now (only once tags is owned; "
                                           "reads the files, writes only the database)")
    ft.add_argument("--reason", required=True)
    sub.add_parser("schedule", help="T42: traqfreq's scheduler, each job on or off with its next and last runs, the jobs "
                                    "named for P7, and jimbo-dj's scheduler as its database shows it")
    sr = sub.add_parser("schedule-run", help="T42: run one of the scheduler's jobs now (waits for it)")
    sr.add_argument("job")
    sr.add_argument("--reason", required=True)
    ss = sub.add_parser("schedule-switch", help="T42: switch one of the scheduler's jobs on or off")
    ss.add_argument("job")
    ss.add_argument("state", choices=("on", "off"))
    ss.add_argument("--reason", required=True)
    bk = sub.add_parser("backup", help="T44: back up library.sqlite and traqfreq.sqlite into backups/ now, checked, "
                                       "keeping 7 daily and 4 weekly")
    bk.add_argument("--reason", required=True)
    sub.add_parser("backups", help="T44: every kept backup, its check, the newest run and restore")
    bc = sub.add_parser("backup-check", help="T44: the restore check again on one kept backup (its day)")
    bc.add_argument("day")
    br = sub.add_parser("backup-restore", help="T44: restore a backup folder into an empty data folder, checked "
                                               "(on the laptop: never into a live data folder)")
    br.add_argument("src", type=Path)
    br.add_argument("dest", type=Path)
    sub.add_parser("retire-gate", help="T75 (P8): the P8 gate: every cut-over owned and gated, jimbo-dj off a week")
    rt = sub.add_parser("retire", help="T75 (P8): retire jimbo-dj (refused unless the P8 gate passes): archive its last "
                                       "database into backups/, copy the leftovers, freeze the gates; then "
                                       "TRAQFREQ_LEGACY_DB can be unset")
    rt.add_argument("--reason", required=True)
    ur = sub.add_parser("unretire", help="T75 (P8): undo the retirement (reads go back to jimbo-dj's file)")
    ur.add_argument("--reason", required=True)
    gr = sub.add_parser("gate-record", help="T75 (P8): record a script-only gate's answer (p5_gate.py --json), or "
                                            "accept a gate that can't pass, with a reason (--accept)")
    gr.add_argument("gate", choices=("p5", "c1", "c2", "c3", "c4", "c5", "c6", "c7", "d"))
    gr.add_argument("--answer", type=Path, help="the script's --json output, saved to a file (required for p5)")
    gr.add_argument("--reason", required=True)
    gr.add_argument("--accept", action="store_true",
                    help="accept it without the script passing (the reason says why); shown and logged as accepted")
    for cmd in ("undo", "redo"):
        p = sub.add_parser(cmd, help=f"T32: {cmd} one import (its history_imports id)")
        p.add_argument("import_id", type=int)
        p.add_argument("--reason", required=True)
    for cmd in ("copy", "rollback"):
        p = sub.add_parser(cmd)
        p.add_argument("name", choices=sorted(CUTOVERS))
        p.add_argument("--reason", required=True)
        if cmd == "rollback":  # T38: rollback playlists undoes every push first; T40: rollback tags every batch
            p.add_argument("--leave-pushes", action="store_true",
                           help="playlists only: hand back without undoing traqfreq's pushes (servers left as they are)")
            p.add_argument("--leave-batches", action="store_true",
                           help="tags only: hand back without undoing traqfreq's Fix in Plex batches (Plex left as it is)")
    args = ap.parse_args(argv)
    s = Settings.from_env()
    try:
        if args.cmd == "status":
            out = status(s.data_dir, legacy_db=s.legacy_db)
        elif args.cmd == "sync":
            from . import plexsync

            out = plexsync.run_all(s, args.reason, musicbrainz=not args.no_musicbrainz)
            if not out["sync"].get("ok"):
                raise CutoverError(out["sync"]["note"])
        elif args.cmd == "history":
            from . import playlog

            out = {"history": playlog.after_sync(s, args.reason)}
        elif args.cmd == "listenbrainz":
            from . import playlog

            out = playlog.import_listenbrainz(s, args.reason)
        elif args.cmd == "musicbrainz":
            from . import playlog

            out = playlog.enrich(s, args.reason, limit=args.limit)
        elif args.cmd == "timezone":
            from . import imports

            out = imports.set_timezone(s, "" if args.zone == "default" else args.zone, args.reason)
        elif args.cmd in ("upload", "imports", "undo", "redo"):
            from . import imports

            if args.cmd == "upload":
                out = imports.upload(s, args.source, args.reason, [(f.name, f.read_bytes()) for f in args.files])
            elif args.cmd == "imports":
                out = imports.listing(s)
            else:
                out = getattr(imports, args.cmd)(s, args.import_id, args.reason)
        elif args.cmd in ("job", "job-undo", "jobs"):
            from . import playlist_jobs

            if args.cmd == "jobs":
                out = playlist_jobs.state(s)
            elif args.cmd == "job":
                out = playlist_jobs.run(s, args.job, args.reason, force=args.force)
            else:
                out = playlist_jobs.undo_run(s, args.run_id, args.reason)
        elif args.cmd in ("schedule", "schedule-run", "schedule-switch"):
            from . import scheduler

            if args.cmd == "schedule":
                out = scheduler.state(s)
            elif args.cmd == "schedule-run":
                out = scheduler.run_now(s, args.job, args.reason, wait=True)
            else:
                out = scheduler.set_enabled(s, args.job, args.state == "on", args.reason)
        elif args.cmd in ("backup", "backups", "backup-check", "backup-restore"):
            from . import backups

            if args.cmd == "backup":
                out = backups.run(s, args.reason)
            elif args.cmd == "backups":
                out = backups.listing(s)
            elif args.cmd == "backup-check":
                out = backups.check(s.data_dir, args.day)
            else:
                out = backups.restore(args.src, args.dest)
            if args.cmd != "backups" and not out["ok"]:
                print(json.dumps(out, indent=2, sort_keys=True, default=str))
                raise CutoverError("the backup didn't check (above)")
        elif args.cmd in ("retire-gate", "retire", "unretire", "gate-record"):
            from . import retire

            if args.cmd == "unretire":
                out = retire.unretire(s, args.reason)
            elif args.cmd == "gate-record":
                answer = None
                if args.answer is not None:
                    try:
                        answer = json.loads(args.answer.read_text())
                    except (OSError, ValueError) as e:
                        raise CutoverError(f"can't read the answer: {e}") from e
                out = retire.record_gate(s, args.gate, args.reason, answer, accept=args.accept)
            else:
                import dataclasses
                import os

                from .app import create_app

                os.environ["TRAQFREQ_WATCH"] = "off"  # this process only asks the gates: no watcher, no scheduler
                app = create_app(dataclasses.replace(s, scheduler=False))
                answers = {} if retired(s.data_dir) else app.state.gate_answers()
                out = (retire.gate(s, answers) if args.cmd == "retire-gate"
                       else retire.retire(s, args.reason, answers))
                if args.cmd == "retire-gate" and not out["passed"]:
                    print(json.dumps(out, indent=2, sort_keys=True, default=str))
                    raise CutoverError("the P8 gate hasn't passed (above)")
        elif args.cmd == "file-tags":
            from . import file_tags

            out = file_tags.run(s, args.reason)
        elif args.cmd == "copy":
            if s.legacy_db is None:
                raise CutoverError("TRAQFREQ_LEGACY_DB is not set")
            out = copy(s.legacy_db, s.data_dir, args.name, args.reason)
        else:
            out = {}
            if args.name == "playlists" and not args.leave_pushes and record(s.data_dir, "playlists")["state"] == OWNED:
                from . import playlist_push  # T38: every push undone from the log, newest first, before handing back

                out["pushes"] = playlist_push.undo_all(s, args.reason)
                if out["pushes"]["failed"]:
                    print(json.dumps(out, indent=2, sort_keys=True))
                    raise CutoverError(f"{len(out['pushes']['failed'])} pushes couldn't be undone (above), so nothing "
                                       f"was rolled back; the ones undone stay undone. Fix them and run it again, or "
                                       f"add --leave-pushes.")
            if args.name == "tags" and not args.leave_batches and record(s.data_dir, "tags")["state"] == OWNED:
                from . import tagfix  # T40/T41: every batch traqfreq applied (Plex and files) undone first

                out["batches"] = tagfix.undo_all(s, args.reason)
                if out["batches"]["failed"]:
                    print(json.dumps(out, indent=2, sort_keys=True))
                    raise CutoverError(f"{len(out['batches']['failed'])} Fix in Plex batches couldn't be undone (above), "
                                       f"so nothing was rolled back; the ones undone stay undone. Fix them and run it "
                                       f"again, or add --leave-batches.")
            out |= rollback(s.data_dir, args.name, args.reason)
    except (CutoverError, RuntimeError, LookupError, ValueError) as e:  # retire.RetireError is a RuntimeError
        print(f"refused: {e}")
        return 1
    print(json.dumps(out, indent=2, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
