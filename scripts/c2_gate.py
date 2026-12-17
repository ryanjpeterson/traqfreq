"""P6 cut-over 2 gate ("History imports"): each source imported once with its counts matching the file or the API,
nothing counted twice, a week with nothing new on jimbo-dj's side. Read-only.

Asks a deployed traqfreq for ``GET /api/imports/gate`` and prints its five checks:

1. week: the plex cut-over is owned, jimbo-dj's side hasn't moved, and the first upload is 7 days old;
2. uploads: Spotify's, Apple Music's and Last.fm's newest upload against its files (checked before they were deleted);
3. ListenBrainz: its own listen count equals traqfreq's ListenBrainz listens;
4. counted once: no two plays from different sources are the same play;
5. undo and redo: on the fixture, in CI (shown with any live undo or redo).

    python scripts/c2_gate.py --url http://macmini:4492

traqfreq reads ListenBrainz with GET only; this script sends one GET to traqfreq. ``--json`` prints the whole answer.
Exit status 0 = passed, 1 = not passed (or not a full week yet), 2 = couldn't run.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

NAMES = {"week": "week", "uploads": "uploads", "listenbrainz": "ListenBrainz", "counted_once": "counted once",
         "undo_redo": "undo and redo"}


def from_url(url: str) -> dict:
    with urllib.request.urlopen(url.rstrip("/") + "/api/imports/gate?fresh=1", timeout=900) as r:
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
        return [f"   state {c['state']}; {moved}; first upload {c['first_import'] or 'none yet'}, {c['days']} days ago"]
    if i == "uploads":
        out = []
        for r in c["rows"]:
            fc = r.get("file_check")
            if fc is None:
                out.append(f"   {r['label']}: {r.get('note', '')}")
                continue
            out.append(f"   {r['label']}: import {r['import_id']}, file {_n(fc['rows'])} rows (import {_n(r['rows'])}); "
                       f"listens {_n(fc['present'])}, too early {_n(fc['too_early'])}, summary taken out "
                       f"{_n(fc['summary_taken_out'])}, missing {_n(fc['missing'])}; added {_n(r['added'])}, recorded "
                       f"{_n(r['recorded'])}" + ("" if r["passed"] else "  NOT PASSED"))
            out += [f"     missing: {m['started_at']} {m['artist']} – {m['title']}" for m in fc["missing_examples"]]
        return out
    if i == "listenbrainz":
        if not c["set_up"] or "listenbrainz" not in c:
            return [f"   {c.get('note', '')}"]
        return [f"   until {c['until']}: ListenBrainz {_n(c['listenbrainz'])}, traqfreq {_n(c['traqfreq'])} "
                f"({_n(c['after_last_import'])} after the last import)"]
    if i == "counted_once":
        out = [f"   counted twice {_n(c['twice'])}, listens recorded under two imports {_n(c['recorded_twice'])}"]
        out += [f"   twice: {t['source']} {t['id']} and {t['other_source']} {t['other_id']} ({t['match_key']})"
                for t in c["twice_examples"]]
        return out
    if i == "undo_redo":
        return [f"   {c['note']}"] + [f"   live: {x['job']} import {x['import_id']} at {x['at']}" for x in c["live"]]
    return []


def report(g: dict) -> str:
    out = [f"Cut-over 2 gate: plex copied {g['copied_at']}" + ("" if g["week"] else " (no clean full week yet)")]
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
