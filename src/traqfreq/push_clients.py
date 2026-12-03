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

Secrets go in headers or per-request auth inside each client, never in a message or a log line (the token, key or
password is blanked from every error). No retries, no redirects. Tests hand in ``httpx.MockTransport``s through
``TRANSPORTS``; a test never reaches a real server.
"""
from __future__ import annotations

import datetime as dt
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
