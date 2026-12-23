"""D guruh: range, o'rtachaga qaytish (42-52). Umumiy filtr: H4 ADX past bo'lsin."""
import numpy as np

from ..indicators import cci, cross_up, highest, lowest, shift, zscore
from ..setups import (
    Setup,
    below,
    confirm,
    day_open,
    first_in,
    fresh,
    green,
    group_open,
    pin,
    prev_day,
    strategy,
    swing_low,
)


@strategy(42, "Support / resistance dan qaytish", "D", "M15 H1",
          "Kamida 2 marta ushlangan supportda uzun pastki soyali sham yopiladi.",
          "SL daraja ortida 1 ATR, yarmi diapazon o'rtasida, qolgani narigi chetida", regime="yon")
def support_bounce(m, b):
    p, a = b.pivots(3, 3), b.atr()
    level, top = np.minimum(p.lo1, p.lo2), highest(b.h, 50)
    held = (np.abs(p.lo1 - p.lo2) <= 0.5 * a) & (p.lo1_i - p.lo2_i >= 5)
    touch = (b.l <= level + 0.3 * a) & (b.c > level)
    signal = held & touch & pin(b) & (top - level >= 3 * a)
    return Setup(signal, sl=level - a, tp1=(top + level) / 2, tp=top)


@strategy(43, "Bollinger dan qaytish", "D", "M15 H1",
          "Sham pastki chiziq ostida, keyingisi chiziq ichida yopiladi, RSI 35 dan past. "
          "Chiziqlar keskin kengaysa savdo yo'q.",
          "SL oxirgi past ortida 0.5 ATR, yarmi SMA20 da, qolgani yuqori chiziqda", regime="yon")
def bollinger_bounce(m, b):
    mid, up, lo = b.bollinger()
    width = up - lo
    back_inside = (shift(b.c, 1) < shift(lo, 1)) & (b.c >= lo)
    signal = back_inside & (shift(b.rsi(), 1) < 35) & (width < 1.5 * shift(width, 5))
    return Setup(signal, sl=lowest(b.l, 3) - 0.5 * b.atr(), tp1=mid, tp=up)


@strategy(44, "RSI 30/70", "D", "M30 H1",
          "RSI(14) 30 ostiga tushib, yana 30 ustiga chiqadi.",
          "SL oxirgi past ortida 0.5 ATR, TP 1.5R", regime="yon")
def rsi_30(m, b):
    return Setup(cross_up(b.rsi(), 30), sl=lowest(b.l, 10) - 0.5 * b.atr(), tp_r=1.5)


@strategy(45, "RSI(2) Connors", "D", "D1 H4",
          "Narx SMA200 dan yuqorida, RSI(2) 10 dan past.",
          "SL 2.25 ATR, narx SMA5 ustida yopilsa chiqiladi", regime="yon")
def connors_rsi2(m, b):
    signal = fresh(b.rsi(2) < 10) & (b.c > b.sma(200))
    return Setup(signal, sl=b.c - 2.25 * b.atr(), exit=b.c > b.sma(5))


@strategy(46, "Stochastic range", "D", "M15 H1",
          "Narx 50 shamlik diapazon pastida, Stochastic(5,3,3) 20 ostida %K %D ni yuqoriga kesadi.",
          "SL diapazon ortida 1 ATR, yarmi diapazon o'rtasida, qolgani narigi chetida", regime="yon")
def stochastic_range(m, b):
    k, d = b.stoch(5, 3, 3)
    top, bottom, a = highest(b.h, 50), lowest(b.l, 50), b.atr()
    size = top - bottom
    signal = cross_up(k, d) & (shift(k, 1) < 20) & (b.c <= bottom + 0.3 * size) & (size >= 4 * a)
    return Setup(signal, sl=bottom - a, tp1=(top + bottom) / 2, tp=top)


@strategy(47, "CCI +/-100 qaytishi", "D", "M30 H1",
          "CCI(20) -100 ostiga tushib, yana -100 ustiga chiqadi.",
          "SL oxirgi swing ortida, TP 1.5R", regime="yon")
def cci_100(m, b):
    x = b.memo("cci", lambda: cci(b.h, b.l, b.c, 20))
    return Setup(cross_up(x, -100), sl=below(swing_low(b), b), tp_r=1.5)


@strategy(48, "VWAP dan og'ish", "D", "M5 M15",
          "Narx kunlik VWAP dan 2 standart og'ish pastga tushadi va tasdiq shami beradi. ADX 25 dan past.",
          "SL 3 standart og'ish ortida, TP VWAP", regime="yon")
def vwap_deviation(m, b):
    line, sd = b.day_vwap()
    settled = b.t - b.t[group_open(b, b.day)] >= 3 * 3600
    floor = line - 3 * sd
    signal = settled & (b.l <= line - 2 * sd) & (b.c > floor) & confirm(b) & (b.adx()[0] < 25)
    return Setup(signal, sl=below(floor, b), tp=line)


@strategy(49, "Pivot point", "D", "M15 M30",
          "Kun PP ustida ochilgan, narx PP yoki S1 dan tasdiq shami bilan qaytadi.",
          "SL daraja ortida 1 ATR, TP keyingi pivot darajasi", regime="yon")
def pivot_point(m, b):
    h, low, c = prev_day(m, b)
    pp = (h + low + c) / 3
    r1, s1 = 2 * pp - low, 2 * pp - h
    touch = lambda x: (b.l <= x) & (b.c > x) & (shift(b.c, 1) > x)
    from_pp, from_s1 = touch(pp), touch(s1)
    level, target = np.where(from_s1, s1, pp), np.where(from_s1, pp, r1)
    signal = (day_open(b) > pp) & (from_pp | from_s1) & confirm(b)
    return Setup(signal, sl=level - b.atr(), tp=target)


@strategy(50, "Camarilla", "D", "M15",
          "Narx S3 darajasiga tushib, uning ustida yashil yopiladi (kuniga 1 marta).",
          "SL S4 ostida, TP R3", regime="yon")
def camarilla(m, b):
    h, low, c = prev_day(m, b)
    step = (h - low) * 1.1 / 4
    s3, s4, r3 = c - step, c - 2 * step, c + step
    signal = first_in((b.l <= s3) & (b.c > s3) & green(b), b.day)
    return Setup(signal, sl=below(s4, b), tp=r3)


@strategy(51, "Z-score", "D", "H1 H4",
          "Z (SMA50 dan og'ish) -2 ostiga tushib, yana -2 ustiga qaytadi.",
          "SL 2 ATR, Z = 0 da chiqiladi", regime="yon")
def z_score(m, b):
    z = b.memo("z", lambda: zscore(b.c, 50))
    return Setup(cross_up(z, -2), sl=b.c - 2 * b.atr(), exit=z >= 0)


@strategy(52, "Yumaloq raqamlar", "D", "M15 H1",
          "Narx yuqoridan 50$ ga bo'linadigan darajaga tushib tegadi va tasdiq shami beradi.",
          "SL daraja ortida 1 ATR, TP 2R", regime="yon")
def round_numbers(m, b):
    level, a = np.round(b.l / 50) * 50, b.atr()
    from_above = (shift(b.c, 1) > level) & (highest(b.h, 20) > level + 2 * a)
    signal = from_above & (b.l <= level) & (b.c > level) & confirm(b)
    return Setup(signal, sl=level - a, tp_r=2)
