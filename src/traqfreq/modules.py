"""T45: module switches on SETUP (docs/specs/p7-new-modules.md, "Built in T45").

Until T45 a module was on only when ``TRAQFREQ_MODULES`` named it. P7's modules get a switch on SETUP, with a reason,
starting with DISCOVER (``SWITCHABLE``); MIXES and FETCH join when they're built. **Off by default.** A module's row
in ``modules`` (library.sqlite) decides once it has one; without a row ``TRAQFREQ_MODULES`` decides, as before. Each
switch is a ``runs`` row (``module_switch``) with what it was and how to switch it back. A module switched off keeps
everything it holds: its pages are gone from the nav (L2) and its jobs keep running on the scheduler (they have their
own switches).
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from urllib.parse import quote

from . import own
from .settings import CORE, MODULES, NAMES, Settings

SWITCHABLE = ("D",)  # T45: DISCOVER; MIXES and FETCH when they're built
JOB = "module_switch"


class Refused(ValueError):
    """The switch was refused: the reason says why. Nothing was written."""


def _rows(data_dir: Path) -> dict[str, dict]:
    """Every row of ``modules`` (empty when there's no file or table yet: reading never creates them)."""
    p = own.path(data_dir)
    if not p.is_file():
        return {}
    con = sqlite3.connect(f"file:{quote(str(p.resolve()))}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'modules'").fetchone():
            return {}
        return {r["id"]: dict(r) for r in con.execute("SELECT * FROM modules")}
    finally:
        con.close()


def on(settings: Settings, rows: dict | None = None) -> frozenset[str]:
    """The modules switched on: core ones always, a switchable one by its row (else TRAQFREQ_MODULES), the rest by
    TRAQFREQ_MODULES."""
    rows = _rows(settings.data_dir) if rows is None else rows
    out = set(settings.modules)
    for m in SWITCHABLE:
        if m in rows:
            (out.add if rows[m]["on"] else out.discard)(m)
    return frozenset(out | CORE)


def listing(settings: Settings) -> dict:
    rows = _rows(settings.data_dir)
    now_on = on(settings, rows)
    out = []
    for m in MODULES:
        row = rows.get(m)
        out.append({"id": m, "on": m in now_on, "core": m in CORE, "switchable": m in SWITCHABLE,
                    "env": m in settings.modules, "set_at": row and row["set_at"], "set_reason": row and row["reason"]})
    return {"modules": out, "env": "TRAQFREQ_MODULES"}


def switch(settings: Settings, module: str, turn_on: bool, reason: str) -> dict:
    """Switch one module on or off with a reason; logged in ``runs`` (``module_switch``) with how to switch it back."""
    t0 = time.time()
    m = module.strip().upper()
    m = {v: k for k, v in NAMES.items()}.get(m, m)
    if m not in MODULES:
        raise Refused(f"no module {module!r}")
    if m not in SWITCHABLE:
        raise Refused(f"{NAMES[m]} has no switch on SETUP" + (": it's always on" if m in CORE else
                                                              ": TRAQFREQ_MODULES decides"))
    if not (reason or "").strip():
        raise Refused("a reason is required")
    was = m in on(settings)
    con = own.connect(settings.data_dir)
    try:
        con.execute('INSERT INTO modules (id, "on", set_at, reason) VALUES (?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET '
                    '"on" = excluded."on", set_at = excluded.set_at, reason = excluded.reason',
                    (m, int(bool(turn_on)), t0, reason.strip()))
    finally:
        con.close()
    word, back = ("on", "off") if turn_on else ("off", "on")
    note = f"{NAMES[m]}: switched {word}" + ("" if was != bool(turn_on) else f" (it was already {word})") + "."
    run_id = own.log_run(settings.data_dir, JOB, t0, True, {"module": m, "on": bool(turn_on), "was": was}, note,
                         reason.strip(), f"Switch it {back} again: SETUP → Modules, or POST /api/modules/{m} "
                                         f"{{\"on\": {json.dumps(was)}, \"reason\": …}}.")
    return {"module": m, "on": bool(turn_on), "was": was, "run_id": run_id, "note": note}
