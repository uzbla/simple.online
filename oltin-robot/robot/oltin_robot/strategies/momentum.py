"""G va H guruhlar: divergensiya, hajm, skalping (80-83, 86, 88, 90, 91)."""
import numpy as np

from .. import indicators as ind
from .. import sessions
from ..indicators import cross_up, lowest, recent, shift, sma
from ..setups import (
    Setup,
    above,
    below,
    break_of,
    busy_hours,
    confirm,
    midnight,
    neckline,
    strategy,
    swing_low,
    trend_up,
    window,
)


def _at(values, idx):
    """Pivot turgan shamdagi qiymat."""
    return np.where(idx >= 0, values[np.maximum(idx, 0)], np.nan)


@strategy(80, "RSI oddiy divergensiyasi", "G", "H1 H4",
          "Narx pastroq Low, RSI(14) balandroq Low qiladi. Oradagi kichik High yorilganda kiriladi.",
          "SL oxirgi past ortida, TP 2R")
def rsi_divergence(m, b):
    p, r = b.pivots(3, 3), b.rsi()
    r1, r2 = _at(r, p.lo1_i), _at(r, p.lo2_i)
    neck = b.memo("neck33", lambda: neckline(b, p))
    fresh_shape = np.arange(len(b)) - p.lo1_i <= 25
    diverges = (p.lo1 < p.lo2) & (r1 > r2 + 1) & (r2 < 40)
    return Setup(diverges & fresh_shape & break_of(b, neck), sl=below(np.fmin(p.lo1, lowest(b.l, 5)), b), tp_r=2)


@strategy(81, "RSI yashirin divergensiyasi", "G", "H1 H4",
          "O'sish trendida narx balandroq Low, RSI esa pastroq Low qiladi.",
          "SL oxirgi swing ortida, TP 2R")
def hidden_divergence(m, b):
    p, r = b.pivots(3, 3), b.rsi()
    new_low = p.lo1_i != np.concatenate(([-1], p.lo1_i[:-1]))
    diverges = (p.lo1 > p.lo2) & (_at(r, p.lo1_i) < _at(r, p.lo2_i) - 1)
    return Setup(trend_up(b) & new_low & diverges & (b.c > p.lo1), sl=below(np.fmin(p.lo1, b.l), b), tp_r=2)


def _histogram_divergence(b):
    """Gistogrammaning ikki chuqurligini solishtiradi, orada noldan yuqoriga chiqqan bo'lishi shart."""
    hist, low = b.macd()[2].tolist(), b.l.tolist()
    signal, tip = np.zeros(len(b), bool), np.full(len(b), np.nan)
    before = current = None  # (gistogramma chuqurligi, narx pasti)
    done = False
    for i in range(1, len(b)):
        x = hist[i]
        if x != x:
            continue
        if x >= 0:
            if current:
                before, current, done = current, None, False
            continue
        current = (min(x, current[0]), min(low[i], current[1])) if current else (x, low[i])
        turned = x > hist[i - 1] and hist[i - 1] == current[0]
        if turned and not done and before and current[1] < before[1] and current[0] > before[0]:
            signal[i], tip[i], done = True, current[1], True
    return signal, tip


@strategy(82, "MACD gistogramma divergensiyasi", "G", "H1 H4",
          "Narx yangi Low qiladi, gistogrammaning ikkinchi chuqurligi esa sayozroq. "
          "Gistogramma ko'tarila boshlagan birinchi shamda kiriladi.",
          "SL oxirgi past ortida, TP 2R")
def macd_divergence(m, b):
    signal, tip = b.memo("histdiv", lambda: _histogram_divergence(b))
    return Setup(signal, sl=below(tip, b), tp_r=2)


@strategy(83, "Awesome Oscillator likopchasi", "G", "H1 H4",
          "AO noldan yuqorida, 2 ta qizil ustundan keyin yashil ustun chiqadi. Shu sham tepasiga BUY stop.",
          "SL oxirgi swing ortida, TP 2R")
def ao_saucer(m, b):
    x = b.memo("ao", lambda: ind.ao(b.h, b.l))
    x1, x2, x3 = shift(x, 1), shift(x, 2), shift(x, 3)
    signal = (x1 > 0) & (x2 < x3) & (x1 < x2) & (x > x1)
    return Setup(signal, sl=below(swing_low(b), b), stop=above(b.h, b), valid=2, tp_r=2)


@strategy(86, "Hajm kulminatsiyasi", "G", "M15 H1",
          "Uzoq pasayishdan keyin hajmi o'rtachadan 2.5 barobar katta, uzun pastki soyali sham. "
          "Keyingi sham uning tepasidan yuqorida yopiladi.",
          "SL kulminatsiya shami uchi ortida, TP 1.5R")
def volume_climax(m, b):
    low_body = np.minimum(b.o, b.c)
    size = b.h - b.l
    climax = ((b.v >= 2.5 * shift(sma(b.v, 20), 1)) & (low_body - b.l >= 0.4 * size)
              & (b.l <= lowest(b.l, 40)) & (b.c < b.ema(50)))
    return Setup(shift(climax, 1) & (b.c > shift(b.h, 1)), sl=below(np.fmin(b.l, shift(b.l, 1)), b), tp_r=1.5)


@strategy(88, "5 daqiqalik momo (Kathy Lien)", "H", "M5",
          "EMA20 ostida turgan narx uni yuqoriga kesadi, MACD gistogrammasi 5 sham ichida musbatga o'tgan. "
          "Faqat London va Nyu-York soatlarida.",
          "SL oxirgi swing ortida, yarmi 1R da, qolgani kirish narxidan boshlab EMA20 bo'yicha suriladi")
def five_minute_momo(m, b):
    line, hist = b.ema(20), b.macd()[2]
    was_under = shift(sma((b.c < line).astype(float), 10), 1) >= 0.7
    signal = cross_up(b.c, line) & was_under & (hist > 0) & recent(cross_up(hist, 0), 5) & busy_hours(b)
    return Setup(signal, sl=below(swing_low(b), b), tp1_r=1, trail=below(line, b), trail_after_tp1=True)


@strategy(90, "VWAP + EMA 9", "H", "M5",
          "Narx va EMA9 kunlik VWAP dan yuqorida. Narx EMA9 ga qaytadi, keyin oldingi sham tepasi ustida yopiladi. "
          "Faqat London va Nyu-York soatlarida.",
          "SL pullback uchi ortida, TP 1.5R")
def vwap_ema9(m, b):
    line, fast = b.day_vwap()[0], b.ema(9)
    pulled = shift(b.l <= fast, 1) & (shift(b.c, 1) > shift(line, 1))
    signal = (b.c > line) & (fast > line) & pulled & (b.c > shift(b.h, 1)) & busy_hours(b)
    return Setup(signal, sl=below(np.fmin(b.l, shift(b.l, 1)), b), tp_r=1.5)


@strategy(91, "Osiyo diapazonida skalping", "H", "M5",
          "05:00-07:00 (Toshkent) diapazoni pastida RSI(7) 30 dan past va tasdiq shami. Savdo 07:00-11:00 da.",
          "SL diapazon ortida 1 ATR, yarmi diapazon o'rtasida, qolgani narigi chetida, London ochilishidan oldin yopiladi",
          regime="yon")
def asia_scalp(m, b):
    d, a = midnight(b), b.atr()
    hi, lo = window(b, d, d + 2 * 3600)
    in_time = (b.end > d + 2 * 3600) & (b.end <= d + 6 * 3600)
    low_rsi = np.fmin(b.rsi(7), shift(b.rsi(7), 1)) < 30
    signal = in_time & (b.l <= lo + 0.15 * (hi - lo)) & (b.c > lo - 0.5 * a) & low_rsi & confirm(b)
    return Setup(signal, sl=lo - a, tp1=(hi + lo) / 2, tp=hi, close_at=sessions.london_open(d) - 900)


