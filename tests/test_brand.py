"""T31c: the jimbo-ui config page's saved look lives in traqfreq's own data folder, never in jimbo-dj's database."""

from fastapi.testclient import TestClient

from traqfreq.app import create_app
from traqfreq.settings import Settings


def _client(tmp_path):
    s = Settings(data_dir=tmp_path / "data", legacy_db=None, port=4492, host="127.0.0.1", web_dir=tmp_path / "dist")
    return TestClient(create_app(s))


def test_theme_defaults_saves_and_resets(tmp_path):
    c = _client(tmp_path)
    assert c.get("/api/theme").json() == {"theme": {}, "faviconUrl": None}
    theme = {"accent": "#F0D722", "background": "#111111", "motif": "squares", "fonts": {"headings": "inter"}}
    assert c.put("/api/theme", json={"theme": theme}).json() == {"theme": theme}
    assert c.get("/api/theme").json()["theme"] == theme
    assert (tmp_path / "data" / "brand" / "theme.json").is_file()
    assert c.delete("/api/theme").json() == {"ok": True}
    assert c.get("/api/theme").json()["theme"] == {}


def test_theme_refuses_bad_colours(tmp_path):
    c = _client(tmp_path)
    r = c.put("/api/theme", json={"theme": {"accent": "yellow", "background": "#111111"}})
    assert r.status_code == 400 and "#RRGGBB" in r.json()["detail"]
    assert c.put("/api/theme", json={"theme": {"accent": "#F0D722"}}).status_code == 400
    assert c.put("/api/theme", json=["nope"]).status_code == 400
    assert c.get("/api/theme").json()["theme"] == {}


def test_favicon_upload_replace_and_remove(tmp_path):
    c = _client(tmp_path)
    assert c.get("/api/brand/favicon").status_code == 404
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"/>'
    assert c.put("/api/brand/favicon", content=svg, headers={"content-type": "image/svg+xml"}).json() == {"ok": True}
    url = c.get("/api/theme").json()["faviconUrl"]
    assert url.startswith("/api/brand/favicon?v=")
    r = c.get(url)
    assert r.content == svg and r.headers["content-type"].startswith("image/svg+xml")
    c.put("/api/brand/favicon", content=b"\x89PNG", headers={"content-type": "image/png"})
    assert c.get("/api/brand/favicon").headers["content-type"] == "image/png"
    assert not (tmp_path / "data" / "brand" / "favicon.svg").exists()
    assert c.delete("/api/brand/favicon").json() == {"ok": True}
    assert c.get("/api/theme").json()["faviconUrl"] is None


def test_favicon_refuses_other_types_and_large_files(tmp_path):
    c = _client(tmp_path)
    assert c.put("/api/brand/favicon", content=b"x", headers={"content-type": "text/html"}).status_code == 400
    big = b"0" * 1_000_001
    assert c.put("/api/brand/favicon", content=big, headers={"content-type": "image/png"}).status_code == 400
