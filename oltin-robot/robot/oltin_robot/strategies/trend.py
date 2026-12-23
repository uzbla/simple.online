"""A guruh: trend (1-16)."""
import numpy as np

from .. import indicators as ind
from ..indicators import cross_down, cross_up, lowest, recent, shift
from ..setups import Setup, above, below, break_of, fresh, from_higher, green, strategy, swing_low


@strategy(1, "EMA 50/200 + pullback", "A", "H1 H4",
          "EMA50 EMA200 dan yuqorida. Narx EMA50 ga qaytib tegadi va uning ustida yashil sham yopiladi.",
          "SL 1.5 ATR, TP 2R", regime="trend")
def ema_pullback(m, b):
    fast, slow = b.ema(50), b.ema(200)
    from_above = recent(shift(b.l > fast, 1), 10)
    signal = (fast > slow) & (b.l <= fast) & (b.c > fast) & green(b) & from_above
    return Setup(signal, sl=b.c - 1.5 * b.atr(), tp_r=2)


@strategy(2, "Golden cross / Death cross", "A", "D1",
          "SMA50 SMA200 ni pastdan yuqoriga kesadi, narx ikkalasidan yuqorida.",
          "SL 3 ATR, teskari kesishuvda chiqiladi")
def golden_cross(m, b):
    fast, slow = b.sma(50), b.sma(200)
    ready = recent(cross_up(fast, slow), 10) & (fast > slow) & (b.c > fast) & (b.c > slow)
    return Setup(fresh(ready), sl=b.c - 3 * b.atr(), exit=cross_down(fast, slow))


@strategy(3, "EMA 9/21 kesishuvi", "A", "M15 H1",
          "EMA9 EMA21 ni yuqoriga kesadi, narx EMA200 dan yuqorida, ADX 20 dan past emas.",
          "SL 1.5 ATR, TP 2R yoki teskari kesishuv", regime="trend")
def ema_cross(m, b):
    fast, slow = b.ema(9), b.ema(21)
    signal = cross_up(fast, slow) & (b.c > b.ema(200)) & (b.adx()[0] >= 20)
    return Setup(signal, sl=b.c - 1.5 * b.atr(), tp_r=2, exit=cross_down(fast, slow))


@strategy(4, "Uchlik EMA (20/50/200)", "A", "H1 H4",
          "EMA20 > EMA50 > EMA200. Narx EMA20 va EMA50 orasiga qaytadi, keyin EMA20 ustida yopiladi.",
          "SL EMA50 dan 0.5 ATR pastda, yarmi 2R da, qolgani EMA50 ostida yopilguncha", regime="trend")
def triple_ema(m, b):
    e20, e50, e200 = b.ema(20), b.ema(50), b.ema(200)
    between = shift((b.c < e20) & (b.c > e50), 1)
    signal = (e20 > e50) & (e50 > e200) & between & (b.c > e20)
    return Setup(signal, sl=e50 - 0.5 * b.atr(), tp1_r=2, exit=b.c < e50)


@strategy(5, "EMA lentasi (ribbon)", "A", "M15 H1",
          "Yopishib turgan EMA 8, 13, 21, 34, 55 yuqoriga yelpig'ichdek ochiladi.",
          "SL EMA55 ortida, narx EMA34 ostida yopilsa yoki lenta chigallashsa chiqiladi", regime="trend")
def ema_ribbon(m, b):
    lines = [b.ema(n) for n in (8, 13, 21, 34, 55)]
    stack = np.array(lines)
    width = stack.max(axis=0) - stack.min(axis=0)
    ordered = np.logical_and.reduce([x > y for x, y in zip(lines, lines[1:])])
    was_tight = recent(width < 0.6 * b.atr(), 10)
    signal = fresh(ordered) & was_tight & (width > shift(width, 1)) & (b.c > lines[0])
    return Setup(signal, sl=below(lines[4], b), exit=(b.c < lines[3]) | (lines[0] < lines[2]))


@strategy(6, "MACD + EMA 200", "A", "H1 H4",
          "Narx EMA200 dan yuqorida, MACD nol ostida turib signal chizig'ini yuqoriga kesadi.",
          "SL oxirgi swing ortida, TP 2R", regime="trend")
def macd_ema(m, b):
    line, sig, _ = b.macd()
    signal = cross_up(line, sig) & (line < 0) & (b.c > b.ema(200))
    return Setup(signal, sl=below(swing_low(b), b), tp_r=2)


@strategy(7, "ADX + DI", "A", "H1 H4",
          "+DI -DI ni yuqoriga kesadi, ADX 20 dan oshgan va o'smoqda.",
          "SL 1.75 ATR, DI teskari kesishsa yoki ADX 40 dan yuqorida qayrilsa chiqiladi", regime="trend")
def adx_di(m, b):
    adx, plus, minus = b.adx()
    ready = recent(cross_up(plus, minus), 3) & (plus > minus) & (adx > 20) & (adx > shift(adx, 1))
    tired = (shift(adx, 1) > 40) & (adx < shift(adx, 1))
    return Setup(fresh(ready), sl=b.c - 1.75 * b.atr(), exit=cross_down(plus, minus) | tired)


@strategy(8, "Supertrend", "A", "M15 H1 H4",
          "Supertrend(10,3) yashilga o'tadi, narx EMA200 dan yuqorida.",
          "SL Supertrend chizig'i, u bilan birga suriladi. Rang almashsa chiqiladi", regime="trend")
def supertrend(m, b):
    line, side = b.memo("supertrend", lambda: ind.supertrend(b.h, b.l, b.c, 10, 3))
    turned = (side == 1) & (shift(side, 1) == -1)
    return Setup(turned & (b.c > b.ema(200)), sl=line, trail=np.where(side == 1, line, np.nan), exit=side == -1)


@strategy(9, "Parabolic SAR + EMA 200", "A", "M30 H1",
          "Narx EMA200 dan yuqorida, SAR nuqtasi sham ostiga o'tadi.",
          "SL SAR nuqtasi, har shamda suriladi. SAR narigi tomonga o'tsa chiqiladi", regime="trend")
def parabolic_sar(m, b):
    dot, side = b.memo("psar", lambda: ind.psar(b.h, b.l, 0.02, 0.2))
    turned = (side == 1) & (shift(side, 1) == -1)
    return Setup(turned & (b.c > b.ema(200)), sl=dot, trail=np.where(side == 1, dot, np.nan), exit=side == -1)


@strategy(10, "Ichimoku bulutidan chiqish", "A", "H4 D1",
          "Sham bulut ustida yopiladi, oldindagi bulut yashil, Chikou 26 sham oldingi narxdan yuqorida.",
          "SL Kijun ortida, yarmi 2R da, qolgani Kijun ostida yopilguncha", regime="trend")
def ichimoku_breakout(m, b):
    ich = b.memo("ichimoku", lambda: ind.ichimoku(b.h, b.l, b.c))
    over = b.c > np.maximum(ich.cloud_a, ich.cloud_b)
    ready = over & (ich.next_a > ich.next_b) & (b.c > shift(b.c, 26)) & (b.c > ich.kijun)
    signal = fresh(ready) & recent(fresh(over), 5)
    return Setup(signal, sl=below(ich.kijun, b), tp1_r=2, exit=b.c < ich.kijun)


@strategy(11, "Ichimoku Tenkan/Kijun kesishuvi", "A", "H1 H4",
          "Tenkan(9) Kijun(26) ni bulut ustida yuqoriga kesadi (faqat kuchli signal olinadi).",
          "SL Kijun dan 0.5 ATR pastda, TP 2R yoki teskari kesishuv", regime="trend")
def tenkan_kijun(m, b):
    ich = b.memo("ichimoku", lambda: ind.ichimoku(b.h, b.l, b.c))
    signal = cross_up(ich.tenkan, ich.kijun) & (b.c > np.maximum(ich.cloud_a, ich.cloud_b)) & (b.c > ich.kijun)
    return Setup(signal, sl=ich.kijun - 0.5 * b.atr(), tp_r=2, exit=cross_down(ich.tenkan, ich.kijun))


@strategy(12, "Donchian / Toshbaqalar (Turtle)", "A", "D1 H4",
          "Sham oldingi 20 shamning eng yuqori nuqtasi ustida yopiladi.",
          "SL 2 ATR, 10 shamlik Low yorilganda chiqiladi")
def turtle(m, b):
    signal = b.c > shift(ind.highest(b.h, 20), 1)
    return Setup(signal, sl=b.c - 2 * b.atr(), trail=lowest(b.l, 10))


@strategy(13, "Alligator + fraktal", "A", "H1 H4",
          "Alligator yuqoriga ochilgan (Lips > Teeth > Jaw), Teeth ustidagi oxirgi yuqori fraktal yoriladi.",
          "SL oxirgi pastki fraktal ortida, narx Teeth ostida yopilsa chiqiladi", regime="trend")
def alligator(m, b):
    jaw, teeth, lips = b.memo("alligator", lambda: ind.alligator(b.h, b.l))
    p = b.pivots(2, 2)
    signal = (lips > teeth) & (teeth > jaw) & (p.hi1 > teeth) & break_of(b, p.hi1)
    return Setup(signal, sl=below(np.fmin(p.lo1, b.l), b), exit=b.c < teeth)


@strategy(14, "Elder: uch ekran", "A", "H1",
          "D1 da MACD gistogrammasi o'smoqda, H4 da Stochastic 30 dan past. H1 oldingi sham tepasiga BUY stop.",
          "SL oxirgi H1 swing ortida, TP 2.5R", regime="trend")
def triple_screen(m, b):
    day_up = from_higher(m, b, "D1", lambda d: d.macd()[2] > shift(d.macd()[2], 1)) == 1
    pulled_back = from_higher(m, b, "H4", lambda x: x.stoch()[0]) < 30
    return Setup(day_up & pulled_back, sl=below(swing_low(b), b), stop=above(b.h, b), valid=1, tp_r=2.5)


@strategy(15, "Heikin Ashi trendi", "A", "H1 H4",
          "Kamida 2 ta ketma-ket pastki soyasiz yashil HA sham, narx EMA50 dan yuqorida.",
          "SL oxirgi swing ortida, HA rangi almashsa chiqiladi", regime="trend")
def heikin_ashi(m, b):
    o, _, low, c = b.memo("ha", lambda: ind.heikin_ashi(b.o, b.h, b.l, b.c))
    strong = (c > o) & (low >= o - 1e-9)
    signal = fresh(strong & shift(strong, 1)) & (b.c > b.ema(50))
    return Setup(signal, sl=below(swing_low(b), b), exit=c < o)


@strategy(16, "Hull MA burilishi", "A", "M30 H1",
          "HMA(55) pastdan yuqoriga qayriladi, narx EMA200 dan yuqorida.",
          "SL 1.5 ATR, TP 2R yoki HMA teskari qayrilganda", regime="trend")
def hull_turn(m, b):
    line = b.hma(55)
    prev = shift(line, 1)
    signal = (line > prev) & (prev <= shift(line, 2)) & (b.c > b.ema(200))
    return Setup(signal, sl=b.c - 1.5 * b.atr(), tp_r=2, exit=line < prev)
