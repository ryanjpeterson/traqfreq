"""jimbo-dj's playlists.py, the names only: the emoji each kind of playlist starts with and ``base_name``, copied
unchanged at 1d8a7cb (T37 adds ``_KINDS``, ``prefixes``, ``full_title``, ``_EMOJI`` and ``named``, unchanged, for saving).
T38 (cut-over 4's push) adds ``NotOurs``, ``legacy_title``, ``is_cluster``, ``_check``, ``owned``, ``push`` and ``delete``,
unchanged: traqfreq.playlist_push calls them with its own stand-in for plexapi's server (traqfreq.push_clients), which
writes only playlists. Not copied: ``rename`` and ``set_poster`` (covers stay as jimbo-dj left them: see playlist_push)."""
from __future__ import annotations

import logging

from .config import Settings

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/playlists.py (CLUSTER … PREFIXES, base_name; T37: _KINDS, prefixes, full_title, _EMOJI, named; T38: NotOurs, legacy_title, is_cluster, _check, owned, push, delete)"

# --- src/jimbodj/playlists.py -----------------------------------------------------------------------------
log = logging.getLogger(__name__)


class NotOurs(ValueError):
    pass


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


# --- src/jimbodj/playlists.py (T38) ---------------------------------------------------------------------
def legacy_title(s: Settings, title: str) -> str | None:
    """What the same playlist was called with the old prefix ("DJ · Cluster: Heavy Punk"), to rename it."""
    if not s.playlist_prefix.strip():
        return None
    for lead, emoji, strip in _KINDS:
        if title.startswith(emoji):
            return s.playlist_prefix + (lead if strip else "") + title[len(emoji):]
    return s.playlist_prefix + title[len(MIX):] if title.startswith(MIX) else None


def is_cluster(s: Settings, title: str) -> bool:
    return title.startswith(CLUSTER) or bool(s.playlist_prefix.strip()) and title.startswith(s.playlist_prefix + "Cluster: ")


def _check(s: Settings, title: str) -> None:
    if not title.startswith(prefixes(s)):
        raise NotOurs(f"refusing to touch {title!r}: jimbo-dj only manages playlists starting with {' '.join(p.strip() for p in prefixes(s))}")


def owned(server, s: Settings) -> list:
    return [p for p in server.playlists(playlistType="audio") if p.title.startswith(prefixes(s))]


def push(server, s: Settings, title: str, rating_keys: list[int], summary: str = "") -> dict:
    """Create the playlist, or replace the tracks of the one with this title. Order is kept."""
    title = full_title(s, title)
    _check(s, title)
    if not rating_keys:
        raise ValueError("no tracks to push")
    items = server.fetchItems("/library/metadata/" + ",".join(str(int(k)) for k in rating_keys))
    by_key = {int(i.ratingKey): i for i in items}
    ordered = [by_key[int(k)] for k in rating_keys if int(k) in by_key]
    mine = owned(server, s)
    old_title = legacy_title(s, title)
    existing = [p for p in mine if p.title == title] or [p for p in mine if old_title and p.title == old_title]
    if existing:
        pl = existing[0]
        _check(s, pl.title)
        if pl.title != title:  # an old "DJ · …" playlist: rename it, so its Plex ID stays the same
            pl.editTitle(title)
            log.info("renamed %r to %r", pl.title, title)
        old = pl.items()
        if old:
            pl.removeItems(old)
        pl.addItems(ordered)
        action = "updated"
    else:
        pl = server.createPlaylist(title, items=ordered)
        action = "created"
    if summary:
        try:
            pl.editSummary(summary)
        except Exception as e:  # noqa: BLE001 - the summary is a nicety
            log.info("couldn't set summary on %s: %s", title, e)
    log.info("%s %r with %d tracks", action, title, len(ordered))
    return {"title": title, "action": action, "tracks": len(ordered), "missing": len(rating_keys) - len(ordered),
            "rating_key": int(pl.ratingKey)}


def delete(server, s: Settings, title: str) -> bool:
    _check(s, title)
    for p in owned(server, s):
        if p.title == title:
            _check(s, p.title)
            p.delete()
            return True
    return False
