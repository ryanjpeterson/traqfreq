"""jimbo-dj's make.py, the part that says which saved playlists have a tree: the spec types, ``kind_of``,
``silo``, ``clean`` and ``spec_of``, copied unchanged at 1d8a7cb. Building (candidates, build) is not copied: P5
builds trees through vendor/rules.py and shows the other kinds as jimbo-dj stored them.

T39 (cut-over 4's jobs) copies building unchanged too (``_plays`` … ``summary``, below): the schedule's On this day
(``build`` for an ``on`` spec) and Keep fresh (vendor/refresh.py). What they reach for that traqfreq doesn't have yet
(``stats.this_day`` beyond its library counts: vendor/stats.py; ``similar.more_like``, ``browse.matching``, ``journey``,
``releases``) refuses when called, so a Radio, a journey phase, New releases or the whole library isn't remade yet."""
from __future__ import annotations

import datetime as dt
import re
import sqlite3
from collections import Counter
from urllib.parse import parse_qsl

from . import history, songs

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/make.py (HISTORY … MONTHS, Unmakeable, kind_of, silo, clean, spec_of, details; T39: _plays, _rank, _period_range, _phase, _phase_keys, _entity_key, candidates, rules_tree, radio_tracks, tracks, build, _period_label, summary)"

# --- src/jimbodj/make.py ---------------------------------------------------------------------------------
HISTORY = ("alltime", "period", "on", "week", "phase", "listening")
LIBRARY = ("rules", "filter", "releases")
RADIO = ("radio",)
TYPES = HISTORY + LIBRARY + RADIO
DEFAULT_N, MAX_N = 50, 200
_PERIOD = re.compile(r"^(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?$")
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")


class Unmakeable(ValueError):
    """The spec is fine but nothing in the library fits it (now)."""


def kind_of(spec: dict) -> str:
    t = spec["type"]
    return "history" if t in HISTORY else "explore" if t in LIBRARY else "like"


def silo(spec: dict) -> str:
    t = spec["type"]
    return "history" if t in HISTORY else "library" if t in LIBRARY else "radio"


def clean(spec: dict | None) -> dict:
    """The spec, checked and normalised. ValueError says what's wrong."""
    if not isinstance(spec, dict) or spec.get("type") not in TYPES:
        raise ValueError(f"a source is one of: {', '.join(TYPES)}")
    t = spec["type"]
    if t == "period":
        p = str(spec.get("period") or "").strip()
        m = _PERIOD.match(p)
        if not m or (m[2] and not 1 <= int(m[2]) <= 12):
            raise ValueError("a period is a year (2018), a month (2018-06) or a day (2018-06-21)")
        parts = [m[1]] + [f"{int(x):02d}" for x in m.groups()[1:] if x]
        return {"type": t, "period": "-".join(parts)}
    if t == "on":
        month, day = int(spec.get("month") or 0), int(spec.get("day") or 0)
        if not (1 <= month <= 12 and 1 <= day <= 31):
            raise ValueError("this day is a month (1–12) and a day")
        return {"type": t, "month": month, "day": day}
    if t in ("week", "alltime"):
        return {"type": t}
    if t == "phase":
        if not spec.get("id"):
            raise ValueError("a phase needs its id")
        return {"type": t, "id": str(spec["id"])}
    if t == "listening":
        if spec.get("entity") not in ("artist", "album") or not spec.get("ref"):
            raise ValueError("listening is an artist or an album, by its slug")
        return {"type": t, "entity": spec["entity"], "ref": str(spec["ref"])}
    if t == "filter":  # older saves and pages: one branch
        from . import rules
        f = {str(k): str(v) for k, v in (spec.get("filters") or {}).items() if v not in (None, "")}
        if not f:  # the whole library, most played
            return {"type": t, "filters": {}}
        return {"type": "rules", "rules": rules.from_filters(f, int(spec.get("n") or rules.DEFAULT_N))}
    if t == "rules":
        from . import rules
        return {"type": t, "rules": rules.clean(spec.get("rules"))}
    if t == "releases":
        return {"type": t}
    seed = spec.get("seed") or {}
    if seed.get("type") not in ("track", "album", "artist", "filter", "prompt"):
        raise ValueError("a radio needs its seed")
    return {"type": t, "seed": seed}


def spec_of(row: dict) -> dict | None:
    """The spec that makes a saved playlist, from what it was saved with: `source.make`, or what older
    saves kept (a Radio seed, Explore's filters, Wrapped's period, This day's date). None: not a page's."""
    src = row.get("source") or {}
    try:
        if src.get("make"):
            return clean(src["make"])
        if row["kind"] == "like" and src.get("seed"):
            return clean({"type": "radio", "seed": src["seed"]})
        if row["kind"] == "explore" and src.get("filters"):
            return clean({"type": "filter", "filters": src["filters"]})
        if row["kind"] == "blend" and src.get("parts"):  # a genre blend: one branch per style
            from . import rules
            return {"type": "rules", "rules": rules.from_blend(src["parts"], int(src.get("n") or row.get("tracks") or 60),
                                                                int(src.get("per_artist") or 3), int(src.get("shuffle") or 0))}
        if row["kind"] == "explore" and src.get("wrapped"):
            return clean({"type": "period", "period": src["wrapped"]})
    except ValueError:
        return None
    return None


# --- src/jimbodj/make.py: details (rules.build calls it) -------------------------------------------------
def details(con, index, keys: list[int], exclude=None) -> dict[int, dict]:
    """The keys as track dicts for flow.order (full detail for analysed ones), without what's never in mixes."""
    from .similar import _public
    basics = {r["rating_key"]: dict(r) for r in con.execute(
        "SELECT rating_key, title, artist, artist_key, album, album_key, year, duration_ms, track_artist FROM tracks "
        "WHERE removed_at IS NULL AND rating_key IN (SELECT value FROM json_each(?))", (str(list(keys)),))} if keys else {}
    out = {}
    for k in keys:
        m = index.meta.get(k)
        if m is None and k not in basics:
            continue
        if m is not None and exclude and exclude(m):
            continue
        out[k] = _public(m) if m is not None else {**basics[k], "bpm": None, "camelot": None, "moods": [], "genres": []}
    return out


# --- src/jimbodj/make.py (T39: building, for On this day and Keep fresh) ---------------------------------------
def _plays(con: sqlite3.Connection, a: float | None = None, b: float | None = None):
    """(rating key, match key, album as written, plays) for library tracks played in [a, b)."""
    where, args = ["l.counted=1", "COALESCE(l.rating_key, m.rating_key) IS NOT NULL"], []
    if a is not None:
        where.append("l.started_at >= ? AND l.started_at < ?")
        args += [int(a), int(b)]
    return con.execute(
        "SELECT COALESCE(l.rating_key, m.rating_key) rk, l.match_key mk, l.album album, COUNT(*) n FROM listens l "
        "LEFT JOIN listen_matches m ON m.match_key = l.match_key "
        f"WHERE {' AND '.join(where)} GROUP BY rk, mk, album", args).fetchall()


def _rank(rows, keep=None) -> list[int]:
    plays: Counter = Counter()
    for r in rows:
        if keep is None or keep(r):
            plays[r["rk"]] += r["n"]
    return [k for k, _ in plays.most_common()]


def _period_range(con, period: str) -> tuple[float, float]:
    m = _PERIOD.match(period)
    return history._range(con, int(m[1]), int(m[2]) if m[2] else None, int(m[3]) if m[3] else None)


def _phase(con, pid: str) -> dict:
    from . import journey
    journey.ensure_schema(con)
    r = con.execute("SELECT * FROM journey_events WHERE id=?", (pid,)).fetchone()
    if not r:
        raise Unmakeable("that phase isn't in your journey any more")
    return dict(r)


def _phase_keys(con, e: dict) -> list[int]:
    from . import genres
    tz = history.listen_tz(con)
    a = dt.datetime.combine(dt.date.fromisoformat(e["start"]), dt.time(), tzinfo=tz).timestamp()
    b = dt.datetime.combine(dt.date.fromisoformat(e["end"]) + dt.timedelta(days=1), dt.time(), tzinfo=tz).timestamp()
    rows = _plays(con, a, b)
    kind, key = e["kind"], e["key"]
    if kind == "artist":
        return _rank(rows, lambda r: r["mk"].partition("|")[0] == key)
    if kind == "track":
        return _rank(rows, lambda r: r["mk"] == key)
    if kind == "album":
        if key.isdigit():
            albums = {r[0] for r in con.execute("SELECT rating_key FROM tracks WHERE album_key=?", (int(key),))}
            return _rank(rows, lambda r: r["rk"] in albums)
        return _rank(rows, lambda r: f"{r['mk'].partition('|')[0]}|{history.norm_title(r['album'])}" == key)
    st = genres.get(con)
    if kind == "style":
        return _rank(rows, lambda r: (st.scores.get(r["rk"]) or {}).get(key, 0) >= genres.MATCH)
    fam = {}

    def families(rk):
        if rk not in fam:
            fam[rk] = {genres.family(s, st.parent.get(s)) for s, v in (st.scores.get(rk) or {}).items() if v >= genres.MATCH}
        return fam[rk]
    return _rank(rows, lambda r: key in families(r["rk"]))


def _entity_key(con, entity: str, ref: str) -> int:
    idx = songs.index(con)
    key = (idx.artist if entity == "artist" else idx.album)(ref) or (int(ref) if ref.isdigit() else None)
    if not key:
        raise Unmakeable(f"no such {entity} in the library")
    return key


def candidates(con: sqlite3.Connection, index, spec: dict, limit: int = 400) -> list[int]:
    """Library tracks for a spec, best first (most played, or the browser's order), up to `limit`."""
    from . import browse
    t = spec["type"]
    if t == "alltime":
        return _rank(_plays(con))[:limit]
    if t == "period":
        a, b = _period_range(con, spec["period"])
        return _rank(_plays(con, a, b))[:limit]
    if t == "on":
        from . import stats
        lib = stats.this_day(con, spec["month"], spec["day"]).get("_lib", {})
        return [k for k, _ in sorted(lib.items(), key=lambda kv: (-kv[1][0], -kv[1][1]))][:limit]
    if t == "week":
        today = dt.datetime.now(history.listen_tz(con)).date()
        tz = history.listen_tz(con)
        a = dt.datetime.combine(today - dt.timedelta(days=6), dt.time(), tzinfo=tz).timestamp()
        b = dt.datetime.combine(today + dt.timedelta(days=1), dt.time(), tzinfo=tz).timestamp()
        return _rank(_plays(con, a, b))[:limit]
    if t == "phase":
        return _phase_keys(con, _phase(con, spec["id"]))[:limit]
    if t == "listening":
        col = f"{spec['entity']}_key"
        key = _entity_key(con, spec["entity"], spec["ref"])
        mine = {r[0] for r in con.execute(f"SELECT rating_key FROM tracks WHERE {col}=? AND removed_at IS NULL", (key,))}
        return _rank(_plays(con), lambda r: r["rk"] in mine)[:limit]
    if t == "filter":
        return browse.matching(con, spec["filters"], limit=limit, index=index)
    if t == "rules":
        from . import rules
        sets = rules.branch_sets(con, spec["rules"], index)
        return rules.rank(con, set().union(*sets), limit)
    if t == "releases":
        from . import releases
        new = releases.new_releases(con)
        owned = [r["album_key"] for r in new["owned"] if not r["upcoming"]]
        artists = {history.norm_artist(r["artist"]) for r in new["out_now"] + new["owned"] if not r["upcoming"]}
        rows = con.execute("SELECT rating_key, album_key, artist, view_count FROM tracks WHERE removed_at IS NULL").fetchall()
        first = [r["rating_key"] for k in owned for r in rows if r["album_key"] == k]
        rest = sorted((r for r in rows if history.norm_artist(r["artist"]) in artists and r["rating_key"] not in set(first)),
                      key=lambda r: -(r["view_count"] or 0))
        return (first + [r["rating_key"] for r in rest])[:limit]
    raise ValueError("a radio is made by similar.more_like (radio_tracks)")


def rules_tree(spec: dict, n: int) -> dict:
    """A rules spec's tree at the length asked for (the shares rescaled to it)."""
    from . import rules
    return rules.clean(spec["rules"], n)


def radio_tracks(con, index, seed: dict, n: int, exclude=None) -> list[dict]:
    """A radio's candidates, as Radio itself makes them (the seed as Radio saves it)."""
    from . import browse, prompt, similar
    seed = dict(seed)
    if seed["type"] == "filter":
        query = str(seed.get("query") or "")
        if any(k == "b" for k, _ in parse_qsl(query)):  # the branch builder's tree: every branch's tracks
            from . import rules
            tree = rules.from_query(query)
            keys = rules.rank(con, set().union(*rules.branch_sets(con, tree, index)), 400)
        else:
            keys = browse.matching(con, dict(parse_qsl(query)), index=index)
        seed = {"type": "filter", "key": 0, "keys": keys, "label": seed.get("label")}
    elif seed["type"] == "prompt":
        text = prompt.clean(str(seed.get("text") or seed.get("label")))
        seed = {"type": "prompt", "key": 0, "text": text, "vector": prompt.vector(text)}
    else:
        if not seed.get("key"):
            raise Unmakeable("the radio's seed has no key")
        seed = {"type": seed["type"], "key": int(seed["key"])}
    return similar.more_like(con, index, seed, n=n, exclude=exclude)["tracks"]


def tracks(con, index, keys: list[int], exclude=None) -> list[dict]:
    """The keys as track dicts (details), one copy per song, best first. A track's `score` is how high it ranked."""
    from .similar import _norm_title
    got = details(con, index, keys, exclude)
    out, seen = [], set()
    for i, k in enumerate(keys):
        if k not in got:
            continue
        t = got[k]
        song = ((t.get("artist") or "").lower(), _norm_title(t.get("title") or ""))
        if song in seen:
            continue
        seen.add(song)
        t["score"] = 1.0 - i / max(len(keys), 1)
        out.append(t)
    return out


def build(con, index, spec: dict, n: int = DEFAULT_N, exclude=None) -> list[int]:
    """The playlist a spec makes now: its best n tracks, ordered for flow. Unmakeable if there are none."""
    from . import flow
    n = max(5, min(int(n or DEFAULT_N), MAX_N))
    if spec["type"] == "radio":
        picked = radio_tracks(con, index, spec["seed"], n, exclude)
    elif spec["type"] == "rules":
        from . import rules
        picked = rules.build(con, index, rules_tree(spec, n), exclude)["tracks"]
        if not picked:
            raise Unmakeable("nothing in your library fits these branches (yet)")
        return [t["rating_key"] for t in picked]
    else:
        picked = tracks(con, index, candidates(con, index, spec, limit=max(4 * n, 400)), exclude)[:n]
    if not picked:
        raise Unmakeable("nothing in your library fits this page (yet)")
    return [t["rating_key"] for t in flow.order(picked)]


def _period_label(period: str) -> str:
    y, *rest = period.split("-")
    if not rest:
        return y
    d = dt.date(int(y), int(rest[0]), int(rest[1]) if len(rest) > 1 else 1)
    return f"{d.day} {d.strftime('%B %Y')}" if len(rest) > 1 else d.strftime("%B %Y")


def summary(con, spec: dict, count: int) -> str:
    t = spec["type"]
    what = {
        "period": lambda: f"your most played songs of {_period_label(spec['period'])}",
        "on": lambda: f"the songs you've played on {spec['day']} {MONTHS[spec['month'] - 1].capitalize()} over the years, the ones from the most years first",
        "week": lambda: "your most played songs of the last seven days",
        "alltime": lambda: "your most played songs ever",
        "phase": lambda: f"the songs behind “{_phase(con, spec['id'])['title']}”",
        "listening": lambda: "the songs you've played most from it",
        "rules": lambda: "",
        "filter": lambda: "the most played tracks in your library",
        "releases": lambda: "the new albums you already own, then the rest of the artists with something new out",
        "radio": lambda: "the tracks that sound closest to its seed",
    }[t]()
    if t == "rules":
        from . import rules
        return rules.summary(spec["rules"], count)
    return f"{count} tracks: {what}. Ordered so key and tempo flow. Made by jimbo-dj."
