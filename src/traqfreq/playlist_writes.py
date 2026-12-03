"""T37, P6 cut-over 4: saving from the Junction and the three switches per playlist and mix
(docs/specs/t29-cutovers.md, "4. Playlists").

- **One writer.** Every write goes to library.sqlite through ``vendor/db.connect``, only once the ``playlists``
  cut-over is owned (it needs ``plex`` first). Before that each call is refused with the reason (409) and writes
  nothing: jimbo-dj still saves and pushes its playlists.
- **Saving** is jimbo-dj's ``POST /api/make`` for a ``rules`` spec (the branch builder's Make a playlist): the tracks
  are what ``rules.build`` picks now (``make.build``'s rules branch: the tree at the length asked for, Never in mixes
  left out), so what is saved is exactly what the Junction previews. The title is ``playlists.named("explore", name)``
  and the row is written by jimbo-dj's ``store.save``, both copied unchanged. The same name again replaces it and
  keeps its switches, as in jimbo-dj.
- **The switches** are traqfreq's own ``playlist_servers`` rows (Plex, Jellyfin, Navidrome, each on its own; a mix is
  a saved playlist of kind mix, so it has them too). Plex's switch also sets jimbo-dj's ``in_plex`` with its own
  ``store.set_in_plex``, so the copy still reads the way jimbo-dj's code expects. Nothing is pushed here: a push is
  its own step, previewed first (traqfreq.playlist_push, T38).
- **Logged with an undo.** Each save and switch change is a ``playlist_log`` row with its reason and the playlist (or
  the switch) before and after; ``undo`` puts the before back, refused if the playlist changed since. Each is a
  ``runs`` row too, for SETUP's runs list.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time

from . import junction, own
from .playlog import StepRefused
from .settings import Settings
from .vendor import config, db, make, playlists, rules, store

CUTOVER = "playlists"
SERVERS = own.PLAYLIST_SERVER_NAMES
JOB_SAVE, JOB_SWITCH, JOB_UNDO = "playlist_save", "playlist_switch", "playlist_undo"
JOBS = (JOB_SAVE, JOB_SWITCH, JOB_UNDO)
NOT_PUSHED = ("Kept in traqfreq: each server whose switch is on gets it when you push it from the playlist's page, "
              "after a preview (T38).")
ROW_COLUMNS = ("kind", "title", "summary", "keys", "source", "created_at", "updated_at", "in_plex", "plex_key",
               "pushed_at", "plex_error", "stale", "stale_in_plex")

_lock = threading.Lock()


class BadRequest(ValueError):
    """Refused for what the request holds (no tree, no tracks, an unknown server). Nothing written."""


class NotFound(LookupError):
    pass


def is_owned(settings: Settings) -> bool:
    return own.record(settings.data_dir, CUTOVER)["state"] == own.OWNED


def _needs_reason(reason: str) -> str:
    if not (reason or "").strip():
        raise StepRefused("a reason is required")
    return reason.strip()


def _writer(settings: Settings, job: str, t0: float, reason: str) -> sqlite3.Connection:
    state = own.record(settings.data_dir, CUTOVER)["state"]
    if state != own.OWNED:
        why = (f"the {CUTOVER} cut-over isn't owned by traqfreq ({state.replace('_', ' ')}), so jimbo-dj still saves "
               f"and pushes its playlists. Run traqfreq-cutover copy {CUTOVER} at deploy, after jimbo-dj's playlist "
               f"jobs are switched off.")
        if own.path(settings.data_dir).is_file():
            own.log_run(settings.data_dir, job, t0, False, {}, f"Refused: {why}", reason or "-", "Nothing was written.")
        raise StepRefused(why)
    return db.connect(own.path(settings.data_dir))


def _row(con: sqlite3.Connection, pid: int) -> dict | None:
    r = con.execute("SELECT * FROM saved_playlists WHERE id = ?", (pid,)).fetchone()
    return dict(r) if r else None


def _switch(con: sqlite3.Connection, pid: int, server: str) -> dict | None:
    r = con.execute("SELECT * FROM playlist_servers WHERE playlist_id = ? AND server = ?", (pid, server)).fetchone()
    return dict(r) if r else None


def _log(con, pid: int, action: str, reason: str, before, after, server: str | None = None,
         undoes: int | None = None) -> int:
    return con.execute("INSERT INTO playlist_log (at, playlist_id, action, server, reason, before, after, undoes) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (time.time(), pid, action, server, reason, json.dumps(before, sort_keys=True),
                        json.dumps(after, sort_keys=True), undoes)).lastrowid


def _undo_text(log_id: int) -> str:
    return f"POST /api/playlists/log/{log_id}/undo with a reason (PLAYLISTS, the playlist's log)."


# --- saving from the Junction ------------------------------------------------------------------------------

def _tree(body: dict) -> dict:
    if body.get("query"):
        try:
            return rules.from_query(str(body["query"]))
        except (TypeError, ValueError) as e:
            raise BadRequest(str(e)) from e
    if isinstance(body.get("rules"), dict):
        return body["rules"]
    raise BadRequest("a tree is required: query (the Junction's URL form, b=…&n=…) or rules")


def pick(settings: Settings, tree: dict, n: int | None) -> tuple[dict, list[int]]:
    """jimbo-dj's make.build for a rules spec: the tree at the length asked for, picked by rules.build with Never in
    mixes left out (junction._pick, the Junction's own preview). Returns (the spec, the picked keys in order)."""
    try:
        spec = make.clean({"type": "rules", "rules": tree})
        n = max(5, min(int(n or spec["rules"].get("n") or make.DEFAULT_N), make.MAX_N))
    except (TypeError, ValueError) as e:
        raise BadRequest(str(e)) from e
    sized = rules.clean(spec["rules"], n)
    conn = own.reader(settings.legacy_db, settings.data_dir)
    try:
        r, *_ = junction._pick(conn, sized, settings.tz)
    finally:
        conn.close()
    keys = [t["rating_key"] for t in r["tracks"]]
    if not keys:
        raise BadRequest(make.Unmakeable("nothing in your library fits these branches (yet)").args[0])
    return {"type": "rules", "rules": sized}, keys


def save(settings: Settings, body: dict) -> dict:
    """Save what the Junction picks now as a saved playlist (``{query | rules, name?, n?, from?, servers?, reason}``).
    ``servers`` ({"plex": true, …}) sets switches in the same step; a new playlist starts with all three off, as
    jimbo-dj's Make a playlist starts with Plex off. Returns the saved playlist, its switches and the log row."""
    t0 = time.time()
    body = body or {}
    reason = str(body.get("reason") or "")
    _needs_reason(reason)
    servers = body.get("servers") or {}
    if not isinstance(servers, dict) or set(servers) - set(SERVERS):
        raise BadRequest(f"servers are {', '.join(SERVERS)}")
    con = _writer(settings, JOB_SAVE, t0, reason)
    try:
        spec, keys = pick(settings, _tree(body), body.get("n"))
        tree = spec["rules"]
        name = str(body.get("name") or "").strip() or rules.name(tree)
        try:
            title = playlists.named(make.kind_of(spec), name)
        except ValueError as e:
            raise BadRequest(str(e)) from e
        frm = str(body.get("from") or "")
        source = {"make": spec, "from": frm if frm.startswith("/") else rules.path(tree)}
        s = config.from_traqfreq(settings)
        with _lock:
            old = con.execute("SELECT id FROM saved_playlists WHERE title = ?", (title,)).fetchone()
            before = _row(con, old["id"]) if old else None
            row = store.save(con, s, make.kind_of(spec), title, keys, rules.summary(tree, len(keys)), source)
            pid = row["id"]
            with con:
                log_id = _log(con, pid, "save", reason.strip(), before, _row(con, pid))
            changed = []
            for server, on in servers.items():
                if bool(on) != _is_on(con, pid, server):
                    changed.append(_set(con, pid, server, bool(on), reason.strip()))
        counts = {"tracks": len(keys), "replaced": int(before is not None), "switches": len(changed)}
        own.log_run(settings.data_dir, JOB_SAVE, t0, True, counts,
                    f"{'Replaced' if before else 'Saved'} {title} ({len(keys)} tracks). {NOT_PUSHED}", reason.strip(),
                    _undo_text(log_id))
        return {"action": "replaced" if before else "saved", "log_id": log_id, "switch_logs": changed,
                "playlist": switches_of(con, pid) | {"id": pid, "title": title, "slug": store.slugs(con).get(pid),
                                                    "tracks": len(keys)},
                "note": NOT_PUSHED}
    finally:
        con.close()


# --- the three switches ------------------------------------------------------------------------------------

def _is_on(con, pid: int, server: str) -> bool:
    r = _switch(con, pid, server)
    return bool(r and r["on"])


def _set(con, pid: int, server: str, on: bool, reason: str, undoes: int | None = None,
         restore: dict | None = None, restore_updated: int | None = None) -> int:
    """One switch to ``on``, or (an undo) back to ``restore``: the row it had, or {} for none (off). Plex's switch
    sets jimbo-dj's in_plex the same way (store.set_in_plex), which also stamps the playlist's updated_at: the log keeps
    the stamp from before (``playlist_updated_at``) and the undo puts it back (``restore_updated``), so a save before
    the switch can still be undone after the switch's undo. Logged with the switch before and after."""
    before = _switch(con, pid, server)
    stamp = None
    if server == "plex":
        stamp = con.execute("SELECT updated_at FROM saved_playlists WHERE id = ?", (pid,)).fetchone()[0]
    with con:
        if restore is not None:
            con.execute("DELETE FROM playlist_servers WHERE playlist_id = ? AND server = ?", (pid, server))
            if restore:
                cols = list(restore)
                con.execute(f"INSERT INTO playlist_servers ({', '.join(f'{chr(34)}{c}{chr(34)}' for c in cols)}) "
                            f"VALUES ({', '.join('?' * len(cols))})", [restore[c] for c in cols])
            on = bool(restore.get("on"))
        else:
            con.execute('INSERT INTO playlist_servers (playlist_id, server, "on", set_at, set_by) '
                        "VALUES (?, ?, ?, ?, 'traqfreq') ON CONFLICT(playlist_id, server) DO UPDATE SET "
                        '"on" = excluded."on", set_at = excluded.set_at, set_by = excluded.set_by',
                        (pid, server, int(on), time.time()))
    if server == "plex":
        store.set_in_plex(con, pid, on)
        if restore_updated is not None:
            with con:
                con.execute("UPDATE saved_playlists SET updated_at = ? WHERE id = ?", (restore_updated, pid))
    logged = {**(before or {}), PLAYLIST_STAMP: stamp} if server == "plex" else before
    with con:
        return _log(con, pid, "undo" if undoes else "switch", reason, logged, _switch(con, pid, server),
                    server=server, undoes=undoes)


def _pid(con, ref: str) -> int:
    pid = store.resolve(con, ref)
    if pid is None or _row(con, pid) is None:
        raise NotFound(f"no saved playlist {ref!r}")
    return pid


def set_switch(settings: Settings, ref: str, server: str, on: bool, reason: str) -> dict:
    """Turn one of a playlist's (or mix's) three switches on or off. Stored only: the push is its own step (T38)."""
    t0 = time.time()
    _needs_reason(reason)
    if server not in SERVERS:
        raise BadRequest(f"server must be one of {', '.join(SERVERS)}")
    con = _writer(settings, JOB_SWITCH, t0, reason)
    try:
        with _lock:
            pid = _pid(con, ref)
            if _is_on(con, pid, server) == bool(on):
                return {"action": "unchanged", "log_id": None, "playlist": switches_of(con, pid) | {"id": pid},
                        "note": NOT_PUSHED}
            log_id = _set(con, pid, server, bool(on), reason.strip())
        title = _row(con, pid)["title"]
        own.log_run(settings.data_dir, JOB_SWITCH, t0, True, {"server": server, "on": int(bool(on))},
                    f"{server.capitalize()} switch {'on' if on else 'off'} for {title}. {NOT_PUSHED}", reason.strip(),
                    _undo_text(log_id))
        return {"action": "on" if on else "off", "log_id": log_id, "playlist": switches_of(con, pid) | {"id": pid},
                "note": NOT_PUSHED}
    finally:
        con.close()


PLAYLIST_STAMP = "playlist_updated_at"  # T39: in a Plex switch log entry's before, not a switch field
SWITCH_FIELDS = ("on", "set_at", "set_by")  # the switch's own; pushed_at, server_key and error are the push's (T38)


def _own_fields(row: dict | None) -> dict:
    return {k: (row or {}).get(k) for k in SWITCH_FIELDS}


def _restore(before: dict | None, cur: dict | None) -> dict:
    """T39: a switch's undo puts back only the switch (on, set_at, set_by). What the pushes left (pushed_at, server_key,
    error) stays as the server is now: a push undone since may have made the playlist again under a new id, and a switch
    turned back off must still know the playlist is there."""
    if not (cur and (cur.get("server_key") or cur.get("pushed_at") or cur.get("error"))):
        return before or {}
    return {**cur, **_own_fields(before)} if before else {**cur, "on": 0}


def switches_of(con: sqlite3.Connection, pid: int) -> dict:
    """{"switches": {server: {on, pushed_at, server_key, error, set_at, set_by}}} from library.sqlite."""
    rows = {r["server"]: dict(r) for r in con.execute("SELECT * FROM playlist_servers WHERE playlist_id = ?", (pid,))}
    return {"switches": {s: {k: (rows.get(s) or {}).get(k) for k in ("pushed_at", "server_key", "error", "set_at",
                                                                     "set_by")}
                         | {"on": bool((rows.get(s) or {}).get("on"))} for s in SERVERS}}


# --- the log and undo ----------------------------------------------------------------------------------------

def _public_log(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["before"], d["after"] = json.loads(d["before"] or "null"), json.loads(d["after"] or "null")
    for side in ("before", "after"):  # the stored track list is long: its length is enough here
        if isinstance(d[side], dict) and "keys" in d[side]:
            d[side] = {k: v for k, v in d[side].items() if k != "keys"} | {"tracks": len(json.loads(d[side]["keys"]))}
        if isinstance(d[side], dict):  # T38: a push's server lists and missing tracks, as counts
            for k in ("items", "missing"):
                if isinstance(d[side].get(k), list):
                    d[side][k] = len(d[side][k])
    d["can_undo"] = d["undone_by"] is None and d["action"] != "undo"
    return d


def log(settings: Settings, ref: str | None = None, limit: int = 50) -> dict:
    """The newest saves, switch changes and undos (of one playlist, given ``ref``). Empty before the copy."""
    if not is_owned(settings):
        return {"owned": False, "entries": []}
    con = db.connect(own.path(settings.data_dir))
    try:
        q, args = "SELECT * FROM playlist_log", []
        if ref is not None:
            q, args = q + " WHERE playlist_id = ?", [_pid(con, ref)]
        rows = con.execute(q + " ORDER BY id DESC LIMIT ?", args + [max(1, min(limit, 200))]).fetchall()
        return {"owned": True, "entries": [_public_log(r) for r in rows]}
    finally:
        con.close()


def undo(settings: Settings, log_id: int, reason: str) -> dict:
    """Put back what a save or switch change found: the playlist as it was (a new one is taken out again, with its
    switches), or the switch as it was. Undone newest first: refused while a newer change to the same playlist stands,
when it was undone already, or when the playlist or switch no longer reads as that change left it."""
    t0 = time.time()
    _needs_reason(reason)
    con = _writer(settings, JOB_UNDO, t0, reason)
    try:
        with _lock:
            e = con.execute("SELECT * FROM playlist_log WHERE id = ?", (log_id,)).fetchone()
            if e is None:
                raise NotFound(f"no playlist log entry {log_id}")
            if e["action"] == "undo":
                raise StepRefused("an undo isn't undone: save again or set the switch again")
            if e["undone_by"] is not None:
                raise StepRefused(f"already undone (log entry {e['undone_by']})")
            if e["action"] == "push":  # T38: the server's list put back (playlist_push), newest first per server
                from . import playlist_push
                return playlist_push.undo_entry(settings, con, e, reason.strip())
            pid, before, after = e["playlist_id"], json.loads(e["before"] or "null"), json.loads(e["after"] or "null")
            newer = con.execute("SELECT id FROM playlist_log WHERE playlist_id = ? AND id > ? AND action != 'undo' "
                                "AND undone_by IS NULL ORDER BY id DESC LIMIT 1", (pid, log_id)).fetchone()
            if newer:
                raise StepRefused(f"the playlist changed since (log entry {newer['id']}): undo the newer change first")
            now = _row(con, pid)
            if e["action"] == "save":
                if now is None or now["updated_at"] != after["updated_at"] or now["keys"] != after["keys"]:
                    raise StepRefused("the playlist changed since this save: undo the newer change first")
                with con:
                    if before is None:
                        con.execute("DELETE FROM saved_playlists WHERE id = ?", (pid,))
                        aside = [dict(r) for r in con.execute("SELECT * FROM playlist_servers WHERE playlist_id = ?",
                                                              (pid,))]
                        con.execute("DELETE FROM playlist_servers WHERE playlist_id = ?", (pid,))
                        new = _log(con, pid, "undo", reason.strip(), now | {"switches": aside}, None, undoes=log_id)
                    else:
                        con.execute(f"UPDATE saved_playlists SET {', '.join(c + ' = ?' for c in ROW_COLUMNS)} "
                                    "WHERE id = ?", [before[c] for c in ROW_COLUMNS] + [pid])
                        new = _log(con, pid, "undo", reason.strip(), now, _row(con, pid), undoes=log_id)
            else:
                server = e["server"]
                cur = _switch(con, pid, server)
                if _own_fields(cur) != _own_fields(after):
                    raise StepRefused("the switch changed since: undo the newer change first")
                before = dict(before or {})
                stamp = before.pop(PLAYLIST_STAMP, None)
                new = _set(con, pid, server, False, reason.strip(), undoes=log_id, restore=_restore(before or None, cur),
                           restore_updated=stamp)
            with con:
                con.execute("UPDATE playlist_log SET undone_by = ? WHERE id = ?", (new, log_id))
        own.log_run(settings.data_dir, JOB_UNDO, t0, True, {"log_id": log_id},
                    f"Undid playlist log entry {log_id} ({e['action']}). {NOT_PUSHED}", reason.strip(),
                    "Save again or set the switch again.")
        return {"action": "undone", "log_id": new, "undid": log_id}
    finally:
        con.close()
