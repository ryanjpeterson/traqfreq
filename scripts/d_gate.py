"""DISCOVER's gate (P7, D4): the same as jimbo-dj on the copy day, a week of jobs, every number and wishlist change
accounted for. Writes nothing.

Asks a deployed traqfreq for ``GET /api/discover/gate`` and prints its three checks:

1. same: on cut-over 8's copy day, new releases and the journey's closed phases from jimbo-dj's own file equal
   traqfreq's (a release only on one side is explained when traqfreq's releases job read that artist's page after the
   copy);
2. week: releases, journey, stats and release_tracks each ran well every time they were due in the last 7 days, none
   missed, and jimbo-dj wrote none of the copied tables since (cut-over 8's switch-off check);
3. accounted: every DISCOVER number answers, has its rule and adds up; every wishlist change is logged with its reason
   and its undo, the log replays to the wishlist as it is, and every undo names the change it undid.

Then, as the PX gate's check 2 for module D: every DISCOVER number page with the params the pages link to (the crawl's
px-params.json) and the links those pages give (facets, elsewhere), one link deep, answers and adds up.

    python scripts/d_gate.py --url http://macmini:4492

This script sends GETs only. ``--json`` prints the whole answer.
Exit status 0 = passed, 1 = not passed (or not a full week yet), 2 = couldn't run.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from px_gate import PARAMS, _api, _ok, get  # noqa: E402

NAMES = {"same": "the same as jimbo-dj on the copy day", "week": "a week of jobs",
         "accounted": "every number and wishlist change accounted for"}
SHOWN = 20


def numbers(url: str) -> dict:
    """The PX gate's check 2, DISCOVER's numbers only."""
    asks = {f"/api/numbers/{mid}{q}": "pages" for mid, qs in json.loads(PARAMS.read_text()).items()
            if mid.startswith("discover.") for q in qs}
    fails, checked, absent = [], 0, 0
    done: set[str] = set()

    def ask(path: str, src: str, deep: bool) -> None:
        nonlocal checked, absent
        if path in done:
            return
        done.add(path)
        s, j = get(url, path)
        if src == "pages" and s in (404, 400):
            absent += 1  # the fixture's own params (an artist, a style) not in this library
            return
        checked += 1
        if s != 200 or not isinstance(j, dict):
            fails.append(f"{path}: answered {s}")
            return
        why = _ok(j)
        if why:
            fails.append(f"{path}: {why}")
        if deep:
            links = [x["href"] for items in (j.get("facets") or {}).values() for x in items]
            links += [e["href"] for e in j.get("elsewhere") or []]
            for href in links:
                if re.match(r"^/discover/n/[a-z_]+", href):
                    ask(_api(href), "link", False)

    for path, src in sorted(asks.items()):
        ask(path, src, True)
    return {"passed": not fails, "checked": checked, "absent": absent, "fails": fails}


def _state(c: dict) -> str:
    return "passed" if c["passed"] else "NOT PASSED"


def _detail(c: dict) -> list[str]:
    i = c["id"]
    if i == "same":
        if not c["copied"]:
            return ["   cut-over 8 isn't copied yet: nothing to compare"]
        r, p = c["releases"], c["phases"]
        out = [f"   copy day {c['day']}: releases {r['equal']} equal, jimbo-dj {r['jimbodj']}, traqfreq {r['traqfreq']}"
               + ("" if r["ready"] else " (no releases cache on one side)")]
        out += [f"      only {side.split('_')[1]}: {x['title']} by {x['artist']} ({x['list']})"
                + (" — explained: its page was read after the copy" if x["explained"] else "")
                for side in ("only_jimbodj", "only_traqfreq") for x in r[side]]
        out.append(f"   phases closed before the copy day: {p['equal']} of {p['compared']} equal")
        out += [f"      differs: {d['title']} ({', '.join(d['fields'])})" for d in p["differ"]]
        out += [f"      missing in traqfreq: {d['title']}" for d in p["missing"]]
        out += [f"      only in traqfreq: {d['title']}" for d in p["new"]]
        return out
    if i == "week":
        out = []
        for r in c["rows"]:
            if r["passed"] is None:
                off = r["off"]
                why = f"{off['env_name']}=off" if off["env"] else f"switched off {off['at']}: {off['reason']}"
                out.append(f"   {r['label']}: off ({why})")
            elif r.get("note"):
                out.append(f"   {r['label']}: {r['note']}")
            else:
                out.append(f"   {r['label']}: {r['ran']} of {r['due']} due times ran well"
                           + ("" if r.get("week", True) else f" (copied {r['days']} days ago: not a week yet)"))
                out += [f"      missed {m}" for m in r["missing"]]
                out += [f"      {f['at']}: run {f['run']} didn't end well: {f['note']}" for f in r["failed"]]
        so = c.get("switch_off")
        if so is None:
            out.append("   jimbo-dj's side: not checked (cut-over 8 isn't copied)")
        elif so.get("error"):
            out.append(f"   jimbo-dj's side: {so['error']}")
        else:
            out.append("   jimbo-dj wrote none of the copied tables" if so["clean"]
                       else f"   jimbo-dj wrote {so['missed']} rows since the copy")
            out += [f"      {t['table']}: {t['copied']} then, {t['now']} now" for t in so["moved"]]
        return out
    if i == "accounted":
        n, w = c["numbers"], c["wishlist"]
        out = [f"   {n['checked']} DISCOVER numbers asked, {n['fails_n']} failing"]
        out += [f"      {f['number']} {f['params']}: {f['why']}" for f in n["fails"]]
        out.append(f"   {w['changes']} wishlist changes ({', '.join(f'{v} {k}' for k, v in w['actions'].items())}), "
                   f"{w['bare_n']} without reason or undo, {w['broken_n']} not replaying")
        out += [f"      #{b['change']} {b['what']}: no {' or '.join(b['missing'])}" for b in w["bare"]]
        out += [f"      #{b['change']} {b['what']}: {b['why']}" for b in w["broken"]]
        return out
    return []


def report(g: dict, n: dict) -> str:
    out = ["DISCOVER's gate" + ("" if g["week"] else " (not a full week yet)")]
    for k, c in enumerate(g["checks"], 1):
        out.append(f"{k}. {NAMES.get(c['id'], c['id'])}: {_state(c)}")
        out += _detail(c)
    out.append(f"PX, DISCOVER's number pages: {'passed' if n['passed'] else 'NOT PASSED'} "
               f"({n['checked']} asked, {n['absent']} of the pages' fixture params not in this library)")
    out += [f"   {f}" for f in n["fails"][:SHOWN]]
    out.append("PASSED" if g["passed"] and n["passed"] else "NOT PASSED")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--url", required=True, help="traqfreq's address, e.g. http://macmini:4492")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        s, g = get(args.url, "/api/discover/gate?fresh=1")
        if s != 200 or not isinstance(g, dict):
            print(f"couldn't run: {s} {g}", file=sys.stderr)
            return 2
        n = numbers(args.url)
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"couldn't run: {e}", file=sys.stderr)
        return 2
    print(json.dumps({"gate": g, "numbers": n}, indent=2) if args.json else report(g, n))
    return 0 if g["passed"] and n["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
