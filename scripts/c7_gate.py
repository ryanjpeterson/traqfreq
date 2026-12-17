"""P6 cut-over 7 gate ("Backups"): a restore of last night's backup on the laptop with the P1 to P5 gate numbers
equal on it, and a week of backups in the log.

Run on the laptop, in the repo (never on the server checkout, never over SMB):

    uv run python scripts/c7_gate.py --url http://macmini:4492

1. Downloads last night's backup from the deployed traqfreq over Tailscale (``GET /api/backups``, then each file of
   the newest backup: closed files, nothing opens the live databases) into ``data/restore/<day>/backup/`` (git-ignored).
2. Restores it into ``data/restore/<day>/data/`` (``traqfreq.backups.restore``: sha256 as the manifest says,
   ``PRAGMA integrity_check`` and every table's count equal to the live file's when it was taken).
3. Gets jimbo-dj's database as ``scripts/dev.py fetch`` does (jimbo-dj's own ``GET /api/backup``; ``--legacy`` for a
   file already here) and starts a traqfreq on the restored copy on ``--port`` (127.0.0.1; scheduler, nightly sync,
   backup, playlist jobs, file_tags read, watcher and MusicBrainz all off: it only reads).
4. Asks both the live traqfreq and the restored one for the P1 to P5 gate answers (``/api/history/compare``,
   ``/api/library/compare``, ``/api/servers/compare``, ``/api/tags/compare``, ``/api/playlists/compare``) and compares
   their numbers (``traqfreq.c7_gate.summary``: every true/false and whole number, times and stamps left out).
5. Records the restore on the live traqfreq (``POST /api/backups/restores``, a ``backup_restore`` run; ``--no-record``
   to skip) and prints cut-over 7's gate (``GET /api/backups/gate``): the week of backups, kept as planned, last night's
   checking again, and this restore.

P3 asks Jellyfin and Navidrome: give the restored traqfreq their settings with ``--env-file`` (a file of KEY=VALUE
lines, such as a copy of the server's .env; its values go only to that process and are never printed). Run it in the
morning, before anything is changed by hand: the live numbers are read now, the restored ones are last night's.

``--no-restore`` only prints the gate. ``--json`` prints the whole answer.
Exit status 0 = passed, 1 = not passed (or not a full week yet), 2 = couldn't run.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from traqfreq import backups, c7_gate  # noqa: E402

NAMES = {"week": "a week of backups", "kept": "kept as planned", "check": "last night's backup checks again",
         "restore": "restored on the laptop with P1-P5 equal"}
REASON = "Restore of last night's backup on the laptop (scripts/c7_gate.py)"
OFF = {"TRAQFREQ_SCHEDULER": "off", "TRAQFREQ_NIGHTLY": "off", "TRAQFREQ_BACKUP": "off",
       "TRAQFREQ_PLAYLIST_JOBS": "off", "TRAQFREQ_FILE_TAGS": "off", "TRAQFREQ_WATCH": "off",
       "TRAQFREQ_MUSICBRAINZ": "0"}


def get(url: str, path: str, timeout: float = 900) -> dict:
    with urllib.request.urlopen(url.rstrip("/") + path, timeout=timeout) as r:  # noqa: S310 (Tailscale URL from the command line)
        return json.load(r)


def post(url: str, path: str, body: dict) -> dict:
    assert path == "/api/backups/restores", "the gate only POSTs the restore's record"
    req = urllib.request.Request(url.rstrip("/") + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310
        return json.load(r)


def download(url: str, bid: str, out: Path) -> dict:
    """The newest backup's manifest and files into ``out`` (each to a .part file, then renamed)."""
    out.mkdir(parents=True, exist_ok=True)
    m = get(url, f"/api/backups/{bid}/{backups.MANIFEST}")
    for name in [backups.MANIFEST] + [n for n, f in m["files"].items() if not f.get("missing")]:
        part = out / (name + ".part")
        with urllib.request.urlopen(f"{url.rstrip('/')}/api/backups/{bid}/{name}", timeout=1800) as r, \
                part.open("wb") as f:  # noqa: S310
            shutil.copyfileobj(r, f, 1 << 20)
        part.replace(out / name)
    return m


def read_env_file(p: Path | None) -> dict[str, str]:
    if p is None:
        return {}
    out = {}
    for line in p.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            out[k.strip().removeprefix("export ").strip()] = v.strip().strip('"').strip("'")
    return out


def local_env(data: Path, legacy: Path, port: int, tz: str | None, extra: dict[str, str],
              base: dict[str, str] | None = None) -> dict[str, str]:
    """The restored traqfreq's environment: the shell's without any TRAQFREQ_*, then ``extra`` (the env file), then
    the restored copy, 127.0.0.1 and every writer and outside call off."""
    env = {k: v for k, v in (os.environ if base is None else base).items() if not k.startswith("TRAQFREQ_")}
    env.update(extra)
    env.update({"TRAQFREQ_DATA_DIR": str(data), "TRAQFREQ_LEGACY_DB": str(legacy), "TRAQFREQ_HOST": "127.0.0.1",
                "TRAQFREQ_PORT": str(port), "TRAQFREQ_MODULES": "L,H,T,D,M,F,S", **OFF})
    if tz:
        env["TZ"] = tz
    return env


def wait_up(url: str, proc: subprocess.Popen, seconds: float = 120) -> None:
    end = time.time() + seconds
    while time.time() < end:
        if proc.poll() is not None:
            raise RuntimeError(f"the restored traqfreq stopped (exit {proc.returncode})")
        try:
            get(url, "/api/health", timeout=5)
            return
        except (urllib.error.URLError, OSError, ValueError):
            time.sleep(1)
    raise RuntimeError(f"the restored traqfreq didn't answer on {url} within {seconds:.0f} s")


def gates(live_get, restored_get) -> dict:
    """Each of P1–P5 asked of both sides and compared (``c7_gate.compare``)."""
    out = {}
    for name, path in c7_gate.GATES.items():
        answers, errors = {}, {}
        for side, fn in (("live", live_get), ("restored", restored_get)):
            try:
                answers[side] = fn(path)
            except urllib.error.HTTPError as e:
                errors[side] = f"{side}: {e.code} {e.read().decode(errors='replace')[:200]}"
            except (urllib.error.URLError, OSError, ValueError) as e:
                errors[side] = f"{side}: {e}"
        out[name] = c7_gate.compare(answers.get("live"), answers.get("restored"), errors.get("live"),
                                    errors.get("restored"))
    return out


def restore_here(args, listing: dict) -> dict:
    newest = (listing.get("backups") or [None])[0]
    if newest is None:
        raise RuntimeError("the live traqfreq has no backup yet")
    bid = newest["id"]
    root = Path(args.dir).resolve() / bid
    print(f"Downloading backup {bid} …", flush=True)
    download(args.url, bid, root / "backup")
    data = root / "data"
    if data.exists():
        shutil.rmtree(data)  # an earlier restore of this backup, made here by this script
    restored = backups.restore(root / "backup", data)
    print(f"Restore check: {'ok' if restored['ok'] else 'NOT ok'}", flush=True)
    if args.legacy:
        legacy = Path(args.legacy)
    else:
        import dev  # scripts/dev.py: jimbo-dj's own online backup over Tailscale

        jd = args.jimbodj or args.url.rsplit(":", 1)[0] + ":4490"
        legacy = dev.fetch(jd, root / "jimbodj.sqlite")
    local = f"http://127.0.0.1:{args.port}"
    env = local_env(data, legacy, args.port, listing.get("tz"), read_env_file(args.env_file))
    proc = subprocess.Popen([sys.executable, "-m", "traqfreq"], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_up(local, proc)
        print("Comparing P1–P5 …", flush=True)
        compared = gates(lambda p: get(args.url, p), lambda p: get(local, p))
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
    return {"backup": bid, "restore": {k: v for k, v in restored.items() if k != "dest"}, "gates": compared}


def _state(c: dict) -> str:
    return "passed" if c["passed"] else "NOT PASSED"


def _detail(c: dict) -> list[str]:
    i = c["id"]
    if i == "week":
        if c.get("note"):
            return [f"   {c['note']} ({c['env']})"]
        out = [f"   {c['ran']} of {c['due']} nights backed up well ({c['when']})"
               + ("" if c.get("week") else f" (first backup {c['days']} days ago: not a week yet)")]
        out += [f"      missed {m}" for m in c["missing"]]
        out += [f"      {f['at']}: run {f['run']} didn't end well: {f['note']}" for f in c["failed"]]
        return out
    if i == "kept":
        out = [f"   {len(c['rows'])} kept (up to {c['keep']['daily']} daily and {c['keep']['weekly']} weekly); newest "
               f"{c['newest'] or 'none'}" + ("" if c["fresh"] else f", not made since it was last due ({c['due']})" if c["due"] else ", the backup job is off")]
        out += [f"   {b}: didn't check" for b in c["bad"]] + [f"   {b}: kept past the plan" for b in c["extra"]]
        return out
    if i == "check":
        if not c.get("backup"):
            return [f"   {c.get('note')}"]
        return [f"   {c['backup']} {n}: " + ("not there" if f.get("missing") else
                                              f"integrity {f.get('integrity')}, sha256 "
                                              f"{'same' if f.get('sha256_same') else 'DIFFERS'}, "
                                              f"{len(f.get('differ') or {})} counts differ")
                for n, f in c["files"].items()]
    if i == "restore":
        n = c.get("newest")
        if not n:
            return [f"   {c['note']}"]
        out = [f"   {n['at']}: {n['note']}"]
        out += [f"      {k}: {'equal' if g['equal'] else g.get('error') or str(g['differ_n']) + ' numbers differ'}"
                for k, g in n["gates"].items()]
        return out
    return []


def report(g: dict, compared: dict | None = None) -> str:
    out = []
    if compared:
        out.append(f"Restored {compared['backup']} here: restore check {'ok' if compared['restore']['ok'] else 'NOT ok'}")
        for k, c in compared["gates"].items():
            if c["equal"]:
                out.append(f"   {k}: equal ({c['numbers']} numbers)")
            elif c.get("error"):
                out.append(f"   {k}: couldn't compare: {c['error']}")
            else:
                out.append(f"   {k}: {c['differ_n']} numbers differ")
                out += [f"      {d['key']}: live {d['live']}, restored {d['restored']}" for d in c["differ"]]
    out.append("Cut-over 7 gate: backups" + ("" if g["week"] else " (not a full week yet)"))
    for n, c in enumerate(g["checks"], 1):
        out.append(f"{n}. {NAMES.get(c['id'], c['id'])}: {_state(c)}")
        out += _detail(c)
    out.append("PASSED" if g["passed"] else "NOT PASSED")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--url", required=True, help="the deployed traqfreq, e.g. http://macmini:4492")
    ap.add_argument("--jimbodj", help="jimbo-dj, for its database (default: the same host, port 4490)")
    ap.add_argument("--legacy", help="jimbo-dj's database already on this laptop, instead of fetching it")
    ap.add_argument("--dir", default=str(ROOT / "data" / "restore"), help="where the restore goes (git-ignored data/)")
    ap.add_argument("--port", type=int, default=4499, help="the restored traqfreq's port on 127.0.0.1")
    ap.add_argument("--env-file", type=Path, help="KEY=VALUE settings for the restored traqfreq (Jellyfin, Navidrome)")
    ap.add_argument("--no-restore", action="store_true", help="only print the gate")
    ap.add_argument("--no-record", action="store_true", help="don't record the restore on the live traqfreq")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    compared = None
    try:
        if not args.no_restore:
            listing = get(args.url, "/api/backups")
            listing["tz"] = (get(args.url, "/api/jobs").get("scheduler") or {}).get("tz")
            compared = restore_here(args, listing)
            if not args.no_record:
                post(args.url, "/api/backups/restores", {**compared, "reason": REASON, "host": socket.gethostname()})
        g = get(args.url, "/api/backups/gate?fresh=1")
    except urllib.error.HTTPError as e:
        print(f"couldn't run: {e.code} {e.read().decode(errors='replace')}", file=sys.stderr)
        return 2
    except (urllib.error.URLError, OSError, ValueError, RuntimeError, SystemExit) as e:
        print(f"couldn't run: {e}", file=sys.stderr)
        return 2
    print(json.dumps({"restore": compared, "gate": g}, indent=2) if args.json else report(g, compared))
    return 0 if g["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
