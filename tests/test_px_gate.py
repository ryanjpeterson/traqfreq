"""PX TX5: the gate script (scripts/px_gate.py) on the fixture: its three checks pass, it says when it can't run,
and it only reads."""
import importlib.util
import io
import json
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("px_gate", ROOT / "scripts/px_gate.py")
GATE = importlib.util.module_from_spec(spec)
spec.loader.exec_module(GATE)


ROUTES = json.loads((ROOT / "web/src/test/px-routes.json").read_text())["routes"]


def _stand_in(client):
    """The deployed app: its API through the test client; its pages as served (tests have no web/dist)."""
    def get(url, path):
        assert url == "http://traqfreq.test"
        if not path.startswith("/api/"):
            return (200 if path in ROUTES else 404), None
        r = client.get(path)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, None
    return get


def test_gate_passes_on_the_fixture(client, monkeypatch):
    monkeypatch.setattr(GATE, "get", _stand_in(client))
    out = io.StringIO()
    with redirect_stdout(out):
        code = GATE.main(["--url", "http://traqfreq.test"])
    text = out.getvalue()
    assert code == 0, text
    assert text.rstrip().endswith("PASSED") and "1. crawl: passed" in text and "3. tags: passed" in text
    with redirect_stdout(io.StringIO()) as j:
        assert GATE.main(["--url", "http://traqfreq.test", "--json"]) == 0
    res = json.loads(j.getvalue())
    assert res["passed"] and [c["name"] for c in res["checks"]] == ["crawl", "numbers", "tags"]
    assert res["checks"][1]["checked"] > 100 and res["checks"][2]["checked"] > 10


def test_gate_fails_on_a_number_that_doesnt_add_up(client, monkeypatch):
    inner = _stand_in(client)

    def get(url, path):
        s, j = inner(url, path)
        if path == "/api/numbers/history.plays" and isinstance(j, dict):
            j = {**j, "adds_up": False}
        return s, j
    monkeypatch.setattr(GATE, "get", get)
    out = io.StringIO()
    with redirect_stdout(out):
        assert GATE.main(["--url", "http://traqfreq.test"]) == 1
    assert "2. numbers: NOT PASSED" in out.getvalue() and "/api/numbers/history.plays: value" in out.getvalue()


def test_gate_says_when_it_cant_run(monkeypatch):
    def down(url, path):
        raise OSError("connection refused")
    monkeypatch.setattr(GATE, "get", down)
    assert GATE.main(["--url", "http://traqfreq.test"]) == 2


def test_gate_script_is_read_only():
    src = (ROOT / "scripts/px_gate.py").read_text()
    assert src.count("urlopen(") == 1 and "method=" not in src and "data=" not in src and "Request(" not in src
