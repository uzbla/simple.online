"""B guruh: pullback (18-23, 26)."""
import numpy as np

from ..indicators import cross_up, highest, lowest, recent, shift, sma
from ..setups import (
    Setup,
    above,
    below,
    chandelier,
    confirm,
    green,
    group_open,
    since_low,
    strategy,
    swing_low,
    trend_up,
    week,
)


@strategy(18, "Fibonacci 38.2-61.8", "B", "H1 H4",
          "O'sish impulsidan keyin narx uning 38.2-61.8% zonasiga qaytadi va tasdiq shami beradi.",
          "SL 78.6% ortida, yarmi impuls cho'qqisida, qolgani 127.2% da", regime="trend")
def fibonacci(m, b):
    p = b.pivots(5, 3)
    size = p.hi1 - p.lo1
    impulse = (p.hi1_i > p.lo1_i) & (p.lo1_i >= 0) & (size >= 3 * b.atr())
    deepest = p.hi1 - 0.786 * size
    in_zone = (b.l <= p.hi1 - 0.382 * size) & (b.c >= p.hi1 - 0.618 * size)
    alive = since_low(b, p.hi1_i) > deepest
    signal = impulse & in_zone & alive & confirm(b)
    return Setup(signal, sl=below(deepest, b), tp1=p.hi1, tp=p.lo1 + 1.272 * size)


@strategy(19, "Holy Grail (Linda Raschke)", "B", "H1 H4",
          "ADX 30 dan yuqori va o'smoqda. Narx EMA20 ga birinchi marta qaytadi, shu sham tepasiga BUY stop.",
          "SL pullback uchi ortida, yarmi oldingi swing da, qolgani trailing bilan", regime="trend")
def holy_grail(m, b):
    adx, plus, minus = b.adx()
    line = b.ema(20)
    touch = b.l <= line
    first = touch & ~recent(shift(touch, 1), 8) & (shift(b.l, 8) > shift(line, 8))
    signal = first & (adx > 30) & (adx > shift(adx, 3)) & (plus > minus)
    return Setup(signal, sl=below(lowest(b.l, 3), b), stop=above(b.h, b), valid=3,
                 tp1=highest(b.h, 20), tp1_r=1, trail=chandelier(b, 10, 2.5), trail_after_tp1=True)


@strategy(20, "RSI 40-50 zonasi", "B", "H1 H4",
          "O'sish trendida RSI(14) 40-50 ga tushadi va yana yuqoriga qayriladi.",
          "SL pullback uchi ortida, TP 2R", regime="trend")
def rsi_zone(m, b):
    r = b.rsi()
    was = shift(r, 1)
    turned = (was >= 40) & (was <= 50) & (was <= shift(r, 2)) & (r > was)
    signal = trend_up(b) & turned & (lowest(np.nan_to_num(r), 10) >= 40)
    return Setup(signal, sl=below(lowest(b.l, 5), b), tp_r=2)


@strategy(21, "Stochastic pullback", "B", "M15 H1",
          "Narx EMA200 dan yuqorida. Stochastic(14,3,3) 20 ostiga tushib, yana 20 ustiga chiqadi.",
          "SL oxirgi swing ortida, TP 1.5R", regime="trend")
def stochastic_pullback(m, b):
    signal = cross_up(b.stoch()[0], 20) & (b.c > b.ema(200))
    return Setup(signal, sl=below(swing_low(b), b), tp_r=1.5)


@strategy(22, "Bollinger o'rta chizig'i", "B", "H1",
          "Narx yuqori chiziq bo'ylab o'sgan, keyin o'rta chiziqqa qaytadi va uning ustida yopiladi.",
          "SL o'rta chiziqdan 1 ATR pastda, TP 2R", regime="trend")
def bollinger_middle(m, b):
    mid, up, _ = b.bollinger()
    walked = sma((b.h >= up).astype(float), 15) * 15 >= 3
    signal = walked & (b.l <= mid) & (b.c > mid) & green(b) & (mid > shift(mid, 3))
    return Setup(signal, sl=mid - b.atr(), tp_r=2)


def _retest(b, wait=20):
    """Yorilgan qarshilikka qaytib, uni support sifatida ushlagan shamlar."""
    p = b.pivots(5, 5)
    tops, known_at, a = p.hi1.tolist(), p.hi1_i.tolist(), b.atr().tolist()
    close, low, up = b.c.tolist(), b.l.tolist(), green(b).tolist()
    signal, level = np.zeros(len(b), bool), np.full(len(b), np.nan)
    pending: list[float] = []  # hali yorilmagan tepalar
    broken, left, last = None, 0, -1
    for i in range(len(b)):
        if broken is not None:
            left -= 1
            if close[i] < broken - 0.3 * a[i] or left < 0:
                broken = None  # daraja ushlamadi yoki retest kechikdi
            elif low[i] <= broken + 0.15 * a[i] and close[i] > broken and up[i]:
                signal[i], level[i], broken = True, broken, None
        passed = [x for x in pending if close[i] > x]
        if passed:
            broken, left = max(passed), wait
            pending = [x for x in pending if x > close[i]]
        if known_at[i] != last:
            last = known_at[i]
            if tops[i] > close[i]:
                pending = [x for x in pending if x > tops[i]][-4:] + [tops[i]]
    return signal, level


@strategy(23, "Breakout + retest", "B", "M15 H1 H4",
          "Sham resistance ustida yopiladi, narx shu darajaga qaytib uni ushlaydi va yashil sham beradi.",
          "SL daraja ortida 1 ATR, TP 2R", regime="trend")
def breakout_retest(m, b):
    signal, level = b.memo("retest", lambda: _retest(b))
    return Setup(signal, sl=level - b.atr(), tp_r=2)


@strategy(26, "Anchored VWAP pullback", "B", "M15 H1",
          "Narx hafta boshidan tortilgan VWAP dan yuqorida, unga qaytib tegadi va ustida yopiladi.",
          "SL AVWAP ortida 1 ATR, TP 2R", regime="trend")
def anchored_vwap(m, b):
    line, _ = b.week_vwap()
    started = b.t[group_open(b, week(b))]
    settled = b.t - started >= 8 * 3600
    from_above = recent(shift(b.l > line, 1), 5) & (shift(b.c, 1) > shift(line, 1))
    signal = settled & from_above & (b.l <= line) & (b.c > line) & green(b)
    return Setup(signal, sl=line - b.atr(), tp_r=2)
