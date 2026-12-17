"""P6 cut-over 6 gate ("Jobs and log"): a week with jimbo-dj's scheduler off, every job's runs in traqfreq's log, and
none missed. Read-only.

Asks a deployed traqfreq for ``GET /api/jobs/gate`` and prints its four checks:

1. jimbo-dj: no job of jimbo-dj's ran in the last 7 days (its meta schedule_last, read-only);
2. owned: the cut-overs that moved the jobs (plex, playlists, tags) are owned;
3. runs: a week since each job's cut-over, and every time each job traqfreq runs was due in it, a run ended well
   (jobs switched off are named);
4. log: every run of the week says how to undo it, and every one that changed something has its reason.

    python scripts/c6_gate.py --url http://macmini:4492

This script sends one GET to traqfreq. ``--json`` prints the whole answer.
Exit status 0 = passed, 1 = not passed (or not a full week yet), 2 = couldn't run.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

NAMES = {"jimbodj": "jimbo-dj's scheduler off", "owned": "the jobs' cut-overs owned", "runs": "none missed",
         "log": "every run with its reason and undo"}


def from_url(url: str) -> dict:
    with urllib.request.urlopen(url.rstrip("/") + "/api/jobs/gate?fresh=1", timeout=300) as r:
        return json.load(r)


def _state(c: dict) -> str:
    return "not checked" if c["passed"] is None else "passed" if c["passed"] else "NOT PASSED"


def _detail(c: dict) -> list[str]:
    if c.get("error"):
        return [f"   {c['error']}"]
    i = c["id"]
    if i == "jimbodj":
        n = c.get("newest")
        out = [f"   newest jimbo-dj job: {n['label']} at {n['at']} ({c['days']} days ago)" if n
               else "   jimbo-dj has no job run recorded"]
        out += [f"   ran this week: {r['label']} at {r['at']}" for r in c["recent"]]
        return out
    if i == "owned":
        return [f"   {r['cutover']}: {r['state']} ({', '.join(r['jobs'])})" for r in c["rows"]]
    if i == "runs":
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
        return out
    if i == "log":
        out = [f"   {c['runs']} runs of {c['jobs']} jobs this week"]
        out += [f"   run {b['run']} ({b['job']}, {b['at']}) has no {' or '.join(b['missing'])}" for b in c["bare"]]
        return out
    return []


def report(g: dict) -> str:
    out = ["Cut-over 6 gate: jobs and log" + ("" if g["week"] else " (not a full week yet)")]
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
