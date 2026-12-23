"""Qo'llanmadagi indikatorlar. Hammasi oddiy numpy massivlari bilan ishlaydi.

Qoida: i-shamdagi qiymat faqat i va undan oldingi shamlardan hisoblanadi.
Hisoblash uchun sham yetmasa, qiymat NaN bo'ladi.
"""
from __future__ import annotations

from typing import NamedTuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

NAN = float("nan")


# --- yordamchilar ---------------------------------------------------------


def _windowed(x, n, fn):
    x = np.asarray(x, float)
    out = np.full(len(x), NAN)
    if n <= len(x):
        out[n - 1:] = fn(sliding_window_view(x, n))
    return out


def shift(x, k: int):
    x = np.asarray(x)
    fill = False if x.dtype == bool else NAN
    out = np.full(len(x), fill, dtype=bool if x.dtype == bool else float)
    if k < len(x):
        out[k:] = x[: len(x) - k]
    return out


def highest(x, n):
    return _windowed(x, n, lambda w: w.max(axis=1))


def lowest(x, n):
    return _windowed(x, n, lambda w: w.min(axis=1))


def recent(cond, n: int):
    """Shart oxirgi n sham ichida (hozirgisi bilan) bajarilganmi."""
    cond = np.asarray(cond, bool)
    total = np.cumsum(cond)
    before = np.zeros(len(cond), dtype=total.dtype)
    before[n:] = total[:-n] if n < len(cond) else 0
    return total > before


def cross_up(a, b):
    a = np.asarray(a, float)
    b = np.broadcast_to(np.asarray(b, float), a.shape)
    out = np.zeros(len(a), bool)
    out[1:] = (a[1:] > b[1:]) & (a[:-1] <= b[:-1])
    return out


def cross_down(a, b):
    a = np.asarray(a, float)
    b = np.broadcast_to(np.asarray(b, float), a.shape)
    out = np.zeros(len(a), bool)
    out[1:] = (a[1:] < b[1:]) & (a[:-1] >= b[:-1])
    return out


def _smooth(x, n: int, k: float):
    """Birinchi n qiymat o'rtachasidan boshlanadigan silliqlash."""
    x = np.asarray(x, float)
    out = np.full(len(x), NAN)
    ok = np.flatnonzero(~np.isnan(x))
    if len(ok) == 0:
        return out
    start = ok[0] + n - 1
    if start >= len(x):
        return out
    v = float(x[ok[0]: start + 1].mean())
    vals = [v]
    for value in x[start + 1:].tolist():
        v += k * (value - v)
        vals.append(v)
    out[start:] = vals
    return out


# --- trend ----------------------------------------------------------------


def sma(x, n):
    return _windowed(x, n, lambda w: w.mean(axis=1))


def ema(x, n):
    return _smooth(x, n, 2 / (n + 1))


def rma(x, n):
    """Wilder silliqlashi (SMMA)."""
    return _smooth(x, n, 1 / n)


def wma(x, n):
    w = np.arange(1, n + 1, dtype=float)
    return _windowed(x, n, lambda win: win @ w / w.sum())


def hma(x, n):
    return wma(2 * wma(x, n // 2) - wma(x, n), int(np.sqrt(n)))


def macd(x, fast=12, slow=26, signal=9):
    line = ema(x, fast) - ema(x, slow)
    sig = ema(line, signal)
    return line, sig, line - sig


def true_range(h, l, c):
    prev = np.concatenate(([c[0]], c[:-1]))
    return np.maximum(h - l, np.maximum(np.abs(h - prev), np.abs(l - prev)))


def atr(h, l, c, n=14):
    """MT5 dagi ATR kabi: haqiqiy diapazonning oddiy o'rtachasi."""
    return sma(true_range(h, l, c), n)


def adx(h, l, c, n=14):
    up = np.concatenate(([NAN], h[1:] - h[:-1]))
    dn = np.concatenate(([NAN], l[:-1] - l[1:]))
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = true_range(h, l, c)
    pdm[0] = mdm[0] = tr[0] = NAN
    str_ = rma(tr, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        pdi, mdi = 100 * rma(pdm, n) / str_, 100 * rma(mdm, n) / str_
        dx = 100 * np.abs(pdi - mdi) / (pdi + mdi)
    dx[(pdi + mdi) == 0] = 0.0
    return rma(dx, n), pdi, mdi


def supertrend(h, l, c, n=10, mult=3.0):
    """Chiziq va yo'nalish (+1 yashil, -1 qizil)."""
    a = rma(true_range(h, l, c), n)
    mid = (h + l) / 2
    upper, lower = (mid + mult * a).tolist(), (mid - mult * a).tolist()
    close = c.tolist()
    size = len(close)
    line, direction = np.full(size, NAN), np.zeros(size)
    start = n - 1
    if start >= size:
        return line, direction
    fu, fl = upper[start], lower[start]
    d = 1.0 if close[start] >= mid[start] else -1.0
    line[start], direction[start] = (fl if d > 0 else fu), d
    for i in range(start + 1, size):
        prev = close[i - 1]
        if upper[i] < fu or prev > fu:
            fu = upper[i]
        if lower[i] > fl or prev < fl:
            fl = lower[i]
        if d > 0 and close[i] < fl:
            d = -1.0
        elif d < 0 and close[i] > fu:
            d = 1.0
        line[i], direction[i] = (fl if d > 0 else fu), d
    return line, direction


def psar(h, l, step=0.02, maximum=0.2):
    """Parabolic SAR nuqtasi va yo'nalishi (+1 nuqta sham ostida)."""
    hi, lo = h.tolist(), l.tolist()
    size = len(hi)
    out, direction = np.full(size, NAN), np.zeros(size)
    if size < 2:
        return out, direction
    up = hi[1] + lo[1] >= hi[0] + lo[0]
    sar, ep, af = (lo[0], hi[0], step) if up else (hi[0], lo[0], step)
    out[0], direction[0] = sar, 1.0 if up else -1.0
    for i in range(1, size):
        sar += af * (ep - sar)
        j = max(i - 2, 0)
        if up:
            sar = min(sar, lo[i - 1], lo[j])
            if lo[i] < sar:
                up, sar, ep, af = False, max(ep, hi[i]), lo[i], step
            elif hi[i] > ep:
                ep, af = hi[i], min(af + step, maximum)
        else:
            sar = max(sar, hi[i - 1], hi[j])
            if hi[i] > sar:
                up, sar, ep, af = True, min(ep, lo[i]), hi[i], step
            elif lo[i] < ep:
                ep, af = lo[i], min(af + step, maximum)
        out[i], direction[i] = sar, 1.0 if up else -1.0
    return out, direction


class Ichimoku(NamedTuple):
    tenkan: np.ndarray
    kijun: np.ndarray
    cloud_a: np.ndarray  # hozirgi sham ustidagi bulut (26 sham oldin hisoblangan)
    cloud_b: np.ndarray
    next_a: np.ndarray  # oldinga chizilgan bulut
    next_b: np.ndarray


def ichimoku(h, l, c, tenkan=9, kijun=26, senkou=52):
    mid = lambda n: (highest(h, n) + lowest(l, n)) / 2
    t, k, b = mid(tenkan), mid(kijun), mid(senkou)
    a = (t + k) / 2
    return Ichimoku(t, k, shift(a, kijun), shift(b, kijun), a, b)


def alligator(h, l):
    """Jaw, Teeth, Lips - oldinga surilgan silliq o'rtachalar."""
    mid = (h + l) / 2
    return shift(rma(mid, 13), 8), shift(rma(mid, 8), 5), shift(rma(mid, 5), 3)


def heikin_ashi(o, h, l, c):
    hc = (o + h + l + c) / 4
    ho = np.empty(len(o))
    v = (o[0] + c[0]) / 2
    prev = hc.tolist()
    vals = [v]
    for i in range(1, len(o)):
        v = (v + prev[i - 1]) / 2
        vals.append(v)
    ho[:] = vals
    return ho, np.maximum(h, np.maximum(ho, hc)), np.minimum(l, np.minimum(ho, hc)), hc


# --- momentum -------------------------------------------------------------


def rsi(c, n=14):
    diff = np.concatenate(([NAN], np.diff(c)))
    gain, loss = rma(np.maximum(diff, 0), n), rma(np.maximum(-diff, 0), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = 100 - 100 / (1 + gain / loss)
    out[(loss == 0) & (gain > 0)] = 100.0
    out[(loss == 0) & (gain == 0)] = 50.0
    return out


def stoch(h, l, c, n=14, slowing=3, d=3):
    lo, hi = lowest(l, n), highest(h, n)
    ones = np.ones(slowing)
    roll = lambda x: _windowed(x, slowing, lambda w: w @ ones)
    with np.errstate(divide="ignore", invalid="ignore"):
        k = 100 * roll(c - lo) / roll(hi - lo)
    return k, sma(k, d)


def cci(h, l, c, n=20):
    tp = (h + l + c) / 3

    def calc(w):
        m = w.mean(axis=1)
        dev = np.abs(w - m[:, None]).mean(axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(dev > 0, (w[:, -1] - m) / (0.015 * dev), 0.0)

    return _windowed(tp, n, calc)


def ao(h, l):
    mid = (h + l) / 2
    return sma(mid, 5) - sma(mid, 34)


def linreg_end(x, n):
    """n sham bo'yicha eng mos to'g'ri chiziqning oxirgi qiymati."""
    j = np.arange(n) - (n - 1) / 2
    w = 1 / n + j * j[-1] / (j @ j)
    return _windowed(x, n, lambda win: win @ w)


def ttm_momentum(h, l, c, n=20):
    base = ((highest(h, n) + lowest(l, n)) / 2 + sma(c, n)) / 2
    return linreg_end(c - base, n)


# --- volatillik -----------------------------------------------------------


def stdev(x, n):
    return _windowed(x, n, lambda w: w.std(axis=1))


def bollinger(c, n=20, k=2.0):
    m, s = sma(c, n), stdev(c, n)
    return m, m + k * s, m - k * s


def keltner(h, l, c, n=20, k=2.0, atr_n=10):
    m, a = ema(c, n), atr(h, l, c, atr_n)
    return m, m + k * a, m - k * a


def zscore(c, n=50):
    s = stdev(c, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(s > 0, (c - sma(c, n)) / s, NAN)


# --- hajm va darajalar ----------------------------------------------------


def vwap(h, l, c, v, group):
    """Guruh (kun yoki hafta) boshidan hisoblangan VWAP va standart og'ish."""
    tp = (h + l + c) / 3
    group = np.asarray(group)
    first = np.concatenate(([True], group[1:] != group[:-1]))
    start = np.maximum.accumulate(np.where(first, np.arange(len(tp)), 0))
    x = tp - tp[start]  # katta sonlar ayirmasidagi xatoni kamaytiradi
    w = np.maximum(v, 1e-9)

    def cum(y):
        total = np.cumsum(y)
        return total - (total[start] - y[start])

    cw, cx, cxx = cum(w), cum(w * x), cum(w * x * x)
    mean = cx / cw
    return tp[start] + mean, np.sqrt(np.maximum(cxx / cw - mean**2, 0))


class Pivots(NamedTuple):
    """Har bir shamda ma'lum bo'lgan oxirgi ikki tepa va past (narxi, o'rni)."""

    hi1: np.ndarray
    hi1_i: np.ndarray
    hi2: np.ndarray
    hi2_i: np.ndarray
    lo1: np.ndarray
    lo1_i: np.ndarray
    lo2: np.ndarray
    lo2_i: np.ndarray


def _last_two(price, is_pivot, right):
    size = len(price)
    p1, i1 = np.full(size, NAN), np.full(size, -1)
    p2, i2 = np.full(size, NAN), np.full(size, -1)
    where = np.flatnonzero(is_pivot)
    known = where + right
    keep = known < size
    where, known = where[keep], known[keep]
    if len(where) == 0:
        return p1, i1, p2, i2
    idx = np.searchsorted(known, np.arange(size), side="right") - 1
    has1, has2 = idx >= 0, idx >= 1
    i1[has1] = where[idx[has1]]
    i2[has2] = where[idx[has2] - 1]
    p1[has1], p2[has2] = price[i1[has1]], price[i2[has2]]
    return p1, i1, p2, i2


def pivots(h, l, left=2, right=2) -> Pivots:
    """Fraktal nuqtalar. Tepa faqat o'ngdagi shamlar yopilgach ma'lum bo'ladi."""

    def tops(x):
        size = len(x)
        ok = np.zeros(size, bool)
        if size > left + right:
            win = sliding_window_view(x, left + right + 1)
            mid = win[:, left]
            ok[left: size - right] = (mid >= win[:, :left].max(axis=1)) & (mid > win[:, left + 1:].max(axis=1))
        return ok

    hi = _last_two(h, tops(h), right)
    lo = _last_two(l, tops(-l), right)
    return Pivots(*hi, *lo)
