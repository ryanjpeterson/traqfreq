"""A stand-in for jimbo-dj's statcache.py, for the vendored ``history._bump`` (vendor/playlog.py): ``forget``.

jimbo-dj keeps its stats pages' rows in a cache it forgets after an import. traqfreq has no such in-memory cache to
forget: its summaries are keyed by meta ``history_version`` (store.py, history.py, library.py), which ``_bump`` sets
right before calling this, so the next read rebuilds them."""
from __future__ import annotations


def forget() -> None:
    return None
