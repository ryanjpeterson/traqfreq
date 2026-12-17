"""P6 cut-over 3 gate ("Analyzer"): a week of nightly runs into traqfreq, every track new since cut-over 1 analysed,
and the Analysis numbers equal to jimbo-dj's at the copy plus what's new. Read-only.

Asks a deployed traqfreq for ``GET /api/analysis/gate`` and prints its five checks:

1. week: the analysis cut-over is owned, jimbo-dj's analyzer tables haven't moved, and the copy is 7 days old;
2. nights: each of the last 7 nights the window was looked at, and a run started there ended well (or nothing to do);
3. new tracks: every track new since cut-over 1 is out of the queue (analysed, or an error the analyzer reported);
4. numbers: done, errors and versions at the copy and now, every changed row named by a logged batch of results;
5. P5 trees: run scripts/p5_gate.py against traqfreq and jimbo-dj (not checked here).

    python scripts/c3_gate.py --url http://macmini:4492

This script sends one GET to traqfreq. ``--json`` prints the whole answer.
Exit status 0 = passed, 1 = not passed (or not a full week yet), 2 = couldn't run.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

NAMES = {"week": "week", "nights": "nightly runs", "new_tracks": "new tracks analysed", "numbers": "Analysis numbers",
         "p5": "P5 trees"}


def from_url(url: str) -> dict:
    with urllib.request.urlopen(url.rstrip("/") + "/api/analysis/gate?fresh=1", timeout=900) as r:
        return json.load(r)


def _n(v) -> str:
    return f"{v:,}" if isinstance(v, int) else str(v)


def _state(c: dict) -> str:
    return "not checked" if c["passed"] is None else "passed" if c["passed"] else "NOT PASSED"


def _detail(c: dict) -> list[str]:
    if c.get("error"):
        return [f"   {c['error']}"]
    i = c["id"]
    if i == "week":
        moved = (f"moved: {', '.join(c['moved'])}; {_n(c['missed'])} rows missed" if c["moved"]
                 else "nothing moved on jimbo-dj's side")
        return [f"   state {c['state']}; {moved}; copied {c['days']} days ago"]
    if i == "nights":
        return [f"   {r['night']}: {r['note']}" + ("" if r["passed"] else "  NOT PASSED") for r in c["rows"]]
    if i == "new_tracks":
        out = [f"   {_n(c['new'])} new since cut-over 1: {_n(c['analysed'])} analysed, {_n(c['errors'])} errors, "
               f"{_n(c['waiting'])} waiting (version {c['version']}); {_n(c['remaining_all'])} waiting in all"]
        out += [f"   waiting: {t['rating_key']} {t['artist']} – {t['title']}" for t in c["waiting_examples"]]
        return out
    if i == "numbers":
        out = [f"   {k}: at the copy {c['at_copy'].get(k, '–')}, now {c['now'][k]}" for k in c["now"]]
        out.append(f"   {_n(c['changed'])} rows changed since the copy, {_n(c['logged_tracks'])} tracks in logged results "
                   f"({_n(c['new_rows'])} new); unexplained {_n(c['unexplained'])}, gone {_n(c['gone'])}")
        out += [f"   unexplained: {k}" for k in c["unexplained_examples"]]
        out += [f"   gone: {k}" for k in c["gone_examples"]]
        return out
    if i == "p5":
        return [f"   {c['note']}"]
    return []


def report(g: dict) -> str:
    out = [f"Cut-over 3 gate: analysis copied {g['copied_at']}" + ("" if g["week"] else " (no clean full week yet)")]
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
