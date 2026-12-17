"""P6 cut-over 4 gate ("Playlists"): a week of mixes and Keep fresh on every server in use as the switches say, nothing
pushed that a switch didn't name, every push undoable and one undone and redone. Read-only.

Asks a deployed traqfreq for ``GET /api/playlists/gate`` and prints its six checks:

1. week: the playlists cut-over is owned, jimbo-dj's playlist tables haven't moved, and the copy is 7 days old;
2. jobs: the daily mix, On this day and Keep fresh ran well every day; the weekly mix, the dig and re-clustering in the week;
3. servers: a job pushed every day to each server with a mix switched on (at least one; one with none is not used);
4. switches: every push went the way its switch said (made or replaced when on, taken off when off);
5. undo: every push keeps the server's list before it, and one was undone and pushed again;
6. P5 trees: run scripts/p5_gate.py against traqfreq and jimbo-dj (not checked here).

    python scripts/c4_gate.py --url http://macmini:4492

This script sends one GET to traqfreq. ``--json`` prints the whole answer.
Exit status 0 = passed, 1 = not passed (or not a full week yet), 2 = couldn't run.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

NAMES = {"week": "week", "jobs": "the jobs", "servers": "every server in use", "switches": "only what a switch named",
         "undo": "undo and redo", "p5": "P5 trees"}


def from_url(url: str) -> dict:
    with urllib.request.urlopen(url.rstrip("/") + "/api/playlists/gate?fresh=1", timeout=300) as r:
        return json.load(r)


def _state(c: dict) -> str:
    return "not checked" if c["passed"] is None else "passed" if c["passed"] else "NOT PASSED"


def _detail(c: dict) -> list[str]:
    if c.get("error"):
        return [f"   {c['error']}"]
    i = c["id"]
    if i == "week":
        moved = (f"moved: {', '.join(c['moved'])}; {c['missed']:,} rows missed" if c["moved"]
                 else "nothing moved on jimbo-dj's side")
        return [f"   state {c['state']}; {moved}; copied {c['days']} days ago"]
    if i == "jobs":
        out = []
        for r in c["rows"]:
            when = f"{len(r['ok_days'])} of 7 days" if r["every"] == "day" else ("ran" if r["ok_days"] else "didn't run")
            out.append(f"   {r['label']}: {when}" + ("" if r["passed"] else f"  NOT PASSED (missing {', '.join(r['missing'])})"))
            out += [f"      failed {f['day']}: {f['note']}" for f in r["failed"]]
        return out
    if i == "servers":
        out = []
        for r in c["rows"]:
            if not r.get("used", True):
                out.append(f"   {r['server']}: no mix switched on, not used")
                continue
            out.append(f"   {r['server']}: {r['mixes_on']} mixes switched on, {r['job_pushes']} job pushes, "
                       f"{len(r['days'])} of 7 days" + ("" if r["passed"] else "  NOT PASSED"))
            out += [f"      failed {f['day']} {f['title']}: {f['why']}" for f in r["failed"]]
        return out
    if i == "switches":
        out = [f"   {c['pushes']} pushes since the copy, {c['wrong']} against their switch"]
        out += [f"   log entry {w['log_id']}: {w['action']} on {w['server']} with the switch "
                f"{'on' if w['switch_on'] else 'off'}" for w in c["wrong_examples"]]
        return out
    if i == "undo":
        out = [f"   {c['pushes']} pushes, {c['without_undo']} without the list before them; {c['undone']} undone, "
               f"{c['redone']} pushed again after"]
        out += [f"   push {r['pushed']} undone by {r['undone']}, pushed again by {r['pushed_again']} ({r['server']})"
                for r in c["redone_examples"]]
        return out
    if i == "p5":
        return [f"   {c['note']}"]
    return []


def report(g: dict) -> str:
    out = [f"Cut-over 4 gate: playlists copied {g['copied_at']}" + ("" if g["week"] else " (no clean full week yet)")]
    for n, c in enumerate(g["checks"], 1):
        out.append(f"{n}. {NAMES.get(c['id'], c['id'])}: {_state(c)}")
        out += _detail(c)
    out.append("PASSED" if g["passed"] else "NOT PASSED")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--url", required=True, help="traqfreq's address, e.g. http://macmini:4492")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        g = from_url(args.url)
    except urllib.error.HTTPError as e:
        print(f"couldn't run: {e.code} {e.read().decode(errors='replace')}", file=sys.stderr)
        return 2
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"couldn't run: {e}", file=sys.stderr)
        return 2
    print(json.dumps(g, indent=2) if args.json else report(g))
    return 0 if g["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
