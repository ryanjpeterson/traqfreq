"""jimbo-dj's journey (P7 DISCOVER, T45; docs/specs/p7-new-modules.md, "Built in T45"): the whole of
src/jimbodj/journey.py, copied unchanged at 1d8a7cb (its docstring as a comment below). Never edit the copy; copy it
again when jimbo-dj changes.

``update`` is the ``journey`` job: it reads the play log and the styles (vendor/genres.py) and writes only
journey_events and meta ``journey_state``, on the connection traqfreq.discover hands it (library.sqlite, only once the
``discover`` cut-over is owned). ``listen_tz`` is vendor/history.py's (the zone traqfreq.discover sets with
``in_zone``). ``load`` and ``for_item`` are what DISCOVER's page reads (T46).
"""
from __future__ import annotations

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/journey.py (the whole file)"

# --- src/jimbodj/journey.py ------------------------------------------------------------------
# """Your journey: how your taste has moved over the years, as **phases** — stretches when one artist, album,
# song, genre family or style took over a much bigger share of your listening than usual; a season or more
# (ERA_WEEKS) makes it an **era** — and **firsts**, when a genre or a big artist first showed up. Written up
# grandly on purpose ("We are living in the King Crimson Era, Part V"), with the real numbers.
#
# A phase that only echoes another is folded in: a genre phase that's mostly one artist's phase is left out,
# and an album or song that's most of an artist phase becomes a line in it ("Mostly Open, on repeat").
#
# Every counted play (all sources) is put in a week, in your listening time zone, and counted for its
# artist, its album and its styles and families (genres.Styles for tracks in the library; for plays not in
# the library, the styles most of that artist's library tracks have). A week is part of a phase when the
# four weeks around it give the thing at least MIN_SHARE of your plays and LIFT times its share over your
# whole history, with enough plays behind it (KINDS). Active weeks join into runs, a gap of up to
# GAP_WEEKS weeks doesn't break one, and runs that are too short or too small are dropped. Each phase is
# numbered for its thing ("your fifth big King Crimson phase") and gets a line about when it ran ("It
# took over all of October 2026").
#
# Stored in journey_events (so a phase keeps the time it was first seen, and the page can say what's new)
# and rebuilt by `update` when the history or the styles have changed: after each import (app._warm) and
# nightly (the `journey` job). A full rebuild takes a few seconds; nothing else waits for it.
# """
import calendar
import datetime as dt
import json
import logging
import time
from collections import Counter, defaultdict

import numpy as np

from . import genres, history
from .history import listen_tz, norm_artist, norm_title
from .releases import NOT_ARTISTS

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS journey_events (
    id          TEXT PRIMARY KEY,   -- event|kind|key|start
    event       TEXT NOT NULL,      -- phase | first
    kind        TEXT NOT NULL,      -- artist | album | track | family | style
    scale       TEXT,               -- phase | era (a phase of ERA_WEEKS or more)
    key         TEXT NOT NULL,
    name        TEXT NOT NULL,
    sub         TEXT,               -- an album's or song's artist, a style's family
    ordinal     INTEGER,            -- the nth phase of this thing
    start       TEXT NOT NULL,      -- YYYY-MM-DD, the first day
    end         TEXT NOT NULL,      -- YYYY-MM-DD, the last day
    plays       INTEGER NOT NULL,
    share       REAL,               -- of all your plays in the phase
    ongoing     INTEGER NOT NULL DEFAULT 0,
    title       TEXT NOT NULL,
    blurb       TEXT NOT NULL,
    link        TEXT,               -- JSON: what the page links to
    first_seen  INTEGER NOT NULL,
    updated_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS journey_start ON journey_events(start);
"""

WINDOW = 4        # weeks, centred on the week judged
GAP_WEEKS = 2     # a quiet stretch this long doesn't end a phase
MIN_WEEKS = 2     # a phase lasts at least this long
STYLE_SHARE = 0.3  # a style counts for an artist's plays outside the library when this share of their tracks has it
# kind → (MIN_SHARE of the window's plays, LIFT over its usual share, plays in the window, plays in the phase,
#         plays overall before it's considered at all)
KINDS = {
    "artist": (0.08, 2.0, 25, 30, 30),
    "album": (0.06, 2.0, 20, 25, 25),
    "track": (0.04, 2.0, 15, 20, 20),
    "family": (0.15, 1.6, 40, 60, 50),
    "style": (0.06, 2.0, 25, 40, 40),
}
# firsts: kind → plays overall to get a "you got into…" line, and plays it takes to count as in
FIRSTS = {"family": (100, 10), "style": (100, 10), "artist": (300, 10)}
# An album binge or a song on repeat is that one standing out: this share of its artist's plays in the stretch.
OF_ARTIST = {"album": 0.4, "track": 0.3}
ERA_WEEKS = 13  # a phase this long (a season or more) is an era
SETTLING_WEEKS = 8  # no firsts this close to the start of the history: everything "starts" there

CARDINALS = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
ORDINALS = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"]


def ensure_schema(con) -> None:
    cols = {r[1] for r in con.execute("PRAGMA table_info(journey_events)")}
    if cols and "scale" not in cols:  # from before eras: it's all worked out from the history, so start again
        with con:
            con.execute("DROP TABLE journey_events")
            con.execute("DELETE FROM meta WHERE key='journey_state'")
        cols = set()
    if not cols:
        con.executescript(SCHEMA)


def ordinal(n: int) -> str:
    if n <= len(ORDINALS):
        return ORDINALS[n - 1]
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def week_of(d: dt.date) -> int:
    return (d.toordinal() - 1) // 7      # day 1 (1 Jan of year 1) was a Monday


def week_start(w: int) -> dt.date:
    return dt.date.fromordinal(w * 7 + 1)


# --- When it ran, in words ------------------------------------------------------------------------

def _month_name(y: int, m: int, year: bool = True) -> str:
    return f"{calendar.month_name[m]} {y}" if year else calendar.month_name[m]


def _months(start: dt.date, end: dt.date) -> list[tuple[int, int, float]]:
    """(year, month, share of the month in the span) for each month it touches, without the slivers at
    either end: phases are whole weeks, so a few days of the months either side get in."""
    touched: list[tuple[int, int, float]] = []
    d = start.replace(day=1)
    while d <= end:
        dim = calendar.monthrange(d.year, d.month)[1]
        lo, hi = max(start, d), min(end, d.replace(day=dim))
        touched.append((d.year, d.month, ((hi - lo).days + 1) / dim))
        d = d.replace(day=dim) + dt.timedelta(days=1)
    while len(touched) > 1 and touched[0][2] < 0.25:
        touched.pop(0)
    while len(touched) > 1 and touched[-1][2] < 0.25:
        touched.pop()
    return touched


def span_label(start: dt.date, end: dt.date, ongoing: bool = False) -> str:
    """The short date line: "Oct 2026", "Since Oct 2026", "Jun – Aug 2019", "Nov 2013 – Feb 2014"."""
    t = _months(start, end)
    (y0, m0, _), (y1, m1, _) = t[0], t[-1]
    short = lambda y, m, year=True: f"{calendar.month_abbr[m]} {y}" if year else calendar.month_abbr[m]  # noqa: E731
    if ongoing:
        return f"Since {short(y0, m0)}"
    if (y0, m0) == (y1, m1):
        return short(y0, m0)
    return f"{short(y0, m0, y0 != y1)} – {short(y1, m1)}"


def describe_span(start: dt.date, end: dt.date, ongoing: bool = False) -> str:
    """"It took over all of October 2026", "It took over 3 weeks of May 2014", "It took over most of 2014",
    "It ran from November 2013 to February 2014"; an ongoing one adds ", and it isn't over yet"."""
    days = (end - start).days + 1
    touched = _months(start, end)
    full = [t for t in touched if t[2] >= 0.8]
    first, last = touched[0], touched[-1]
    main = max(touched, key=lambda t: t[2])
    tail = ", and it isn't over yet" if ongoing else ""
    # One month in full and only a stray week or two either side (phases are counted in whole weeks).
    if len(touched) == 1 or (len(full) == 1 and days - calendar.monthrange(full[0][0], full[0][1])[1] <= 14):
        y, m, part = full[0] if full else main
        if part >= 0.8:
            return f"It took over all of {_month_name(y, m)}{tail}"
        weeks = max(1, round(days / 7))
        return f"It took over {'a week' if weeks == 1 else f'{weeks} weeks'} of {_month_name(y, m)}{tail}"
    years = {t[0] for t in touched}
    if len(years) == 1 and len(full) >= 9:
        return f"It took over most of {first[0]}{tail}"
    if ongoing:
        return f"It's been going since {_month_name(first[0], first[1])}, and it isn't over yet"
    same = first[0] == last[0]
    return f"It ran from {_month_name(first[0], first[1], not same)} to {_month_name(last[0], last[1])}"


def roman(n: int) -> str:
    out = ""
    for v, r in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
                 (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            out, n = out + r, n - v
    return out


def grand(name: str) -> str:
    """A genre's name as a title: "punk & hardcore" → "Punk and Hardcore"."""
    small = {"and", "of", "the", "n", "'n'"}
    words = name.replace("&", "and").split()
    return " ".join(w if (i and w.lower() in small) else w[:1].upper() + w[1:] for i, w in enumerate(words))


def title_for(kind: str, name: str, n: int, ongoing: bool, era: bool = False) -> str:
    """"Your fifth big King Crimson phase", "We are living in the King Crimson Era, Part V", "The Age of Jazz,
    Part III", "Your third Red binge", "Girls Not Grey on repeat, round two"."""
    part = f", Part {roman(n)}" if n > 1 else ""
    if kind == "artist" and name.lower().startswith("the ") and len(name) > 4:
        name = name[4:]  # "your fifth big Cure phase", "the Cure Era", not "the The Cure Era"
    if era:
        lead = "We are living in the" if ongoing else "The"
        if kind == "artist":
            return f"{lead} {name} Era{part}"
        if kind == "family":
            return f"{lead} Age of {grand(name)}{part}"
        if kind == "style":
            return f"{lead} {grand(name)} Years{part}"
        if kind == "album":
            return f"{'We are living through' if ongoing else 'The'} Long Reign of {name}{part}"
        return f"{'We are living through' if ongoing else 'The'} Endless Season of {name}{part}"
    lead = "This is your" if ongoing else "Your"
    if kind == "album":
        return f"{lead} {ordinal(n)} {name} binge"
    if kind == "track":
        return f"{lead} {name} fixation" if n == 1 else f"{name} on repeat, round {CARDINALS[n - 1] if n <= len(CARDINALS) else n}"
    shown = name if kind == "artist" else name.lower()
    return f"{lead} {ordinal(n)} big {shown} phase"


NOUN = {"artist": "one artist", "album": "one record", "track": "one song", "family": "one genre", "style": "one style"}


def flourish(kind: str, share: float, plays: int, ongoing: bool) -> str:
    """The sentence after when it ran: how big a deal it was, with the number."""
    pct = round(100 * share)
    of = "of everything you've played lately" if ongoing else "of everything you played"
    if share >= 0.5:
        line = f"{'A hostile takeover in progress' if ongoing else 'A hostile takeover'}: {pct}% {of}."
    elif share >= 0.3:
        line = f"{'It rules' if ongoing else 'It ruled'} with an iron fist: {pct}% {of}."
    elif share >= 0.15:
        line = f"{'A firm grip' if not ongoing else 'Tightening its grip'}: {pct}% {of}."
    else:
        line = f"{pct}% {of}, which is a lot for {NOUN[kind]}."
    if kind == "track":
        line += f" {plays:,} plays. The neighbours have been informed."
    return line


# --- Building it ----------------------------------------------------------------------------------

def _plays(con, tz):
    """(week, norm artist, artist as written, rating key or None, album as written, match key, title as
    written) per counted play."""
    for started, artist, album, mk, rk, title in con.execute(
            "SELECT l.started_at, l.artist, l.album, l.match_key, COALESCE(l.rating_key, m.rating_key), l.title FROM listens l "
            "LEFT JOIN listen_matches m ON m.match_key = l.match_key WHERE l.counted = 1"):
        n, _, song = mk.partition("|")
        if not n:
            continue
        yield week_of(dt.datetime.fromtimestamp(started, tz).date()), n, artist, rk, album, (mk if song else None), title


def collect(con) -> dict:
    """Weekly play counts for everything: totals, and per (kind, key) — with display names."""
    tz = listen_tz(con)
    styles = genres.get(con)
    tracks = {r[0]: (r[1], r[2], r[3]) for r in con.execute(
        "SELECT rating_key, album_key, album, artist FROM tracks")}

    def track_styles(rk):
        sc = styles.scores.get(rk) or {}
        return [s for s, v in sc.items() if v >= genres.MATCH]

    # The styles most of an artist's library tracks have, for their plays outside the library.
    by_artist: dict[str, Counter] = defaultdict(Counter)
    artist_tracks: Counter = Counter()
    for rk, (_ak, _al, ar) in tracks.items():
        n = norm_artist(ar)
        artist_tracks[n] += 1
        by_artist[n].update(track_styles(rk))
    artist_styles = {n: [s for s, c in cnt.items() if c >= STYLE_SHARE * artist_tracks[n]] for n, cnt in by_artist.items()}
    fam_cache: dict[str, str] = {}

    def fam(s):
        if s not in fam_cache:
            fam_cache[s] = genres.family(s, styles.parent.get(s))
        return fam_cache[s]

    total: Counter = Counter()
    counts: dict[tuple[str, str], Counter] = defaultdict(Counter)
    names: dict[tuple[str, str], Counter] = defaultdict(Counter)
    subs: dict[tuple[str, str], str] = {}
    links: dict[tuple[str, str], dict] = {}
    for w, n, artist, rk, album, mk, title in _plays(con, tz):
        total[w] += 1
        k = ("artist", n)
        counts[k][w] += 1
        names[k][artist or n] += 1
        if mk:  # the song, every copy of it together
            tk = ("track", mk)
            counts[tk][w] += 1
            names[tk][title or "?"] += 1
            subs.setdefault(tk, artist)
            links.setdefault(tk, {"artist": artist, "title": title})
        t = tracks.get(rk) if rk else None
        if t and t[0]:
            ak = ("album", str(t[0]))
            names[ak][t[1] or "?"] += 1
            subs.setdefault(ak, t[2] or artist)
            links.setdefault(ak, {"album_key": t[0], "artist": t[2] or artist, "album": t[1]})
        elif album:
            ak = ("album", f"{n}|{norm_title(album)}")
            names[ak][album] += 1
            subs.setdefault(ak, artist)
            links.setdefault(ak, {"album_key": None, "artist": artist, "album": album})
        else:
            ak = None
        if ak:
            counts[ak][w] += 1
        sts = track_styles(rk) if t else artist_styles.get(n, [])
        for s in sts:
            counts[("style", s)][w] += 1
            names[("style", s)][s] += 1
            f = fam(s)
            if f != "Other":
                subs.setdefault(("style", s), f)
        for f in {fam(s) for s in sts} - {"Other"}:
            counts[("family", f)][w] += 1
            names[("family", f)][f] += 1
    # One name per artist and song, the library's spelling first (history.Names), not just the most played.
    nm = history.names(con)
    named = {k: v.most_common(1)[0][0] for k, v in names.items()}
    for k in named:
        if k[0] == "artist" and k[1] in nm.artists:
            named[k] = nm.artists[k[1]]
        elif k[0] == "track" and k[1] in nm.titles:
            named[k] = nm.titles[k[1]]
    subs = {k: nm.artist(v) if k[0] in ("track", "album") else v for k, v in subs.items()}
    return {"total": total, "counts": counts, "names": named, "subs": subs, "links": links}


def _runs(active: np.ndarray) -> list[tuple[int, int]]:
    """Index ranges [a, b] of active weeks, joined across gaps of up to GAP_WEEKS."""
    idx = np.flatnonzero(active)
    if not len(idx):
        return []
    runs, a, b = [], idx[0], idx[0]
    for i in idx[1:]:
        if i - b <= GAP_WEEKS + 1:
            b = i
        else:
            runs.append((a, b))
            a = b = i
    runs.append((a, b))
    return runs


def find(data: dict, today: dt.date | None = None) -> list[dict]:
    """Every phase and first, oldest first."""
    today = today or dt.date.today()
    total = data["total"]
    if not total:
        return []
    w0, w1 = min(total), max(max(total), week_of(today))  # from the first week of history to this one
    span = w1 - w0 + 1
    tot = np.zeros(span)
    for w, c in total.items():
        tot[w - w0] = c
    grand = tot.sum()
    kernel = np.ones(WINDOW)
    tot_win = np.convolve(tot, kernel, mode="same")
    events = []
    for (kind, key), weekly in data["counts"].items():
        min_share, lift, min_win, min_run, min_total = KINDS[kind]
        n_all = sum(weekly.values())
        if n_all < min(min_total, FIRSTS.get(kind, (min_total,))[0]):
            continue
        name = data["names"][(kind, key)]
        sub = data["subs"].get((kind, key))
        link = data["links"].get((kind, key)) or ({"artist": name} if kind == "artist" else {"style": key} if kind == "style" else {"family": key})
        arr = np.zeros(span)
        for w, c in weekly.items():
            arr[w - w0] = c
        if kind == "artist" and key in NOT_ARTISTS:
            continue
        cum = np.cumsum(arr)
        i = int(np.argmax(cum >= FIRSTS.get(kind, (0, 1))[1]))
        # Played in the first weeks of the history: you were into it before the records start.
        if kind in FIRSTS and n_all >= FIRSTS[kind][0] and int(np.flatnonzero(arr)[0]) >= SETTLING_WEEKS:
            first_day = week_start(w0 + int(np.flatnonzero(arr)[0]))
            day = week_start(w0 + i)
            shown = name if kind == "artist" else name.lower()
            events.append({"event": "first", "scale": None, "kind": kind, "key": key, "name": name, "sub": sub, "ordinal": None,
                           "start": first_day.isoformat(), "end": day.isoformat(), "plays": int(n_all), "share": None,
                           "ongoing": False, "title": f"You got into {shown}",
                           "blurb": f"{day.strftime('%B %Y')}: the week it went from a curiosity to a habit. {int(n_all):,} plays since.",
                           "link": link})
        if n_all < min_total:
            continue
        base = n_all / grand
        win = np.convolve(arr, kernel, mode="same")
        share = np.divide(win, tot_win, out=np.zeros(span), where=tot_win > 0)
        bar = max(min_share, lift * base)
        active = (share >= bar) & (win >= min_win) & (arr > 0)
        weekly_share = np.divide(arr, tot, out=np.zeros(span), where=tot > 0)
        for a, b in _runs(active):
            # The window smears a phase's edges into the weeks around it: trim to weeks over the bar on their own.
            while a < b and weekly_share[a] < bar:
                a += 1
            while b > a and weekly_share[b] < bar:
                b -= 1
            plays = int(arr[a:b + 1].sum())
            if b - a + 1 < MIN_WEEKS or plays < min_run:
                continue
            if kind in OF_ARTIST and sub:
                by_artist = data["counts"].get(("artist", norm_artist(sub))) or {}
                artist_plays = sum(by_artist.get(w0 + i, 0) for i in range(a, b + 1))
                if artist_plays and plays < OF_ARTIST[kind] * artist_plays:
                    continue
            start, end = week_start(w0 + a), week_start(w0 + b) + dt.timedelta(days=6)
            ongoing = w0 + b >= week_of(today) - 1
            if ongoing:
                end = min(end, today)
            sh = plays / max(1, tot[a:b + 1].sum())
            era = b - a + 1 >= ERA_WEEKS
            events.append({"event": "phase", "scale": "era" if era else "phase", "kind": kind, "key": key, "name": name, "sub": sub,
                           "ordinal": None, "start": start.isoformat(), "end": end.isoformat(), "plays": plays, "share": round(sh, 3),
                           "ongoing": bool(ongoing), "title": "", "blurb": "", "note": "", "link": link})
    events = _drop_echoes(events, data)
    events.sort(key=lambda e: (e["start"], e["event"]))
    seen: Counter = Counter()
    for e in events:  # numbered and written up once the echoes are gone, so no "round two" without a round one
        if e["event"] != "phase":
            continue
        seen[(e["kind"], e["key"])] += 1
        e["ordinal"] = n = seen[(e["kind"], e["key"])]
        start, end = dt.date.fromisoformat(e["start"]), dt.date.fromisoformat(e["end"])
        e["title"] = title_for(e["kind"], e["name"], n, e["ongoing"], e["scale"] == "era")
        e["blurb"] = f"{describe_span(start, end, e['ongoing'])}. {flourish(e['kind'], e['share'], e['plays'], e['ongoing'])}{e.pop('note')}"
    return events


ECHO = 0.7  # a genre or style phase that's this much one artist's phase at the same time is that phase again


def _drop_echoes(events: list[dict], data: dict) -> list[dict]:
    """Leave out genre and style phases that only echo an artist phase (a Rush phase is also a progressive
    rock phase); one spread over several artists stays."""
    artist_phases = [e for e in events if e["event"] == "phase" and e["kind"] == "artist"]
    if not artist_phases:
        return events

    def plays(kind, key, a: str, b: str) -> int:
        wa, wb = week_of(dt.date.fromisoformat(a)), week_of(dt.date.fromisoformat(b))
        weekly = data["counts"].get((kind, key)) or {}
        return sum(c for w, c in weekly.items() if wa <= w <= wb)

    def overlaps(x, e):
        return x["start"] <= e["end"] and x["end"] >= e["start"]

    out = []
    for e in events:
        if e["event"] == "phase" and e["kind"] in ("family", "style"):
            mine = plays(e["kind"], e["key"], e["start"], e["end"]) or 1
            if any(overlaps(x, e) and plays("artist", x["key"], e["start"], e["end"]) >= ECHO * mine for x in artist_phases):
                continue
        if e["event"] == "phase" and e["kind"] in ("album", "track") and e["sub"]:
            # One record or song that is most of an artist phase: say so in that phase instead.
            host = next((x for x in artist_phases if x["key"] == norm_artist(e["sub"]) and overlaps(x, e)
                         and e["plays"] >= ECHO * plays("artist", x["key"], e["start"], e["end"])), None)
            if host:
                if e["kind"] == "track":
                    host["note"] = f" Mostly {e['name']}, on repeat, {e['plays']:,} times. The neighbours have been informed."
                elif not host["note"]:
                    host["note"] = f" Mostly {e['name']}."
                continue
        out.append(e)
    return out


def save(con, events: list[dict]) -> int:
    """Replace the stored events with these, keeping when each was first seen."""
    ensure_schema(con)
    now = int(time.time())
    seen = {r[0]: r[1] for r in con.execute("SELECT id, first_seen FROM journey_events")}
    first_build = not seen and not con.execute("SELECT 1 FROM meta WHERE key='journey_state'").fetchone()
    rows = []
    for e in events:
        eid = f"{e['event']}|{e['kind']}|{e['key']}|{e['start']}"
        rows.append((eid, e["event"], e["kind"], e.get("scale"), e["key"], e["name"], e["sub"], e["ordinal"], e["start"], e["end"], e["plays"],
                     e["share"], int(e["ongoing"]), e["title"], e["blurb"], json.dumps(e["link"]), seen.get(eid, 0 if first_build else now), now))
    with con:
        con.execute("DELETE FROM journey_events")
        con.executemany("INSERT INTO journey_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    return len(rows)


def _stamp(con) -> list:
    from .db import get_meta
    return [get_meta(con, "history_version"), genres.version(), dt.date.today().isoformat()]


def update(con, force: bool = False) -> dict:
    """Rebuild the journey if the history, the styles or the day changed since the last build."""
    from .db import get_meta, set_meta
    ensure_schema(con)
    state = json.loads(get_meta(con, "journey_state") or "{}")
    stamp = _stamp(con)
    if not force and state.get("stamp") == stamp:
        return {**state, "rebuilt": False}
    t0 = time.time()
    events = find(collect(con))
    n = save(con, events)
    state = {"stamp": stamp, "built_at": time.time(), "seconds": round(time.time() - t0, 1), "events": n,
             "phases": sum(1 for e in events if e["event"] == "phase")}
    with con:
        set_meta(con, "journey_state", json.dumps(state))
    log.info("journey: %d events in %.1f s", n, state["seconds"])
    return {**state, "rebuilt": True}


def for_item(con, kind: str, keys: set[str] | str) -> list[dict]:
    """One thing's phases and firsts, newest first, for its page: an artist's (and their albums' and songs'),
    an album's (journey keys: the library album key, or "artist|album" outside it), a song's (its match
    keys) or a style's."""
    if kind == "artist":
        return load(con, keys if isinstance(keys, str) else next(iter(keys), ""))["events"]
    want = {keys} if isinstance(keys, str) else set(keys)
    return [e for e in load(con)["events"] if e["kind"] == kind and e["key"] in want]


def load(con, artist: str | None = None) -> dict:
    """Everything for the page: events newest first, what's happening now, and when it was built. With
    `artist`, only that artist's phases and firsts and their albums' and songs'."""
    from .db import get_meta
    ensure_schema(con)
    rows = con.execute("SELECT * FROM journey_events ORDER BY start DESC, event DESC").fetchall()
    events = [{**dict(r), "ongoing": bool(r["ongoing"]), "link": json.loads(r["link"]) if r["link"] else None} for r in rows]
    for e in events:
        e.pop("updated_at", None)
    totals = Counter((e["kind"], e["key"]) for e in events if e["event"] == "phase")
    for e in events:
        if e["event"] == "phase":
            e["of"] = totals[(e["kind"], e["key"])]
            e["span"] = span_label(dt.date.fromisoformat(e["start"]), dt.date.fromisoformat(e["end"]), e["ongoing"])
        else:
            e["span"] = dt.date.fromisoformat(e["end"]).strftime("%b %Y")
    if artist:
        n = norm_artist(artist)
        events = [e for e in events if (e["kind"] == "artist" and e["key"] == n) or (e["kind"] in ("album", "track") and norm_artist(e["sub"]) == n)]
    state = json.loads(get_meta(con, "journey_state") or "{}")
    return {"events": events, "now": [e for e in events if e["ongoing"]],
            "built_at": state.get("built_at"), "seconds": state.get("seconds")}
