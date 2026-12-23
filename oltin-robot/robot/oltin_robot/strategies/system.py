"""I guruh: tizimli (97, 99, 100)."""
from datetime import datetime, timezone

import numpy as np

from ..indicators import shift
from ..setups import Setup, below, day_atr, group_open, running_low, strategy, week


def _dates(b):
    """Shamlar tushgan oy va kun."""
    d = b.t.astype("datetime64[s]").astype("datetime64[D]")
    month = d.astype("datetime64[M]")
    return month.astype(int) % 12 + 1, (d - month).astype(int) + 1, month.astype(int)


def _end_of_january(ts):
    d = datetime.fromtimestamp(ts, timezone.utc)
    return int(datetime(d.year + (d.month == 12), 1, 31, tzinfo=timezone.utc).timestamp())


@strategy(97, "Mavsumiylik (yanvar effekti)", "I", "D1",
          "27-dekabr - 5-yanvar oralig'ida kun EMA50 dan yuqorida yopiladi. Yiliga 1 marta, faqat BUY.",
          "SL 2.5 ATR, yanvar oxirida yopiladi", sides=(1,))
def january_effect(m, b):
    month, day, index = _dates(b)
    season = ((month == 12) & (day >= 27)) | ((month == 1) & (day <= 5))
    ready = season & (b.c > b.ema(50))
    year = np.where(month == 12, index // 12 + 1, index // 12)
    first = np.zeros(len(b), bool)
    hits = np.flatnonzero(ready)
    first[hits[np.unique(year[hits], return_index=True)[1]]] = True
    return Setup(first, sl=b.c - 2.5 * b.atr(), close_at=_end_of_january)


@strategy(99, "Dushanba gepi", "I", "M15 H1",
          "Dushanba ochilishi juma yopilishidan D1 ATR ning 20-50% iga past. Birinchi soatda narx pastga davom etmaydi.",
          "SL birinchi soat pasti ortida, TP juma yopilish narxi")
def monday_gap(m, b):
    w = week(b)
    start = group_open(b, w)
    friday = np.where(start > 0, b.c[np.maximum(start - 1, 0)], np.nan)
    opened, hour_end = b.o[start], b.t[start] + 3600
    gap = friday - opened
    size = day_atr(m, b)
    low = running_low(b, w, b.end <= hour_end)
    signal = (b.end == hour_end) & (gap >= 0.2 * size) & (gap <= 0.5 * size) & (b.c >= opened)
    return Setup(signal, sl=below(low, b), tp=friday)


@strategy(100, "Vaqtli momentum", "I", "D1",
          "Oyning birinchi kunida narx 252 savdo kuni (12 oy) oldingisidan yuqori. Faqat BUY.",
          "SL 3 ATR, yangi oyda signal o'zgarsa chiqiladi", sides=(1,))
def time_momentum(m, b):
    index = _dates(b)[2]
    new_month = np.concatenate(([False], index[1:] != index[:-1]))
    year_ago = shift(b.c, 252)
    return Setup(new_month & (b.c > year_ago), sl=b.c - 3 * b.atr(), exit=new_month & (b.c < year_ago))
