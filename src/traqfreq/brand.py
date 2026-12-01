"""The jimbo-ui config page's saved look (T31c): the app-wide theme and an uploaded favicon.

Stored only in traqfreq's own data folder (``<data>/brand/``), never in jimbo-dj's database. traqfreq has no sign-in
(jimbo-ui.json ``auth: none``), so anyone using the app may change the look, as on every page. Nothing here touches
music, listens or Plex.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

MAX_THEME_BYTES = 64_000
MAX_FAVICON_BYTES = 1_000_000
FAVICON_TYPES = {"image/svg+xml": "svg", "image/png": "png", "image/webp": "webp", "image/jpeg": "jpg"}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_COLOURS = ("accent", "background", "highlight", "support")


class BrandError(ValueError):
    """A theme or favicon that can't be saved; the message says why in plain words."""


def _dir(data_dir: Path) -> Path:
    return Path(data_dir) / "brand"


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def get_theme(data_dir: Path) -> dict:
    """The saved theme, or ``{}`` (the default look in brand.config.ts)."""
    f = _dir(data_dir) / "theme.json"
    if not f.is_file():
        return {}
    try:
        value = json.loads(f.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def set_theme(data_dir: Path, theme: object) -> dict:
    """Save a theme (a jimbo-ui ``Theme`` object). Colours must be #RRGGBB; the rest passes through as jimbo-ui wrote it."""
    if not isinstance(theme, dict):
        raise BrandError("A theme is an object with at least an accent and a background.")
    for k in _COLOURS:
        v = theme.get(k)
        if v is not None and not (isinstance(v, str) and _HEX.match(v)):
            raise BrandError(f"The {k} colour must look like #RRGGBB.")
    if not theme.get("accent") or not theme.get("background"):
        raise BrandError("A theme needs an accent and a background.")
    data = json.dumps(theme, ensure_ascii=False, sort_keys=True).encode()
    if len(data) > MAX_THEME_BYTES:
        raise BrandError("That theme is too large to save.")
    _write(_dir(data_dir) / "theme.json", data)
    return theme


def reset_theme(data_dir: Path) -> None:
    (_dir(data_dir) / "theme.json").unlink(missing_ok=True)


def favicon(data_dir: Path) -> tuple[Path, str] | None:
    """The uploaded favicon and its media type, or None (the built-in one)."""
    for media, ext in FAVICON_TYPES.items():
        f = _dir(data_dir) / f"favicon.{ext}"
        if f.is_file():
            return f, media
    return None


def favicon_url(data_dir: Path) -> str | None:
    found = favicon(data_dir)
    return f"/api/brand/favicon?v={int(found[0].stat().st_mtime)}" if found else None


def set_favicon(data_dir: Path, media: str, data: bytes) -> None:
    media = (media or "").split(";")[0].strip().lower()
    if media not in FAVICON_TYPES:
        raise BrandError("Upload an SVG, PNG, WebP or JPEG.")
    if not data:
        raise BrandError("That file is empty.")
    if len(data) > MAX_FAVICON_BYTES:
        raise BrandError("That file is over 1 MB. Upload one under 1 MB.")
    remove_favicon(data_dir)
    _write(_dir(data_dir) / f"favicon.{FAVICON_TYPES[media]}", data)


def remove_favicon(data_dir: Path) -> None:
    for ext in FAVICON_TYPES.values():
        (_dir(data_dir) / f"favicon.{ext}").unlink(missing_ok=True)
