"""Strategiya qoidasidan tayyor savdo rejasi.

BUY uchun qoida o'zi, SELL uchun narxi ko'zguda aks etgan bozor hisoblanadi.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .bars import DAY, TF_SEC, Market, align
from .catalog import STRATEGIES
from .setups import Setup

MIN_SL_ATR = 0.5  # SL bundan yaqin bo'lsa, shovqin uni urib ketadi
TREND_ADX, RANGE_ADX = 20.0, 25.0


@dataclass(frozen=True)
class Idea:
    """Bitta savdo g'oyasi, haqiqiy narxlarda."""

    sid: int
    tf: str
    side: int  # 1 = BUY, -1 = SELL
    end: int  # signal bergan sham yopilgan vaqt
    price: float
    atr: float
    sl: float
    stop: float | None
    until: int | None
    tp: float | None
    tp_r: float | None
    tp1: float | None
    tp1_r: float | None
    close_at: int | None

    @property
    def key(self) -> str:
        return f"{self.sid}:{self.tf}"


def bars_later(end: int, seconds: int) -> int:
    """Hafta oxirini hisobga olmasdan keyingi vaqt: juma + 1 kun = dushanba."""
    t = end + seconds
    saturday = end + (5 - (end // DAY + 3) % 7) % 7 * DAY - end % DAY
    if saturday < end:
        saturday += 7 * DAY
    return t + 2 * DAY if t > saturday else t


@dataclass
class Signals:
    """Bitta strategiya, taymfreym va tomon uchun tayyor massivlar."""

    sid: int
    tf: str
    side: int
    end: np.ndarray
    price: np.ndarray
    atr: np.ndarray
    signal: np.ndarray
    sl: np.ndarray
    stop: np.ndarray | None
    tp: np.ndarray | None
    tp1: np.ndarray | None
    trail: np.ndarray | None
    exit: np.ndarray | None
    setup: Setup

    @property
    def key(self) -> str:
        return f"{self.sid}:{self.tf}"

    def row(self, t: int) -> int:
        """t paytida yopilgan oxirgi shamning o'rni."""
        return int(np.searchsorted(self.end, t, side="right")) - 1

    def idea(self, i: int) -> Idea:
        s, end = self.setup, int(self.end[i])
        price = lambda x: None if x is None or np.isnan(x[i]) else float(x[i])
        when = lambda x: None if x is None else int(x(end) if callable(x) else x[i])
        stop = price(self.stop)
        until = None
        if stop is not None:
            until = when(s.until) if s.until is not None else bars_later(end, s.valid * TF_SEC[self.tf])
        return Idea(self.sid, self.tf, self.side, end, float(self.price[i]), float(self.atr[i]), float(self.sl[i]),
                    stop, until, price(self.tp), s.tp_r, price(self.tp1), s.tp1_r, when(s.close_at))


def _one_side(spec, market: Market, tf: str, side: int, regime: bool) -> Signals:
    b = market.get(tf)
    s: Setup = spec.fn(market, b)
    a = b.atr()
    ref = b.c if s.stop is None else np.fmax(s.stop, b.c)
    sl = np.fmin(s.sl, ref - MIN_SL_ATR * a)
    ok = s.signal & ~np.isnan(s.sl) & (a > 0)
    if s.stop is not None:
        ok &= ~np.isnan(s.stop)
    for target, backup in ((s.tp, s.tp_r), (s.tp1, s.tp1_r)):
        if target is not None and backup is None:  # nishon narxdan nariroqda bo'lishi shart
            ok &= target > ref
    if regime and spec.regime:
        h4 = market.get("H4")
        adx = align(h4.adx()[0], h4, b)
        ok &= adx >= TREND_ADX if spec.regime == "trend" else adx <= RANGE_ADX
    real = lambda x: None if x is None else side * np.asarray(x, float)
    clean = lambda x: None if x is None else np.where(x > ref, x, np.nan)
    return Signals(spec.sid, tf, side, b.end, side * b.c, a, ok, real(sl), real(s.stop if s.stop is None else ref),
                   real(clean(s.tp)), real(clean(s.tp1)), real(s.trail), s.exit, s)


def build(market: Market, sid: int, tf: str, regime: bool = True) -> dict[int, Signals]:
    if any(len(market.get(x)) == 0 for x in ("H4", "D1")):  # bitta to'liq kun ham yo'q: hisoblaydigan narsa yo'q
        return {}
    spec = STRATEGIES[sid]
    return {side: _one_side(spec, market if side > 0 else market.mirror(), tf, side, regime) for side in spec.sides}
