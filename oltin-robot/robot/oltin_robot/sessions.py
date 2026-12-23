"""Bozor vaqtlari. Ichkarida hamma vaqt UTC soniyada.

Yozgi/qishki vaqt Nyu-York va London soatlaridan olinadi, shuning uchun
qo'llanmadagi "qishda / yozda" jadvali o'zi chiqadi.
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

import numpy as np

DAY = 86400
LONDON = "Europe/London"
NEW_YORK = "America/New_York"

BREAK_START, BREAK_END = 17 * 60, 18 * 60  # kunlik tanaffus, Nyu-York vaqti
BREAK_MARGIN = 30  # tanaffus atrofida spred kengayadi
FRIDAY_LAST_ENTRY = 13 * 60
DAY_CLOSE = 16 * 60 + 30
SESSION = (8 * 60, 17 * 60)  # London va Nyu-York ish vaqti, o'z soati bilan


@lru_cache(maxsize=None)
def _offset(day: int, tz: str) -> int:
    noon = datetime.fromtimestamp(day * DAY + DAY // 2, ZoneInfo(tz))
    return int(noon.utcoffset().total_seconds())


def offsets(t, tz: str):
    """UTC dan farq, soniyada."""
    if np.ndim(t) == 0:
        return _offset(int(t) // DAY, tz)
    days, inv = np.unique(np.asarray(t) // DAY, return_inverse=True)
    return np.array([_offset(int(d), tz) for d in days], dtype=np.int64)[inv]


def local_minute(t, tz: str):
    """Mahalliy yarim tundan beri o'tgan daqiqa."""
    return (t + offsets(t, tz)) % DAY // 60


def _at_local(t, tz: str, minutes: int):
    """t tushgan UTC kunidagi mahalliy soat."""
    day_start = t // DAY * DAY
    return day_start + minutes * 60 - offsets(day_start, tz)


def london_open(t):
    return _at_local(t, LONDON, 8 * 60)


def comex_open(t):
    return _at_local(t, NEW_YORK, 8 * 60 + 20)


def us_data(t):
    """AQSH statistikasi (CPI, NFP, PCE) chiqadigan vaqt."""
    return _at_local(t, NEW_YORK, 8 * 60 + 30)


def _ny_clock(t):
    local = t + offsets(t, NEW_YORK)
    weekday = (local // DAY + 3) % 7  # dushanba = 0
    return weekday, local % DAY // 60


def usual_news(t: int) -> list[int]:
    """Dollar xabarlari odatda chiqadigan vaqtlar: har ish kuni 08:30, chorshanba yana 14:00 (FOMC), Nyu-York."""
    weekday = _ny_clock(t)[0]
    return ([us_data(t)] if weekday < 5 else []) + ([_at_local(t, NEW_YORK, 14 * 60)] if weekday == 2 else [])


def market_open(t):
    """Oltin savdosi ochiqmi. Son ham, massiv ham bo'ladi."""
    wd, minute = _ny_clock(t)
    closed = (
        (wd == 5)
        | ((wd == 4) & (minute >= BREAK_START))
        | ((wd == 6) & (minute < BREAK_END))
        | ((wd <= 3) & (minute >= BREAK_START) & (minute < BREAK_END))
    )
    return ~closed if np.ndim(t) else not closed


def entry_block(t: int) -> str | None:
    """Yangi savdo ochib bo'lmaydigan vaqt bo'lsa, sababini qaytaradi."""
    wd, minute = _ny_clock(t)
    if not market_open(t):
        return "kunlik tanaffus" if wd <= 3 else "bozor yopiq"
    if BREAK_START - BREAK_MARGIN <= minute < BREAK_START or BREAK_END <= minute < BREAK_END + BREAK_MARGIN:
        return "kunlik tanaffus yaqin, spred keng"
    if wd == 4 and minute >= FRIDAY_LAST_ENTRY:
        return "juma kechqurun, hafta oxiri gepi xavfi"
    return None


def open_seconds(a: int, b: int) -> int:
    """a va b orasida bozor necha soniya ochiq bo'lgan."""
    if b <= a:
        return 0
    grid = np.arange(a, b, 60)
    return int(market_open(grid).sum()) * 60


def day_close(t: int) -> int:
    """Kunlik savdolar yopiladigan payt: tanaffusdan yarim soat oldin."""
    off = _offset(int(t) // DAY, NEW_YORK)
    local = t + off
    day, minute = local // DAY, local % DAY // 60
    if minute >= BREAK_END:
        day += 1
    while (day + 3) % 7 >= 5:
        day += 1
    return int(day * DAY + DAY_CLOSE * 60 - _offset(int(day), NEW_YORK))


def is_friday_close(t: int) -> bool:
    """Juma yopilishidan oldingi oxirgi yarim soat."""
    wd, minute = _ny_clock(t)
    return bool(wd == 4 and DAY_CLOSE <= minute < BREAK_START)


def low_liquidity(t: int) -> bool:
    """24-dekabrdan 2-yanvargacha likvidlik past."""
    d = datetime.fromtimestamp(t, timezone.utc)
    return (d.month == 12 and d.day >= 24) or (d.month == 1 and d.day <= 2)


def day_plan(t: int) -> dict:
    """Panel uchun savdo kuni: chegaralari, sessiyalar va yangi savdo ochilmaydigan oraliqlar.

    Bozor yopiq bo'lsa, keyingi savdo kuni olinadi.
    """
    local = int(t + offsets(t, NEW_YORK))
    day = local // DAY + (local % DAY // 60 >= BREAK_START)
    while (day + 3) % 7 >= 5:
        day += 1
    at = lambda d, tz, minute: int(_at_local(d * DAY, tz, minute))
    ny = lambda d, minute: at(d, NEW_YORK, minute)
    start, end, london = ny(day - 1, BREAK_END), ny(day, BREAK_START), at(day, LONDON, SESSION[0])
    friday = (day + 3) % 7 == 4
    return {
        "from": start, "to": end,
        "sessions": [{"name": "Osiyo", "from": start, "to": london},
                     {"name": "London", "from": london, "to": at(day, LONDON, SESSION[1])},
                     {"name": "Nyu-York", "from": ny(day, SESSION[0]), "to": ny(day, SESSION[1])}],
        "quiet": [{"from": start, "to": start + BREAK_MARGIN * 60, "why": "Tanaffusdan keyin spred keng"},
                  {"from": ny(day, FRIDAY_LAST_ENTRY if friday else BREAK_START - BREAK_MARGIN), "to": end,
                   "why": "Hafta oxiri oldidan" if friday else "Tanaffus oldidan spred keng"}],
    }


def session_name(t: int) -> str:
    if not market_open(t):
        return "Bozor yopiq"
    london = SESSION[0] <= local_minute(t, LONDON) < SESSION[1]
    new_york = SESSION[0] <= local_minute(t, NEW_YORK) < SESSION[1]
    if london and new_york:
        return "London + Nyu-York"
    if london:
        return "London"
    if new_york:
        return "Nyu-York"
    return "Osiyo"
