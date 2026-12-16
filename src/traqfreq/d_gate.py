"""T48: DISCOVER's gate (docs/specs/p7-new-modules.md, "DISCOVER's gate" and "Built in T48"). Read-only.

Three checks, each with the rows behind it:

1. **The same as jimbo-dj on the copy day:** on the day cut-over 8 copied DISCOVER's caches (the listening time zone),
   new releases (``releases.new_releases``, vendored) and the journey's phases (``journey.load``) read from jimbo-dj's
   own file equal traqfreq's. jimbo-dj's DISCOVER writers are off since cut-over 6, so its file is the copy day's
   answer. A release only on one side is explained (``why``) when traqfreq's ``releases`` job read that artist's page
   after the copy (its ``fetched_at``: ``page``), or when the two files follow that artist differently (``ids``, each
   side's MusicBrainz ID, None when not followed): Plex gave the artist another MusicBrainz ID since jimbo-dj's last
   scan (traqfreq's sync rewrites ``artists.mbid`` each day; ``artist_id``), or its plays took it over or under
   ``releases.MIN_PLAYS`` (``followed``). Each file is read with the vendored caches cleared, so neither answers from
   the other's (they're keyed on the data's version, not the file). A phase is compared when jimbo-dj had it closed before the copy day (one still going
   then may have grown since, by traqfreq's ``journey`` job). Anything else differing fails the check.
2. **A week of jobs:** ``releases``, ``journey`` and ``stats`` (taken from jimbo-dj) and ``release_tracks`` (T47's,
   traqfreq's own: it is DISCOVER's too and runs each night on the same copy, so the rule fits it) each ran well every
   time it was due in the last 7 days, logged in ``runs``, none missed (cut-over 6's rule, ``c6_gate.missed``; a job
   switched off is named with why and not counted); and jimbo-dj wrote none of the copied tables since (cut-over 8's
   switch-off check, ``own.switch_off``).
3. **Every number and wishlist change accounted for:** every DISCOVER number (the registry's module D, with the
   params DISCOVER's pages give it here) answers, has its rule, and adds up (its value is its rows' total); and every
   wishlist change is in ``wishlist_log`` with its reason and a ``runs`` row saying how to undo it, the log replays to
   the wishlist as it is (each change's "before" is the item as the change before left it), and every undo names the
   change it undid and that change says so. ``scripts/d_gate.py`` also asks every number page the pages link to (the
   PX gate's check 2, for module D).

``passed`` needs all three. Before cut-over 8 the first two say the copy hasn't been made.
"""
from __future__ import annotations

import datetime as dt
import time

from . import discover, discover_page as dp, history, legacy, numbers, own, scheduler, wishlist
from .c1_gate import EXAMPLES, _when
from .c6_gate import missed
from .vendor import history as vhistory
from .vendor import journey, releases

JOBS = (*scheduler.DISCOVER, *discover.OWN_JOBS)  # releases, journey, stats; release_tracks (T47)
PHASE_FIELDS = ("start", "end", "plays", "share", "ongoing")


# --- 1 -----------------------------------------------------------------------------------------------------------
def _fresh() -> None:
    """The vendored caches are keyed on the data (its history version, the day), not the file: two files, asked
    fresh."""
    releases._released.clear()
    vhistory._summaries.clear()


def _release_keys(conn, day: dt.date) -> dict[tuple, dict]:
    _fresh()
    got = releases.new_releases(conn, today=day)
    return {(k, r["mbid"]): r for k in ("out_now", "coming_up", "owned") for r in got[k]}


def _followed(conn) -> dict[str, str | None]:
    """norm → the MusicBrainz ID new releases follow the artist by (None: followed, no ID)."""
    _fresh()
    return {a["norm"]: a["mbid"] for a in releases.followed(conn)}


def _why(r: dict, mine: dict, other: dict, fetched: dict, copied_at: float) -> tuple[str | None, dict | None]:
    """Why a release is only in ``mine``'s answer: ``page``, ``artist_id`` or ``followed`` (see the module doc), with
    the artist's MusicBrainz ID on each side; (None, ids) when nothing explains it."""
    if (fetched.get(r["artist_mbid"]) or 0) > copied_at:
        return "page", None
    norms = [n for n, m in mine.items() if m == r["artist_mbid"]]
    for n in norms:
        if other.get(n) != r["artist_mbid"]:
            return ("artist_id" if n in other else "followed"), {"mine": r["artist_mbid"], "other": other.get(n)}
    return None, ({"mine": r["artist_mbid"], "other": other.get(norms[0])} if norms else None)


def _phases(conn) -> dict[str, dict]:
    if "journey_events" not in legacy.table_names(conn):
        return {}
    return {e["id"]: e for e in journey.load(conn)["events"] if e["event"] == "phase"}


def same(settings, rec: dict) -> dict:
    out = {"id": "same", "passed": False, "copied": rec["state"] == own.OWNED, "day": None, "releases": None,
           "phases": None}
    if rec["state"] != own.OWNED:
        return out | {"note": "not_copied"}
    jd = legacy.connect(settings.legacy_db)  # jimbo-dj's own file, not the reading connection's copies
    tq = own.reader(settings.legacy_db, settings.data_dir)
    try:
        tz = history.listen_tz(tq, settings.tz)
        day = dt.datetime.fromtimestamp(rec["copied_at"], tz).date()
        out["day"] = day.isoformat()
        ready = (dp.ready(jd)["releases"], dp.ready(tq)["releases"])
        rel = {"jimbodj": 0, "traqfreq": 0, "equal": 0, "only_jimbodj": [], "only_traqfreq": [], "explained": 0,
               "ready": all(ready)}
        if all(ready):
            a, b = _release_keys(jd, day), _release_keys(tq, day)
            fetched = {r["mbid"]: r["fetched_at"] for r in tq.execute("SELECT mbid, fetched_at FROM mb_artist_pages")}
            fa, fb = _followed(jd), _followed(tq)
            rel.update(jimbodj=len(a), traqfreq=len(b), equal=len(a.keys() & b.keys()))
            for side, mine, other, fm, fo in (("only_jimbodj", a, b, fa, fb), ("only_traqfreq", b, a, fb, fa)):
                for k in sorted(mine.keys() - other.keys(), key=str):
                    r = mine[k]
                    why, ids = _why(r, fm, fo, fetched, rec["copied_at"])
                    if ids is not None:  # by file, not by side
                        ids = ({"jimbodj": ids["mine"], "traqfreq": ids["other"]} if side == "only_jimbodj"
                               else {"jimbodj": ids["other"], "traqfreq": ids["mine"]})
                    rel["explained"] += why is not None
                    rel[side].append({"list": k[0], "title": r["title"], "artist": r["artist"], "date": r["date"],
                                      "explained": why is not None, "why": why, "ids": ids})
        rel["passed"] = rel["ready"] and all(x["explained"] for x in rel["only_jimbodj"] + rel["only_traqfreq"])
        pa, pb = _phases(jd), _phases(tq)
        closed = {i: e for i, e in pa.items() if not e["ongoing"] and e["end"] < day.isoformat()}
        differ, missing = [], []
        for i, e in sorted(closed.items()):
            mine = pb.get(i)
            if mine is None:
                missing.append({"id": i, "title": e["title"]})
                continue
            fields = {f: [e[f], mine[f]] for f in PHASE_FIELDS if e[f] != mine[f]}
            if fields:
                differ.append({"id": i, "title": e["title"], "fields": fields})
        new_closed = [{"id": i, "title": e["title"]} for i, e in sorted(pb.items())
                      if i not in pa and e["end"] < day.isoformat() and e["start"] < day.isoformat()]
        ph = {"jimbodj": len(pa), "traqfreq": len(pb), "compared": len(closed),
              "equal": len(closed) - len(differ) - len(missing), "differ": differ[:EXAMPLES], "differ_n": len(differ),
              "missing": missing[:EXAMPLES], "missing_n": len(missing), "new": new_closed[:EXAMPLES],
              "new_n": len(new_closed), "ready": "journey_events" in legacy.table_names(jd)}
        ph["passed"] = ph["ready"] and not differ and not missing and not new_closed
        rel["only_jimbodj"], rel["only_traqfreq"] = rel["only_jimbodj"][:EXAMPLES], rel["only_traqfreq"][:EXAMPLES]
    finally:
        jd.close()
        tq.close()
    return out | {"releases": rel, "phases": ph, "passed": rel["passed"] and ph["passed"]}


# --- 2 -----------------------------------------------------------------------------------------------------------
def week(settings, rec: dict, now: float, runs: list[dict]) -> dict:
    m = missed(settings, now, runs, jobs=JOBS)
    so = None
    if rec["state"] == own.OWNED:
        try:
            s = own.switch_off(settings.legacy_db, rec)
            so = {"clean": s["clean"], "missed": s["missed"],
                  "moved": [{"table": t["table"], "copied": t["copied"], "now": t["now"], "new": t["new"]}
                            for t in s["tables"] if t["moved"]]}
        except Exception as e:  # noqa: BLE001 - a check that can't read says so
            so = {"clean": False, "error": f"{type(e).__name__}: {e}", "moved": []}
    passed = bool(m["passed"]) and bool(so and so["clean"])
    return {"id": "week", "passed": passed, "rows": m["rows"], "off": m["off"], "switch_off": so,
            "copied": rec["state"] == own.OWNED}


# --- 3 -----------------------------------------------------------------------------------------------------------
def asks(conn, settings) -> list[tuple[str, dict]]:
    """The DISCOVER numbers to ask: each with no params (or each value of the one it needs), and the neighbours
    of DISCOVER's own seed (the artist played most lately)."""
    from . import neighbours as nb
    out: list[tuple[str, dict]] = []
    for m in numbers.REGISTRY.values():
        if m.module != "D":
            continue
        if m.id == "discover.unowned":
            out += [(m.id, {"kind": k}) for k in dp.UNOWNED_KINDS]
        elif m.id in ("discover.neighbours", "discover.close"):
            seed = nb.home_seed(conn)
            if seed is not None:
                out.append((m.id, {"artist_key": str(seed)}))
        elif m.id != "discover.plays":  # a story's plays need its subject: the PX gate asks the pages' own
            out.append((m.id, {}))
    return out


def _numbers(settings) -> dict:
    conn = own.reader(settings.legacy_db, settings.data_dir)
    fails, checked = [], 0
    try:
        for mid, params in asks(conn, settings):
            checked += 1
            try:
                a = numbers.answer(conn, mid, params, settings.tz, data_dir=settings.data_dir, settings=settings)
            except Exception as e:  # noqa: BLE001 - a number page that fails is named
                fails.append({"number": mid, "params": params, "why": f"{type(e).__name__}: {e}"})
                continue
            if not a.get("rule"):
                fails.append({"number": mid, "params": params, "why": "no rule"})
            elif not a.get("adds_up"):
                fails.append({"number": mid, "params": params,
                              "why": f"value {a['value']} isn't its rows' total {a['rows']['total']}"})
    finally:
        conn.close()
    return {"checked": checked, "fails": fails[:EXAMPLES], "fails_n": len(fails), "passed": not fails}


def _wishlist(settings) -> dict:
    log = sorted(wishlist.changes(settings.data_dir), key=lambda c: c["id"])
    now = {r["key"]: r for r in _all_items(settings)}
    runs = {r["id"]: r for r in own.runs(settings.data_dir, 100_000, wishlist.JOB)}
    state: dict[str, dict | None] = {}
    bare, broken, undos = [], [], 0
    for c in log:
        if (state.get(c["key"]) or None) != (_cmp(c["before"]) if c["before"] else None):
            broken.append({"change": c["id"], "what": c["what"], "why": "before"})
        state[c["key"]] = _cmp(c["after"]) if c["after"] else None
        run = runs.get(c.get("run_id"))
        lacks = [x for x, ok in (("reason", (c.get("reason") or "").strip()),
                                 ("run", run), ("undo", run and (run.get("undo") or "").strip())) if not ok]
        if lacks:
            bare.append({"change": c["id"], "what": c["what"], "missing": lacks})
        if c["action"] == "undo":
            undos += 1
            target = next((x for x in log if x["id"] == c["undoes"]), None)
            if target is None or target.get("undone_by") != c["id"]:
                broken.append({"change": c["id"], "what": c["what"], "why": "undoes"})
    for key, row in now.items():
        if state.get(key) != _cmp(row):
            broken.append({"change": None, "what": key, "why": "now"})
    for key in state.keys() - now.keys():
        if state[key] is not None:
            broken.append({"change": None, "what": key, "why": "now"})
    return {"changes": len(log), "actions": {a: sum(c["action"] == a for c in log) for a in wishlist.ACTIONS},
            "undos": undos, "bare": bare[:EXAMPLES], "bare_n": len(bare), "broken": broken[:EXAMPLES],
            "broken_n": len(broken), "passed": not bare and not broken}


def _cmp(row: dict | None) -> dict | None:
    """An item as the log and the table both keep it, without when it last changed (an undo stamps a new time)."""
    if row is None:
        return None
    return {k: row.get(k) for k in wishlist.COLUMNS if k != "changed_at"}


def _all_items(settings) -> list[dict]:
    con = wishlist._ro(settings.data_dir)
    if con is None:
        return []
    try:
        return [dict(r) for r in con.execute("SELECT * FROM wishlist")]
    finally:
        con.close()


def accounted(settings) -> dict:
    n = _numbers(settings)
    w = _wishlist(settings)
    return {"id": "accounted", "passed": n["passed"] and w["passed"], "numbers": n, "wishlist": w}


def check(settings, now: float | None = None) -> dict:
    """The three checks, read-only. Works before cut-over 8 too (checks 1 and 2 then say the copy isn't made)."""
    fz = own.frozen_gate(settings.data_dir, "d")  # T75: frozen once jimbo-dj is retired (P8)
    if fz is not None:
        return fz
    now = now or time.time()
    rec = own.record(settings.data_dir, discover.CUTOVER)
    runs = own.runs(settings.data_dir, 100_000)
    checks = [same(settings, rec), week(settings, rec, now, runs), accounted(settings)]
    full = all(r.get("week", True) for r in checks[1]["rows"] if r["passed"] is not None)
    return {"passed": all(c["passed"] for c in checks), "week": full and checks[1]["copied"], "checks": checks,
            "checked_at": _when(now), "copied_at": _when(rec["copied_at"]), "tz": scheduler.tz(settings),
            "jobs": list(JOBS)}

