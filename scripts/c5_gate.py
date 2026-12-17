"""P6 cut-over 5 gate ("Fix in Plex"): one batch previewed, applied and undone with Plex the same afterwards, the P4
gate still passing, and a week of file_tags reads with nothing new on jimbo-dj's side. Read-only.

Asks a deployed traqfreq for ``GET /api/tags/gate`` and prints its four checks:

1. week: the tags cut-over is owned, jimbo-dj's tag_edits, tag_file_edits and file_tags haven't moved, and the copy
   is 7 days old;
2. file_tags: the file_tags read ended well on each of the last 7 days;
3. batch: a batch traqfreq applied from a preview was undone, with Plex (genres and lock) and its files reading as
   before the batch;
4. P4: ladders, per-track tags and the audit still equal jimbo-dj's (run by traqfreq for this answer; the same as
   scripts/p4_gate.py).

    python scripts/c5_gate.py --url http://macmini:4492

This script sends one GET to traqfreq. ``--json`` prints the whole answer.
Exit status 0 = passed, 1 = not passed (or not a full week yet), 2 = couldn't run.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

NAMES = {"week": "week", "file_tags": "the file_tags read", "batch": "one batch previewed, applied and undone",
         "p4": "P4 gate"}


def from_url(url: str) -> dict:
    with urllib.request.urlopen(url.rstrip("/") + "/api/tags/gate?fresh=1", timeout=900) as r:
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
    if i == "file_tags":
        out = [f"   {len(c['ok_days'])} of 7 days" + ("" if c["passed"] else f" (missing {', '.join(c['missing'])})")]
        out += [f"   failed {f['day']}: {f['note']}" for f in c["failed"]]
        return out
    if i == "batch":
        out = [f"   {c['applied']} batches applied, {c['undone']} undone ({c['with_files']} with files), "
               f"{c['not_undone']} still standing"]
        for r in c["rows"]:
            out.append(f"   batch {r['batch']}: {r['albums']} albums, {r['files']} files; "
                       + ("Plex and the files as before" if r["same"] else "NOT the same afterwards"))
            out += [f"      {d.get('title') or d.get('album_key')}: Plex {d.get('plex')}, before {d.get('before')}"
                    for d in r["albums_differ"]]
            out += [f"      {d.get('path')}: {d.get('now')}, before {d.get('before')}" for d in r["files_differ"]]
        return out
    if i == "p4":
        if c["passed"] is None:
            return [f"   {c.get('note', '')}"]
        return [f"   failed: {', '.join(c['failed'])}"] if c["failed"] else []
    return []


def report(g: dict) -> str:
    out = [f"Cut-over 5 gate: tags copied {g['copied_at']}" + ("" if g["week"] else " (no clean full week yet)")]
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
