"""Shamlar va taymfreymlar.

Robot brokerdan faqat M5 va H1 shamlarni oladi, qolganini o'zi yig'adi. Shunda
jonli savdo ham, backtest ham aynan bir xil shamlarni ko'radi.
"""
from __future__ import annotations

import numpy as np

from . import indicators as ind

DAY = 86400
TF_SEC = {"M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": DAY, "W1": 7 * DAY}


def trading_day(t):
    """Savdo kuni raqami. Yakshanba kechqurungi shamlar dushanbaga qo'shiladi,
    aks holda 1-2 soatlik yakshanba "kechagi kun" bo'lib qoladi."""
    day = np.asarray(t) // DAY
    weekday = (day + 3) % 7  # dushanba = 0
    return day + np.where(weekday == 6, 1, np.where(weekday == 5, 2, 0))


class Bars:
    """Yopilgan shamlar ustunlari. t - ochilish, end - yopilish vaqti."""

    def __init__(self, tf, t, end=None, *, o, h, l, c, v=None, spread=None):
        self.tf = tf
        self.t = np.asarray(t, dtype=np.int64)
        self.end = self.t + TF_SEC[tf] if end is None else np.asarray(end, dtype=np.int64)
        self.o, self.h, self.l, self.c = (np.asarray(x, dtype=float) for x in (o, h, l, c))
        n = len(self.t)
        self.v = np.ones(n) if v is None else np.asarray(v, dtype=float)
        self.spread = np.zeros(n) if spread is None else np.asarray(spread, dtype=float)
        self._memo: dict = {}

    def __len__(self):
        return len(self.t)

    def __getitem__(self, s: slice) -> "Bars":
        return Bars(self.tf, self.t[s], self.end[s], o=self.o[s], h=self.h[s], l=self.l[s],
                    c=self.c[s], v=self.v[s], spread=self.spread[s])

    def head(self, n: int) -> "Bars":
        return self[:n]

    def mirror(self) -> "Bars":
        """Narxi ko'zguda aks etgan shamlar: o'sish pasayishga aylanadi."""
        if "mirror" not in self._memo:
            m = Bars(self.tf, self.t, self.end, o=-self.o, h=-self.l, l=-self.h, c=-self.c,
                     v=self.v, spread=self.spread)
            m._memo["mirror"] = self
            self._memo["mirror"] = m
        return self._memo["mirror"]

    def memo(self, key, fn):
        if key not in self._memo:
            self._memo[key] = fn()
        return self._memo[key]

    # Tez-tez ishlatiladigan indikatorlar, bir marta hisoblanadi
    @property
    def day(self):
        return self.memo("day", lambda: trading_day(self.t))

    def sma(self, n):
        return self.memo(("sma", n), lambda: ind.sma(self.c, n))

    def ema(self, n):
        return self.memo(("ema", n), lambda: ind.ema(self.c, n))

    def hma(self, n):
        return self.memo(("hma", n), lambda: ind.hma(self.c, n))

    def atr(self, n=14):
        return self.memo(("atr", n), lambda: ind.atr(self.h, self.l, self.c, n))

    def adx(self, n=14):
        return self.memo(("adx", n), lambda: ind.adx(self.h, self.l, self.c, n))

    def rsi(self, n=14):
        return self.memo(("rsi", n), lambda: ind.rsi(self.c, n))

    def macd(self):
        return self.memo("macd", lambda: ind.macd(self.c))

    def stoch(self, n=14, slowing=3, d=3):
        return self.memo(("stoch", n, slowing, d), lambda: ind.stoch(self.h, self.l, self.c, n, slowing, d))

    def bollinger(self, n=20, k=2.0):
        return self.memo(("bb", n, k), lambda: ind.bollinger(self.c, n, k))

    def keltner(self, n=20, k=2.0):
        return self.memo(("kc", n, k), lambda: ind.keltner(self.h, self.l, self.c, n, k))

    def pivots(self, left=2, right=2) -> ind.Pivots:
        return self.memo(("piv", left, right), lambda: ind.pivots(self.h, self.l, left, right))

    def day_vwap(self):
        return self.memo("vwap", lambda: ind.vwap(self.h, self.l, self.c, self.v, self.day))

    def week_vwap(self):
        return self.memo("wvwap", lambda: ind.vwap(self.h, self.l, self.c, self.v, (self.day + 3) // 7))


def resample(b: Bars, tf: str, now: int | None = None) -> Bars:
    """Kichik shamlardan kattasini yig'adi. Hali yopilmagan oxirgi sham kirmaydi."""
    if len(b) == 0:
        empty = np.array([])
        return Bars(tf, empty, o=empty, h=empty, l=empty, c=empty)
    sec = TF_SEC[tf]
    if tf == "D1":
        key = trading_day(b.t)
        opens, ends = key * DAY, (key + 1) * DAY
    elif tf == "W1":
        key = (trading_day(b.t) + 3) // 7
        opens, ends = (key * 7 - 3) * DAY, (key * 7 + 2) * DAY
    else:
        key = b.t // sec
        opens, ends = key * sec, (key + 1) * sec
    first = np.flatnonzero(np.concatenate(([True], key[1:] != key[:-1])))
    last = np.concatenate((first[1:], [len(b)])) - 1
    out = Bars(tf, opens[first], ends[first], o=b.o[first], c=b.c[last],
               h=np.maximum.reduceat(b.h, first), l=np.minimum.reduceat(b.l, first),
               v=np.add.reduceat(b.v, first), spread=b.spread[last])
    known = int(b.end[-1]) if now is None else max(now, int(b.end[-1]))
    return out if out.end[-1] <= known else out[:-1]


def align(values, higher: Bars, lower: Bars):
    """Katta taymfreym qiymatini kichigiga ko'chiradi: har shamga faqat shu paytda
    allaqachon yopilgan katta shamning qiymati tushadi."""
    idx = np.searchsorted(higher.end, lower.end, side="right") - 1
    out = np.full(len(lower), np.nan)
    ok = idx >= 0
    out[ok] = np.asarray(values, float)[idx[ok]]
    return out


def previous(values, higher: Bars, lower: Bars):
    """Har shamga undan oldingi savdo kunining (yoki haftasining) qiymati."""
    if higher.tf == "W1":
        own, keys = (lower.day + 3) // 7, (higher.t // DAY + 3) // 7
    else:
        own, keys = lower.day, higher.t // DAY
    idx = np.searchsorted(keys, own, side="left") - 1
    out = np.full(len(lower), np.nan)
    ok = idx >= 0
    out[ok] = np.asarray(values, float)[idx[ok]]
    return out


class Market:
    """Bitta belgi uchun hamma taymfreymlar."""

    FROM_M5 = ("M15", "M30")

    def __init__(self, m5: Bars | None, h1: Bars | None, now: int | None = None):
        self.m5, self.h1, self.now = m5, h1, now
        self._cache: dict[str, Bars] = {}
        self._mirror: Market | None = None

    def get(self, tf: str) -> Bars:
        if tf not in TF_SEC:
            raise KeyError(tf)
        if tf not in self._cache:
            base_name = "M5" if tf == "M5" or tf in self.FROM_M5 else "H1"
            base = self.m5 if base_name == "M5" else self.h1
            if base is None:
                raise ValueError(f"{tf} uchun {base_name} shamlari yuklanmagan")
            self._cache[tf] = base if tf == base_name else resample(base, tf, self.now)
        return self._cache[tf]

    def mirror(self) -> "Market":
        if self._mirror is None:
            m = Market(self.m5 and self.m5.mirror(), self.h1 and self.h1.mirror(), self.now)
            m._mirror = self
            self._mirror = m
        return self._mirror
