"""Local dev against realistic data: fetch a snapshot, sample it, run traqfreq on it.

    uv run python scripts/dev.py            # fetch (if missing), seed (if missing), run on :4492
    uv run python scripts/dev.py fetch      # jimbo-dj's GET /api/backup -> data/dev/snapshot.sqlite
    uv run python scripts/dev.py seed --tracks 2000 [--seed 7] [--full]
    uv run python scripts/dev.py run [--vite] [--build]

Why this shape (docs/specs/t31b-jimbo-ui.md, "Local dev"):
- Never open jimbo-dj's SQLite over SMB from the laptop: a checkpoint from
  another host broke its database on 2026-11-10. The snapshot is made on the
  mini by jimbo-dj itself (GET /api/backup, SQLite's online backup) and comes
  over Tailscale as a closed file; nothing here touches the live file.
- Everything lands in data/dev/ (git-ignored, like all of data/ and *.sqlite).
  Real data never goes into git or into tests: tests use only
  scripts/make_fixture.py.
- The run turns off every writer and every outside call: no Plex, Last.fm,
  MusicBrainz, Jellyfin, Navidrome, watcher or nightly run. It only reads.
"""

from __future__ import annotations

import argparse
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / "data" / "dev"
SNAPSHOT = DEV / "snapshot.sqlite"
SEED = DEV / "jimbodj.sqlite"
DATA = DEV / "data"  # traqfreq's own data dir for the dev run (caches, its library.sqlite never made)
DEFAULT_URL = "http://macmini:4490"

# Tables copied whole when they have no track key: small, and pages read them as a whole.
WHOLE_LIMIT = 50_000


# ---------- fetch ----------

def fetch(url: str = DEFAULT_URL, out: Path = SNAPSHOT) -> Path:
    """Download jimbo-dj's online backup. Writes to a .part file, checks it, then renames."""
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(".part")
    src = url.rstrip("/") + "/api/backup"
    print(f"Fetching {src} …", flush=True)
    with urllib.request.urlopen(src, timeout=900) as r, part.open("wb") as f:  # noqa: S310 (Tailscale URL from the command line)
        shutil.copyfileobj(r, f, 1 << 20)
    con = sqlite3.connect(f"file:{part}?mode=ro", uri=True)
    try:
        ok = con.execute("PRAGMA quick_check").fetchone()[0]
        tracks = con.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
    finally:
        con.close()
    if ok != "ok":
        part.unlink(missing_ok=True)
        raise SystemExit(f"The snapshot failed SQLite's quick check ({ok}); nothing kept.")
    part.replace(out)
    print(f"Snapshot: {_show(out)} ({out.stat().st_size / 1e6:.0f} MB, {tracks:,} track rows)")
    return out


# ---------- seed ----------

def _show(p: Path) -> str:
    """A path relative to the repo when it is inside it."""
    return str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)


def _cols(con: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in con.execute(f'PRAGMA src.table_info("{table}")')]


def seed(snapshot: Path = SNAPSHOT, out: Path = SEED, tracks: int = 2000, rng_seed: int = 7, full: bool = False) -> dict:
    """Sample N random live tracks with everything that hangs off them into a small DB.

    The snapshot is opened read-only. Tables:
    - tracks: N live tracks plus up to N/50 removed ones (so "removed" stays visible).
    - albums, artists: the sampled tracks' keys. mb_artists, mb_releases: their MBIDs.
    - any table with a rating_key column (analysis, features, file_tags, listen_matches,
      cluster_members, tags …): the sampled tracks' rows.
    - listens: every listen of the sampled tracks' songs (match keys), and every listen of
      the same share of songs not in the library, so a repeat or duplicate keeps the listen
      it is of and "counted once" still adds up.
    - every other table: whole if it has at most 50,000 rows (meta, imports, playlists,
      stored stats …), else empty. Stored stats are jimbo-dj's full-library numbers, so
      compare cards show differences on a sample; --full keeps everything.
    """
    if not snapshot.exists():
        raise SystemExit(f"No snapshot at {snapshot}: run `scripts/dev.py fetch` first.")
    out.parent.mkdir(parents=True, exist_ok=True)
    for p in (out, out.with_name(out.name + "-wal"), out.with_name(out.name + "-shm")):
        p.unlink(missing_ok=True)
    if full:
        src = sqlite3.connect(f"file:{snapshot}?mode=ro", uri=True)
        dst = sqlite3.connect(out)
        src.backup(dst)
        src.close(), dst.close()
        print(f"Seed: the whole snapshot → {_show(out)}")
        return {"full": True}

    # uri=True on the main connection so ATTACH takes a file: URI; the snapshot is attached mode=ro.
    con = sqlite3.connect(f"file:{out}", uri=True)
    con.execute("ATTACH DATABASE ? AS src", (f"file:{snapshot}?mode=ro",))

    schema = con.execute(
        "SELECT type, name, tbl_name, sql FROM src.sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' "
        "ORDER BY CASE type WHEN 'table' THEN 0 WHEN 'view' THEN 1 ELSE 2 END"
    ).fetchall()
    tables = [n for t, n, _, _ in schema if t == "table"]
    for t, n, _, sql in schema:
        if t == "table":
            con.execute(sql)
    rnd = random.Random(rng_seed)

    live = [r[0] for r in con.execute("SELECT rating_key FROM src.tracks WHERE removed_at IS NULL")]
    gone = [r[0] for r in con.execute("SELECT rating_key FROM src.tracks WHERE removed_at IS NOT NULL")]
    keys = rnd.sample(live, min(tracks, len(live))) + rnd.sample(gone, min(max(tracks // 50, 1), len(gone)))
    share = len(keys) / max(len(live) + len(gone), 1)
    con.execute("CREATE TEMP TABLE pick(rating_key PRIMARY KEY)")
    con.executemany("INSERT INTO pick VALUES (?)", [(k,) for k in keys])

    counts: dict[str, int] = {}

    def copy(table: str, where: str) -> None:
        cols = ", ".join(f'"{c}"' for c in _cols(con, table))
        con.execute(f'INSERT OR IGNORE INTO main."{table}" ({cols}) SELECT {cols} FROM src."{table}" WHERE {where}')

    copy("tracks", "rating_key IN (SELECT rating_key FROM pick)")
    if "albums" in tables:
        copy("albums", "album_key IN (SELECT album_key FROM main.tracks)")
    if "artists" in tables:
        copy("artists", "artist_key IN (SELECT artist_key FROM main.tracks)")
    if "mb_artists" in tables:
        copy("mb_artists", "mbid IN (SELECT mbid FROM main.artists WHERE mbid IS NOT NULL)")
    if "mb_releases" in tables:
        copy("mb_releases", "mbid IN (SELECT mbid FROM main.albums WHERE mbid IS NOT NULL) "
             "OR group_mbid IN (SELECT mbid FROM main.albums WHERE mbid IS NOT NULL)"
             if "group_mbid" in _cols(con, "mb_releases") else
             "mbid IN (SELECT mbid FROM main.albums WHERE mbid IS NOT NULL)")

    done = {"tracks", "albums", "artists", "mb_artists", "mb_releases", "listens"}
    for t in tables:
        if t in done:
            continue
        if "rating_key" in _cols(con, t):
            copy(t, "rating_key IN (SELECT rating_key FROM pick)")
            done.add(t)

    if "listens" in tables:
        # By song, never by single listen: a repeat or duplicate is "of" an earlier listen of the same song
        # (dup_of names that listen's source; counted.py finds it by jimbo-dj's window), so a song comes whole.
        con.execute("CREATE TEMP TABLE song(match_key PRIMARY KEY)")
        con.execute("INSERT OR IGNORE INTO song SELECT match_key FROM src.listens "
                    "WHERE rating_key IN (SELECT rating_key FROM pick) AND match_key IS NOT NULL")
        if "listen_matches" in tables:
            con.execute("INSERT OR IGNORE INTO song SELECT match_key FROM main.listen_matches")
        others = [r[0] for r in con.execute(
            "SELECT DISTINCT match_key FROM src.listens WHERE rating_key IS NULL AND match_key IS NOT NULL")]
        con.executemany("INSERT OR IGNORE INTO song VALUES (?)", [(k,) for k in others if rnd.random() < share])
        con.execute("CREATE TEMP TABLE lid(id PRIMARY KEY)")
        con.execute("INSERT OR IGNORE INTO lid SELECT id FROM src.listens "
                    "WHERE match_key IN (SELECT match_key FROM song) OR rating_key IN (SELECT rating_key FROM pick)")
        copy("listens", "id IN (SELECT id FROM lid)")

    for t in tables:
        if t in done:
            continue
        n = con.execute(f'SELECT COUNT(*) FROM src."{t}"').fetchone()[0]
        if n <= WHOLE_LIMIT:
            copy(t, "1")
        else:
            print(f"  {t}: {n:,} rows, no track key: left empty")

    for t, n, _, sql in schema:
        if t != "table":
            try:
                con.execute(sql)
            except sqlite3.OperationalError as e:  # e.g. an FTS shadow table's index
                print(f"  skipped {t} {n}: {e}")
    con.commit()
    for t in tables:
        counts[t] = con.execute(f'SELECT COUNT(*) FROM main."{t}"').fetchone()[0]
    con.execute("DETACH DATABASE src")
    con.execute("VACUUM")
    con.close()
    print(f"Seed: {len(keys):,} tracks sampled (seed {rng_seed}) → {_show(out)} ({out.stat().st_size / 1e6:.1f} MB)")
    for t in ("tracks", "albums", "artists", "listens", "listen_matches", "features", "analysis"):
        if t in counts:
            print(f"  {t}: {counts[t]:,}")
    return counts


# ---------- run ----------

def dev_env(base: dict[str, str] | None = None, db: Path = SEED, data: Path = DATA, modules: str = "L,H,T,S") -> dict[str, str]:
    """The run's environment: every TRAQFREQ_* setting from the shell dropped, then only reads."""
    env = {k: v for k, v in (os.environ if base is None else base).items() if not k.startswith("TRAQFREQ_")}
    env.update({
        "TRAQFREQ_LEGACY_DB": str(db),
        "TRAQFREQ_DATA_DIR": str(data),
        "TRAQFREQ_MODULES": modules,
        "TRAQFREQ_HOST": "127.0.0.1",
        "TRAQFREQ_PORT": "4492",
        "TRAQFREQ_WATCH": "off",
        "TRAQFREQ_NIGHTLY": "off",
        "TRAQFREQ_MUSICBRAINZ": "0",
    })
    return env


def run(vite: bool = False, build: bool = False, modules: str = "L,H,T,S") -> int:
    if not SEED.exists():
        raise SystemExit("No dev data yet: run `scripts/dev.py` (fetch + seed) first.")
    DATA.mkdir(parents=True, exist_ok=True)
    env = dev_env(modules=modules)
    web = ROOT / "web"
    if build or (not vite and not (web / "dist" / "index.html").exists()):
        if not (web / "node_modules").exists():
            subprocess.run(["npm", "ci"], cwd=web, check=True)
        subprocess.run(["npm", "run", "build"], cwd=web, check=True)
    api = subprocess.Popen([sys.executable, "-m", "traqfreq"], cwd=ROOT, env=env)
    try:
        if vite:
            print("API on http://127.0.0.1:4492, Vite on http://localhost:5173 (the Style guide is at /jimbo-ui)", flush=True)
            return subprocess.call(["npm", "run", "dev"], cwd=web)
        print("traqfreq on http://127.0.0.1:4492 (dev data, read-only)", flush=True)
        return api.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        api.terminate()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd")
    f = sub.add_parser("fetch", help="download jimbo-dj's online backup")
    f.add_argument("--url", default=DEFAULT_URL)
    s = sub.add_parser("seed", help="sample the snapshot into data/dev/jimbodj.sqlite")
    s.add_argument("--tracks", type=int, default=2000)
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--full", action="store_true", help="the whole snapshot, no sampling")
    for p in (sub.add_parser("run", help="serve traqfreq on the dev data"), ap):
        p.add_argument("--vite", action="store_true", help="Vite dev server (hot reload) beside the API")
        p.add_argument("--build", action="store_true", help="rebuild web/dist first")
        p.add_argument("--modules", default="L,H,T,S")
    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        fetch(a.url)
    elif a.cmd == "seed":
        seed(tracks=a.tracks, rng_seed=a.seed, full=a.full)
    else:
        if not SNAPSHOT.exists() and not SEED.exists():
            fetch()
        if not SEED.exists():
            seed()
        return run(vite=a.vite, build=a.build, modules=a.modules)
    return 0


if __name__ == "__main__":
    sys.exit(main())
