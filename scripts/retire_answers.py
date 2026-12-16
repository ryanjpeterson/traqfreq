"""Writes web/src/pages/retire.answers.json (T75, P8): SETUP's "Retiring jimbo-dj" card on the fixture (invented rows),
never a real server.

Before: every cut-over copied, jimbo-dj's file changed today, no P5 record: the retirement state and the P8 gate (each
gate asked through the app). After: the file aged 8 days, P5 recorded by hand, the gates' answers stood in as passed (each
gate's own answers are its own tests'), retired, then read with TRAQFREQ_LEGACY_DB unset: the state and the frozen gate.
Paths are made relative so no temporary folder leaks into the answers. Run: uv run python scripts/retire_answers.py"""
import json
import os
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from fastapi.testclient import TestClient  # noqa: E402

from conftest import _load_make_fixture  # noqa: E402
from traqfreq import own, retire  # noqa: E402
from traqfreq.app import create_app  # noqa: E402
from traqfreq.settings import Settings  # noqa: E402

REASON = "jimbo-dj off for a week, every gate passed"


def scrub(v, d: str):
    if isinstance(v, dict):
        return {k: scrub(x, d) for k, x in v.items()}
    if isinstance(v, list):
        return [scrub(x, d) for x in v]
    if isinstance(v, str):
        return v.replace(d + "/data/", "").replace(d + "/", "")
    return v


with tempfile.TemporaryDirectory() as d:
    d = str(Path(d).resolve())
    os.environ["TRAQFREQ_MUSICBRAINZ"] = "0"
    db = _load_make_fixture().build(Path(d) / "jimbodj.sqlite", analyzer=True, discover=True)
    s = Settings(data_dir=Path(d) / "data", legacy_db=db, port=4492, host="127.0.0.1")
    for name in ("plex", "analysis", "playlists", "tags", "discover"):
        own.copy(db, s.data_dir, name, f"cut-over {name}")
    c = TestClient(create_app(s))
    out = {"before": {"state": c.get("/api/retire").json(), "gate": c.get("/api/retire/gate").json()}}
    t = time.time() - 8 * 86400
    os.utime(db, (t, t))
    retire.record_gate(s, "p5", "p5_gate.py exit 0 before jimbo-dj stopped", {"passed": True})
    retire.retire(s, REASON, {g: {"passed": True, "week": True} for g, *_ in retire.GATES})
    c2 = TestClient(create_app(replace(s, legacy_db=None)))
    out["after"] = {"state": c2.get("/api/retire").json(), "gate": c2.get("/api/retire/gate").json()}
    text = json.dumps(scrub(out, d), indent=2, ensure_ascii=False)
    assert d not in text
assert "/tmp" not in text and "/var/folders" not in text
(ROOT / "web/src/pages/retire.answers.json").write_text(text + "\n")
print("wrote web/src/pages/retire.answers.json")
