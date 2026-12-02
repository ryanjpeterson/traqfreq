"""traqfreq's stand-in for the part of plexapi's ``PlexServer`` that jimbo-dj's Plex sync and watcher use, not
vendored: ``friendlyName``, ``version``, ``machineIdentifier``, ``myPlexSubscription``, ``library.sections()`` (each
with ``type``, ``title``, ``key``), ``query(path)`` (the answer's XML root element) and, T31, ``history`` (the play
history jimbo-dj's ``history.import_plex`` reads: plexapi's ``PlexServer.history`` for a library and a start date).

**GET only.** It is built on ``httpx`` and has no method that sends anything else; the client underneath is never
handed out. The token goes in the ``X-Plex-Token`` header (never in a URL, so never in a log line), and every error
message has it taken out. Redirects aren't followed. Tests hand in an ``httpx.MockTransport``."""
from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from urllib.parse import urlencode
from xml.etree import ElementTree
from xml.etree.ElementTree import Element

import httpx

logging.getLogger("httpx").setLevel(logging.WARNING)


class PlexUnavailable(RuntimeError):
    """Plex didn't answer, or answered with an error. The message never holds the token."""


@dataclass(frozen=True)
class Section:
    key: str
    title: str
    type: str


class _Library:
    def __init__(self, server: "PlexServer"):
        self._server = server

    def sections(self) -> list[Section]:
        return [Section(key=str(el.get("key")), title=el.get("title") or "", type=el.get("type") or "")
                for el in self._server.query("/library/sections").findall("Directory")]


class HistoryItem:
    """One play in Plex's history, with the attributes jimbo-dj's ``import_plex`` reads from plexapi's objects:
    ``type``, ``viewedAt`` (a local datetime, as plexapi gives it), ``ratingKey`` (a string), ``title``,
    ``grandparentTitle``, ``parentTitle``, and ``_data`` (the XML element; ``import_plex`` takes the raw epoch from it)."""

    def __init__(self, el: Element):
        self._data = el
        self.type = el.get("type") or el.tag.lower()
        v = el.get("viewedAt")
        self.viewedAt = dt.datetime.fromtimestamp(int(v)) if v and v.isdigit() else None
        self.ratingKey = el.get("ratingKey")
        self.title = el.get("title")
        self.grandparentTitle = el.get("grandparentTitle")
        self.parentTitle = el.get("parentTitle")


HISTORY_PAGE = 500


class PlexServer:
    def __init__(self, baseurl: str, token: str, timeout: float = 60, transport: httpx.BaseTransport | None = None):
        self._token = token
        self.requests = 0
        self._http = httpx.Client(
            base_url=baseurl.rstrip("/"), timeout=httpx.Timeout(timeout, connect=5.0), follow_redirects=False,
            headers={"X-Plex-Token": token, "Accept": "application/xml", "X-Plex-Product": "traqfreq"},
            transport=transport if transport is not None else httpx.HTTPTransport(retries=0))
        root = self.query("/")
        self.friendlyName = root.get("friendlyName")
        self.version = root.get("version")
        self.machineIdentifier = root.get("machineIdentifier")
        self.myPlexSubscription = (root.get("myPlexSubscription") or "").lower() in ("1", "true")
        self.library = _Library(self)

    def _clean(self, text: str) -> str:
        return text.replace(self._token, "…") if self._token else text

    def query(self, path: str) -> Element:
        where = f"GET {path.split('?')[0]}"
        self.requests += 1
        try:
            r = self._http.get(path)
        except httpx.TimeoutException:
            raise PlexUnavailable(f"Plex didn't answer in time ({where}).") from None
        except httpx.HTTPError as e:
            raise PlexUnavailable(self._clean(f"Couldn't reach Plex ({where}): {type(e).__name__}.")) from None
        if r.status_code >= 300:
            raise PlexUnavailable(f"Plex answered {r.status_code} {r.reason_phrase} ({where}).")
        try:
            return ElementTree.fromstring(r.content)
        except ElementTree.ParseError:
            raise PlexUnavailable(f"Plex answered {where} with something that isn't XML.") from None

    def history(self, maxresults: int | None = None, mindate: dt.datetime | None = None, ratingKey=None,
                accountID=None, librarySectionID=None) -> list[HistoryItem]:
        """Plays, newest first, as plexapi's ``history`` asks for them (``/status/sessions/history/all``, sorted by
        ``viewedAt:desc``, ``viewedAt>`` the start date), read page by page. GET only, like everything here."""
        args: dict = {"sort": "viewedAt:desc"}
        if ratingKey:
            args["metadataItemID"] = ratingKey
        if accountID:
            args["accountID"] = accountID
        if librarySectionID:
            args["librarySectionID"] = librarySectionID
        if mindate:
            args["viewedAt>"] = int(mindate.timestamp())
        out: list[HistoryItem] = []
        start = 0
        while True:
            q = urlencode({**args, "X-Plex-Container-Start": start, "X-Plex-Container-Size": HISTORY_PAGE})
            page = list(self.query(f"/status/sessions/history/all?{q}"))
            out += [HistoryItem(el) for el in page]
            start += len(page)
            if len(page) < HISTORY_PAGE or (maxresults and len(out) >= maxresults):
                return out[:maxresults] if maxresults else out

    def close(self) -> None:
        self._http.close()
