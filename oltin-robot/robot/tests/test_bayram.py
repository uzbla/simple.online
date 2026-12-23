"""Bayramlar. Exness'ning 2026-yilgi jadvali: oltin 24-dekabr 18:45 da yopiladi va 27-dekabr 23:05 da ochiladi,
31-dekabr 21:58 dan 3-yanvar 23:05 gacha yana yopiq. AQSH bayramlarida bozor kunduzi erta yopiladi."""
from datetime import date, timedelta

import numpy as np
import pytest

from oltin_robot import sessions as s
from yasash import utc


def ny(kun: date, soat, daqiqa=0):
    """Nyu-York vaqtidagi payt."""
    t = utc(kun.year, kun.month, kun.day, soat, daqiqa)
    return t - s._offset(t // s.DAY, s.NEW_YORK)


def test_rojdestvo_va_yangi_yilda_bozor_yopiq():
    assert s.market_open(utc(2026, 12, 24, 17, 59)) and s.market_open(utc(2026, 12, 31, 21, 30))
    yopiq = [(2026, 12, 24, 18, 45), (2026, 12, 24, 23, 30), (2026, 12, 25, 15), (2026, 12, 25, 23, 30), (2026, 12, 27, 22),
             (2026, 12, 31, 22, 10), (2026, 12, 31, 23, 30), (2027, 1, 1, 15), (2027, 1, 3, 22)]
    assert [t for t in yopiq if s.market_open(utc(*t))] == []
    assert s.market_open(utc(2026, 12, 27, 23, 5)) and s.market_open(utc(2027, 1, 3, 23, 5))


def test_hafta_ortasidagi_bayram_kechqurun_tugaydi():
    """2025: Rojdestvo payshanba, bozor o'sha kuni 23:00 UTC da qayta ochilgan."""
    assert not s.market_open(utc(2025, 12, 24, 23, 30)) and not s.market_open(utc(2025, 12, 25, 21))
    assert s.market_open(utc(2025, 12, 25, 23, 5)) and s.market_open(utc(2025, 12, 26, 15))


@pytest.mark.parametrize("kun", [
    date(2024, 3, 29), date(2025, 4, 18), date(2026, 4, 3), date(2027, 3, 26), date(2028, 4, 14),  # Pasxadan oldingi juma
    date(2024, 1, 1), date(2025, 1, 1), date(2024, 12, 25),
    date(2022, 12, 26), date(2023, 1, 2),  # yakshanbaga tushgan bayram dushanbaga ko'chadi
    date(2021, 12, 24), date(2027, 12, 24),  # shanbaga tushgan Rojdestvo jumaga
])
def test_kun_boyi_yopiq_bayramlar(kun):
    kecha = kun - timedelta(1)
    assert not any(s.market_open(ny(kun, soat)) for soat in range(17)) and not s.market_open(ny(kecha, 19))


def test_shanbaga_tushgan_yangi_yil_jumaga_kochmaydi():
    assert s.market_open(ny(date(2021, 12, 31), 16)) and s.market_open(ny(date(2027, 12, 31), 16))


ERTA = [date(2026, 1, 19), date(2026, 2, 16), date(2026, 5, 25), date(2026, 6, 19), date(2026, 7, 3), date(2026, 9, 7),
        date(2026, 11, 26), date(2026, 11, 27), date(2026, 12, 24), date(2027, 6, 18), date(2027, 7, 5), date(2027, 5, 31)]


@pytest.mark.parametrize("kun", ERTA)
def test_aqsh_bayramlarida_erta_yopiladi(kun):
    assert s.market_open(ny(kun, 12, 59)) and not s.market_open(ny(kun, 13)) and not s.market_open(ny(kun, 16))
    assert s.entry_block(ny(kun, 12)) is None or kun.weekday() == 4 or kun == date(2026, 12, 24)
    assert "bayram" in s.entry_block(ny(kun, 12, 45)) and "bayram" in s.entry_block(ny(kun, 14))


def test_oddiy_kunlar_ozgarmagan():
    """Bir yilda faqat bayramlar farq qiladi: 3 ta yopiq va 9 ta erta yopiladigan kun."""
    kunlar = [date(2026, 1, 1) + timedelta(k) for k in range(365)]
    ish = [k for k in kunlar if k.weekday() < 5]
    boshqacha = [k for k in ish if not s.market_open(ny(k, 16))]
    assert set(boshqacha) == {date(2026, 1, 1), date(2026, 4, 3), date(2026, 12, 25)} | {k for k in ERTA if k.year == 2026}
    t = np.arange(utc(2026, 11, 20), utc(2026, 12, 29), 900)
    assert s.market_open(t).tolist() == [s.market_open(int(x)) for x in t]


def test_ochiq_vaqt_bayramni_hisoblamaydi():
    # 24-dekabr 17:00-18:00 (1 soat) va 27-dekabr 23:00-23:30 (yarim soat)
    assert s.open_seconds(utc(2026, 12, 24, 17), utc(2026, 12, 27, 23, 30)) == 5400


@pytest.mark.parametrize("vaqt, sabab", [
    ((2026, 1, 16, 21, 30), "Juma yopilishi"), ((2026, 1, 16, 21, 29), None), ((2026, 1, 16, 22), None),
    ((2026, 12, 24, 17, 40), "Bayram"), ((2026, 12, 24, 17, 20), None), ((2026, 12, 31, 21, 40), "Bayram"),
    ((2026, 4, 2, 20, 40), "Bayram"),  # Good Friday oldidagi payshanba, yozgi vaqt
    ((2026, 11, 27, 17, 40), "Juma yopilishi"),  # Black Friday: bozor erta yopiladi
    ((2026, 11, 26, 17, 40), None), ((2026, 1, 19, 17, 40), None),  # kechqurun yana ochiladi
    ((2026, 1, 14, 21, 40), None), ((2026, 12, 25, 21, 40), None),
    ((2026, 12, 25, 4, 45), None), ((2026, 1, 17, 4, 45), None)])  # yopilgandan keyingi yarim tun
def test_uzun_yopilishdan_oldingi_yarim_soat(vaqt, sabab):
    topildi = s.last_call(utc(*vaqt))
    assert topildi is None if sabab is None else topildi.startswith(sabab)


def test_kunlik_savdo_yopiladigan_payt():
    assert s.day_close(utc(2026, 12, 24, 10)) == utc(2026, 12, 24, 17, 30)
    assert s.day_close(utc(2026, 12, 24, 23, 30)) == utc(2026, 12, 28, 21, 30)
    assert s.day_close(utc(2026, 12, 31, 23, 30)) == utc(2027, 1, 4, 21, 30)
    assert s.day_close(utc(2026, 1, 14, 10)) == utc(2026, 1, 14, 21, 30)


def test_bayram_oldidan_yangi_savdo_yoq():
    assert s.entry_block(utc(2026, 12, 24, 13, 30)) is None
    assert "bayram" in s.entry_block(utc(2026, 12, 24, 14, 30)) and "bayram" in s.entry_block(utc(2026, 12, 31, 18, 30))
    assert "bayram" in s.entry_block(utc(2026, 12, 25, 12)) and "bayram" in s.entry_block(utc(2026, 12, 31, 22, 10))
    assert s.entry_block(utc(2026, 12, 26, 12)) == s.entry_block(utc(2026, 1, 16, 22, 10)) == "bozor yopiq"
    assert s.entry_block(utc(2026, 12, 31, 17)) is None


def test_paneldagi_kun_bayramni_otkazib_yuboradi():
    keyingi = (utc(2026, 12, 27, 23), utc(2026, 12, 28, 22))
    for t in ((2026, 12, 24, 18, 30), (2026, 12, 25, 10), (2026, 12, 26, 10)):
        kun = s.day_plan(utc(*t))
        assert (kun["from"], kun["to"]) == keyingi
    kun = s.day_plan(utc(2026, 12, 24, 10))
    assert kun["to"] == utc(2026, 12, 24, 18) and max(x["to"] for x in kun["sessions"]) == kun["to"]
    assert "bayram" in kun["quiet"][-1]["why"].lower()
