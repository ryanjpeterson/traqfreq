"""T38: stand-ins for Plex, Jellyfin and Navidrome as ``httpx.MockTransport``s, each a small in-memory server of
playlists (invented, never a real server). Every request is recorded so a test can say what was sent."""
from __future__ import annotations

import json
from urllib.parse import parse_qs, parse_qsl, unquote
from xml.sax.saxutils import quoteattr

import httpx

LIBRARY = {101: ("Westkreuz", "Kollektiv Nord"), 102: ("Ostkreuz", "Kollektiv Nord"),
           103: ("Harbour Lights", "The Paper Lanterns"), 104: ("Static Gulls", "The Paper Lanterns"),
           105: ("Coil", "Ada Vey")}  # 106 was removed from Plex


def _xml(tag: str, attrs: dict) -> str:
    return f"<{tag} " + " ".join(f"{k}={quoteattr(str(v))}" for k, v in attrs.items() if v is not None) + "/>"


class FakePlex:
    def __init__(self):
        self.requests: list[tuple[str, str]] = []
        self.next_key, self.next_item = 9500, 1
        self.lists: dict[int, dict] = {}
        self.fail: str | None = None  # "write": every write answers 500
        self.add(9001, "🧭 Night lines", [101, 103, 102])
        self.add(9002, "🎧 Daily mix", [101, 103, 104])
        self.add(7000, "My own mix", [101])  # Ryan's own: never touched

    def add(self, key: int, title: str, keys: list[int]) -> None:
        self.lists[key] = {"title": title, "summary": "", "items": [self._item(k) for k in keys]}

    def _item(self, rk: int) -> tuple[int, int]:
        self.next_item += 1
        return self.next_item, rk

    def keys(self, key: int) -> list[int]:
        return [rk for _, rk in self.lists[key]["items"]]

    def by_title(self, title: str) -> int | None:
        return next((k for k, p in self.lists.items() if p["title"] == title), None)

    def handler(self, req: httpx.Request) -> httpx.Response:
        path, q = req.url.path, dict(parse_qsl(req.url.query.decode()))
        self.requests.append((req.method, path))
        assert req.headers.get("X-Plex-Token") == "plex-secret" and "plex-secret" not in str(req.url)
        if req.method != "GET" and self.fail == "write":
            return httpx.Response(500, text="Plex fell over")
        if req.method == "GET" and path == "/":
            return self._mc(attrs={"machineIdentifier": "mid", "friendlyName": "Fake Plex"})
        if path == "/playlists" and req.method == "GET":
            return self._mc("".join(_xml("Playlist", {"ratingKey": k, "title": p["title"], "summary": p["summary"],
                                                      "leafCount": len(p["items"]), "playlistType": "audio",
                                                      "smart": 0}) for k, p in self.lists.items()))
        if path == "/playlists" and req.method == "POST":
            key = self.next_key = self.next_key + 1
            self.lists[key] = {"title": q["title"], "summary": "", "items": [self._item(k) for k in self._uri(q["uri"])]}
            return self._mc(_xml("Playlist", {"ratingKey": key, "title": q["title"]}))
        if path.startswith("/library/metadata/") and req.method == "GET":
            keys = [int(k) for k in path.rsplit("/", 1)[1].split(",")]
            return self._mc("".join(self._track(k) for k in keys if k in LIBRARY))
        parts = path.strip("/").split("/")
        if parts[0] == "playlists" and len(parts) >= 2:
            key = int(parts[1])
            if key not in self.lists:
                return httpx.Response(404)
            p = self.lists[key]
            if len(parts) == 2 and req.method == "PUT":
                p.update({k: v for k, v in q.items() if k in ("title", "summary")})
                return httpx.Response(200)
            if len(parts) == 2 and req.method == "DELETE":
                del self.lists[key]
                return httpx.Response(200)
            if parts[2:] == ["items"] and req.method == "GET":
                return self._mc("".join(self._track(rk, item) for item, rk in p["items"]))
            if parts[2:] == ["items"] and req.method == "PUT":
                p["items"] += [self._item(k) for k in self._uri(q["uri"])]
                return httpx.Response(200)
            if len(parts) == 4 and parts[2] == "items" and req.method == "DELETE":
                p["items"] = [i for i in p["items"] if i[0] != int(parts[3])]
                return httpx.Response(200)
        return httpx.Response(400, text=f"fake Plex doesn't know {req.method} {path}")

    @staticmethod
    def _uri(uri: str) -> list[int]:
        assert uri.startswith("server://mid/com.plexapp.plugins.library/library/metadata/")
        return [int(k) for k in uri.rsplit("/", 1)[1].split(",")]

    @staticmethod
    def _track(rk: int, item: int | None = None) -> str:
        title, artist = LIBRARY.get(rk, ("?", "?"))
        return _xml("Track", {"ratingKey": rk, "playlistItemID": item, "title": title, "grandparentTitle": artist})

    @staticmethod
    def _mc(inner: str = "", attrs: dict | None = None) -> httpx.Response:
        a = "".join(f" {k}={quoteattr(v)}" for k, v in (attrs or {}).items())
        return httpx.Response(200, text=f"<MediaContainer{a}>{inner}</MediaContainer>")


class FakeJellyfin:
    def __init__(self):
        self.requests: list[tuple[str, str]] = []
        self.lists: dict[str, dict] = {"pl-own": {"name": "🧭 From the 2020s", "ids": ["x"]}}  # made by hand in Jellyfin
        self.n = 0

    def handler(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path
        self.requests.append((req.method, path))
        assert req.headers.get("Authorization") == 'MediaBrowser Token="jf-secret"'
        if path == "/Users":
            return httpx.Response(200, json=[{"Id": "u1", "Name": "listener"}])
        if path == "/Users/u1/Items":
            return httpx.Response(200, json={"Items": [{"Id": k, "Name": p["name"], "Type": "Playlist"}
                                                       for k, p in self.lists.items()]})
        if path == "/Playlists" and req.method == "POST":
            body = json.loads(req.content)
            assert body["UserId"] == "u1" and body["MediaType"] == "Audio"
            self.n += 1
            pid = f"jfpl{self.n}"
            self.lists[pid] = {"name": body["Name"], "ids": list(body["Ids"])}
            return httpx.Response(200, json={"Id": pid})
        parts = path.strip("/").split("/")
        if parts[0] == "Playlists" and parts[1] in self.lists:
            p = self.lists[parts[1]]
            if parts[2:] == ["Items"] and req.method == "GET":
                return httpx.Response(200, json={"Items": [{"Id": i, "Name": f"item {i[-2:]}"} for i in p["ids"]]})
            if len(parts) == 2 and req.method == "POST":
                p["ids"] = list(json.loads(req.content)["Ids"])
                return httpx.Response(204)
        if parts[0] == "Items" and req.method == "DELETE" and parts[1] in self.lists:
            del self.lists[parts[1]]
            return httpx.Response(204)
        return httpx.Response(404, json={"message": f"fake Jellyfin doesn't know {req.method} {path}"})


class FakeNavidrome:
    def __init__(self):
        self.requests: list[tuple[str, list]] = []
        self.lists: dict[str, dict] = {
            # made in NaviBeat by Ryan, with a title traqfreq also uses: never touched
            "nb1": {"name": "🎧 Daily mix", "comment": "", "owner": "listener", "songs": ["b1"]},
        }
        self.n = 0

    def handler(self, req: httpx.Request) -> httpx.Response:
        name = req.url.path.rsplit("/", 1)[1]
        pairs = [(k, unquote(v)) for k, v in parse_qsl(req.url.query.decode(), keep_blank_values=True)]
        q = parse_qs(req.url.query.decode(), keep_blank_values=True)
        self.requests.append((name, pairs))
        assert req.method == "GET" and q["u"] == ["listener"] and "nd-secret" not in str(req.url)
        ok = {"status": "ok", "version": "1.16.1", "type": "navidrome"}
        if name == "getPlaylists":
            return self._ok(ok | {"playlists": {"playlist": [
                {"id": k, "name": p["name"], "comment": p["comment"], "owner": p["owner"], "songCount": len(p["songs"])}
                for k, p in self.lists.items()]}})
        if name == "getPlaylist":
            p = self.lists.get(q["id"][0])
            if not p:
                return self._ok({"status": "failed", "error": {"code": 70, "message": "playlist not found"}})
            return self._ok(ok | {"playlist": {"id": q["id"][0], "name": p["name"],
                                               "entry": [{"id": s, "title": f"song {s}"} for s in p["songs"]]}})
        if name == "createPlaylist":
            self.n += 1
            pid = f"nd{self.n}"
            self.lists[pid] = {"name": q["name"][0], "comment": "", "owner": "listener", "songs": q.get("songId", [])}
            return self._ok(ok | {"playlist": {"id": pid, "name": q["name"][0]}})
        if name == "updatePlaylist":
            p = self.lists[q["playlistId"][0]]
            if "comment" in q:
                p["comment"] = q["comment"][0]
            out = {int(i) for i in q.get("songIndexToRemove", [])}
            p["songs"] = [s for i, s in enumerate(p["songs"]) if i not in out] + q.get("songIdToAdd", [])
            return self._ok(ok)
        if name == "deletePlaylist":
            del self.lists[q["id"][0]]
            return self._ok(ok)
        return httpx.Response(404)

    @staticmethod
    def _ok(body: dict) -> httpx.Response:
        return httpx.Response(200, json={"subsonic-response": body})


def calls(fake, *names) -> list:
    """The recorded requests whose name (Navidrome) or method (Plex, Jellyfin) is one of ``names``."""
    return [r for r in fake.requests if r[0] in names]


class FakePlexAlbums:
    """T40: a stand-in Plex for Fix in Plex: the fixture's albums (invented) with their genres and the genre field's
    lock, answering GET /library/metadata/{key} and plexapi's edit, PUT /library/sections/{id}/all. Each request is
    recorded with its fields, so a test can say exactly what was sent."""
    SECTION = 3

    def __init__(self, albums: dict[int, list[str]]):
        self.requests: list[tuple[str, str, dict]] = []
        self.albums = {k: {"title": f"Album {k}", "genres": list(g), "locked": False} for k, g in albums.items()}
        self.tracks = {101: "Westkreuz"}  # a track: Fix in Plex must never edit one
        self.fail: str | None = None  # "write": every write answers 500

    def handler(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path
        q = parse_qsl(req.url.query.decode(), keep_blank_values=True)
        self.requests.append((req.method, path, dict(q)))
        assert req.headers.get("X-Plex-Token") == "plex-secret" and "plex-secret" not in str(req.url)
        if req.method != "GET" and self.fail == "write":
            return httpx.Response(500, text="Plex fell over")
        if req.method == "GET" and path.startswith("/library/metadata/"):
            key = int(path.rsplit("/", 1)[1])
            if key in self.tracks:
                return FakePlex._mc(_xml("Track", {"ratingKey": key, "type": "track", "title": self.tracks[key],
                                                   "librarySectionID": self.SECTION}))
            a = self.albums.get(key)
            if a is None:
                return httpx.Response(404)
            inner = "".join(_xml("Genre", {"tag": g}) for g in a["genres"])
            inner += _xml("Field", {"locked": 1, "name": "genre"}) if a["locked"] else ""
            return FakePlex._mc(f'<Directory ratingKey="{key}" type="album" title={quoteattr(a["title"])} '
                                f'librarySectionID="{self.SECTION}">{inner}</Directory>')
        if req.method == "PUT" and path == f"/library/sections/{self.SECTION}/all":
            fields = dict(q)
            assert fields.get("type") == "9"
            a = self.albums[int(fields["id"])]
            if "genre[].tag.tag-" in fields:
                gone = {unquote(t) for t in fields["genre[].tag.tag-"].split(",")}
                a["genres"] = [g for g in a["genres"] if g not in gone]
            else:
                tags = sorted(((int(k[6:k.index("]")]), v) for k, v in fields.items() if k.startswith("genre[")))
                a["genres"] = [v for _, v in tags]
            if "genre.locked" in fields:
                a["locked"] = fields["genre.locked"] == "1"
            return httpx.Response(200)
        return httpx.Response(400, text=f"fake Plex doesn't know {req.method} {path}")
