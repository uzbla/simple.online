"""Strategiya qoidasini yozish uchun umumiy qurilma va yordamchilar.

Har bir strategiya faqat BUY tomonini yozadi. SELL xuddi shu qoidani narxi
ko'zguda aks etgan bozorga qo'llab olinadi (qarang: signals.build). Shuning uchun
bu yerda narxga bo'lish yoki "narx noldan katta" deb hisoblash mumkin emas.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Union

import numpy as np

from . import sessions
from .bars import DAY, Bars, Market, align, previous
from .indicators import highest, lowest, shift

BUF = 0.15  # SL va stop-orderlarga qo'shiladigan zaxira, ATR ulushi (qo'llanma: 0.1-0.2)

When = Union[np.ndarray, Callable[[int], int], None]


@dataclass
class Setup:
    """BUY rejasi. Har massivning i-elementi i-sham yopilgan paytga tegishli."""

    signal: np.ndarray
    sl: np.ndarray
    stop: np.ndarray | None = None  # BUY stop narxi; yo'q bo'lsa bozor narxida kiriladi
    valid: int = 1  # kutuvchi order necha sham kutadi
    until: When = None  # yoki aniq qaysi vaqtgacha kutadi
    tp: np.ndarray | None = None  # oxirgi nishon, narx
    tp_r: float | None = None  # oxirgi nishon, R da. Ikkalasi berilsa uzoqrog'i olinadi
    tp1: np.ndarray | None = None  # yarmi yopiladigan birinchi nishon
    tp1_r: float | None = None
    trail: np.ndarray | None = None  # SL shu narxgacha ko'tariladi (pastga tushmaydi)
    trail_after_tp1: bool = False
    exit: np.ndarray | None = None  # shu sham yopilganda chiqiladi
    close_at: When = None  # savdo shu vaqtdan qoldirilmaydi


@dataclass(frozen=True)
class Spec:
    sid: int
    name: str
    group: str
    tfs: tuple[str, ...]
    rule: str  # BUY sharti, o'zbekcha
    plan: str  # SL, TP va chiqish
    fn: Callable[[Market, Bars], Setup] = field(repr=False)
    regime: str | None = None  # "trend" yoki "yon": bozor holati filtri
    sides: tuple[int, ...] = (1, -1)


GROUPS = {
    "A": "Trend",
    "B": "Pullback",
    "C": "Breakout",
    "D": "Range, o'rtachaga qaytish",
    "E": "Price action",
    "F": "Smart Money",
    "G": "Divergensiya va hajm",
    "H": "Skalping",
    "I": "Tizimli",
}

STRATEGIES: dict[int, Spec] = {}


def strategy(sid: int, name: str, group: str, tfs: str, rule: str, plan: str, *,
             regime: str | None = None, sides=(1, -1)):
    def register(fn):
        STRATEGIES[sid] = Spec(sid, name, group, tuple(tfs.split()), rule, plan, fn, regime, tuple(sides))
        return fn

    return register


# --- sham shakllari --------------------------------------------------------


def green(b: Bars):
    return b.c > b.o


def pin(b: Bars):
    """Pastki soyasi tanasidan 2 barobar uzun, tanasi yuqori uchdan birida."""
    low_body = np.minimum(b.o, b.c)
    size = b.h - b.l
    return (size > 0) & (low_body - b.l >= 2 * np.abs(b.c - b.o)) & (low_body >= b.h - size / 3)


def engulfing(b: Bars):
    """Yashil sham tanasi oldingi qizil sham tanasini to'liq yopadi."""
    po, pc = shift(b.o, 1), shift(b.c, 1)
    return green(b) & (pc < po) & (b.o <= pc) & (b.c >= po) & (b.c - b.o > po - pc)


def confirm(b: Bars):
    return pin(b) | engulfing(b)


# --- darajalar --------------------------------------------------------------


def swing_low(b: Bars, bars: int = 5):
    """Oxirgi aniq past nuqta: tasdiqlangan fraktal yoki undan keyingi pastroq narx."""
    return np.fmin(b.pivots(2, 2).lo1, lowest(b.l, bars))


def below(level, b: Bars, k: float = BUF):
    return level - k * b.atr()


def above(level, b: Bars, k: float = 0.05):
    return level + k * b.atr()


def prev_day(m: Market, b: Bars):
    d = m.get("D1")
    return previous(d.h, d, b), previous(d.l, d, b), previous(d.c, d, b)


def day_atr(m: Market, b: Bars):
    """Kechagi kungacha bo'lgan D1 ATR."""
    d = m.get("D1")
    return previous(d.atr(), d, b)


def from_higher(m: Market, b: Bars, tf: str, fn):
    """Katta taymfreymdagi qiymatni (yoki shartni) kichigiga ko'chiradi."""
    high = m.get(tf)
    return align(fn(high), high, b)


def day_trend_up(m: Market, b: Bars):
    """D1 trend yuqoriga: kun yopilishi EMA50 dan yuqorida."""
    return from_higher(m, b, "D1", lambda d: d.c > d.ema(50)) == 1


def trend_up(b: Bars):
    return (b.ema(50) > b.ema(200)) & (b.c > b.ema(200))


def at_support(m: Market, b: Bars, low=None):
    """Sham pasti ma'lum darajaga tegib, uning ustida yopilgan: oxirgi tepa-pastlar,
    kechagi va o'tgan haftadagi past narx."""
    low = b.l if low is None else low
    a = b.atr()
    p = b.pivots(5, 5)
    levels = [p.lo1, p.lo2, previous(m.get("W1").l, m.get("W1"), b)]
    if b.tf != "D1":
        levels.append(prev_day(m, b)[1])
    near = [(low <= x + 0.3 * a) & (low >= x - 0.6 * a) & (b.c > x) for x in levels]
    return np.logical_or.reduce(near)


# --- kun ichidagi oraliqlar --------------------------------------------------


def week(b: Bars):
    return (b.day + 3) // 7


def _segments(group):
    cuts = np.flatnonzero(group[1:] != group[:-1]) + 1
    return zip(np.concatenate(([0], cuts)), np.concatenate((cuts, [len(group)])))


def first_in(cond, group):
    """Har guruhda (kun, hafta) shart birinchi marta bajarilgan sham."""
    out = np.zeros(len(cond), bool)
    hits = np.flatnonzero(cond)
    if len(hits):
        g = group[hits]
        out[hits[np.concatenate(([True], g[1:] != g[:-1]))]] = True
    return out


def group_open(b: Bars, group):
    """Guruhdagi birinchi shamning o'rni."""
    first = np.concatenate(([True], group[1:] != group[:-1]))
    return np.maximum.accumulate(np.where(first, np.arange(len(b)), 0))


def day_open(b: Bars):
    return b.o[group_open(b, b.day)]


def running_low(b: Bars, group, where):
    """Guruh ichida `where` shartidagi shamlarning shu paytgacha eng past narxi."""
    x = np.where(where, b.l, np.inf)
    for i, j in _segments(group):
        x[i:j] = np.minimum.accumulate(x[i:j])
    return np.where(np.isfinite(x), x, np.nan)


def window(b: Bars, start, end):
    """Har kunning [start, end) oralig'idagi High va Low. Oraliq tugaguncha NaN."""
    inside = (b.t >= start) & (b.end <= end)
    hi, lo = np.full(len(b), np.nan), np.full(len(b), np.nan)
    if not inside.any():
        return hi, lo
    group = b.day
    for i, j in _segments(group):
        part = inside[i:j]
        need = (int(end[i]) - int(start[i])) // int(b.end[i] - b.t[i])
        if part.sum() < 0.6 * need:  # shamlar yetishmasa diapazonga ishonilmaydi
            continue
        hi[i:j], lo[i:j] = b.h[i:j][part].max(), b.l[i:j][part].min()
    ready = b.end >= end
    return np.where(ready, hi, np.nan), np.where(ready, lo, np.nan)


def midnight(b: Bars):
    return b.day * DAY


def asia_range(b: Bars):
    """05:00-12:00 Toshkent = 00:00-07:00 UTC."""
    d = midnight(b)
    return window(b, d, d + 7 * 3600)


def after(b: Bars, start, hours: float):
    """Sham start dan keyin yopilgan va hours soat ichida."""
    return (b.end > start) & (b.end <= start + int(hours * 3600))


def busy_hours(b: Bars):
    """London va Nyu-York soatlari."""
    d = midnight(b)
    return (b.end > sessions.london_open(d)) & (b.end <= sessions.comex_open(d) + 7 * 3600)


# --- shakllar ----------------------------------------------------------------


def since_low(b: Bars, idx):
    """idx-shamdan hozirgacha bo'lgan eng past narx."""
    low = b.l.tolist()
    out, prev, cur = np.full(len(b), np.nan), -1, np.nan
    for i, k in enumerate(np.asarray(idx).tolist()):
        if k < 0:
            continue
        cur = min(low[k: i + 1]) if k != prev else min(cur, low[i])
        out[i], prev = cur, k
    return out


def neckline(b: Bars, p):
    """Oxirgi ikki past nuqta orasidagi eng yuqori narx."""
    out = np.full(len(b), np.nan)
    pair = np.stack([p.lo2_i, p.lo1_i])
    change = np.concatenate(([True], (pair[:, 1:] != pair[:, :-1]).any(axis=0)))
    starts = np.flatnonzero(change)
    for i, j in zip(starts, np.concatenate((starts[1:], [len(b)]))):
        a, z = pair[:, i]
        if a >= 0:
            out[i:j] = b.h[a: z + 1].max()
    return out


def fresh(cond):
    """Shart endigina bajarildi."""
    return cond & ~shift(cond, 1)


def break_of(b: Bars, level):
    """Sham daraja ustida yopildi, oldingisi esa undan pastda edi."""
    return (b.c > level) & (shift(b.c, 1) <= level)


def chandelier(b: Bars, n: int, k: float):
    return highest(b.h, n) - k * b.atr()
