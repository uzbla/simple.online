"""F guruh: Smart Money (68, 70, 71, 72, 75)."""
import numpy as np

from .. import sessions
from ..bars import align
from ..indicators import lowest, shift
from ..setups import (
    Setup,
    after,
    asia_range,
    below,
    day_trend_up,
    first_in,
    green,
    midnight,
    prev_day,
    running_low,
    strategy,
)


def _order_blocks(b, max_age=60):
    """BOS dan keyingi bullish order block: (pasti, tepasi, impuls cho'qqisi, raqami)."""
    p = b.pivots(3, 3)
    top, start = p.hi1.tolist(), p.hi1_i.tolist()  # impuls oxirgi High dan keyingi pastdan boshlanadi
    o, h, low, c = b.o.tolist(), b.h.tolist(), b.l.tolist(), b.c.tolist()
    out = np.full((4, len(b)), np.nan)
    zone, count, born, peak = None, 0, 0, np.nan
    for i in range(1, len(b)):
        if c[i] > top[i] and c[i - 1] <= top[i] and start[i] >= 0:
            j = min(range(start[i], i), key=low.__getitem__)
            red = next((k for k in range(j, max(j - 6, -1), -1) if c[k] < o[k]), None)
            if red is not None:
                zone, count, born, peak = (low[red], h[red]), count + 1, i, h[i]
        elif zone:
            peak = max(peak, h[i])
            if c[i] < zone[0] or i - born > max_age:
                zone = None
        if zone:
            out[:, i] = (*zone, peak, count)
    return out


@strategy(68, "BOS + order block", "F", "M15",
          "H1 da oxirgi High yorildi (BOS). Narx impuls oldidagi oxirgi qizil shamga (order block) birinchi marta qaytadi.",
          "SL order block ortida, TP oxirgi High, kamida 2R")
def order_block(m, b):
    h1 = m.get("H1")
    low, top, peak, number = (align(x, h1, b) for x in h1.memo("ob", lambda: _order_blocks(h1)))
    touch = (b.l <= top) & (b.c > low)
    signal = first_in(touch, np.nan_to_num(number, nan=-1)) & (peak > b.c)
    return Setup(signal, sl=below(low, b), tp=peak, tp_r=2)


def _after_sweep(b, swept, wait=12):
    """Low supurilgandan keyin oxirgi kichik High ustida yopilish (CHoCH)."""
    tops = b.pivots(2, 2).hi1.tolist()
    close, low = b.c.tolist(), b.l.tolist()
    signal, tip = np.zeros(len(b), bool), np.full(len(b), np.nan)
    left, level, ext = 0, np.nan, np.nan
    for i, hit in enumerate(swept.tolist()):
        if hit:
            left, level, ext = wait, tops[i], min(low[i], ext) if left else low[i]
        elif left:
            left, ext = left - 1, min(ext, low[i])
            if close[i] > level:
                signal[i], tip[i], left = True, ext, 0
    return signal, tip


@strategy(70, "Likvidlik supurilishi", "F", "M5 M15",
          "Narx kechagi Low, Osiyo Low yoki teng Low nuqtalar ostiga soya bilan tushib qaytadi, "
          "keyin oxirgi kichik High ustida yopiladi.",
          "SL soya uchi ortida, TP kechagi High, kamida 2R, kun oxirida yopiladi")
def liquidity_sweep(m, b):
    top, bottom, _ = prev_day(m, b)
    p = b.pivots(3, 3)
    equal = np.where(np.abs(p.lo1 - p.lo2) <= 0.1 * b.atr(), np.minimum(p.lo1, p.lo2), np.nan)
    swept = np.zeros(len(b), bool)
    for level in (bottom, asia_range(b)[1], equal):
        swept |= (b.l < level) & (b.c > level) & (shift(b.c, 1) > level)
    signal, tip = _after_sweep(b, swept)
    return Setup(signal, sl=below(tip, b), tp=top, tp_r=2, close_at=sessions.day_close)


@strategy(71, "Turtle soup", "F", "H4 D1",
          "Narx 20 shamlik Low ni yangilaydi (eskisi kamida 4 sham oldin bo'lgan) va eski Low ustiga qaytib yopiladi.",
          "SL yangi past nuqta ortida, TP 2R")
def turtle_soup(m, b):
    old = shift(lowest(b.l, 20), 1)
    aged = shift(lowest(b.l, 3), 1) > old
    under = (b.l < old) & aged
    same_bar = under & (b.c > old)
    next_bar = shift(under & (b.c <= old), 1) & (b.c > shift(old, 1))
    return Setup(same_bar | next_bar, sl=below(np.fmin(b.l, np.where(next_bar, shift(b.l, 1), b.l)), b), tp_r=2)


def _fvg(b, wait=20):
    """Oxirgi bullish FVG o'rtasiga birinchi qaytish."""
    a, up = b.atr().tolist(), green(b).tolist()
    h, low, c = b.h.tolist(), b.l.tolist(), b.c.tolist()
    signal, tip = np.zeros(len(b), bool), np.full(len(b), np.nan)
    gap = None  # (pasti, o'rtasi, SL uchun Low, muddati)
    for i in range(2, len(b)):
        if gap:
            floor, middle, base, until = gap
            if c[i] < floor or i > until:
                gap = None
            elif low[i] <= middle:
                signal[i], tip[i], gap = True, base, None
        if low[i] - h[i - 2] >= 0.3 * a[i] and up[i - 1]:
            gap = (h[i - 2], (h[i - 2] + low[i]) / 2, low[i - 2], i + wait)
    return signal, tip


@strategy(72, "Fair Value Gap (FVG)", "F", "M15 H1",
          "3 shamli o'sish impulsida bo'shliq qoladi, trend yuqoriga. Narx bo'shliq yarmiga qaytadi.",
          "SL birinchi sham uchi ortida, TP 2R")
def fair_value_gap(m, b):
    signal, tip = b.memo("fvg", lambda: _fvg(b))
    return Setup(signal & (b.ema(50) > b.ema(200)) & (b.c > b.ema(50)), sl=below(tip, b), tp_r=2)


@strategy(75, "Judas swing", "F", "M5 M15",
          "D1 trend yuqoriga. London ochilishidan keyingi 2 soatda Osiyo Low supuriladi "
          "va sham diapazon ichiga qaytib yopiladi.",
          "SL soxta yorilish uchi ortida, yarmi Osiyo High da, qolgani 3R da, kun oxirida yopiladi")
def judas_swing(m, b):
    hi, lo = asia_range(b)
    in_time = after(b, sessions.london_open(midnight(b)), 2)
    tip = running_low(b, b.day, in_time)
    signal = first_in(in_time & (tip < lo) & (b.c > lo), b.day) & day_trend_up(m, b)
    return Setup(signal, sl=below(tip, b), tp1=hi, tp_r=3, close_at=sessions.day_close)
