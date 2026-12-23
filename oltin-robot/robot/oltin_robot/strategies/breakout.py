"""C guruh: breakout (28-39, 41)."""
import numpy as np

from .. import indicators as ind
from .. import sessions
from ..bars import previous
from ..indicators import cross_up, highest, lowest, recent, shift
from ..setups import (
    Setup,
    above,
    after,
    asia_range,
    below,
    break_of,
    day_atr,
    day_open,
    day_trend_up,
    first_in,
    midnight,
    prev_day,
    strategy,
    week,
    window,
)


@strategy(28, "Osiyo diapazoni yorilishi", "C", "M15",
          "London sessiyasida M15 sham 05:00-12:00 (Toshkent) diapazonining High nuqtasi ustida yopiladi. "
          "Diapazon D1 ATR ning yarmidan katta bo'lsa savdo yo'q.",
          "SL diapazon o'rtasi, TP diapazon balandligi x 1.25, kun oxirida yopiladi")
def asia_breakout(m, b):
    hi, lo = asia_range(b)
    size = hi - lo
    london = after(b, sessions.london_open(midnight(b)), 9)
    signal = first_in(london & (b.c > hi), b.day) & (size <= 0.5 * day_atr(m, b))
    return Setup(signal, sl=(hi + lo) / 2, tp=hi + 1.25 * size, close_at=sessions.day_close)


@strategy(29, "London ochilishi yorilishi", "C", "M5 M15",
          "London ochilishidan oldingi 1 soat High nuqtasiga BUY stop, Low nuqtasiga SELL stop. "
          "2 soatda ishlamasa bekor qilinadi.",
          "SL diapazonning narigi cheti, TP 1.5R, kun oxirida yopiladi")
def london_breakout(m, b):
    start = sessions.london_open(midnight(b))
    hi, lo = window(b, start - 3600, start)
    return Setup(b.end == start, sl=below(lo, b), stop=above(hi, b), until=start + 7200, tp_r=1.5,
                 close_at=sessions.day_close)


@strategy(30, "Nyu-York ORB", "C", "M5",
          "COMEX ochilishidan keyingi 30 daqiqa diapazoni ustida M5 sham yopiladi (3 soat ichida). "
          "Diapazon juda keng bo'lsa savdo yo'q.",
          "SL diapazon o'rtasi, TP 2R, kun oxirida yopiladi")
def new_york_orb(m, b):
    start = sessions.comex_open(midnight(b))
    hi, lo = window(b, start, start + 1800)
    ready = after(b, start + 1800, 3) & (hi - lo <= 0.4 * day_atr(m, b))
    signal = first_in(ready & (b.c > hi), b.day)
    return Setup(signal, sl=(hi + lo) / 2, tp_r=2, close_at=sessions.day_close)


@strategy(31, "Kechagi High/Low yorilishi", "C", "H1",
          "H1 sham kechagi High ustida yopiladi, D1 trend yuqoriga (narx EMA50 dan yuqorida).",
          "SL daraja ortida 1 ATR, TP 2R")
def previous_day_break(m, b):
    top = prev_day(m, b)[0]
    signal = first_in(b.c > top, b.day) & day_trend_up(m, b)
    return Setup(signal, sl=top - b.atr(), tp_r=2)


@strategy(32, "Haftalik High/Low yorilishi", "C", "H4",
          "H4 sham o'tgan hafta High narxi ustida yopiladi.",
          "SL 1.5 ATR, yarmi o'tgan hafta diapazonining yarmida, qolgani to'liq balandligida")
def previous_week_break(m, b):
    w = m.get("W1")
    top, bottom = previous(w.h, w, b), previous(w.l, w, b)
    size = top - bottom
    return Setup(first_in(b.c > top, week(b)), sl=b.c - 1.5 * b.atr(), tp1=top + 0.5 * size, tp=top + size)


@strategy(33, "Bollinger squeeze", "C", "H1 H4",
          "Bollinger kengligi 120 shamdagi eng past qiymatga yaqin, sham yuqori chiziq ustida katta hajm bilan yopiladi.",
          "SL o'rta chiziq, TP 2.5R")
def bollinger_squeeze(m, b):
    mid, up, lo = b.bollinger()
    width = up - lo
    tight = recent(width <= 1.1 * lowest(np.nan_to_num(width, nan=np.inf), 120), 6)
    signal = tight & cross_up(b.c, up) & (b.v > ind.sma(b.v, 20))
    return Setup(signal, sl=mid, tp_r=2.5)


@strategy(34, "Keltner kanali yorilishi", "C", "H1",
          "Sham Keltner(20, 2 ATR) yuqori chizig'i ustida yopiladi, EMA20 yuqoriga qiya.",
          "SL EMA20 ortida, sham EMA20 ostida yopilsa chiqiladi")
def keltner_break(m, b):
    mid, up, _ = b.keltner(20, 2.0)
    return Setup(cross_up(b.c, up) & (mid > shift(mid, 3)), sl=below(mid, b), exit=b.c < mid)


@strategy(35, "TTM squeeze (John Carter)", "C", "H1 H4",
          "Bollinger Keltner ichidan tashqariga chiqadi, momentum noldan yuqori va o'smoqda.",
          "SL 1.75 ATR, momentum 2 sham ketma-ket zaiflashsa chiqiladi")
def ttm_squeeze(m, b):
    _, bb_up, bb_lo = b.bollinger()
    _, kc_up, kc_lo = b.keltner(20, 1.5)
    on = (bb_up < kc_up) & (bb_lo > kc_lo)
    mom = b.memo("ttm", lambda: ind.ttm_momentum(b.h, b.l, b.c, 20))
    weaker = mom < shift(mom, 1)
    signal = shift(on, 1) & ~on & (mom > 0) & (mom > shift(mom, 1))
    return Setup(signal, sl=b.c - 1.75 * b.atr(), exit=weaker & shift(weaker, 1))


@strategy(36, "NR7 (Toby Crabel)", "C", "D1",
          "7 kun ichidagi eng tor kundan keyin uning High nuqtasiga BUY stop, Low nuqtasiga SELL stop.",
          "SL shu kunning narigi cheti, TP 1.5R yoki kun oxiri")
def nr7(m, b):
    size = b.h - b.l
    narrow = size < shift(lowest(size, 6), 1)
    return Setup(narrow, sl=below(b.l, b, 0.05), stop=above(b.h, b), until=sessions.day_close, tp_r=1.5,
                 close_at=sessions.day_close)


@strategy(37, "Inside bar yorilishi", "C", "H4 D1",
          "Kichik sham oldingi katta sham ichida, trend yuqoriga. Katta sham tepasiga BUY stop.",
          "SL katta sham o'rtasi, TP 2R")
def inside_bar(m, b):
    top, bottom = shift(b.h, 1), shift(b.l, 1)
    line = b.ema(50)
    signal = (b.h < top) & (b.l > bottom) & (b.c > line) & (line > shift(line, 3))
    return Setup(signal, sl=below((top + bottom) / 2, b, 0.05), stop=above(top, b), valid=3, tp_r=2)


@strategy(38, "Larry Williams volatillik yorilishi", "C", "M15",
          "M15 sham 'kun ochilishi + 0.5 x kechagi diapazon' ustida yopiladi.",
          "SL kun ochilish narxi, kun oxirida yopiladi")
def williams_breakout(m, b):
    top, bottom, _ = prev_day(m, b)
    start = day_open(b)
    signal = first_in(b.c > start + 0.5 * (top - bottom), b.day)
    return Setup(signal, sl=start, close_at=sessions.day_close)


@strategy(39, "Dual Thrust", "C", "M15",
          "M15 sham 'kun ochilishi + 0.5 x diapazon' ustida yopiladi. Diapazon oxirgi 4 kundan hisoblanadi.",
          "SL kun ochilish narxi, kun oxirida yoki teskari signalda yopiladi")
def dual_thrust(m, b):
    d = m.get("D1")
    size = np.maximum(highest(d.h, 4) - lowest(d.c, 4), highest(d.c, 4) - lowest(d.l, 4))
    reach = 0.5 * previous(size, d, b)
    start = day_open(b)
    return Setup(first_in(b.c > start + reach, b.day), sl=start, exit=b.c < start - reach,
                 close_at=sessions.day_close)


def _darvas(b, hold=3):
    """Har shamda tayyor qutining tepasi va pasti."""
    high, low = b.h.tolist(), b.l.tolist()
    top_out, low_out = np.full(len(b), np.nan), np.full(len(b), np.nan)
    top, top_age, bottom, bottom_age, box = -np.inf, 0, np.inf, 0, (np.nan, np.nan)
    for i in range(len(b)):
        if high[i] > top:
            top, top_age, bottom, bottom_age = high[i], 0, np.inf, 0
        else:
            top_age += 1
            if top_age >= hold:  # tepa 3 sham ushlandi, endi past izlanadi
                if low[i] < bottom:
                    bottom, bottom_age = low[i], 0
                else:
                    bottom_age += 1
                    if bottom_age == hold:
                        box = (top, bottom)
                if box[0] == top and low[i] < box[1]:
                    top, top_age, bottom = high[i], 0, np.inf  # quti pastga buzildi, boshidan
        top_out[i], low_out[i] = box
    return top_out, low_out


@strategy(41, "Darvas box", "C", "H4 D1",
          "Yangi High 3 sham yangilanmaydi (quti tepasi), keyingi Low ham 3 sham ushlanadi (quti pasti). "
          "Sham quti tepasi ustida yopiladi.",
          "SL quti pasti ostida, yangi quti hosil bo'lgan sari suriladi")
def darvas(m, b):
    top, bottom = b.memo("darvas", lambda: _darvas(b))
    trending = b.c > b.ema(50)
    signal = break_of(b, top) & (shift(top, 1) == top) & trending
    floor = below(bottom, b)
    return Setup(signal, sl=floor, trail=np.where(b.c > bottom, floor, np.nan))
