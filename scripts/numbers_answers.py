"""Writes web/src/pages/numbers.answers.json (PX, TX1): the answers HISTORY's pages and the number pages get on the
fixture (invented rows), keyed by the URL each page asks for, so the crawl (web/src/test/px-crawl.test.tsx) and the
number page's test render every HISTORY route on real answers. Each number page's answer is included for the metric
with no params and for every period and facet link on it (one step down), so every link the crawl follows from a number
page has its answer too. Cache times pinned. Run: uv run python scripts/numbers_answers.py"""
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fastapi.testclient import TestClient  # noqa: E402

from traqfreq import numbers  # noqa: E402
from traqfreq.app import create_app  # noqa: E402
from traqfreq.settings import Settings  # noqa: E402

spec = importlib.util.spec_from_file_location("make_fixture", ROOT / "scripts/make_fixture.py")
mf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mf)

NOW = 1794200400.0

# The URLs HISTORY's pages ask for when opened at the routes in web/src/test/px-routes.json.
PAGES = [
    "/api/modules", "/api/history/overview", "/api/history/heatmap", "/api/history/compare", "/api/history/counted",
    "/api/history/years", "/api/history/period?kind=year", "/api/history/wrapped?period=2026",
    "/api/history/top?period=all&kind=artists&sort=plays&page=1", "/api/imports", "/api/imports/gate",
    "/api/history/listens?status=play", "/api/history/listens?status=any",
]


def api_of(href: str) -> str:
    """A number page's href (/history/n/plays?…) as the URL the page asks for (/api/numbers/history.plays?…)."""
    parts = urlsplit(href)
    module, _, name = parts.path.strip("/").split("/")
    return f"/api/numbers/{module}.{name}" + (f"?{parts.query}" if parts.query else "")


with tempfile.TemporaryDirectory() as d, mock.patch("time.time", lambda: NOW):
    legacy_db = mf.build(Path(d) / "jimbodj.sqlite")
    s = Settings(data_dir=Path(d) / "data", legacy_db=legacy_db, port=4492, host="127.0.0.1", tz="America/Denver")
    c = TestClient(create_app(s))
    out: dict = {}
    for url in PAGES:
        r = c.get(url)
        out[url] = r.json() if r.status_code == 200 else r.status_code
    out["/api/history/heatmap?year=2025"] = c.get("/api/history/heatmap?year=2025").json()
    for mid in numbers.REGISTRY:
        top = c.get(f"/api/numbers/{mid}").json()
        out[f"/api/numbers/{mid}"] = top
        links = [p["href"] for p in top["periods"] or []]
        links += [x["href"] for items in top["facets"].values() for x in items]
        for href in links:
            out[api_of(href)] = c.get(api_of(href)).json()
    out["/api/numbers"] = c.get("/api/numbers").json()
def _pin(x):
    """A cache's build time is pinned; so is how long it took (it differs every run)."""
    if isinstance(x, dict):
        if "built_at" in x and "seconds" in x:
            x["seconds"] = 0.0
        for v in x.values():
            _pin(v)
    elif isinstance(x, list):
        for v in x:
            _pin(v)


_pin(out)
text = json.dumps(out, indent=2, ensure_ascii=False, sort_keys=True)
(ROOT / "web/src/pages/numbers.answers.json").write_text(text + "\n")
print(f"wrote web/src/pages/numbers.answers.json ({len(out)} answers)")
