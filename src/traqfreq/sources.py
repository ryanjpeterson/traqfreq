"""T33: the listening sources traqfreq knows, as a traqfreq extension of jimbo-dj's (vendor/jimbodj_history.py, copied
unchanged at 1d8a7cb and never edited): ``PRIORITY``, ``DEDUPE_SECONDS`` and ``SOURCES`` with ListenBrainz added.

**Where ListenBrainz sits: last.** jimbo-dj never had it. It scrobbles the same plays Last.fm does (often from the same
player), so it comes right after Last.fm: a play both have counts once, as Last.fm's. It also loses to Plex (which
knows the library track exactly), Spotify and Apple Music (which know how long the play was): a ListenBrainz listen, like a scrobble, only knows when it started. Last is also exactly where
jimbo-dj's unchanged ``dedupe`` puts a source it doesn't know (``sorted(set(sources) - set(PRIORITY))`` after the
rest), with ``window_sql``'s default of 300 s, so the vendored code counts it this way without a change; the test
``test_listenbrainz.py::test_priority_extension`` holds the two together.

**Its window: 300 s,** Last.fm's: a ListenBrainz ``listened_at`` is a scrobble's start time, as Last.fm's ``uts`` is.

**The order since cut-over 1 (C1b): Plex, Spotify, Apple Music, Last.fm, ListenBrainz.** jimbo-dj put Last.fm first
as its source of truth. traqfreq owns the play log now and puts Plex first: it's local, it knows the library track
exactly, and Last.fm's scrobble API now needs a Pro subscription, so Last.fm is historical only (an export uploaded
under HISTORY fills the gaps from before Plex, the iTunes years mostly). Spotify and Apple Music come next as the
historical exports; Spotify keeps its place ahead of Apple Music (it has each play's own end time, Apple's day summary
only a day). ``JIMBODJ_PRIORITY`` keeps jimbo-dj's order for the cut-over 1 gate, which tells a play that moved to
another source by this order apart from one that changed for no reason.

The vendored ``dedupe`` reads ``PRIORITY`` from vendor/playlog.py's module globals (its file unchanged); ``use_order``
points that name at this order, and runs on import, so every dedupe (sync, upload, undo) counts by it. Changing
the order needs every listen deduped again: ``playlog.reorder`` does that once, at the next sync, logged.

traqfreq's own pages (HISTORY's explanations, the counted-once check, the library's sources) read these.
"""
from __future__ import annotations

from .vendor import jimbodj_history as jd

LISTENBRAINZ = "listenbrainz"
JIMBODJ_PRIORITY: tuple[str, ...] = (*jd.PRIORITY, LISTENBRAINZ)
PRIORITY: tuple[str, ...] = ("plex", "spotify", "applemusic", "lastfm", LISTENBRAINZ)
DEDUPE_SECONDS: dict[str, int] = {**jd.DEDUPE_SECONDS, LISTENBRAINZ: 300}
SOURCES: dict[str, str] = {**jd.SOURCES, LISTENBRAINZ: "ListenBrainz"}


# C1c: Plex is the source of truth; from this day on Last.fm only fills gaps. A Last.fm listen on or after
# LASTFM_GAPS_FROM (UTC) counts only when no source ahead of it in PRIORITY has a listen (counted or not) within
# LASTFM_GAP_SECONDS either side; otherwise it's set aside as ``covered`` (``dup_of`` = COVERED, a marker, not a
# source). Change either and the next sync counts every listen again (``order_key`` changes).
LASTFM_GAPS_FROM = "2025-08-01"
LASTFM_GAP_SECONDS = 3 * 3600
COVERED = "covered"


def _gaps_from_ts() -> int:
    import datetime as dt

    return int(dt.datetime.fromisoformat(LASTFM_GAPS_FROM).replace(tzinfo=dt.timezone.utc).timestamp())


def order_key() -> str:
    """What the listens were counted by: the order and the Last.fm gap rule (meta ``dedupe_order``)."""
    return f"{','.join(PRIORITY)};lastfm-gaps-from={LASTFM_GAPS_FROM};gap={LASTFM_GAP_SECONDS}s"


def describe(key: str) -> str:
    """An ``order_key`` (or an older, order-only one) in words."""
    order, *rule = key.split(";")
    words = ", ".join(SOURCES.get(x, x) for x in order.split(","))
    opts = dict(r.split("=", 1) for r in rule if "=" in r)
    if "lastfm-gaps-from" in opts:
        words += (f"; from {opts['lastfm-gaps-from']} Last.fm only where no other source has a listen within "
                  f"{int(opts.get('gap', '0s').rstrip('s')) // 3600} h")
    return words


def cover_gaps(con) -> int:
    """C1c: set aside every Last.fm listen from LASTFM_GAPS_FROM on that a source ahead of it has a listen near.
    Runs right after the vendored dedupe, on what it left counted. Returns how many it set aside."""
    ahead = PRIORITY[:PRIORITY.index("lastfm")]
    marks = ",".join("?" * len(ahead))
    with con:
        return con.execute(
            "UPDATE listens SET counted = 0, dup_of = ? WHERE source = 'lastfm' AND counted = 1 AND started_at >= ? "
            f"AND EXISTS (SELECT 1 FROM listens x WHERE x.source IN ({marks}) "
            "AND x.started_at BETWEEN listens.started_at - ? AND listens.started_at + ?)",
            (COVERED, _gaps_from_ts(), *ahead, LASTFM_GAP_SECONDS, LASTFM_GAP_SECONDS)).rowcount


_vendored_dedupe = None


def dedupe(con) -> int:
    """jimbo-dj's dedupe (vendored, by traqfreq's order), then the Last.fm gap rule. Returns how many listens are set
    aside as another play's duplicate or covered."""
    _vendored_dedupe(con)
    cover_gaps(con)
    return con.execute("SELECT COUNT(*) FROM listens WHERE dup_of IS NOT NULL").fetchone()[0]


def use_order() -> None:
    """Point the vendored code at traqfreq's counting: its dedupe reads the module global ``PRIORITY``, and every
    module that calls ``dedupe`` gets this one (vendored files unchanged; vendor/uploads.py holds its own name)."""
    global _vendored_dedupe
    from .vendor import playlog, uploads

    playlog.PRIORITY = PRIORITY
    if _vendored_dedupe is None:
        _vendored_dedupe = playlog.dedupe
    playlog.dedupe = dedupe
    uploads.dedupe = dedupe


use_order()
