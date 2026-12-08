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


def use_order() -> None:
    """Point the vendored dedupe at traqfreq's order (its module global ``PRIORITY``; the file stays unchanged)."""
    from .vendor import playlog

    playlog.PRIORITY = PRIORITY


use_order()
