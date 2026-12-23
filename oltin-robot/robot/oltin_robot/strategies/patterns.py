"""E guruh: price action va shakllar (53-56, 58, 62)."""
import numpy as np

from ..indicators import lowest, shift
from ..setups import Setup, above, at_support, below, break_of, engulfing, green, neckline, pin, strategy


@strategy(53, "Pin bar", "E", "H1 H4 D1",
          "Supportda pastki soyasi tanasidan 2 barobar uzun sham. Sham tepasiga BUY stop.",
          "SL soya uchi ortida, TP 2R")
def pin_bar(m, b):
    signal = pin(b) & at_support(m, b) & (b.h - b.l >= 0.7 * b.atr())
    return Setup(signal, sl=below(b.l, b), stop=above(b.h, b), valid=2, tp_r=2)


@strategy(54, "Engulfing (yutuvchi sham)", "E", "H1 H4",
          "Supportda yashil sham tanasi oldingi qizil sham tanasini to'liq yopadi.",
          "SL shakl uchi ortida, TP 2R")
def engulfing_bar(m, b):
    low = np.fmin(b.l, shift(b.l, 1))
    signal = engulfing(b) & at_support(m, b, low) & (b.c - b.o >= 0.4 * b.atr())
    return Setup(signal, sl=below(low, b), tp_r=2)


@strategy(55, "Morning star / Evening star", "E", "H4 D1",
          "Katta qizil, keyin kichik tanali, keyin birinchisining yarmidan yuqorida yopilgan yashil sham.",
          "SL ikkinchi sham uchi ortida, TP 2R")
def morning_star(m, b):
    body = b.c - b.o
    first, second = shift(body, 2), np.abs(shift(body, 1))
    middle = (shift(b.o, 2) + shift(b.c, 2)) / 2
    signal = (first <= -0.6 * b.atr()) & (second <= 0.35 * -first) & green(b) & (b.c > middle)
    return Setup(signal, sl=below(lowest(b.l, 3), b), tp_r=2)


@strategy(56, "Fakey (inside bar soxta yorilishi)", "E", "H4 D1",
          "Inside bar pastga soxta yoriladi va narx katta sham ichiga qaytib yopiladi. Inside bar tepasiga BUY stop.",
          "SL soxta yorilish uchi ortida, TP 2.5R")
def fakey(m, b):
    inside = (b.h < shift(b.h, 1)) & (b.l > shift(b.l, 1))
    mother_low = shift(b.l, 1)
    signal, top = np.zeros(len(b), bool), np.full(len(b), np.nan)
    for k in (2, 1):  # yorilish inside bardan keyingi 1- yoki 2-shamda
        floor = shift(mother_low, k)
        hit = shift(inside, k) & (b.l < floor) & (b.c > floor) & (b.c <= shift(b.h, k))
        signal |= hit
        top = np.where(hit, shift(b.h, k), top)
    return Setup(signal, sl=below(b.l, b), stop=above(top, b), valid=3, tp_r=2.5)


@strategy(58, "Double top / Double bottom", "E", "H1 H4",
          "Deyarli teng ikki Low, sham ularning orasidagi High (bo'yin chizig'i) ustida yopiladi.",
          "SL shakl o'rtasi, TP bo'yin chizig'idan shakl balandligicha")
def double_bottom(m, b):
    p, a = b.pivots(3, 3), b.atr()
    neck = b.memo("neck33", lambda: neckline(b, p))
    bottom = np.minimum(p.lo1, p.lo2)
    gap, age = p.lo1_i - p.lo2_i, np.arange(len(b)) - p.lo1_i
    shape = (np.abs(p.lo1 - p.lo2) <= 0.6 * a) & (gap >= 6) & (gap <= 80) & (age <= 30) & (neck - bottom >= 2 * a)
    return Setup(shape & break_of(b, neck), sl=(neck + bottom) / 2, tp=2 * neck - bottom)


@strategy(62, "1-2-3 shakli", "E", "M30 H1 H4",
          "Pasayishdan keyin Low (1), qaytish tepasi (2), balandroq Low (3). Sham 2-nuqta ustida yopiladi.",
          "SL 3-nuqta ortida, yarmi 1-2 masofasining 100% ida, qolgani 161.8% ida")
def one_two_three(m, b):
    p, a = b.pivots(3, 3), b.atr()
    neck = b.memo("neck33", lambda: neckline(b, p))
    floor = lowest(b.l, 40)
    was_lowest = np.zeros(len(b), bool)
    known = p.lo2_i >= 0
    was_lowest[known] = b.l[p.lo2_i[known]] <= floor[p.lo2_i[known]]
    size, age = neck - p.lo2, np.arange(len(b)) - p.lo1_i
    shape = was_lowest & (p.lo1 > p.lo2 + 0.2 * a) & (size >= 1.5 * a) & (age <= 30)
    return Setup(shape & break_of(b, neck), sl=below(p.lo1, b), tp1=neck + size, tp=neck + 1.618 * size)
