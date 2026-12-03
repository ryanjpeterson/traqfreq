"""jimbo-dj's vectors.py ``Index``, whole (the CLAP and EffNet vectors with their meta), copied unchanged at 1d8a7cb for
T39's jobs: the mixes lean toward a taste (``profile``, ``similarity``) and re-clustering maps the vectors. The names
it uses (``META_COLS``, ``_EMB_Q``, ``_META_Q``, ``_norm``, ``_stamp``, ``_vectors``) are vendor/vectors.py's copies, the
same lines. vendor/vectors.py's own Index (meta only) stays what the pages use. jimbo-dj's shared, background-refreshed
index (``get``) is not copied: a job loads a fresh one (``get`` below, jimbo-dj's ``max_age=0``). Read-only."""
from __future__ import annotations

import json
import sqlite3
import time

import numpy as np

from .analyzer_version import ANALYZER_VERSION
from .vectors import _EMB_Q, _META_Q, META_COLS, _norm, _stamp, _vectors

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/vectors.py (Index)"

# --- src/jimbodj/vectors.py -------------------------------------------------------------------------------
class Index:
    def __init__(self, con: sqlite3.Connection):
        t0 = time.time()
        self.stamp = _stamp(con)
        clap, eff = _vectors(con.execute(_EMB_Q.format(extra=""), (ANALYZER_VERSION,)).fetchall())
        keys = sorted(set(clap) & set(eff))
        self.keys = np.array(keys, dtype=np.int64)
        self.pos = {k: i for i, k in enumerate(keys)}
        if keys:
            c = np.stack([clap[k] for k in keys]).astype(np.float32)
            e = np.stack([eff[k] for k in keys]).astype(np.float32)
            self.clap_mean, self.eff_mean = c.mean(0), e.mean(0)
            self.clap = _norm(c - self.clap_mean)
            self.eff = _norm(e - self.eff_mean).astype(np.float16)
        else:
            self.clap = np.zeros((0, 512), np.float32)
            self.eff = np.zeros((0, 1280), np.float16)
            self.clap_mean = np.zeros(512, np.float32)
            self.eff_mean = np.zeros(1280, np.float32)
        self.meta = {r[0]: dict(zip(META_COLS, r)) for r in con.execute(_META_Q.format(extra=""), (ANALYZER_VERSION,))}
        self.full_at = self.loaded_at = time.time()
        self.full_rows, self.grown_rows = len(keys), 0
        self.load_seconds = round(time.time() - t0, 2)

    def grown(self, con: sqlite3.Connection, stamp: tuple) -> "Index":
        """A copy with the tracks analysed since this one was made added (or replaced, if re-analysed),
        centred on this index's means. Much quicker than a full load: only the new rows are read."""
        t0 = time.time()
        since = self.stamp[1]
        extra = "AND a.analyzed_at >= ?"
        clap, eff = _vectors(con.execute(_EMB_Q.format(extra=extra), (ANALYZER_VERSION, since)).fetchall())
        new = sorted(set(clap) & set(eff))
        out = object.__new__(Index)
        out.__dict__.update(self.__dict__)
        out.stamp = stamp
        if new:
            c = _norm(np.stack([clap[k] for k in new]).astype(np.float32) - self.clap_mean)
            e = _norm(np.stack([eff[k] for k in new]).astype(np.float32) - self.eff_mean).astype(np.float16)
            old = np.array([k in self.pos for k in new])
            out.clap, out.eff = self.clap.copy() if old.any() else self.clap, self.eff.copy() if old.any() else self.eff
            if old.any():
                at = [self.pos[k] for k, o in zip(new, old) if o]
                out.clap[at], out.eff[at] = c[old], e[old]
            add = [k for k, o in zip(new, old) if not o]
            if add:
                out.keys = np.concatenate([self.keys, np.array(add, dtype=np.int64)])
                out.pos = {**self.pos, **{k: len(self.keys) + i for i, k in enumerate(add)}}
                out.clap = np.concatenate([out.clap, c[~old]])
                out.eff = np.concatenate([out.eff, e[~old]])
            out.grown_rows = self.grown_rows + len(add)
            meta_extra = "AND t.rating_key IN (SELECT value FROM json_each(?))"
            out.meta = {**self.meta, **{r[0]: dict(zip(META_COLS, r)) for r in con.execute(
                _META_Q.format(extra=meta_extra), (ANALYZER_VERSION, json.dumps(new)))}}
        out.loaded_at = time.time()
        out.load_seconds = round(time.time() - t0, 2)
        return out

    def __len__(self) -> int:
        return len(self.keys)

    def similarity(self, clap_vec: np.ndarray, eff_vec: np.ndarray, w_clap: float = 0.55) -> np.ndarray:
        """Blended cosine similarity of every track to the query vectors (already centred/normalised)."""
        if not len(self):
            return np.zeros(0, np.float32)
        sc = self.clap @ clap_vec
        se = np.empty(len(self), np.float32)
        q = eff_vec.astype(np.float32)
        for i in range(0, len(self), 8192):  # float16 → float32 in chunks
            se[i:i + 8192] = self.eff[i:i + 8192].astype(np.float32) @ q
        return w_clap * sc + (1 - w_clap) * se

    def profile(self, keys: list[int]) -> tuple[np.ndarray, np.ndarray]:
        """Mean direction of some tracks (a seed album or artist)."""
        idx = [self.pos[k] for k in keys if k in self.pos]
        if not idx:
            raise KeyError("none of these tracks have been analysed yet")
        c = self.clap[idx].mean(0)
        e = self.eff[idx].astype(np.float32).mean(0)
        return c / max(np.linalg.norm(c), 1e-9), e / max(np.linalg.norm(e), 1e-9)


# --- traqfreq's stand-in, not vendored --------------------------------------------------------------------
def get(con: sqlite3.Connection, max_age: float = 0) -> Index:  # noqa: ARG001 - jimbo-dj's max_age=0: load now
    return Index(con)
