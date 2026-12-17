"""T38, P6 cut-over 4: pushing saved playlists and mixes to Plex, Jellyfin and Navidrome
(docs/specs/t29-cutovers.md, "4. Playlists", "Built in T38").

- **One writer, and only once owned.** Every push goes through ``playlist_writes._writer``: refused (409, logged in
  ``runs``) until the ``playlists`` cut-over is owned, and each takes a reason.
- **Per server, by its switch** (``playlist_servers``): on, the playlist goes to the server (made, or its list
  replaced in place); off, it comes off a server it is on. A server whose switch is off and that doesn't have it is
  left alone.
- **Only playlists traqfreq made.** The saved title must start with one of jimbo-dj's emoji (``playlists._check``);
  on the server, only a playlist that is traqfreq's is changed: Plex by jimbo-dj's own rule (the emoji title, so its
  playlists there are taken over by title and ``plex_key`` as they are, nothing deleted); Jellyfin and Navidrome by
  the id traqfreq keeps in ``playlist_servers.server_key``, and on Navidrome also Ryan's account as owner and the
  comment ``push_clients.MARK``. A playlist with the same title that isn't traqfreq's is never touched: the preview
  says so and the push is refused.
- **Previewed first** (``preview``): the tracks found on that server and the missing ones with P3's reason
  (``playlists.Copies``, ``matching``), the server's list as it is now, what a push takes out and adds, and a digest.
  ``push`` takes that digest and is refused when the plan has changed since (preview again).
- **Plex** goes through jimbo-dj's ``store.sync`` (``playlists.push`` / ``delete``), vendored unchanged at 1d8a7cb,
  over ``push_clients.PlexPlaylistServer``, which writes only under ``/playlists``: never track metadata. No cover is
  uploaded: Plex keeps a playlist's poster when its list is replaced in place, so jimbo-dj's covers stay on the
  playlists taken over, and the ``poster:<key>`` digests stay behind (they belong to jimbo-dj's cover images; when a
  cover writer comes to traqfreq it uploads each cover once and keeps its own).
- **Navidrome** per T37's NaviBeat rules: changed in place (same id, ``updatePlaylist``), never deleted and made
  again by a push; only songs Navidrome has; as Ryan's account; marked by the emoji title and the comment; the saved
  order. **Jellyfin**: the user ``TRAQFREQ_JELLYFIN_USER`` names, in place (``POST /Playlists/{id}``), same rules.
- **Logged with an undo.** Each push is a ``playlist_log`` row (``action`` push, ``server``) with the server's list
  before it and after it, and a ``runs`` row; ``pushed_at``, ``server_key`` and ``error`` go in
  ``playlist_servers``. ``undo_entry`` puts the server's list back as it was before (made again if the push took it
  off, taken off if the push made it), refused once the server's list no longer reads as the push left it.
  ``undo_all`` undoes every push still standing, newest first: ``traqfreq-cutover rollback playlists`` runs it first.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
import time

from . import matching, own, playlist_writes as pw
from . import playlists as playlists_mod
from .playlog import StepFailed, StepRefused
from .push_clients import MARK, JellyfinPlaylists, NavidromePlaylists, PlexPlaylistServer
from .reading import ServerError
from .servers import NAMES
from .settings import Settings
from .vendor import config, playlists, store

SERVERS = pw.SERVERS
log = logging.getLogger(__name__)
# The end of every summary jimbo-dj's vendored code writes ("… Made by jimbo-dj."), and of one traqfreq wrote before.
_MADE_BY = ("Made by jimbo-dj.", MARK)


def description(summary: str | None, at: float, tz: str | None = None) -> str:
    """The playlist's description on Plex: its saved summary with jimbo-dj's sign-off (and any older "Made by
    traqfreq. Updated …") replaced by traqfreq's and when this push was made, in TZ: "… Made by traqfreq. Updated
    17 Dec 2026, 10:28." The saved summary itself is left as it is."""
    import datetime as dt
    from zoneinfo import ZoneInfo

    text = (summary or "").strip()
    cut = min((i for i in (text.find(m) for m in _MADE_BY) if i >= 0), default=-1)
    if cut >= 0:
        text = text[:cut].rstrip()
    when = dt.datetime.fromtimestamp(at, ZoneInfo(tz)) if tz else dt.datetime.fromtimestamp(at).astimezone()
    stamp = f"{MARK} Updated {when.day} {when:%b %Y, %H:%M}."
    return f"{text} {stamp}" if text else stamp
JOB_PUSH, JOB_PUSH_UNDO = "playlist_push", "playlist_push_undo"
REQUIRED = {"plex": (("plex_token", "TRAQFREQ_PLEX_TOKEN"),),
            "jellyfin": (("jellyfin_url", "TRAQFREQ_JELLYFIN_URL"), ("jellyfin_key", "TRAQFREQ_JELLYFIN_KEY"),
                         ("jellyfin_user", "TRAQFREQ_JELLYFIN_USER")),
            "navidrome": (("navidrome_url", "TRAQFREQ_NAVIDROME_URL"), ("navidrome_user", "TRAQFREQ_NAVIDROME_USER"),
                          ("navidrome_password", "TRAQFREQ_NAVIDROME_PASSWORD"))}
RULES = {
    "found": "the stored tracks that have a copy on this server (Plex: live in the library; Jellyfin and Navidrome: "
             "P3's matches in the stored snapshot), in the saved order. Only these are sent.",
    "missing": "the stored tracks without a copy there, each with one reason (P3's): never sent",
    "now": "the server's own list as it is now (read with GET just now); the push replaces it and keeps it for the "
           "undo",
    "takes_out": "entries in the server's list now that the push takes out (an edit made on the server, say)",
    "adds": "tracks the push adds that the server's list doesn't have now",
    "ours": {"plex": "jimbo-dj's rule: the title starts with one of its emoji (🪩 🎧 🔁 🧭 🎤)",
             "jellyfin": "the playlist id traqfreq keeps (playlist_servers.server_key), with an emoji title, owned by "
                         "TRAQFREQ_JELLYFIN_USER",
             "navidrome": f"owned by TRAQFREQ_NAVIDROME_USER, an emoji title and the comment {MARK!r}"},
}

_lock = threading.Lock()


class NotOurs(StepRefused):
    """A playlist on the server that traqfreq didn't make has the title, or the id's playlist isn't traqfreq's."""


def set_up(settings: Settings, server: str) -> list[str]:
    """The settings a push to ``server`` still needs (their environment names); [] when set up."""
    return [env for field, env in REQUIRED[server] if not getattr(settings, field, None)]


# --- each server, behind one shape: now, put, take_off, restore -----------------------------------------------

class _Target:
    """One server's playlists. ``now(title, key)`` is the server's list ({key, title, items: [{id, title, artist}]}) or
    None; it raises NotOurs for a playlist with the title (or the key) that isn't traqfreq's."""
    server = ""

    def close(self) -> None:
        self.client.close()


class _Plex(_Target):
    server = "plex"

    def __init__(self, settings: Settings):
        self.s = config.from_traqfreq(settings)
        self.tz = settings.tz
        self.client = PlexPlaylistServer(self.s.plex_url, self.s.plex_token)

    def _describe(self, con, pid: int, key: str) -> None:
        """Plex's description of the playlist just pushed: traqfreq's, with when (``description``). A failure is only
        logged, as jimbo-dj treats the summary: the push itself stands."""
        row = con.execute("SELECT summary FROM saved_playlists WHERE id = ?", (pid,)).fetchone()
        try:
            pl = self.client.fetchPlaylist(key)
            if pl is not None:
                pl.editSummary(description(row[0] if row else "", time.time(), self.tz))
        except Exception as e:  # noqa: BLE001 - the description is a nicety, as in jimbo-dj
            log.info("couldn't set the description of Plex playlist %s: %s", key, e)

    def now(self, title: str, key: str | None) -> dict | None:
        pl = None
        if key:
            pl = self.client.fetchPlaylist(key)
            if pl is not None and not pl.title.startswith(playlists.prefixes(self.s)):
                raise NotOurs(f"Plex's playlist {key} is called {pl.title!r} now, which isn't one of jimbo-dj's emoji "
                              f"titles: traqfreq leaves it alone. Rename it back in Plex, or switch Plex off here.")
        if pl is None:
            old = playlists.legacy_title(self.s, title)
            mine = playlists.owned(self.client, self.s)
            pl = next((p for p in mine if p.title == title), None) or next((p for p in mine if old and p.title == old), None)
        elif pl.title not in (title, playlists.legacy_title(self.s, title)):
            raise NotOurs(f"Plex's playlist {key} is called {pl.title!r} now, not {title!r}: a push by title would make "
                          f"a second one. Rename it back in Plex first.")
        if pl is None:
            return None
        return {"key": str(pl.ratingKey), "title": pl.title,
                "items": [{"id": str(i.ratingKey), "title": i.title, "artist": i.grandparentTitle} for i in pl.items()]}

    def put(self, con, pid: int, title: str, ids: list[str], now: dict | None) -> str:
        """jimbo-dj's store.sync with the switch on: playlists.push by title, in place (its ratingKey kept)."""
        r = store.sync(con, self.client, self.s, pid)
        self._describe(con, pid, str(r["rating_key"]))
        return str(r["rating_key"])

    def take_off(self, con, pid: int, title: str, now: dict) -> None:
        store.sync(con, self.client, self.s, pid)  # the switch is off: playlists.delete by title

    def restore(self, title: str, before: dict, now: dict | None) -> str | None:
        ids = [int(i) for i in before["items"]]
        if not before["exists"]:
            if now:
                playlists.delete(self.client, self.s, now["title"])
            return None
        if ids:
            return str(playlists.push(self.client, self.s, title, ids)["rating_key"])
        if now is None:
            raise StepRefused("Plex can't hold an empty playlist made again: nothing to put back")
        pl = self.client.fetchPlaylist(now["key"])
        pl.removeItems(pl.items())
        return now["key"]


class _Other(_Target):
    """Jellyfin and Navidrome: only the playlist whose id traqfreq keeps (or, on Navidrome, one carrying traqfreq's
    marks), changed in place."""

    def __init__(self, settings: Settings, server: str):
        self.server = server
        self.s = config.from_traqfreq(settings)
        self.user = settings.jellyfin_user if server == "jellyfin" else settings.navidrome_user
        self.client = (JellyfinPlaylists(settings.jellyfin_url, settings.jellyfin_key, settings.jellyfin_user)
                       if server == "jellyfin" else
                       NavidromePlaylists(settings.navidrome_url, settings.navidrome_user, settings.navidrome_password))

    def _ours(self, p: dict) -> bool:
        if not p["title"].startswith(playlists.prefixes(self.s)):
            return False
        return self.server == "jellyfin" or (p.get("owner") == self.user and p.get("comment", "").startswith(MARK))

    def now(self, title: str, key: str | None) -> dict | None:
        name = NAMES[self.server]
        pls = self.client.playlists()
        p = next((x for x in pls if key and x["id"] == str(key)), None)
        if p is not None and not self._ours(p):
            raise NotOurs(f"{name}'s playlist {key} ({p['title']!r}) doesn't carry traqfreq's marks any more "
                          f"({RULES['ours'][self.server]}): traqfreq leaves it alone.")
        if p is None:
            same = [x for x in pls if x["title"] == title]
            mine = [x for x in same if self.server == "navidrome" and self._ours(x)]
            if same and not mine:
                raise NotOurs(f"{name} has a playlist called {title!r} that traqfreq didn't make "
                              f"({RULES['ours'][self.server]}): it is never touched. Rename one of them first.")
            p = mine[0] if mine else None
        if p is None:
            return None
        return {"key": p["id"], "title": p["title"], "items": self.client.items(p["id"])}

    def _write(self, title: str, ids: list[str], now: dict | None) -> str:
        if now is None:
            return self.client.create(title, ids)
        if self.server == "navidrome":
            self.client.replace(now["key"], ids, had=len(now["items"]))
        else:
            self.client.replace(now["key"], ids)
        return now["key"]

    def put(self, con, pid: int, title: str, ids: list[str], now: dict | None) -> str:
        return self._write(title, ids, now)

    def take_off(self, con, pid: int, title: str, now: dict) -> None:
        self.client.delete(now["key"])

    def restore(self, title: str, before: dict, now: dict | None) -> str | None:
        if not before["exists"]:
            if now:
                self.client.delete(now["key"])
            return None
        return self._write(title, [str(i) for i in before["items"]], now)


def _target(settings: Settings, server: str) -> _Target:
    need = set_up(settings, server)
    if need:
        raise StepRefused(f"{NAMES[server]} isn't set up for pushing: {', '.join(need)} missing in traqfreq's .env")
    try:
        return _Plex(settings) if server == "plex" else _Other(settings, server)
    except ServerError as e:
        raise StepFailed(e.message) from None


# --- the plan: found, missing, the server's list now ------------------------------------------------------------

def _tracks(conn, keys: list[int]) -> dict[int, dict]:
    if not keys:
        return {}
    return {r["rating_key"]: dict(r) for r in conn.execute(
        "SELECT rating_key, title, artist FROM tracks WHERE rating_key IN (SELECT value FROM json_each(?))",
        (json.dumps(keys),))}


def _found(settings: Settings, keys: list[int], server: str) -> tuple[list[dict], list[dict], dict]:
    """(found [{rating_key, id, title, artist}], missing [{rating_key, title, artist, reason}], reasons) in the saved
    order. Plex's id is the rating key; Jellyfin's and Navidrome's are the item P3 matched to the Plex copy."""
    conn = own.reader(settings.legacy_db, settings.data_dir)
    try:
        copies = playlists_mod.Copies(conn, settings.data_dir, settings.plex_roots)
        if server == "plex":
            ids = {k: str(k) for k in copies.live}
        else:
            m = matching.matches(conn, settings.data_dir, settings.plex_roots)
            ids = {p["left"]: str(p["right"]) for p in m.result[server]["pairs"]} if server in m.result else {}
        keys = list(dict.fromkeys(int(k) for k in keys))
        names = _tracks(conn, keys)
    finally:
        conn.close()
    found, missing, seen, reasons = [], [], set(), {}
    for k in keys:
        label = {"title": (names.get(k) or {}).get("title"), "artist": (names.get(k) or {}).get("artist")}
        why = copies.reason(server, k)
        if why is None and k in ids:
            if ids[k] in seen:  # two copies of one file: the server has it once
                continue
            seen.add(ids[k])
            found.append({"rating_key": k, "id": ids[k]} | label)
        else:
            why = why or "not_on_server"
            reasons[why] = reasons.get(why, 0) + 1
            missing.append({"rating_key": k, "reason": why} | label)
    return found, missing, reasons


def _digest(plan: dict) -> str:
    now = plan["now"]
    raw = json.dumps({"action": plan["action"], "ids": [f["id"] for f in plan["found"]["rows"]],
                      "now": now and {"key": now["key"], "items": [i["id"] for i in now["items"]]}}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _plan(settings: Settings, con: sqlite3.Connection, pid: int, server: str, target: _Target | None) -> dict:
    row = pw._row(con, pid)
    sw = pw._switch(con, pid, server) or {}
    on = bool(sw.get("on"))
    found, missing, reasons = _found(settings, json.loads(row["keys"]), server)
    plan = {"server": server, "name": NAMES[server], "playlist": {"id": pid, "title": row["title"],
                                                                   "slug": store.slugs(con).get(pid)},
            "on": on, "server_key": sw.get("server_key"), "pushed_at": sw.get("pushed_at"), "error": sw.get("error"),
            "found": {"count": len(found), "rows": found}, "missing": {"count": len(missing), "rows": missing,
                                                                       "reasons": reasons},
            "now": None, "read_error": None, "action": None, "digest": None, "rules": RULES | {
                "ours": RULES["ours"][server], "reasons": playlists_mod.MISSING_RULES}}
    try:
        playlists._check(config.from_traqfreq(settings), row["title"])
    except playlists.NotOurs as e:
        plan["read_error"] = str(e)
        return plan
    if target is None:
        need = set_up(settings, server)
        plan["read_error"] = f"{NAMES[server]} isn't set up for pushing: {', '.join(need)} missing in traqfreq's .env"
        return plan
    try:
        plan["now"] = now = target.now(row["title"], sw.get("server_key"))
    except (ServerError, StepRefused) as e:
        plan["read_error"] = e.message if isinstance(e, ServerError) else str(e)
        return plan
    new = [f["id"] for f in found]
    have = [i["id"] for i in now["items"]] if now else []
    if on:
        plan["action"] = "push"
        if not new and now is None:
            plan["action"], plan["read_error"] = None, f"none of its tracks is on {NAMES[server]}: nothing to push"
            return plan
    else:
        plan["action"] = "remove" if now else "none"
    out = have if plan["action"] == "remove" else [i for i in have if i not in set(new)]
    plan["takes_out"] = {"count": len(out), "rows": [i for i in (now or {}).get("items", []) if i["id"] in set(out)]}
    plan["adds"] = {"count": len([i for i in new if i not in set(have)]) if plan["action"] == "push" else 0}
    plan["same"] = plan["action"] == "push" and now is not None and have == new
    plan["digest"] = _digest(plan)
    return plan


def preview(settings: Settings, ref: str, server: str) -> dict:
    """What a push of playlist ``ref`` to ``server`` would do, from its switch: the found and missing tracks, the
    server's list now, what goes out and comes in, and the digest ``push`` needs. Reads only (GET)."""
    if server not in SERVERS:
        raise pw.BadRequest(f"server must be one of {', '.join(SERVERS)}")
    if not pw.is_owned(settings):
        raise StepRefused(f"the {pw.CUTOVER} cut-over isn't owned by traqfreq yet, so jimbo-dj still pushes its "
                          f"playlists: nothing is previewed or pushed from here before the copy.")
    con = own.connect(settings.data_dir)
    target = None
    try:
        pid = pw._pid(con, ref)
        try:
            target = _target(settings, server)
        except StepRefused:
            target = None
        except StepFailed as e:
            plan = _plan(settings, con, pid, server, None)
            plan["read_error"] = str(e)
            return plan
        return _plan(settings, con, pid, server, target)
    finally:
        if target is not None:
            target.close()
        con.close()


# --- the push ---------------------------------------------------------------------------------------------------

def _server_row(con, pid: int, server: str, **cols) -> None:
    """Set pushed_at / server_key / error on the switch's row (made, off, if the server never had one)."""
    with con:
        con.execute('INSERT INTO playlist_servers (playlist_id, server, "on", set_at, set_by) '
                    "VALUES (?, ?, 0, ?, 'traqfreq') ON CONFLICT(playlist_id, server) DO NOTHING",
                    (pid, server, time.time()))
        con.execute(f"UPDATE playlist_servers SET {', '.join(f'{c} = ?' for c in cols)} "
                    "WHERE playlist_id = ? AND server = ?", [*cols.values(), pid, server])


def _plex_row(con, pid: int) -> dict:
    r = con.execute("SELECT in_plex, plex_key, pushed_at, plex_error FROM saved_playlists WHERE id = ?", (pid,)).fetchone()
    return dict(r) if r else {}


def _side(now: dict | None, title: str) -> dict:
    return {"exists": now is not None, "key": now and now["key"], "title": title, "server_title": now and now["title"],
            "items": [i["id"] for i in now["items"]] if now else []}


def push(settings: Settings, ref: str, server: str, reason: str, digest: str) -> dict:
    """Push playlist ``ref`` to ``server`` as its switch says (on: made or replaced in place; off: taken off), only
    when ``digest`` is the preview's: refused when the plan changed since. Logged with the server's list before it."""
    t0 = time.time()
    pw._needs_reason(reason)
    reason = reason.strip()
    if server not in SERVERS:
        raise pw.BadRequest(f"server must be one of {', '.join(SERVERS)}")
    con = pw._writer(settings, JOB_PUSH, t0, reason)
    target = None
    try:
        with _lock:
            pid = pw._pid(con, ref)
            target = _target(settings, server)
            plan = _plan(settings, con, pid, server, target)
            title = plan["playlist"]["title"]
            if plan["read_error"]:
                raise StepRefused(plan["read_error"])
            if plan["action"] == "none":
                raise StepRefused(f"{NAMES[server]}'s switch is off and {NAMES[server]} doesn't have it: nothing to do")
            if not digest or digest != plan["digest"]:
                raise StepRefused("the preview is out of date (the playlist, its switch, P3's matches or the server's "
                                  "list changed since): preview again, then push")
            now = plan["now"]
            sw_before = pw._switch(con, pid, server)
            before = _side(now, title) | {"switch": sw_before}
            if server == "plex":
                before["plex_row"] = _plex_row(con, pid)
                if bool(before["plex_row"].get("in_plex")) != plan["on"]:  # T37 keeps them in step; never push past it
                    raise StepRefused("jimbo-dj's in_plex doesn't match traqfreq's Plex switch: set the switch again")
            ids = [f["id"] for f in plan["found"]["rows"]]
            try:
                if plan["action"] == "push":
                    key = target.put(con, pid, title, ids, now)
                else:
                    target.take_off(con, pid, title, now)
                    key = None
                after_now = target.now(title, key) if key else None
            except (ServerError, playlists.NotOurs, ValueError) as e:
                msg = e.message if isinstance(e, ServerError) else str(e)
                _server_row(con, pid, server, error=msg[:500])
                own.log_run(settings.data_dir, JOB_PUSH, t0, False, {"server": server}, f"Push of {title} to "
                            f"{NAMES[server]} failed: {msg}", reason, "Nothing to undo: preview again and push.")
                raise StepFailed(f"{NAMES[server]} refused the push: {msg}") from None
            stamp = time.time()
            if plan["action"] == "push":
                _server_row(con, pid, server, pushed_at=stamp, server_key=key, error=None)
            else:
                _server_row(con, pid, server, server_key=None, error=None)
            after = _side(after_now, title) | {
                "action": ("updated" if now else "created") if plan["action"] == "push" else "removed",
                "found": len(ids), "missing": [m["rating_key"] for m in plan["missing"]["rows"]],
                "switch": pw._switch(con, pid, server)}
            if server == "plex":
                after["plex_row"] = _plex_row(con, pid)
            with con:
                log_id = pw._log(con, pid, "push", reason, before, after, server=server)
        counts = {"server": server, "sent": len(ids), "missing": plan["missing"]["count"],
                  "took_out": plan["takes_out"]["count"]}
        what = (f"{after['action'].capitalize()} {title} on {NAMES[server]} ({len(ids)} tracks, "
                f"{plan['missing']['count']} missing there)") if plan["action"] == "push" else \
            f"Took {title} off {NAMES[server]}"
        own.log_run(settings.data_dir, JOB_PUSH, t0, True, counts, what + ".", reason, pw._undo_text(log_id))
        return {"action": after["action"], "log_id": log_id, "server": server, "playlist": plan["playlist"],
                "sent": len(ids), "missing": plan["missing"]["count"], "took_out": plan["takes_out"]["count"],
                "server_key": key, "on_server": len(after["items"]),
                "switches": pw.switches_of(con, pid)["switches"]}
    finally:
        if target is not None:
            target.close()
        con.close()


# --- undo ---------------------------------------------------------------------------------------------------------

def _undo(settings: Settings, con, e: sqlite3.Row, reason: str, target: _Target) -> int:
    pid, server = e["playlist_id"], e["server"]
    before, after = json.loads(e["before"]), json.loads(e["after"])
    title = after.get("title") or before.get("title")
    now = target.now(title, after["key"] or before["key"])
    if _side(now, title)["items"] != after["items"] or (now is not None) != after["exists"]:
        raise StepRefused(f"{NAMES[server]}'s list changed since this push (a later push, or an edit on the server): "
                          f"undo the newer push first, or push again")
    try:
        key = target.restore(title, before, now)
        restored = target.now(title, key) if key else None
    except (ServerError, playlists.NotOurs, ValueError) as err:
        msg = err.message if isinstance(err, ServerError) else str(err)
        _server_row(con, pid, server, error=msg[:500])
        raise StepFailed(f"{NAMES[server]} refused the undo: {msg}") from None
    sw = before.get("switch") or {}
    _server_row(con, pid, server, pushed_at=sw.get("pushed_at"), server_key=key, error=sw.get("error"))
    if server == "plex" and before.get("plex_row"):
        pr = before["plex_row"]
        with con:
            con.execute("UPDATE saved_playlists SET plex_key = ?, pushed_at = ?, plex_error = ? WHERE id = ?",
                        (int(key) if key else None, pr.get("pushed_at"), pr.get("plex_error"), pid))
    with con:
        new = pw._log(con, pid, "undo", reason, _side(now, title), _side(restored, title)
                      | {"switch": pw._switch(con, pid, server)}, server=server, undoes=e["id"])
        con.execute("UPDATE playlist_log SET undone_by = ? WHERE id = ?", (new, e["id"]))
    return new


def undo_entry(settings: Settings, con, e: sqlite3.Row, reason: str) -> dict:
    """Undo one push (from playlist_writes.undo, which checked it stands): newest first per playlist and server."""
    t0 = time.time()
    newer = con.execute("SELECT id FROM playlist_log WHERE playlist_id = ? AND server = ? AND action = 'push' "
                        "AND id > ? AND undone_by IS NULL ORDER BY id DESC LIMIT 1",
                        (e["playlist_id"], e["server"], e["id"])).fetchone()
    if newer:
        raise StepRefused(f"a newer push to {NAMES[e['server']]} stands (log entry {newer['id']}): undo it first")
    target = _target(settings, e["server"])
    try:
        new = _undo(settings, con, e, reason, target)
    finally:
        target.close()
    own.log_run(settings.data_dir, JOB_PUSH_UNDO, t0, True, {"log_id": e["id"], "server": e["server"]},
                f"Undid push {e['id']}: {NAMES[e['server']]}'s list put back as it was before it.", reason,
                "Preview and push again.")
    return {"action": "undone", "log_id": new, "undid": e["id"]}


def undo_all(settings: Settings, reason: str) -> dict:
    """Every push still standing undone, newest first (``rollback playlists`` runs it before handing back). Each one
    that can't be undone is named, with why; the others are still undone."""
    t0 = time.time()
    pw._needs_reason(reason)
    con = pw._writer(settings, JOB_PUSH_UNDO, t0, reason)
    undone, failed, targets = [], [], {}
    try:
        with _lock:
            for e in con.execute("SELECT * FROM playlist_log WHERE action = 'push' AND undone_by IS NULL "
                                 "ORDER BY id DESC").fetchall():
                try:
                    if e["server"] not in targets:
                        targets[e["server"]] = _target(settings, e["server"])
                    undone.append({"undid": e["id"], "log_id": _undo(settings, con, e, reason.strip(),
                                                                       targets[e["server"]])})
                except (StepRefused, StepFailed) as err:
                    failed.append({"log_id": e["id"], "server": e["server"], "why": str(err)})
    finally:
        for t in targets.values():
            t.close()
        con.close()
    own.log_run(settings.data_dir, JOB_PUSH_UNDO, t0, not failed, {"undone": len(undone), "failed": len(failed)},
                f"Undid {len(undone)} pushes" + (f"; {len(failed)} couldn't be undone" if failed else "") + ".",
                reason.strip(), "Push again from each playlist's page.")
    return {"undone": undone, "failed": failed}


# --- what's waiting -----------------------------------------------------------------------------------------------

def due(settings: Settings) -> dict:
    """Which switches wait for a push: on and never pushed, saved since the last push, or the last one failed; off
    with a server_key still kept (it's still on the server). From library.sqlite only: no server is read."""
    if not pw.is_owned(settings):
        return {"owned": False, "rows": []}
    con = own.connect(settings.data_dir)
    try:
        slugs = store.slugs(con)
        rows = []
        for r in con.execute('SELECT s.*, p.title, p.updated_at, p.kind FROM playlist_servers s JOIN saved_playlists p '
                             'ON p.id = s.playlist_id ORDER BY p.title, s.server'):
            why = None
            if r["on"]:
                why = ("failed" if r["error"] else "never" if not r["pushed_at"] else
                       "saved_since" if r["updated_at"] > r["pushed_at"] else None)
            elif r["server_key"]:
                why = "off_on_server"
            if why:
                rows.append({"playlist_id": r["playlist_id"], "slug": slugs.get(r["playlist_id"]), "title": r["title"],
                             "kind": r["kind"], "server": r["server"], "why": why, "error": r["error"]})
        return {"owned": True, "rows": rows, "set_up": {s: not set_up(settings, s) for s in SERVERS},
                "rules": {"never": "switch on, never pushed", "saved_since": "saved again after the last push",
                          "failed": "the last push failed (its error)",
                          "off_on_server": "switch off but traqfreq still keeps its id there: take it off"}}
    finally:
        con.close()

