"""Yuklab olingan tarixni bitta faylda saqlash."""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np

from .bars import Bars, Market

COLUMNS = ("t", "end", "o", "h", "l", "c", "v", "spread")


def save(path: str | Path, market: Market, meta: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {f"{tf}_{x}": getattr(b, x) for tf, b in (("M5", market.m5), ("H1", market.h1)) for x in COLUMNS}
    half = path.with_suffix(".yozilmoqda")
    with open(half, "wb") as f:  # yarim yozilgan fayl eskisini buzmasin
        np.savez_compressed(f, meta=np.array(json.dumps(meta)), **data)
    os.replace(half, path)


def load(path: str | Path) -> tuple[Market, dict]:
    with np.load(path, allow_pickle=False) as z:
        bars = [Bars(tf, z[f"{tf}_t"], z[f"{tf}_end"], **{x: z[f"{tf}_{x}"] for x in COLUMNS[2:]})
                for tf in ("M5", "H1")]
        return Market(*bars), json.loads(str(z["meta"]))
