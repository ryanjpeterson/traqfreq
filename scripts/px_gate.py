"""PX gate: every number and every tag goes somewhere. Writes nothing.

The three checks of docs/specs/px-every-number.md, on a deployed traqfreq (GET only, over Tailscale, no browser):

1. the crawl: this checkout's crawl list (web/src/test/px-gaps.json, written by web/src/test/px-crawl.test.tsx, which
   CI runs on the fixture) is empty, every route the crawl doesn't open says why (px-routes.json), and every page a
   number is shown on (the registry's ``shown_on``) is served;
2. every number adds up: for every metric in ``GET /api/numbers``, with the params the pages link to (the crawl's
   px-params.json, those whose rows are in this library) and the params the number pages themselves link to (their
   periods, facets and elsewhere, one link deep), the number page answers, its rule isn't empty, and its value equals
   its rows' total, or it has no rows and says why;
3. every tag has a page: every tag in the live ladder, every Plex spelling of one, and every style and mood the pages
   link to (capped at 2,000 tags in one run, printed), each tag page answers.

    python scripts/px_gate.py --url http://macmini:4492
    python scripts/px_gate.py --url http://macmini:4492 --json

Exit status 0 = passed, 1 = not passed, 2 = couldn't run.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GAPS = ROOT / "web/src/test/px-gaps.json"
ROUTES = ROOT / "web/src/test/px-routes.json"
PARAMS = ROOT / "web/src/test/px-params.json"
TIMEOUT = 600
SHOWN = 20     # failures printed per check
TAG_CAP = 2000
TAG_HREF = re.compile(r"/tags/(style|mood|spelling)/([^\"?#]+)")


def get(base: str, path: str) -> tuple[int, object]:
    """GET a path: its status and its JSON (None when it isn't JSON). The gate's only call."""
    try:
        with urllib.request.urlopen(base.rstrip("/") + path, timeout=TIMEOUT) as r:
            body = r.read()
            status = r.status
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read()
    try:
        return status, json.loads(body)
    except ValueError:
        return status, None


def _api(href: str) -> str:
    """A number page's href (/history/n/plays?…) as its API URL (/api/numbers/history.plays?…)."""
    parts = urllib.parse.urlsplit(href)
    module, _, name = parts.path.strip("/").split("/")
    return f"/api/numbers/{module}.{name}" + (f"?{parts.query}" if parts.query else "")


def check_crawl(url: str) -> dict:
    """Check 1: the crawl's lists in this checkout, and every page a number is shown on served."""
    fails = []
    gaps = json.loads(GAPS.read_text())["gaps"]
    fails += [f"px-gaps.json: {page}: {len(g)} gap(s), e.g. {g[0]!r}" for page, g in gaps.items()]
    routes = json.loads(ROUTES.read_text())["routes"]
    for r, e in routes.items():
        if not e.get("crawl") and (not e.get("why") or re.match(r"TX\d", e.get("until", ""))):
            fails.append(f"px-routes.json: {r} isn't crawled and says no reason")
    status, listing = get(url, "/api/numbers")
    if status != 200 or not isinstance(listing, dict):
        raise OSError(f"GET /api/numbers answered {status}")
    pages = sorted({p for n in listing["numbers"] for p in n["shown_on"]})
    for p in pages:
        s, _ = get(url, p)
        if s != 200:
            fails.append(f"{p}: answered {s}")
    excused = sorted(r for r, e in routes.items() if not e.get("crawl"))
    return {"name": "crawl", "passed": not fails, "checked": len(pages), "fails": fails,
            "note": f"{len(pages)} pages served; not crawled, each with its reason: {', '.join(excused)}"}


def _ok(j: dict) -> str | None:
    """Why a number page's answer fails check 2, or None."""
    if not j.get("rule"):
        return "no rule"
    if j.get("rows") is None:
        return None if j.get("why") else "no rows and no why"
    return None if j.get("adds_up") else f"value {j.get('value')} isn't its rows' total {j['rows'].get('total')}"


def check_numbers(url: str, seen: list) -> dict:
    """Check 2: every metric with the params the pages and the number pages link to."""
    _, listing = get(url, "/api/numbers")
    metrics = {n["id"]: n for n in listing["numbers"]}
    asks: dict[str, str] = {}  # API path → where it came from
    for mid, n in metrics.items():
        if not any(p.get("required") for p in n["params"]):
            asks.setdefault(f"/api/numbers/{mid}", "registry")
    for mid, qs in json.loads(PARAMS.read_text()).items():
        for q in qs:
            asks.setdefault(f"/api/numbers/{mid}{q}", "pages")
    fails, checked, absent = [], 0, 0
    done: set[str] = set()

    def ask(path: str, src: str, deep: bool) -> None:
        nonlocal checked, absent
        if path in done:
            return
        done.add(path)
        s, j = get(url, path)
        seen.append(j)
        if src == "pages" and (s == 404 or (s == 400 and str((j or {}).get("detail", "")).strip("'\"").startswith("no "))):
            absent += 1  # the fixture's own params (a tag, a playlist, artist 301) not in this library
            return
        if s == 400 and src == "registry":
            return  # a metric that needs one of several params (an album, artist or track; a style or mood)
        checked += 1
        if s != 200 or not isinstance(j, dict):
            fails.append(f"{path}: answered {s}")
            return
        why = _ok(j)
        if why:
            fails.append(f"{path}: {why}")
        if deep:
            links = [p["href"] for p in j.get("periods") or []]
            links += [x["href"] for items in (j.get("facets") or {}).values() for x in items]
            links += [e["href"] for e in j.get("elsewhere") or []]
            for href in links:
                if re.match(r"^/[a-z]+/n/[a-z_]+", href):
                    ask(_api(href), "link", False)

    for path, src in sorted(asks.items()):
        ask(path, src, True)
    return {"name": "numbers", "passed": not fails, "checked": checked, "fails": fails,
            "note": f"{len(metrics)} metrics, {checked} number pages asked ({absent} of the pages' fixture params "
                    "not in this library)"}


def check_tags(url: str, seen: list) -> dict:
    """Check 3: every tag in the ladder, every spelling, every style and mood the pages link to, has a page."""
    s, lad = get(url, "/api/tags/ladder")
    if s != 200 or not isinstance(lad, dict):
        return {"name": "tags", "passed": False, "checked": 0, "fails": [f"/api/tags/ladder: answered {s}"], "note": ""}
    paths = [f"/api/tags/tag/{urllib.parse.quote(k, safe='')}" for k in sorted(set(lad["nodes"]) | set(lad["alone"]))]
    raws = sorted({v for n in lad["nodes"].values() for v in n.get("variants") or []})
    paths += [f"/api/tags/spelling/{urllib.parse.quote(r, safe='')}" for r in raws]
    for j in seen:
        for kind, name in TAG_HREF.findall(json.dumps(j)):
            paths.append(f"/api/tags/{kind}/{name}")
    paths = list(dict.fromkeys(paths))
    capped = len(paths) > TAG_CAP
    fails = []
    for p in paths[:TAG_CAP]:
        st, _ = get(url, p)
        if st != 200:
            fails.append(f"{p}: answered {st}")
    note = f"{min(len(paths), TAG_CAP)} tag pages asked" + (f" (capped at {TAG_CAP} of {len(paths)})" if capped else "")
    return {"name": "tags", "passed": not fails, "checked": min(len(paths), TAG_CAP), "fails": fails, "note": note}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--url", required=True, help="a deployed traqfreq, e.g. http://macmini:4492")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    a = ap.parse_args(argv)
    try:
        seen: list = []
        checks = [check_crawl(a.url), check_numbers(a.url, seen)]
        checks.append(check_tags(a.url, seen))
    except (OSError, ValueError, KeyError) as e:
        print(f"PX gate: couldn't run: {e}", file=sys.stderr)
        return 2
    passed = all(c["passed"] for c in checks)
    if a.json:
        print(json.dumps({"passed": passed, "checks": checks}, indent=2))
        return 0 if passed else 1
    for i, c in enumerate(checks, 1):
        print(f"{i}. {c['name']}: {'passed' if c['passed'] else 'NOT PASSED'} · {c['note']}")
        for f in c["fails"][:SHOWN]:
            print(f"   - {f}")
        if len(c["fails"]) > SHOWN:
            print(f"   … and {len(c['fails']) - SHOWN} more")
    print("PASSED" if passed else "NOT PASSED")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
