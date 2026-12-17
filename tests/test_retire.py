"""T75, P8: retiring jimbo-dj (docs/specs/p8-retire-jimbodj.md): the P8 gate, the retirement (archive, leftovers,
frozen gates), traqfreq reading library.sqlite alone with TRAQFREQ_LEGACY_DB unset, and the undo.

Only against the fixture from scripts/make_fixture.py (invented rows; ``build(analyzer=True, discover=True)`` so every
cut-over can be copied). The gates' own answers are stand-ins here (each gate has its own tests); ``gate_answers`` is
checked to answer from the app's endpoints without raising.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sqlite3
import time
from dataclasses import replace
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from conftest import ROOT
from traqfreq import backups, c6_gate, d_gate, legacy, own, retire
from traqfreq.app import create_app
from traqfreq.settings import Settings

REASON = "T75 test"
DAY = 86400


def _fixture():
    spec = importlib.util.spec_from_file_location("make_fixture", ROOT / "scripts/make_fixture.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _age(db, days: float) -> None:
    """jimbo-dj's file (and -wal, if any) last changed ``days`` ago: jimbo-dj off that long."""
    t = time.time() - days * DAY
    for suffix in ("", "-wal"):
        f = db.parent / (db.name + suffix)
        if f.exists():
            os.utime(f, (t, t))


PASSED = {gid: {"passed": True, "week": True, "checked_at": "now"} for gid, *_ in retire.GATES}


@pytest.fixture
def jd(tmp_path):
    return _fixture().build(tmp_path / "jimbodj.sqlite", analyzer=True, discover=True)


@pytest.fixture
def settings(jd, tmp_path):
    return Settings(data_dir=tmp_path / "data", legacy_db=jd, port=4492, host="127.0.0.1")


@pytest.fixture
def owned_all(settings, jd):
    for name in ("plex", "analysis", "playlists", "tags", "discover"):
        own.copy(jd, settings.data_dir, name, REASON)
    return settings


def _p5(settings):
    return retire.record_gate(settings, "p5", "p5_gate.py exit 0", {"passed": True, "trees": 10})


def _ready(settings, jd):
    _p5(settings)
    _age(jd, 8)


def test_gate_before_anything(settings):
    g = retire.gate(settings, {})
    assert g["passed"] is False and g["frozen"] is False
    checks = {c["id"]: c for c in g["checks"]}
    assert not checks["owned"]["passed"]
    assert {r["name"] for r in checks["owned"]["rows"]} == set(own.CUTOVERS)
    assert checks["off"]["passed"] is False and checks["off"]["days"] < 1  # the fixture was just made
    gates = {r["id"]: r for r in checks["gates"]["rows"]}
    assert set(gates) == {g for g, *_ in retire.GATES} | {"p5"}
    assert gates["c1"]["error"] == "not asked" and gates["p5"]["how"] == "by_hand" and not gates["p5"]["passed"]
    assert g["leftovers"] == {"mb_related": 1}


def test_gate_off_week_and_open(owned_all, jd):
    assert retire.jimbodj_off(jd, time.time())["passed"] is False
    _age(jd, 6.5)
    assert retire.jimbodj_off(jd, time.time())["passed"] is False
    _age(jd, 7.5)
    off = retire.jimbodj_off(jd, time.time())
    assert off["passed"] is True and off["open"] is False and off["days"] >= 7
    shm = jd.parent / (jd.name + "-shm")
    shm.write_bytes(b"")  # a connection open on it: jimbo-dj running
    try:
        assert retire.jimbodj_off(jd, time.time())["passed"] is False
    finally:
        shm.unlink()
    assert retire.jimbodj_off(None, time.time())["error"]


def test_gate_passes_with_everything(owned_all, jd):
    _ready(owned_all, jd)
    g = retire.gate(owned_all, PASSED)
    assert g["passed"], [c for c in g["checks"] if not c["passed"]]
    failing = dict(PASSED, c2={"passed": False, "error": "no upload yet"})
    g = retire.gate(owned_all, failing)
    assert not g["passed"]
    assert [r["id"] for r in g["checks"][3]["rows"] if not r["passed"]] == ["c2"]


def test_record_gate_by_hand_only(owned_all):
    with pytest.raises(retire.RetireError, match="only be accepted"):  # a live gate is never recorded passed
        retire.record_gate(owned_all, "c1", REASON, {"passed": True})
    with pytest.raises(retire.RetireError, match="answer"):
        retire.record_gate(owned_all, "p5", REASON, None)
    rec = retire.record_gate(owned_all, "p5", REASON, {"passed": False})
    assert rec["passed"] is False
    assert _p5(owned_all)["passed"] is True  # the newest record counts
    assert own.runs(owned_all.data_dir, 5, retire.RECORD_JOB)[0]["counts"]["gate"] == "p5"


def test_record_p5_accepted_without_passing(owned_all, tmp_path):
    # P5 can't pass once jimbo-dj's data is frozen and traqfreq's moves on: Ryan accepts it, with the reason
    answer = {"passed": False, "trees": 10}
    rec = retire.record_gate(owned_all, "p5", "accepted: jimbo-dj frozen since 15 Dec", answer, accept=True)
    assert rec["passed"] is False and rec["accepted"] is True and rec["answer"] == answer
    row = next(r for c in retire.gate(owned_all, {})["checks"] if c["id"] == "gates" for r in c["rows"] if r["id"] == "p5")
    assert row["passed"] is True and row["accepted"] is True and row["record"]["accepted"] is True
    run = own.runs(owned_all.data_dir, 5, retire.RECORD_JOB)[0]
    assert run["counts"]["accepted"] is True and "accepted without passing" in run["note"]
    # a passing answer is a pass, not an acceptance; a newer record replaces it
    rec = retire.record_gate(owned_all, "p5", REASON, {"passed": True}, accept=True)
    assert rec["passed"] is True and rec["accepted"] is False
    # the command: --accept
    ans = tmp_path / "p5.json"
    ans.write_text(json.dumps(answer))
    with mock.patch.dict(os.environ, {"TRAQFREQ_DATA_DIR": str(owned_all.data_dir), "TRAQFREQ_SCHEDULER": "off"}):
        assert own.main(["gate-record", "p5", "--answer", str(ans), "--reason", REASON, "--accept"]) == 0
    assert retire.records(owned_all.data_dir)["p5"]["accepted"] is True


def test_accept_a_live_gate_that_cant_pass(owned_all):
    # c7's laptop restore can't match P5 once the library moves on after the backup: Ryan accepts c7, with the reason
    def row(answers):
        return next(r for c in retire.gate(owned_all, answers)["checks"] if c["id"] == "gates" for r in c["rows"]
                    if r["id"] == "c7")
    assert row({"c7": {"passed": False}})["passed"] is False
    with pytest.raises(retire.RetireError, match="only be accepted"):
        retire.record_gate(owned_all, "c7", REASON, None)
    with pytest.raises(retire.RetireError, match="no gate"):
        retire.record_gate(owned_all, "c9", REASON, None, accept=True)
    rec = retire.record_gate(owned_all, "c7", "P5 drifts after the 01:30 backup", None, accept=True)
    assert rec["accepted"] is True and rec["passed"] is False
    r = row({"c7": {"passed": False}})
    assert r["passed"] is True and r["accepted"] is True and r["record"]["reason"] == "P5 drifts after the 01:30 backup"
    # passing by itself, it is passed, not accepted
    r = row({"c7": {"passed": True}})
    assert r["passed"] is True and r["accepted"] is False and r["record"] is None
    # the command: no answer needed for a live gate
    with mock.patch.dict(os.environ, {"TRAQFREQ_DATA_DIR": str(owned_all.data_dir), "TRAQFREQ_SCHEDULER": "off"}):
        assert own.main(["gate-record", "c7", "--reason", REASON, "--accept"]) == 0
        assert own.main(["gate-record", "p5", "--reason", REASON, "--accept"]) != 0  # p5 still needs its answer


def test_gate_records_gets_its_column_on_an_older_file(owned_all):
    # a library.sqlite made before "accepted": the column is added on the next connection, old rows not accepted
    con = sqlite3.connect(own.path(owned_all.data_dir))
    con.execute("DROP TABLE gate_records")
    con.execute("CREATE TABLE gate_records (id INTEGER PRIMARY KEY AUTOINCREMENT, gate TEXT NOT NULL, at REAL NOT NULL, "
                "passed INTEGER NOT NULL, reason TEXT NOT NULL, answer TEXT)")
    con.execute("INSERT INTO gate_records (gate, at, passed, reason, answer) VALUES ('p5', 1, 0, 'old', NULL)")
    con.commit()
    con.close()
    assert retire.records(owned_all.data_dir)["p5"]["accepted"] is False


def test_retire_refused_until_gate(owned_all, jd):
    with pytest.raises(retire.RetireError, match="P8 gate hasn't passed"):
        retire.retire(owned_all, REASON, PASSED)  # jimbo-dj changed today, no p5
    assert own.retired(owned_all.data_dir) is None
    assert not list(backups.folder(owned_all.data_dir).glob(f"{retire.ARCHIVE}*"))
    log = own.status(owned_all.data_dir)["log"][0]
    assert log["name"] == retire.NAME and log["action"] == "refused"
    with pytest.raises(retire.RetireError, match="reason"):
        retire.retire(owned_all, " ", PASSED)


def test_retire_archives_freezes_and_reads_without_jimbodj(owned_all, jd, tmp_path):
    _ready(owned_all, jd)
    before_digest = _digest(jd)
    c = TestClient(create_app(owned_all))
    summary_before = c.get("/api/legacy/summary").json()
    overview_before = c.get("/api/history/overview").json()
    out = retire.retire(owned_all, REASON, PASSED)
    assert _digest(jd) == before_digest  # jimbo-dj's file never written
    assert out["retired"] and out["reads"] == "traqfreq" and out["reason"] == REASON
    # the archive: checked, manifest with sha256, every table's rows, not a day folder (never pruned)
    arc = out["archive"]
    folder = backups.folder(owned_all.data_dir) / arc["folder"]
    assert arc["folder"].startswith("jimbodj-final-") and arc["folder"] not in backups.ids(owned_all.data_dir)
    man = json.loads((folder / backups.MANIFEST).read_text())
    assert man["sha256"] == backups.sha256(folder / retire.ARCHIVE_FILE) and man["integrity"] == "ok"
    src = legacy.connect(jd)
    try:
        assert man["counts"] == backups.counts(src)
    finally:
        src.close()
    assert retire.archive_ok(owned_all.data_dir, arc["folder"])["ok"]
    # the leftovers copied and checked
    assert out["leftovers"]["mb_related"] == {"jimbodj": 1, "traqfreq": 1, "only_jimbodj": 0, "only_traqfreq": 0}
    # reading with TRAQFREQ_LEGACY_DB unset: library.sqlite alone, read-only, the same numbers
    s2 = replace(owned_all, legacy_db=None)
    conn = own.reader(None, s2.data_dir)
    try:
        dbs = {r[1]: r[2] for r in conn.execute("PRAGMA database_list")}
        assert dbs["main"].endswith(own.FILE) and dbs["own"] == dbs["main"] and str(jd) not in dbs.values()
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM tracks")
        assert conn.execute("SELECT COUNT(*) FROM mb_related").fetchone()[0] == 1
    finally:
        conn.close()
    c2 = TestClient(create_app(s2))
    assert c2.get("/api/health").json()["jimbodj_retired"] is True
    hist = c2.get("/api/history/listens", params={"import": 1})
    assert hist.status_code != 500 and "import needs" not in hist.text  # own.listens_import, as before
    assert c2.get("/api/legacy/summary").json()["measures"] == summary_before["measures"]
    def nocache(d):
        return {k: v for k, v in d.items() if k != "cache"}
    assert nocache(c2.get("/api/history/overview").json()) == nocache(overview_before)
    # gates and switch-off checks frozen
    fz = c6_gate.check(s2)
    assert fz["frozen"] is True and fz["passed"] is True
    assert d_gate.check(s2)["frozen"] is True
    st = c2.get("/api/cutovers").json()
    assert st["retired"]["reason"] == REASON
    assert all(x["switch_off"]["frozen"] for x in st["cutovers"])
    g = c2.get("/api/retire/gate").json()
    assert g["frozen"] is True and g["passed"] is True and g["retired"]["reason"] == REASON
    r = c2.get("/api/retire").json()
    assert r["retired"] and r["archive_check"]["ok"] and not r["legacy_db_set"]
    # no copy and no rollback any more
    with pytest.raises(own.CutoverError, match="retired"):
        own.rollback(s2.data_dir, "plex", REASON)
    with pytest.raises(retire.RetireError, match="already retired"):
        retire.retire(owned_all, REASON, PASSED)
    with pytest.raises(retire.RetireError, match="frozen"):
        _p5(owned_all)
    assert own.runs(s2.data_dir, 1, retire.JOB)[0]["undo"].startswith("traqfreq-cutover unretire")


def test_every_page_without_jimbodj(owned_all, jd):
    """Every GET endpoint without a path parameter answers without a server error once retired and
    TRAQFREQ_LEGACY_DB is unset (the pages read only library.sqlite)."""
    _ready(owned_all, jd)
    retire.retire(owned_all, REASON, PASSED)
    s2 = replace(owned_all, legacy_db=None)
    app = create_app(s2)
    c = TestClient(app, raise_server_exceptions=False)
    bad = []
    asked = 0
    for r in app.routes:
        path = getattr(r, "path", "")
        if not path.startswith("/api/") or "{" in path or "GET" not in (getattr(r, "methods", None) or ()):
            continue
        asked += 1
        res = c.get(path)
        if res.status_code >= 500:
            bad.append((path, res.status_code, res.text[:200]))
    assert asked > 50
    assert not bad, bad


def test_unretire_puts_back(owned_all, jd):
    _ready(owned_all, jd)
    out = retire.retire(owned_all, REASON, PASSED)
    back = retire.unretire(owned_all, "T75 undo test")
    assert back["retired"] is False and back["reads"] == "jimbodj"
    assert own.retired(owned_all.data_dir) is None
    conn = own.connect(owned_all.data_dir)
    try:
        names = own._tables_in(conn, "main")
    finally:
        conn.close()
    assert "mb_related" not in names and any(n.startswith("mb_related__rolled_back_") for n in names)
    assert (backups.folder(owned_all.data_dir) / out["archive"]["folder"]).is_dir()  # the archive is kept
    with pytest.raises(legacy.LegacyDBMissing):
        own.reader(None, owned_all.data_dir)
    assert c6_gate.check(owned_all).get("frozen") is None
    with pytest.raises(retire.RetireError, match="isn't retired"):
        retire.unretire(owned_all, REASON)
    again = retire.retire(owned_all, "again", PASSED)  # a second retirement, a second archive folder
    assert again["retired"] and again["archive"]["folder"] != out["archive"]["folder"]


def test_gate_answers_from_the_app(settings):
    app = create_app(settings)
    a = retire.gate_answers(app)
    assert set(a) == {g for g, *_ in retire.GATES}
    assert a["c1"]["passed"] is False and "isn't owned" in a["c1"]["error"]  # 409 before the copy
    assert "checks" in a["c6"]  # c6 answers before every copy


def test_command(owned_all, jd, monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("TRAQFREQ_DATA_DIR", str(owned_all.data_dir))
    monkeypatch.setenv("TRAQFREQ_LEGACY_DB", str(jd))
    monkeypatch.setenv("TRAQFREQ_SCHEDULER", "off")
    ans = tmp_path / "p5.json"
    ans.write_text(json.dumps({"passed": True}))
    assert own.main(["gate-record", "p5", "--answer", str(ans), "--reason", REASON]) == 0
    capsys.readouterr()
    assert own.main(["retire-gate"]) == 1  # the fixture's gates don't pass (no week, no Plex)
    assert "hasn't passed" in capsys.readouterr().out
    assert own.main(["retire", "--reason", REASON]) == 1
    assert "refused" in capsys.readouterr().out
    assert own.retired(owned_all.data_dir) is None


def test_p8_gate_script_reports_both(owned_all, jd, monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location("p8_gate", ROOT / "scripts/p8_gate.py")
    p8 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(p8)
    c = TestClient(create_app(owned_all))
    monkeypatch.setattr(p8, "from_url", lambda url: c.get("/api/retire/gate").json())
    assert p8.main(["--url", "http://traqfreq"]) == 1
    text = capsys.readouterr().out
    assert "2. jimbo-dj off for a week: NOT PASSED" in text and "p5 Same tracks as jimbo-dj" in text
    assert "mb_related (1 rows)" in text
    _ready(owned_all, jd)
    retire.retire(owned_all, REASON, PASSED)
    assert p8.main(["--url", "http://traqfreq"]) == 0
    text = capsys.readouterr().out
    assert "(frozen at retirement" in text and text.strip().endswith("PASSED")
