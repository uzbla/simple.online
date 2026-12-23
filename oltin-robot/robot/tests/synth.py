"""Sun'iy oltin bozori: testlar va panelni MT5'siz ko'rish uchun.

Bu haqiqiy narx emas. Undan strategiya foydasi haqida xulosa chiqarib bo'lmaydi.
"""
from __future__ import annotations

import numpy as np

from oltin_robot.bars import Bars, Market, resample
from oltin_robot.sessions import BREAK_START, NEW_YORK, _session, local_minute

START = 1_672_531_200  # 2023-01-01 UTC


def hafta_jadvali(t):
    """Bozor ochiq vaqtlar, bayramlarsiz: bayramlar ro'yxati o'zgarsa ham sun'iy narxlar o'zgarmasin."""
    day, minute = _session(t)
    return ((day + 3) % 7 < 5) & (minute < BREAK_START)


def make_m5(days: int, seed: int = 1, start: int = START, price: float = 2000.0) -> Bars:
    rng = np.random.default_rng(seed)
    t = np.arange(start, start + days * 86400, 300, dtype=np.int64)
    t = t[hafta_jadvali(t)]
    n = len(t)
    minute = local_minute(t, NEW_YORK)
    busy = np.where((minute >= 180) & (minute < 720), 1.5, 0.75)  # London va Nyu-York faolroq
    vol = 1.6 * busy
    drift = np.zeros(n)
    pull = np.zeros(n)
    i = 0
    while i < n:
        size = int(rng.integers(300, 2500))
        kind = rng.choice(["up", "down", "range", "squeeze"], p=[0.27, 0.23, 0.3, 0.2])
        part = slice(i, i + size)
        if kind in ("up", "down"):
            drift[part] = (1 if kind == "up" else -1) * rng.uniform(0.04, 0.14) * vol[part]
        elif kind == "range":
            pull[part] = rng.uniform(0.01, 0.04)
        else:
            vol[part] *= 0.45
            pull[part] = 0.02
        i += size
    noise = rng.standard_t(5, n) * 0.78 * vol
    c = np.empty(n)
    p = anchor = price
    for k, (d, e, r) in enumerate(zip(drift.tolist(), noise.tolist(), pull.tolist())):
        if r == 0:
            anchor = p
        p += d + e - r * (p - anchor)
        p = max(p, 300.0)
        c[k] = p
    gap = np.concatenate(([0], np.diff(t))) > 86400
    o = np.concatenate(([price], c[:-1])) + np.where(gap, rng.normal(0, 6, n), 0)
    wick = np.abs(rng.normal(0, 0.5, (2, n))) * vol
    h, l = np.maximum(o, c) + wick[0], np.minimum(o, c) - wick[1]
    v = np.maximum(1, (np.abs(noise) / vol + rng.gamma(4, 0.25, n)) * 180 * busy).round()
    spread = np.where((minute >= 1080) & (minute < 1110), 0.9, 0.24)
    r2 = lambda x: np.round(x, 2)
    o, c = r2(o), r2(c)
    return Bars("M5", t, o=o, h=np.maximum(r2(h), np.maximum(o, c)), l=np.minimum(r2(l), np.minimum(o, c)),
                c=c, v=v, spread=spread)


def make_market(years: float = 3, seed: int = 1) -> Market:
    m5 = make_m5(int(365 * years), seed)
    return Market(m5, resample(m5, "H1"))
