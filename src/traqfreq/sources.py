"""T33: the listening sources traqfreq knows, as a traqfreq extension of jimbo-dj's (vendor/jimbodj_history.py, copied
unchanged at 1d8a7cb and never edited): ``PRIORITY``, ``DEDUPE_SECONDS`` and ``SOURCES`` with ListenBrainz added.

**Where ListenBrainz sits: last.** jimbo-dj never had it. It scrobbles the same plays Last.fm does (often from the same
player), so it must lose to Last.fm, which stays first as jimbo-dj's source of truth: a play both have counts once,
as Last.fm's. It also loses to Plex (which knows the library track exactly), Spotify and Apple Music (which know how
long the play was): a ListenBrainz listen, like a scrobble, only knows when it started. Last is also exactly where
jimbo-dj's unchanged ``dedupe`` puts a source it doesn't know (``sorted(set(sources) - set(PRIORITY))`` after the
rest), with ``window_sql``'s default of 300 s, so the vendored code counts it this way without a change; the test
``test_listenbrainz.py::test_priority_extension`` holds the two together.

**Its window: 300 s,** Last.fm's: a ListenBrainz ``listened_at`` is a scrobble's start time, as Last.fm's ``uts`` is.

traqfreq's own pages (HISTORY's explanations, the counted-once check, the library's sources) read these; the vendored
code keeps reading its own copies.
"""
from __future__ import annotations

from .vendor import jimbodj_history as jd

LISTENBRAINZ = "listenbrainz"
PRIORITY: tuple[str, ...] = (*jd.PRIORITY, LISTENBRAINZ)
DEDUPE_SECONDS: dict[str, int] = {**jd.DEDUPE_SECONDS, LISTENBRAINZ: 300}
SOURCES: dict[str, str] = {**jd.SOURCES, LISTENBRAINZ: "ListenBrainz"}
