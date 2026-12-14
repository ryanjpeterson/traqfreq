"""jimbo-dj's story of one thing (P7 DISCOVER, T45; docs/specs/p7-new-modules.md, "Built in T45"): the whole of
src/jimbodj/story.py, copied unchanged at 1d8a7cb (its docstring as a comment below). Never edit the copy; copy it
again when jimbo-dj changes. Pure: ``moments`` works on listen rows it is handed and writes nothing. DISCOVER's
story per artist, album, song and style (T46) calls it.
"""
from __future__ import annotations

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/story.py (the whole file)"

# --- src/jimbodj/story.py --------------------------------------------------------------------
# """Your story with one thing: an artist, an album, a song or a style. The journey (journey.py) zoomed in —
# the dated moments in that thing's plays, each a line you could put on a plaque:
#
# - where it started (the first play, and what it was),
# - the biggest day ("You played it 14 times on Tuesday 17 July 2018"), month and year,
# - the longest streak of days in a row, and the longest time away before a comeback,
# - milestone plays (the 100th, the 1,000th) and which song it was,
# - for an album, the days you played (nearly) all of it,
# - this day in an earlier year, and whether it's gone quiet.
#
# Worked out from the page's own listen rows (pages._listens) in your listening time zone, so it costs a pass
# over rows the page already has. The thing's phases and eras come from the journey (journey.for_item) and
# the page puts both on one timeline.
# """
import datetime as dt
from collections import Counter, defaultdict

from .history import SOURCES, norm_title

MILESTONES = (10, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 25000)
KEEP_MILESTONES = 3   # the biggest few reached; "your 10th play" next to "your 5,000th" is noise
MIN_DAY = 3           # plays in a day for it to be a biggest day worth saying
MIN_STREAK = 3        # days in a row
MIN_GAP = 180         # days away before coming back counts as a comeback
QUIET = 365           # days since the last play for "it's gone quiet"
WHOLE = 0.8           # an album sitting: this share of its tracks in one day

NOUN = {"artist": "them", "album": "it", "track": "it", "style": "it"}


def _day(d: dt.date) -> str:
    return f"{d.strftime('%A')} {d.day} {d.strftime('%B %Y')}"


def _short(d: dt.date) -> str:
    return f"{d.day} {d.strftime('%b %Y')}"


def _nth(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n:,}{suffix}"


def _span(days: int) -> str:
    if days >= 730:
        return f"{days // 365} years"
    if days >= 365:
        return "a year" if days < 420 else f"{round(days / 30.4)} months"
    if days >= 60:
        return f"{round(days / 30.4)} months"
    return f"{days} days"


def _times(n: int) -> str:
    return "once" if n == 1 else "twice" if n == 2 else f"{n:,} times"


def moments(rows: list, tz, kind: str, tracks: int | None = None, today: dt.date | None = None) -> list[dict]:
    """The dated moments in these plays, oldest first. `kind` is artist, album, track or style (it changes
    the words, and whether the song is named); `tracks`, an album's track count, for whole-album sittings."""
    if not rows:
        return []
    today = today or dt.datetime.now(tz).date()
    them = NOUN[kind]
    named = kind != "track"  # an artist's, album's or style's moments say which song it was
    plays = sorted(rows, key=lambda r: r["started_at"])
    when = [dt.datetime.fromtimestamp(r["started_at"], tz) for r in plays]
    title = [(r["lib_title"] or r["title"] or "?") for r in plays]
    out: list[dict] = []

    def add(mid: str, d: dt.date, label: str, head: str, body: str, link: dict, meta: str | None = None):
        out.append({"id": f"{kind}-{mid}", "type": mid.split("-")[0], "date": d.isoformat(), "label": label, "title": head,
                    "body": body, "meta": meta, "link": link})

    # Where it started.
    d0, r0 = when[0].date(), plays[0]
    src = SOURCES.get(r0["source"], r0["source"])
    what = f" with {title[0]}" if named else ""
    add("first", d0, "First listen", f"Where it all started{what}",
        f"{_day(d0)}, at {when[0].strftime('%H:%M')}, on {src}. Nobody knew what was coming.", {"day": d0.isoformat()})

    by_day: Counter = Counter(w.date() for w in when)
    songs_by_day: dict[dt.date, Counter] = defaultdict(Counter)
    for w, t in zip(when, title):
        songs_by_day[w.date()][norm_title(t) or t.lower()] += 1
    song_name = {norm_title(t) or t.lower(): t for t in title}

    # The biggest day.
    big, n = max(by_day.items(), key=lambda kv: (kv[1], kv[0]))
    if n >= MIN_DAY:
        top, tn = songs_by_day[big].most_common(1)[0]
        body = f"You played {them} {_times(n)} on {_day(big)}."
        if named and tn >= 0.4 * n and tn > 1:
            body += f" Mostly {song_name[top]} ({_times(tn)})."
        elif named and tn > 1:
            body += f" Heaviest rotation: {song_name[top]} ({_times(tn)})."
        elif kind == "track":
            body += " Whatever was going on that day, this was the soundtrack."
        add("day", big, "Biggest day", f"{n} plays in one day", body, {"day": big.isoformat()})

    # The biggest month and year.
    by_month = Counter((w.year, w.month) for w in when)
    (y, m), mn = max(by_month.items(), key=lambda kv: (kv[1], kv[0]))
    if mn >= 5 and len(by_month) > 1:
        md = dt.date(y, m, 1)
        add("month", next(w.date() for w in when if (w.year, w.month) == (y, m)), "Biggest month", f"{md.strftime('%B %Y')}: peak obsession",
            f"{mn:,} plays that month, {round(100 * mn / len(plays))}% of every play {them} ever got from you.", {"year": y, "month": m})
    by_year = Counter(w.year for w in when)
    if len(by_year) > 1:
        y, yn = max(by_year.items(), key=lambda kv: (kv[1], kv[0]))
        add("year", next(w.date() for w in when if w.year == y), "Biggest year", f"{y} was the year",
            f"{yn:,} plays, more than any other year. {round(100 * yn / len(plays))}% of your all-time total.", {"year": y})

    # The longest streak of days in a row.
    days = sorted(by_day)
    best, run_start, best_start = 1, days[0], days[0]
    run = 1
    for a, b in zip(days, days[1:]):
        if (b - a).days == 1:
            run += 1
        else:
            run, run_start = 1, b
        if run > best:
            best, best_start = run, run_start
    if best >= MIN_STREAK:
        end = best_start + dt.timedelta(days=best - 1)
        n = sum(by_day[best_start + dt.timedelta(days=i)] for i in range(best))
        add("streak", best_start, "Longest streak", f"{best} days in a row",
            f"Every single day from {_short(best_start)} to {_short(end)}, {n:,} plays in all. Commitment.", {"day": best_start.isoformat()})

    # The longest time away, and the comeback.
    gap, back = max(((b - a).days, b) for a, b in zip(days, days[1:])) if len(days) > 1 else (0, None)
    if back and gap >= MIN_GAP:
        left = back - dt.timedelta(days=gap)
        what = f" with {song_name[songs_by_day[back].most_common(1)[0][0]]}" if named else ""
        add("comeback", back, "The comeback", f"Back after {_span(gap)}{what}",
            f"Nothing from {_short(left)} until {_day(back)}. Absence, fondness, etc.", {"day": back.isoformat()})

    # Milestone plays.
    reached = [m for m in MILESTONES if m <= len(plays)][-KEEP_MILESTONES:]
    for m in reached:
        w = when[m - 1]
        what = f": {title[m - 1]}" if named else ""
        add(f"milestone-{m}", w.date(), "Milestone", f"Play number {m:,}{what}",
            f"Your {_nth(m)} play, on {_day(w.date())}.", {"day": w.date().isoformat()})

    # An album played (nearly) all the way through in a day.
    if kind == "album" and tracks and tracks >= 3:
        whole = sorted(d for d, c in songs_by_day.items() if len(c) >= WHOLE * tracks)
        if whole:
            body = f"Days you played (nearly) all of it: {len(whole):,}. The first was {_day(whole[0])}"
            body += "." if len(whole) == 1 else f", the latest {_short(whole[-1])}."
            add("whole", whole[0], "Start to finish", f"The whole thing, {_times(len(whole))}", body, {"day": whole[0].isoformat()})

    # This day in an earlier year.
    earlier = [d for d in by_day if (d.month, d.day) == (today.month, today.day) and d.year < today.year]
    if earlier:
        d = max(earlier)
        ago = today.year - d.year
        add("onthisday", d, "On this day", f"{'A year' if ago == 1 else f'{ago} years'} ago today",
            f"{_day(d)}: {_times(by_day[d])}.", {"on": [today.month, today.day]})

    # Gone quiet.
    last = when[-1].date()
    if (today - last).days >= QUIET:
        add("quiet", last, "Last heard", f"Not a peep in {_span((today - last).days)}",
            f"Last played {_day(last)}. {'They miss' if kind == 'artist' else 'It misses'} you, probably.", {"day": last.isoformat()})
    out.sort(key=lambda x: (x["date"], x["id"]))
    return out
