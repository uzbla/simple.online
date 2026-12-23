"""Bozor vaqtlari. Ichkarida hamma vaqt UTC soniyada.

Yozgi/qishki vaqt Nyu-York va London soatlaridan olinadi, shuning uchun
qo'llanmadagi "qishda / yozda" jadvali o'zi chiqadi.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

import numpy as np

DAY = 86400
LONDON = "Europe/London"
NEW_YORK = "America/New_York"

BREAK_START, BREAK_END = 17 * 60, 18 * 60  # kunlik tanaffus, Nyu-York vaqti
DAY_START = BREAK_END - 24 * 60  # savdo kuni kecha kechqurun ochiladi
BREAK_MARGIN = 30  # tanaffus atrofida spred kengayadi, kunlik savdolar ham shuncha oldin yopiladi
HOLIDAY_CLOSE = 13 * 60  # AQSH bayramlarida bozor 13:00 dan 14:45 gacha yopilib bo'ladi, eng ertasi olinadi
LONG_MARGIN = 4 * 60  # hafta oxiri va bayram oldidan shuncha vaqt yangi savdo ochilmaydi
SESSION = (8 * 60, 17 * 60)  # London va Nyu-York ish vaqti, o'z soati bilan


@lru_cache(maxsize=None)
def _offset(day: int, tz: str) -> int:
    noon = datetime.fromtimestamp(day * DAY + DAY // 2, ZoneInfo(tz))
    return int(noon.utcoffset().total_seconds())


def _by_day(day, f):
    """Kunga bog'liq qiymat. Son ham, massiv ham bo'ladi."""
    if np.ndim(day) == 0:
        return f(int(day))
    days, inv = np.unique(day, return_inverse=True)
    return np.array([f(int(d)) for d in days], dtype=np.int64)[inv]


def offsets(t, tz: str):
    """UTC dan farq, soniyada."""
    return _by_day(t // DAY, lambda day: _offset(day, tz))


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


# --- savdo kunlari ----------------------------------------------------------------------


def _easter(year: int) -> date:
    """Pasxa yakshanbasi (Meeus usuli)."""
    a, b, c = year % 19, year // 100, year % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    month, day = divmod(h + k - 7 * ((a + 11 * h + 22 * k) // 451) + 114, 31)
    return date(year, month, day + 1)


@lru_cache(maxsize=None)
def _holidays(year: int) -> dict[date, int]:
    """Oltin bozori erta yopiladigan yoki kun bo'yi yopiq (0) bayramlar, CME jadvali bo'yicha."""
    def nth(month: int, weekday: int, n: int) -> date:
        first = date(year, month, 1)
        return first + timedelta((weekday - first.weekday()) % 7 + 7 * (n - 1))

    def observed(month: int, day: int) -> date:
        """Shanbaga tushgan bayram jumaga, yakshanbaga tushgani dushanbaga ko'chadi."""
        d = date(year, month, day)
        return d + timedelta({5: -1, 6: 1}.get(d.weekday(), 0))

    thanksgiving = nth(11, 3, 4)
    early = [nth(1, 0, 3), nth(2, 0, 3), nth(6, 0, 1) - timedelta(7), observed(6, 19), observed(7, 4), nth(9, 0, 1),
             thanksgiving, thanksgiving + timedelta(1), date(year, 12, 24)]
    # Yangi yil shanbaga tushsa, 31-dekabr oddiy kun bo'lib qoladi: u bu yerda, keyingi yil ro'yxatida, qidirilmaydi
    closed = [observed(1, 1), _easter(year) - timedelta(2), observed(12, 25)]
    return dict.fromkeys(early, HOLIDAY_CLOSE) | dict.fromkeys(closed, 0)


@lru_cache(maxsize=None)
def _close(day: int) -> int:
    """Shu savdo kuni bozor yopiladigan daqiqa, Nyu-York vaqti. Kun bo'yi yopiq bo'lsa 0."""
    d = date(1970, 1, 1) + timedelta(int(day))
    return 0 if d.weekday() >= 5 else _holidays(d.year).get(d, BREAK_START)


def _weekday(day):
    return (day + 3) % 7  # dushanba = 0


def _session(t):
    """Savdo kuni va undagi daqiqa, Nyu-York vaqti. Kun kecha 18:00 da ochiladi, o'sha kechki daqiqalar manfiy."""
    local = t + offsets(t, NEW_YORK)
    day = local // DAY + (local % DAY // 60 >= BREAK_END)
    return day, (local - day * DAY) // 60


def _ending(day: int) -> tuple[int, str, str]:
    """Savdo kunining oxiri: qaysi daqiqadan yangi savdo ochilmaydi, nega, va panelda qanday yoziladi."""
    close, long = _close(day), not _close(day + 1)
    start = close - (LONG_MARGIN if long else BREAK_MARGIN)
    if close < BREAK_START:
        return start, "bayram, bozor erta yopiladi", "Bayram, bozor erta yopiladi"
    if not long:
        return start, "kunlik tanaffus yaqin, spred keng", "Tanaffus oldidan spred keng"
    if _weekday(day) == 4:
        return start, "juma kechqurun, hafta oxiri gepi xavfi", "Hafta oxiri oldidan"
    return start, "ertaga bayram, bozor uzoq yopiladi", "Bayram oldidan"


def usual_news(t: int) -> list[int]:
    """Dollar xabarlari odatda chiqadigan vaqtlar: har ish kuni 08:30, chorshanba yana 14:00 (FOMC), Nyu-York."""
    weekday = _weekday((t + offsets(t, NEW_YORK)) // DAY)
    return ([us_data(t)] if weekday < 5 else []) + ([_at_local(t, NEW_YORK, 14 * 60)] if weekday == 2 else [])


def market_open(t):
    """Oltin savdosi ochiqmi. Son ham, massiv ham bo'ladi."""
    day, minute = _session(t)
    close = _by_day(day, _close)
    ready = (close > 0) & (minute < close)
    return ready if np.ndim(t) else bool(ready)


def entry_block(t: int) -> str | None:
    """Yangi savdo ochib bo'lmaydigan vaqt bo'lsa, sababini qaytaradi."""
    day, minute = _session(t)
    close = _close(day)
    if not market_open(t):
        if close == BREAK_START and _close(day + 1):
            return "kunlik tanaffus"
        closed = day + (close == BREAK_START)
        return "bozor yopiq" if _weekday(closed) >= 5 else "bayram, bozor yopiq"
    if minute < DAY_START + BREAK_MARGIN:
        return "kunlik tanaffus yaqin, spred keng"
    start, why, _ = _ending(day)
    return why if minute >= start else None


def open_seconds(a: int, b: int) -> int:
    """a va b orasida bozor necha soniya ochiq bo'lgan."""
    if b <= a:
        return 0
    grid = np.arange(a, b, 60)
    return int(market_open(grid).sum()) * 60


def day_close(t: int) -> int:
    """Kunlik savdolar yopiladigan payt: bozor yopilishidan yarim soat oldin."""
    day = int(_session(t)[0])
    while not _close(day):
        day += 1
    return day * DAY + (_close(day) - BREAK_MARGIN) * 60 - _offset(day, NEW_YORK)


def last_call(t: int) -> str | None:
    """Hafta oxiri yoki bayram oldidan bozor yopilishiga yarim soat qolgan bo'lsa, sababi."""
    day, minute = _session(t)
    close = _close(day)
    if not close or _close(day + 1) or not close - BREAK_MARGIN <= minute < close:
        return None
    return "Juma yopilishi" if _weekday(day) == 4 else "Bayram oldidan yopildi"


def low_liquidity(t: int) -> bool:
    """24-dekabrdan 2-yanvargacha likvidlik past."""
    d = datetime.fromtimestamp(t, timezone.utc)
    return (d.month == 12 and d.day >= 24) or (d.month == 1 and d.day <= 2)


def day_plan(t: int) -> dict:
    """Panel uchun savdo kuni: chegaralari, sessiyalar va yangi savdo ochilmaydigan oraliqlar.

    Bozor yopiq bo'lsa, keyingi savdo kuni olinadi.
    """
    day, minute = (int(x) for x in _session(t))
    day += minute >= _close(day)
    while not _close(day):
        day += 1
    at = lambda d, tz, minute: int(_at_local(d * DAY, tz, minute))
    ny = lambda minute: at(day, NEW_YORK, minute)
    start, end, london = at(day - 1, NEW_YORK, BREAK_END), ny(_close(day)), at(day, LONDON, SESSION[0])
    last, _, why = _ending(day)
    return {
        "from": start, "to": end,
        "sessions": [{"name": "Osiyo", "from": start, "to": london},
                     {"name": "London", "from": london, "to": at(day, LONDON, SESSION[1])},
                     {"name": "Nyu-York", "from": ny(SESSION[0]), "to": min(ny(SESSION[1]), end)}],
        "quiet": [{"from": start, "to": start + BREAK_MARGIN * 60, "why": "Tanaffusdan keyin spred keng"},
                  {"from": ny(last), "to": end, "why": why}],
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
