"""T38, P6 cut-over 4: the clients that write playlists to Plex, Jellyfin and Navidrome (traqfreq.playlist_push).

They are apart from the read-only clients (``reading.Client``, ``vendor/plexserver.PlexServer``: GET only), and each
can send a write only to its server's playlist endpoints, nothing else:

- **Plex** (``PlexPlaylistServer``): traqfreq's stand-in for the part of plexapi's server that jimbo-dj's
  ``playlists.push``, ``delete`` and ``owned`` use (vendored unchanged): ``playlists``, ``fetchItems``,
  ``createPlaylist``, and per playlist ``items``, ``removeItems``, ``addItems``, ``editTitle``, ``editSummary``,
  ``delete``, as plexapi sends them. Reads are GETs; a write (POST, PUT, DELETE) is refused unless its path is under
  ``/playlists``, so no track, album or artist metadata can be changed through it.
- **Jellyfin** (``JellyfinPlaylists``): the playlists of the user ``TRAQFREQ_JELLYFIN_USER`` names (a playlist
  belongs to a user; an API key to none). ``POST /Playlists`` makes one, ``POST /Playlists/{id}`` (10.9+) replaces
  its items in place, keeping its id, and ``DELETE /Items/{id}`` takes it off, only for a playlist id the user's own
  playlist list shows.
- **Navidrome** (``NavidromePlaylists``): Subsonic as Ryan's account (``TRAQFREQ_NAVIDROME_USER``), only
  ``getPlaylists``, ``getPlaylist``, ``createPlaylist``, ``updatePlaylist`` and ``deletePlaylist``. A playlist is
  changed in place (``updatePlaylist``: every old entry out and the new ones in, one request, same id), never
  deleted and made again (NaviBeat keeps playlists offline by id: docs/specs/t29-cutovers.md, "NaviBeat").

- **Plex album genres** (``PlexAlbumGenres``, T40, cut-over 5): traqfreq's stand-in for the plexapi album that
  jimbo-dj's ``tagwrite.apply`` and ``undo`` use (vendored unchanged): ``fetchItem`` and per album ``genres``,
  ``isLocked``, ``addGenre``, ``removeGenre``, ``editTags`` and ``reload``, as plexapi sends them. Reads are GETs; the
  one write is plexapi's edit, ``PUT /library/sections/{id}/all``, refused unless it names one album traqfreq read as
  an album (``type=9``, ``id``) and every other field is the genre field (``genre[n].tag.tag``, ``genre[].tag.tag-``,
  ``genre.locked``): no title, no other tag, no track or artist, never a file.

Secrets go in headers or per-request auth inside each client, never in a message or a log line (the token, key or
password is blanked from every error). No retries, no redirects. Tests hand in ``httpx.MockTransport``s through
``TRANSPORTS``; a test never reaches a real server.
"""
from __future__ import annotations

import datetime as dt
import re
from urllib.parse import quote, urlencode
from xml.etree import ElementTree
from xml.etree.ElementTree import Element

import httpx

from . import reading
from .reading import ServerError, _server_message
from .servers import NAMES

TIMEOUT = httpx.Timeout(30.0, connect=5.0)
TRANSPORTS: dict[str, httpx.BaseTransport] = {}  # tests only: server → httpx.MockTransport
MARK = "Made by traqfreq."  # Navidrome's comment on each playlist traqfreq makes (and Plex's summary ends the same way)


def _http(base_url: str, headers: dict, server: str) -> httpx.Client:
    t = TRANSPORTS.get(server)
    return httpx.Client(base_url=base_url.rstrip("/"), headers=headers, timeout=TIMEOUT, follow_redirects=False,
                        transport=t if t is not None else httpx.HTTPTransport(retries=0))


class _Base:
    server = ""

    def __init__(self, http: httpx.Client, secrets: tuple[str, ...]):
        self._http = http
        self._secrets = tuple(s for s in secrets if s)
        self.requests = 0

    def close(self) -> None:
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _clean(self, text: str) -> str:
        for s in self._secrets:
            text = text.replace(s, "…")
        return text

    def _allowed(self, method: str, path: str) -> bool:  # each client names its own playlist endpoints
        return method == "GET"

    def _send(self, method: str, path: str, params: dict | list | None = None, json: dict | None = None) -> httpx.Response:
        name = NAMES[self.server]
        bare = path.split("?")[0]
        if not self._allowed(method, bare):
            raise ServerError(self.server, f"traqfreq refused to send {method} {bare} to {name}: it writes only "
                                           f"playlists.")
        where = f"{method} {bare}"
        self.requests += 1
        try:
            r = self._http.request(method, path, params=params, json=json)
        except httpx.TimeoutException:
            raise ServerError(self.server, f"{name} didn't answer in time ({where}).") from None
        except httpx.HTTPError as e:
            raise ServerError(self.server, self._clean(f"Couldn't reach {name} ({where}): {type(e).__name__}.")) from None
        if r.status_code >= 300:
            msg = _server_message(r)
            raise ServerError(self.server, self._clean(f"{name} answered {r.status_code} {r.reason_phrase} ({where})"
                                                       + (f": {msg}" if msg else ".")), r.status_code)
        return r


# --- Plex: a stand-in for the plexapi objects jimbo-dj's playlists.push / delete / owned use ------------------

class _PlexItem:
    def __init__(self, el: Element):
        self._data = el
        self.ratingKey = el.get("ratingKey")
        self.playlistItemID = el.get("playlistItemID")
        self.title = el.get("title")
        self.grandparentTitle = el.get("grandparentTitle")


class _PlexPlaylist:
    def __init__(self, server: "PlexPlaylistServer", el: Element):
        self._server = server
        self.ratingKey = el.get("ratingKey")
        self.title = el.get("title") or ""
        self.summary = el.get("summary") or ""
        self.leafCount = int(el.get("leafCount") or 0)
        u = el.get("updatedAt")
        self.updatedAt = dt.datetime.fromtimestamp(int(u)) if u and u.isdigit() else None
        self.smart = (el.get("smart") or "0") in ("1", "true")

    @property
    def key(self) -> str:
        return f"/playlists/{self.ratingKey}"

    def items(self) -> list[_PlexItem]:
        return [_PlexItem(el) for el in self._server._xml("GET", f"{self.key}/items")]

    def removeItems(self, items) -> None:  # plexapi: one DELETE per playlist entry
        for it in items:
            self._server._send("DELETE", f"{self.key}/items/{it.playlistItemID}")

    def addItems(self, items) -> None:
        if not items:
            raise ValueError("Must include items to add when adding to a playlist.")
        self._server._send("PUT", f"{self.key}/items", params={"uri": self._server._uri(items)})

    def editTitle(self, title: str) -> None:
        self._server._send("PUT", self.key, params={"title": title})
        self.title = title

    def editSummary(self, summary: str) -> None:
        self._server._send("PUT", self.key, params={"summary": summary})
        self.summary = summary

    def delete(self) -> None:
        self._server._send("DELETE", self.key)


class PlexPlaylistServer(_Base):
    """What jimbo-dj's playlist code calls on plexapi's PlexServer, and nothing more. Writes only under /playlists."""
    server = "plex"

    def __init__(self, baseurl: str, token: str):
        super().__init__(_http(baseurl, {"X-Plex-Token": token, "Accept": "application/xml",
                                         "X-Plex-Product": "traqfreq"}, "plex"), (token,))
        root = self._xml("GET", "/")
        self.machineIdentifier = root.get("machineIdentifier")

    def _allowed(self, method: str, path: str) -> bool:
        return method == "GET" or (method in ("POST", "PUT", "DELETE")
                                   and (path == "/playlists" or path.startswith("/playlists/")))

    def _xml(self, method: str, path: str, params: dict | None = None) -> Element:
        r = self._send(method, path, params)
        try:
            return ElementTree.fromstring(r.content)
        except ElementTree.ParseError:
            raise ServerError("plex", f"Plex answered {method} {path.split('?')[0]} with something that isn't XML.") from None

    def _uri(self, items) -> str:
        keys = ",".join(str(int(i.ratingKey)) for i in items)
        return f"server://{self.machineIdentifier}/com.plexapp.plugins.library/library/metadata/{keys}"

    def playlists(self, playlistType: str = "audio") -> list[_PlexPlaylist]:
        return [_PlexPlaylist(self, el) for el in self._xml("GET", "/playlists", {"playlistType": playlistType})
                if el.tag == "Playlist"]

    def fetchItems(self, path: str) -> list[_PlexItem]:
        return [_PlexItem(el) for el in self._xml("GET", path)]

    def fetchPlaylist(self, rating_key) -> _PlexPlaylist | None:
        """The audio playlist with this ratingKey, or None (gone, or not a playlist)."""
        return next((p for p in self.playlists() if str(p.ratingKey) == str(rating_key)), None)

    def createPlaylist(self, title: str, items=None) -> _PlexPlaylist:
        if not items:
            raise ValueError("Must include items to add when creating new playlist.")
        root = self._xml("POST", "/playlists", {"type": "audio", "title": title, "smart": 0, "uri": self._uri(items)})
        el = root.find("Playlist")
        if el is None:
            raise ServerError("plex", "Plex made the playlist but didn't say which it is.")
        return _PlexPlaylist(self, el)


# --- Plex album genres (T40): a stand-in for the plexapi album jimbo-dj's tagwrite.apply / undo use --------------

ALBUM_TYPE = "9"  # plexapi's searchType("album")
_EDIT_PATH = re.compile(r"^/library/sections/(\d+)/all$")
_GENRE_FIELD = re.compile(r"^genre(\[\d+\]\.tag\.tag|\[\]\.tag\.tag-|\.locked)$")


class _PlexTag:
    def __init__(self, tag: str):
        self.tag = tag

    def __repr__(self) -> str:
        return f"<Genre {self.tag!r}>"


class _PlexAlbum:
    """One album as plexapi's Album shows it to tagwrite: its genres (``.tag``), whether a field is locked, and the
    genre edits. ``editTags`` takes only ``genre``."""

    def __init__(self, server: "PlexAlbumGenres", key: int):
        self._server = server
        self.ratingKey = int(key)
        self.reload()

    def reload(self) -> None:
        el = self._server._album(self.ratingKey)
        self.title = el.get("title")
        self.parentTitle = el.get("parentTitle")
        self.librarySectionID = el.get("librarySectionID")
        self.genres = [_PlexTag(g.get("tag")) for g in el.findall("Genre") if g.get("tag")]
        self._locked = {f.get("name") for f in el.findall("Field") if (f.get("locked") or "0") in ("1", "true")}

    def isLocked(self, field: str) -> bool:
        return field in self._locked

    def addGenre(self, genres, locked: bool = True):
        return self.editTags("genre", genres, locked=locked)

    def removeGenre(self, genres, locked: bool = True):
        return self.editTags("genre", genres, locked=locked, remove=True)

    def editTags(self, tag: str, items, locked: bool = True, remove: bool = False):
        """plexapi's EditTagsMixin.editTags for the genre field only: adding sends the whole list (what's there plus
        the new ones), removing sends ``genre[].tag.tag-`` with each name quoted; ``genre.locked`` either way."""
        if tag != "genre":
            raise ServerError("plex", f"traqfreq refused to edit an album's {tag!r}: it writes only the genre field.")
        items = [str(getattr(i, "tag", i)) for i in (items if isinstance(items, list) else [items])]
        edits: dict[str, str | int] = {"genre.locked": 1 if locked else 0}
        if remove:
            edits["genre[].tag.tag-"] = ",".join(quote(t, safe="") for t in items)
        else:
            for i, t in enumerate([g.tag for g in self.genres] + items):
                edits[f"genre[{i}].tag.tag"] = t
        self._server._edit(self, edits)
        return self


class PlexAlbumGenres(_Base):
    """What jimbo-dj's tagwrite calls on plexapi's PlexServer and Album, and nothing more. The one write is an album's
    genre field (``_edit``), checked again in ``_send``; ``fetchItem`` refuses anything that isn't an album."""
    server = "plex"

    def __init__(self, baseurl: str, token: str):
        super().__init__(_http(baseurl, {"X-Plex-Token": token, "Accept": "application/xml",
                                         "X-Plex-Product": "traqfreq"}, "plex"), (token,))
        self._albums: set[int] = set()  # ratingKeys read as albums: the only ids an edit may name

    def _allowed(self, method: str, path: str) -> bool:
        return method == "GET" or (method == "PUT" and bool(_EDIT_PATH.match(path)))

    def _send(self, method: str, path: str, params=None, json=None) -> httpx.Response:
        if method != "GET":
            self._check_edit(path, params, json)
        return super()._send(method, path, params, json)

    def _check_edit(self, path: str, params, body) -> None:
        refuse = lambda why: ServerError("plex", f"traqfreq refused to send PUT {path.split('?')[0]} to Plex: {why}. It writes only "  # noqa: E731
                                                 f"an album's genre field.")
        if not isinstance(params, dict) or body is not None or "?" in path:
            raise refuse("the edit isn't only a set of fields")
        p = {str(k): str(v) for k, v in params.items()}
        if p.get("type") != ALBUM_TYPE:
            raise refuse(f"type {p.get('type')!r} isn't an album ({ALBUM_TYPE})")
        if not p.get("id", "").isdigit() or int(p["id"]) not in self._albums:
            raise refuse(f"id {p.get('id')!r} isn't one album traqfreq read as an album")
        other = [k for k in p if k not in ("type", "id", "includeExternalMedia") and not _GENRE_FIELD.match(k)]
        if other:
            raise refuse(f"it names other fields ({', '.join(sorted(other))})")

    def _album(self, key: int) -> Element:
        r = self._send("GET", f"/library/metadata/{int(key)}")
        try:
            root = ElementTree.fromstring(r.content)
        except ElementTree.ParseError:
            raise ServerError("plex", f"Plex answered GET /library/metadata/{key} with something that isn't XML.") from None
        el = next(iter(root), None)
        if el is None:
            raise ServerError("plex", f"Plex has no item {key} now; sync, then look again.")
        if el.get("type") != "album":
            raise ServerError("plex", f"Plex's item {key} is a {el.get('type') or 'thing'}, not an album: traqfreq "
                                      f"edits only albums' genres.")
        self._albums.add(int(key))
        return el

    def fetchItem(self, key) -> _PlexAlbum:
        return _PlexAlbum(self, int(key))

    def _edit(self, album: _PlexAlbum, edits: dict) -> None:
        """plexapi's LibrarySection._edit for one album: PUT /library/sections/{section}/all?type=9&id=…&<fields>."""
        if not str(album.librarySectionID or "").isdigit():
            raise ServerError("plex", f"Plex didn't say which library album {album.ratingKey} is in.")
        self._send("PUT", f"/library/sections/{album.librarySectionID}/all",
                   params={"type": ALBUM_TYPE, "id": str(album.ratingKey), "includeExternalMedia": 1, **edits})


# --- Jellyfin -----------------------------------------------------------------------------------------------

class JellyfinPlaylists(_Base):
    server = "jellyfin"

    def __init__(self, url: str, key: str, user: str):
        super().__init__(_http(url, {"Accept": "application/json", "Authorization": f'MediaBrowser Token="{key}"'},
                               "jellyfin"), (key,))
        self.user = reading.jellyfin_user(self, user)  # by id or name, as the reader finds it
        self.user_id = str(self.user.get("Id"))
        self._mine: set[str] | None = None

    def _allowed(self, method: str, path: str) -> bool:
        if method == "GET":
            return True
        if method == "POST":
            return path == "/Playlists" or path.startswith("/Playlists/")
        if method == "DELETE":  # a playlist only: delete() checks the id is one of the user's playlists first
            return path.startswith("/Items/") and path.removeprefix("/Items/") in (self._mine or set())
        return False

    def get(self, path: str, params: dict | None = None):
        r = self._send("GET", path, params)
        try:
            return r.json()
        except ValueError:
            raise ServerError("jellyfin", f"Jellyfin answered GET {path} with something that isn't JSON.") from None

    def playlists(self) -> list[dict]:
        """The user's playlists: [{id, title}]."""
        got = self.get(f"/Users/{self.user_id}/Items", {"IncludeItemTypes": "Playlist", "Recursive": "true"})
        out = [{"id": str(i.get("Id")), "title": i.get("Name") or ""} for i in (got or {}).get("Items") or []]
        self._mine = {p["id"] for p in out}
        return out

    def items(self, pid: str) -> list[dict]:
        got = self.get(f"/Playlists/{pid}/Items", {"userId": self.user_id})
        return [{"id": str(i.get("Id")), "title": i.get("Name"),
                 "artist": i.get("AlbumArtist") or ", ".join(i.get("Artists") or []) or None}
                for i in (got or {}).get("Items") or []]

    def create(self, title: str, ids: list[str]) -> str:
        r = self._send("POST", "/Playlists", json={"Name": title, "Ids": ids, "UserId": self.user_id,
                                                   "MediaType": "Audio"})
        pid = (r.json() or {}).get("Id")
        if not pid:
            raise ServerError("jellyfin", "Jellyfin made the playlist but didn't say which it is.")
        return str(pid)

    def replace(self, pid: str, ids: list[str]) -> None:
        self._send("POST", f"/Playlists/{pid}", json={"Ids": ids})

    def delete(self, pid: str) -> None:
        if pid not in {p["id"] for p in self.playlists()}:
            raise ServerError("jellyfin", f"Jellyfin playlist {pid} isn't among {self.user.get('Name')}'s playlists: "
                                          f"not touched.")
        self._send("DELETE", f"/Items/{pid}")


# --- Navidrome ----------------------------------------------------------------------------------------------

NAVIDROME_CALLS = ("/rest/ping", "/rest/getPlaylists", "/rest/getPlaylist", "/rest/createPlaylist",
                   "/rest/updatePlaylist", "/rest/deletePlaylist")


class NavidromePlaylists(_Base):
    server = "navidrome"

    def __init__(self, url: str, user: str, password: str):
        super().__init__(_http(url, {"Accept": "application/json"}, "navidrome"), (password,))
        self.user = user
        self._auth = reading._navidrome_auth(user, password)

    def _allowed(self, method: str, path: str) -> bool:
        return method == "GET" and path in NAVIDROME_CALLS

    def call(self, name: str, params: list[tuple[str, str]] | None = None) -> dict:
        """One Subsonic call (``params`` as pairs: songId and songIdToAdd repeat). Navidrome's own words on failure."""
        q = list(params or []) + list(self._auth().items())
        r = self._send("GET", f"/rest/{name}?{urlencode(q, quote_via=quote)}")
        try:
            body = r.json()
        except ValueError:
            raise ServerError("navidrome", f"Navidrome answered {name} with something that isn't JSON.") from None
        reading._sub(body, "status")  # ServerError with Navidrome's message when it says failed
        return body["subsonic-response"]

    def playlists(self) -> list[dict]:
        """Every playlist Navidrome shows this account: [{id, title, comment, owner, count}]."""
        got = self.call("getPlaylists").get("playlists") or {}
        return [{"id": str(p.get("id")), "title": p.get("name") or "", "comment": p.get("comment") or "",
                 "owner": p.get("owner"), "count": p.get("songCount")} for p in got.get("playlist") or []]

    def items(self, pid: str) -> list[dict]:
        got = self.call("getPlaylist", [("id", pid)]).get("playlist") or {}
        return [{"id": str(e.get("id")), "title": e.get("title"), "artist": e.get("artist")}
                for e in got.get("entry") or []]

    def create(self, title: str, ids: list[str]) -> str:
        got = self.call("createPlaylist", [("name", title)] + [("songId", i) for i in ids]).get("playlist") or {}
        pid = got.get("id")
        if not pid:
            raise ServerError("navidrome", "Navidrome made the playlist but didn't say which it is.")
        self.call("updatePlaylist", [("playlistId", str(pid)), ("comment", MARK)])
        return str(pid)

    def replace(self, pid: str, ids: list[str], had: int) -> None:
        """In place, one request: every old entry (``had`` of them) out, then ``ids`` in, in order; the comment set."""
        self.call("updatePlaylist", [("playlistId", pid), ("comment", MARK)]
                  + [("songIndexToRemove", str(i)) for i in range(had)] + [("songIdToAdd", i) for i in ids])

    def delete(self, pid: str) -> None:
        self.call("deletePlaylist", [("id", pid)])
