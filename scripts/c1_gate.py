"""P6 cut-over 1 gate ("Plex scan and play log"): a week with jimbo-dj's switch off and nothing missed. Read-only.

Asks a deployed traqfreq for ``GET /api/cutovers/gate`` and prints its six checks:

1. switch-off: the plex cut-over is owned and jimbo-dj's side hasn't moved since the copy;
2. tracks: every track Plex lists is in traqfreq, live (and none extra);
3. Plex plays: every play in Plex's history this week is a listen in traqfreq;
4. Last.fm: Last.fm's own scrobble count this week equals traqfreq's Last.fm listens;
5. the P1 and P2 numbers move only by what's new;
6. runs: a sync and an import every night.

    python scripts/c1_gate.py --url http://macmini:4492

traqfreq reads Plex and Last.fm with GET only; this script sends one GET to traqfreq. ``--json`` prints the whole
answer. Exit status 0 = passed, 1 = not passed (or not a full week yet), 2 = couldn't run.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

NAMES = {"switch_off": "switch-off", "tracks": "tracks", "plex_plays": "Plex plays", "lastfm": "Last.fm",
         "measures": "P1/P2 numbers", "runs": "runs"}


def from_url(url: str) -> dict:
    with urllib.request.urlopen(url.rstrip("/") + "/api/cutovers/gate?fresh=1", timeout=900) as r:
        return json.load(r)


def _n(v) -> str:
    return f"{v:,}" if isinstance(v, int) else str(v)


def _state(c: dict) -> str:
    return "not checked" if c["passed"] is None else "passed" if c["passed"] else "NOT PASSED"


def _detail(c: dict) -> list[str]:
    if c.get("error"):
        return [f"   {c['error']}"]
    i = c["id"]
    if i == "switch_off":
        return [f"   state {c['state']}; " + (f"moved: {', '.join(c['moved'])}; {_n(c['missed'])} rows missed"
                                              if c["moved"] else "nothing moved on jimbo-dj's side")]
    if i == "tracks":
        out = [f"   Plex {_n(c['plex'])}, traqfreq live {_n(c['traqfreq'])}; missing {_n(c['missing'])}, extra {_n(c['extra'])}"]
        if c["missing_examples"]:
            out.append(f"   missing (rating keys): {', '.join(map(str, c['missing_examples']))}")
        out += [f"   extra: {e['rating_key']} {e['track']}" for e in c["extra_examples"]]
        return out
    if i == "plex_plays":
        out = [f"   {c['since']} to {c['until']}: {_n(c['plays'])} plays, {_n(c['missing'])} missing; "
               f"{_n(c['after_last_import'])} after the last import (read next time)"]
        out += [f"   missing: {m['viewed_at']} {m['artist']} – {m['title']} ({m['rating_key']})" for m in c["missing_examples"]]
        return out
    if i == "lastfm":
        if not c["set_up"] or "lastfm" not in c:
            return [f"   {c.get('note', '')}"]
        return [f"   {c['since']} to {c['until']}: Last.fm {_n(c['lastfm'])}, traqfreq {_n(c['traqfreq'])}"]
    if i == "measures":
        out = []
        for r in c["rows"]:
            extra = (f"new {_n(r['new'])}, gone {_n(r['gone'])}" if r["id"] != "plays" else
                     f"new plays {_n(r['new'])}, copied listens changed {_n(r['changed'])} "
                     f"({_n(r['unexplained'])} not by a new listen), gone {_n(r['gone'])}")
            out.append(f"   {r['id']:8} jimbo-dj {_n(r['jimbodj'])} → traqfreq {_n(r['traqfreq'])}: {extra}"
                       + ("" if r["passed"] else "  NOT PASSED"))
        return out
    if i == "runs":
        out = [f"   nightly at {c['at']} {c['tz']}; jobs {', '.join(c['jobs'])}"]
        out += [f"   {n['night']}: " + ("ok" if not n["missing"] else "missing " + ", ".join(n["missing"]))
                for n in c["nights"]] or ["   no night since the copy yet"]
        return out
    return []


def report(g: dict) -> str:
    out = [f"Cut-over 1 gate: copied {g['copied_at']}, {g['days']} days ago"
           + ("" if g["week"] else " (not a full week yet)")]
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
