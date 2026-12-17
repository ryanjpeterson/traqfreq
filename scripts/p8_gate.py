"""P8 gate ("Retire jimbo-dj"): jimbo-dj off for a week, every cut-over owned with nothing missed, and every gate passed.
Read-only.

Asks a deployed traqfreq for ``GET /api/retire/gate`` and prints its four checks:

1. owned: every cut-over (plex, analysis, playlists, tags, discover) is traqfreq's;
2. off: jimbo-dj's database unchanged for 7 days and no connection open on it (no ``-shm``: jimbo-dj stopped);
3. nothing missed: every owned cut-over's switch-off check clean;
4. gates: cut-overs 1 to 7 and DISCOVER's as traqfreq answers them now, and P5's from ``scripts/p5_gate.py`` (it needs
   jimbo-dj running, so its pass is recorded by hand: ``traqfreq-cutover gate-record p5 --answer FILE --reason …``).

Once passed, ``traqfreq-cutover retire --reason …`` on the mini archives jimbo-dj's last database and traqfreq reads only
its own; after that this gate answers as it was at retirement (frozen).

    python scripts/p8_gate.py --url http://macmini:4492

This script sends one GET to traqfreq (which asks the eight gates in turn: give it a few minutes). ``--json`` prints
the whole answer. Exit status 0 = passed, 1 = not passed, 2 = couldn't run.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

NAMES = {"owned": "every cut-over owned", "off": "jimbo-dj off for a week", "switch_off": "nothing missed",
         "gates": "every gate passed"}


def from_url(url: str) -> dict:
    with urllib.request.urlopen(url.rstrip("/") + "/api/retire/gate?fresh=1", timeout=900) as r:
        return json.load(r)


def _detail(c: dict) -> list[str]:
    if c.get("error"):
        return [f"   {c['error']}"]
    i = c["id"]
    if i == "owned":
        return [f"   {r['title']}: {r['state'].replace('_', ' ')}" for r in c["rows"]]
    if i == "off":
        out = [f"   jimbo-dj's database last changed {c['changed_at']} ({c['days']} days ago)"]
        if c.get("open"):
            out.append("   a connection is open on it (-shm): jimbo-dj is running")
        return out
    if i == "switch_off":
        return [f"   {r['name']}: " + (r["error"] or ("clean" if r["clean"] else f"{r['missed']} rows new on jimbo-dj's side"))
                for r in c["rows"]]
    if i == "gates":
        out = []
        for r in c["rows"]:
            how = "recorded by hand" if r["how"] == "by_hand" else "checked now"
            out.append(f"   {r['id']} {r['title']} ({how}): {'passed' if r['passed'] else 'NOT PASSED'}")
            if not r["passed"] and r.get("error"):
                out.append(f"      {r['error']}")
            if r.get("record"):
                out.append(f"      recorded {r['record']['at']}: {r['record']['reason']}")
        return out
    return []


def report(g: dict) -> str:
    head = "P8 gate: retire jimbo-dj"
    if g.get("frozen"):
        head += f" (frozen at retirement, {g['frozen_at']}: {g['retired']['reason']})"
    out = [head]
    for n, c in enumerate(g["checks"], 1):
        out.append(f"{n}. {NAMES.get(c['id'], c['id'])}: {'passed' if c['passed'] else 'NOT PASSED'}")
        out += _detail(c)
    if g.get("leftovers") and not g.get("frozen"):
        out.append("Copied at retirement (no cut-over owns them): "
                   + ", ".join(f"{t} ({n} rows)" for t, n in g["leftovers"].items()))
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
