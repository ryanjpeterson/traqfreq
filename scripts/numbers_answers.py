"""Writes web/src/pages/numbers.answers.json (PX, TX1; LIBRARY's pages from TX2): the answers HISTORY's and LIBRARY's
pages and the number pages get on the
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
from urllib.parse import urlencode, urlsplit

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
# The fixture's night-lines tree in jimbo-dj's URL form (as playlists.answers.json has it).
TREE = ("b=decade%3A2010s%2C%21mood%3Asad%7E8%7ERingbahn%252C+not+sad&b=%28artist%3AAda+Vey%7Clistened%3A2025%29%7E6"
        "&b=mood%3Ahappy%2C%28bpm%3A100-110%7Ckey%3A8A%29%7E6&n=20")

# The URLs HISTORY's pages ask for when opened at the routes in web/src/test/px-routes.json.
PAGES = [
    "/api/modules", "/api/history/overview", "/api/history/heatmap", "/api/history/compare", "/api/history/counted",
    "/api/history/years", "/api/history/period?kind=year", "/api/history/wrapped?period=2026",
    "/api/history/top?period=all&kind=artists&sort=plays&page=1", "/api/imports", "/api/imports/gate",
    "/api/history/listens?status=play", "/api/history/listens?status=any",
    # TX2: LIBRARY's and PLAYLISTS' pages (the fixture's night-lines playlist and its tree in the Junction)
    "/api/library/stats", "/api/library/compare", "/api/library/tracks?codec=flac", "/api/library/tracks",
    "/api/library/albums?sort=plays", "/api/library/artists?sort=plays", "/api/library/plays?album=201",
    "/api/library/album/201", "/api/library/artist/301", "/api/library/track/101", "/api/library/track/101/servers",
    "/api/playlists", "/api/playlists/compare", "/api/playlists/gate", "/api/playlists/night-lines?limit=50",
    "/api/playlists/night-lines/rows?line=a&limit=200", "/api/playlists/night-lines/copies?server=plex&limit=200",
    "/api/playlists/night-lines/log", "/api/playlists/jobs", "/api/playlists/log", "/api/playlists/pushes/due",
    f"/api/junction?{TREE}", f"/api/junction/reach?{TREE}", f"/api/junction/rows?{TREE}&line=b&limit=200&which=available",
]

# TX3: TAGS' and SETUP's pages (the fixture's ladder, inbox, servers with its snapshots, log, gates).
PAGES += [
    "/api/tags/ladder", "/api/tags/gate", "/api/tags/compare", "/api/tags/tracks/check", "/api/tags/proposals",
    "/api/tags/albums?tag=metal&set=carries&offset=0", "/api/tags/artists?tag=black+metal&offset=0",
    "/api/tags/tracks?tag=metal&sort=plays&offset=0", "/api/tags/proposals/albums?group=all&offset=0",
    "/api/legacy/summary", "/api/legacy/activity", "/api/servers/identity", "/api/servers/matches",
    "/api/servers/compare", "/api/servers/copies?sort=file&offset=0", "/api/servers/matches?server=jellyfin&offset=0",
    "/api/runs?limit=50&offset=0", "/api/cutovers", "/api/analysis/status", "/api/analysis/control",
    "/api/analysis/gate", "/api/analysis/log", "/api/jobs", "/api/jobs/gate", "/api/backups", "/api/backups/gate",
    "/api/tags/files", "/api/imports", "/api/servers", "/api/tags/fix/batches",
    "/api/servers/copies?sort=artist&limit=5&offset=0",
]

# TX4: every kind of tag a page: the genre map, an album's and a track's tags, genre pages (with their related
# parts), a style's, a mood's and a junk spelling's pages.
PAGES += [
    "/api/tags/map", "/api/tags/album/201", "/api/tags/track/101", "/api/tags/tag/black%20metal", "/api/tags/tag/metal",
    "/api/tags/tag/2010s", "/api/tags/style/Dark%20Ambient", "/api/tags/style/Black%20Metal", "/api/tags/mood/happy",
    "/api/tags/spelling/2010s", "/api/tags/spelled?raw=2010s&of=albums",
]

# TX3: each TAGS and SETUP number with the params its pages use first; facets and elsewhere one link deep.
TAGS_NUMBERS = [
    ("tags.albums", {"tag": "metal"}), ("tags.albums", {"tag": "metal", "set": "under"}),
    ("tags.artists", {"tag": "black metal"}), ("tags.tracks", {"tag": "metal"}), ("tags.plays", {"tag": "metal"}),
    ("tags.tags", {}), ("tags.tags", {"show": "roots"}), ("tags.proposals", {}),
    # TX4
    ("tags.sound_tracks", {"style": "Dark Ambient"}), ("tags.sound_plays", {"mood": "happy"}),
    ("tags.spelling", {"raw": "2010s"}),
]
SETUP_NUMBERS = [
    ("setup.copies", {}), ("setup.files", {"has_file": "true"}), ("setup.songs", {}), ("setup.match_keys", {}),
    ("setup.matches", {"server": "jellyfin", "side": "both"}), ("setup.runs", {}),
    ("setup.table_rows", {"table": "tracks"}), ("setup.compared", {"gate": "history"}),
    ("setup.compared", {"gate": "library"}),
]

# TX2: each LIBRARY number with the params its pages use first; its periods, facets and elsewhere one link deep.
LIBRARY_NUMBERS = [
    ("library.tracks", {}), ("library.plays", {}), ("library.plex_plays", {}), ("library.hours", {}),
    ("library.size_gb", {}), ("library.source_plays", {"source": "lastfm"}), ("library.albums", {}),
    ("library.artists", {}), ("library.listens", {"album": 201}), ("library.listens", {"artist": 301}),
    ("library.listens", {"track": 101}), ("library.tracks", {"artist": 301}), ("library.plays", {"track": 101}),
    ("library.playlist_tracks", {"ref": "night-lines", "line": "a"}),
    ("library.playlist_tracks", {"ref": "night-lines", "which": "picked"}),
    ("library.playlist_copies", {"ref": "night-lines", "server": "plex", "missing": "false"}),
]


def api_of(href: str) -> str:
    """A number page's href (/history/n/plays?…) as the URL the page asks for (/api/numbers/history.plays?…)."""
    parts = urlsplit(href)
    module, _, name = parts.path.strip("/").split("/")
    return f"/api/numbers/{module}.{name}" + (f"?{parts.query}" if parts.query else "")


with tempfile.TemporaryDirectory() as d, mock.patch("time.time", lambda: NOW):
    legacy_db = mf.build(Path(d) / "jimbodj.sqlite")
    mf.load_snapshots(Path(d) / "data")  # TX3: SERVERS' matches on the fixture's invented snapshots
    s = Settings(data_dir=Path(d) / "data", legacy_db=legacy_db, port=4492, host="127.0.0.1", tz="America/Denver")
    c = TestClient(create_app(s))
    out: dict = {}
    for url in PAGES:
        r = c.get(url)
        out[url] = r.json() if r.status_code == 200 else r.status_code
    out["/api/history/heatmap?year=2025"] = c.get("/api/history/heatmap?year=2025").json()
    firsts = [(mid, {}) for mid in numbers.REGISTRY if mid.startswith("history.")] + LIBRARY_NUMBERS + TAGS_NUMBERS + SETUP_NUMBERS
    for mid, params in firsts:
        url = f"/api/numbers/{mid}" + (f"?{urlencode(params)}" if params else "")
        top = c.get(url).json()
        out[url] = top
        links = [p["href"] for p in top["periods"] or []]
        links += [x["href"] for items in top["facets"].values() for x in items]
        if not mid.startswith("history."):
            links += [e["href"] for e in top["elsewhere"]]
        for href in links:
            r = c.get(api_of(href))
            out[api_of(href)] = r.json() if r.status_code == 200 else r.status_code
    out["/api/numbers"] = c.get("/api/numbers").json()

    # T46: DISCOVER on the fixture with its caches (build(discover=True): releases, the journey, three more plays), on
    # its own copy so every answer above stays as it was; DISCOVER switched on. Its pages, their stories and rows, and
    # every number they link to (each with its facets one link deep).
    ddb = mf.add_day_album(mf.build(Path(d) / "jimbodj-discover.sqlite", discover=True))  # T48: an album of the day
    ds = Settings(data_dir=Path(d) / "data-discover", legacy_db=ddb, port=4492, host="127.0.0.1", tz="America/Denver",
                  modules=frozenset({"L", "H", "T", "D", "S"}))
    dc = TestClient(create_app(ds))

    def q(params: dict) -> str:
        return urlencode({k: ("true" if v is True else "false" if v is False else v) for k, v in params.items()})

    # T47: the release_tracks job's rows for the fixture's releases, and a wishlist made the way the page makes it (each
    # change with its reason: three adds, a remove and its undo), before any DISCOVER answer is read.
    mf.load_release_tracks(ds.data_dir)
    for item in ({"kind": "album", "artist": "Marram Grass", "title": "Shore Lines", "origin": "unowned"},
                 {"kind": "track", "artist": "The Paper Lanterns", "title": "Paper Boats", "album": "Low Tide Radio",
                  "origin": "gaps"},
                 {"kind": "album", "artist": "The Paper Lanterns", "title": "Night Ferry", "origin": "releases",
                  "mbid": "00000000-0000-4000-9000-000000000402"}):
        assert dc.post("/api/discover/wishlist", json={**item, "reason": "Fixture: wanted"}).status_code == 200
    assert dc.post("/api/discover/wishlist/remove", json={"key": "album:paperlanterns|nightferry",
                                                          "reason": "Fixture: changed my mind"}).status_code == 200
    assert dc.post("/api/discover/wishlist/undo/4", json={"reason": "Fixture: wanted after all"}).status_code == 200

    home = dc.get("/api/discover").json()
    out["/api/discover"] = home
    nums: list[tuple[str, dict]] = [("discover.releases", {}), ("discover.followed", {}), ("discover.events", {})]
    nums += [("discover.releases", {"list": k}) for k in ("out_now", "coming_up", "owned")]
    nums += [("discover.followed", {k: True}) for k in ("matched", "checked", "due")]
    nums += [("discover.events", p) for p in ({"event": "phase"}, {"scale": "era"}, {"event": "first"}, {"ongoing": True})]
    stories = [{"artist_key": 302}, {"artist_key": 301}, {"artist": "nobodyknown"}, {"album_key": 202}, {"track": 104},
               {"style": "Dark Ambient"}]
    for k in ("out_now", "coming_up", "owned"):
        for r in home["releases"][k]:
            nums.append(("discover.plays", {"artist": r["artist_norm"]}))
    for e in home["journey"]["events"]:
        if e["event"] == "phase":
            nums.append(("discover.events", {"event": "phase", "kind": e["kind"], "key": e["key"]}))
        if e["story"] is None:
            nums.append(("discover.events", {"kind": e["kind"], "key": e["key"]}))
        elif e["story"] not in stories:
            stories.append(e["story"])
    for st in stories:
        url = f"/api/discover/story?{q(st)}"
        page = dc.get(url).json()
        out[url] = page
        nums.append(("discover.plays", st))
        nums += [("discover.plays", m["plays"]) for m in page["moments"]]
        for e in page["phases"]:
            if e["event"] == "phase":
                nums.append(("discover.events", {"event": "phase", "kind": e["kind"], "key": e["key"]}))
    # T47: played not owned, missing tracks and the wishlist: their pages, every number they link to, their rows.
    for url in ("/api/discover/unowned", "/api/discover/tracks", "/api/discover/wishlist"):
        out[url] = dc.get(url).json()
    nums += [("discover.unowned", {"kind": k}) for k in ("artist", "album", "track")] + [("discover.unowned_plays", {})]
    for part in ("artists", "albums", "tracks"):
        nums += [("discover.unowned_plays", x["params"]) for x in out["/api/discover/unowned"][part]]
    nums += [("discover.albums", {})] + [("discover.albums", {"state": st}) for st in
                                          ("gaps", "complete", "no_match", "not_found", "not_checked")]
    nums += [("discover.gaps", {})] + [("discover.gaps", {"album_key": a["album_key"]})
                                       for a in out["/api/discover/tracks"]["albums"] if a["state"] == "gaps"]
    nums += [("discover.wishlist", {})] + [("discover.wishlist", {"kind": k}) for k in ("artist", "album", "track")]
    nums += [("discover.wishlist", {"origin": o}) for o in ("unowned", "gaps", "releases")]
    nums += [("discover.wishlist_changes", {})]
    # T48: neighbours (DISCOVER's own seed, the stories' artists and styles, and each neighbour's), the album of the day,
    # the dig, DISCOVER's gate, and every number they link to.
    out["/api/discover/day"] = home["day"]
    out["/api/discover/gate"] = dc.get("/api/discover/gate").json()
    nums += [("discover.day", {}), ("discover.day_plays", {}), ("discover.dig", {})]
    seeds = [{"artist_key": home["neighbours"]["seed"]["value"]}] if home["neighbours"] else []
    seeds += [{"artist_key": 301}, {"artist_key": 302}, {"style": "Dark Ambient"}, {"style": "Black Metal"}]
    for sd in seeds:
        page = dc.get(f"/api/discover/neighbours?{q(sd)}").json()
        out[f"/api/discover/neighbours?{q(sd)}"] = page
        nums += [("discover.neighbours", {**sd, "by": b}) for b in ("sound", "styles", "relations")]
        nums += [("discover.neighbours", sd), ("discover.close", sd)]
        nums += [("discover.close", {**sd, "near_artist": a["artist_key"]}) for a in page["sound"]["artists"]]
        nums += [("discover.close", {**sd, "near_style": x["style"]}) for x in page["sound"]["styles"]]
        nums += [("discover.plays", a["story"]) for a in page["relations"]["artists"] if a["story"] and a["plays"]]
    for name, params in (("neighbours", {"artist_key": 302}), ("close", {"artist_key": 301}), ("day", {}),
                         ("day_plays", {}), ("dig", {})):
        url = f"/api/discover/rows/{name}?{q({**params, 'limit': 100})}"
        out[url] = dc.get(url).json()
    for name, params in (("releases", {}), ("followed", {}), ("events", {}), ("plays", {"artist": "paperlanterns"}),
                         ("unowned", {"kind": "artist"}), ("unowned", {"kind": "album"}), ("unowned_plays", {}),
                         ("albums", {}), ("gaps", {}), ("wishlist", {}), ("wishlist_changes", {})):
        url = f"/api/discover/rows/{name}?{q({**params, 'limit': 100})}"
        out[url] = dc.get(url).json()
    seen = set()
    for mid, params in nums:
        url = f"/api/numbers/{mid}" + (f"?{q(params)}" if params else "")
        if url in seen:
            continue
        seen.add(url)
        top = dc.get(url).json()
        out[url] = top
        for href in [x["href"] for items in top["facets"].values() for x in items] + [e["href"] for e in top["elsewhere"]]:
            r = dc.get(api_of(href))
            out[api_of(href)] = r.json() if r.status_code == 200 else r.status_code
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
