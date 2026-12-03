"""jimbo-dj's playlists.py, the names only: the emoji each kind of playlist starts with and ``base_name``, copied
unchanged at 1d8a7cb (T37 adds ``_KINDS``, ``prefixes``, ``full_title``, ``_EMOJI`` and ``named``, unchanged, for saving). Nothing that talks to Plex is copied (push, delete, rename, set_poster): traqfreq never writes."""
from __future__ import annotations

from .config import Settings

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/playlists.py (CLUSTER … PREFIXES, base_name; T37: _KINDS, prefixes, full_title, _EMOJI, named)"

# --- src/jimbodj/playlists.py -----------------------------------------------------------------------------
# The name callers give → the emoji that starts the Plex title. Single code points, so no variation
# selectors to get lost on the way through Plex. "Cluster: " and "Explore: " are dropped from the title.
CLUSTER, MIX, LIKE, EXPLORE = "\U0001FAA9 ", "\U0001F3A7 ", "\U0001F501 ", "\U0001F9ED "  # 🪩 🎧 🔁 🧭
SETLIST = "\U0001F3A4 "  # 🎤
PREFIXES = (CLUSTER, MIX, LIKE, EXPLORE, SETLIST)
_KINDS = (("Cluster: ", CLUSTER, True), ("Explore: ", EXPLORE, True), ("More like ", LIKE, False), ("Setlist: ", SETLIST, True))


def prefixes(s: Settings) -> tuple[str, ...]:
    """Every title start jimbo-dj owns: the emoji, and the old text prefix (for renaming and clean-up)."""
    return PREFIXES + ((s.playlist_prefix,) if s.playlist_prefix.strip() else ())


def full_title(s: Settings, title: str) -> str:
    """"Cluster: Heavy Punk" → "🪩 Heavy Punk", "Daily mix" → "🎧 Daily mix". Already-prefixed titles stay."""
    if s.playlist_prefix.strip() and title.startswith(s.playlist_prefix):
        title = title[len(s.playlist_prefix):]
    if title.startswith(PREFIXES):
        return title[:200]
    for lead, emoji, strip in _KINDS:
        if title.startswith(lead):
            return (emoji + (title[len(lead):] if strip else title))[:200]
    return (MIX + title)[:200]


_EMOJI = {"cluster": CLUSTER, "like": LIKE, "explore": EXPLORE, "setlist": SETLIST}


def named(kind: str, name: str) -> str:
    """A playlist's Plex title from its name and kind: ("like", "Late-night jazz") → "🔁 Late-night jazz"."""
    name = " ".join((name or "").split())
    if not name:
        raise ValueError("a playlist needs a name")
    return (_EMOJI.get(kind, MIX) + name)[:200]


def base_name(title: str) -> str:
    """The name without its emoji: "🔁 More like AFI" → "More like AFI"."""
    for p in PREFIXES:
        if title.startswith(p):
            return title[len(p):]
    return title
