"""Vaqt qoidalari qo'llanmadagi Toshkent jadvaliga mos bo'lishi kerak."""
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from oltin_robot import sessions as s

TOSHKENT = timezone(timedelta(hours=5))
QISH = datetime(2026, 1, 14, tzinfo=timezone.utc)  # chorshanba
YOZ = datetime(2026, 7, 15, tzinfo=timezone.utc)  # chorshanba


def utc(y, m, d, hh=0, mm=0):
    return int(datetime(y, m, d, hh, mm, tzinfo=timezone.utc).timestamp())


def toshkent(ts):
    return datetime.fromtimestamp(int(ts), TOSHKENT).strftime("%H:%M")


@pytest.mark.parametrize("kun, kutilgan", [(QISH, "13:00"), (YOZ, "12:00")])
def test_london_ochilishi(kun, kutilgan):
    assert toshkent(s.london_open(int(kun.timestamp()))) == kutilgan


@pytest.mark.parametrize("kun, kutilgan", [(QISH, "18:20"), (YOZ, "17:20")])
def test_comex_ochilishi(kun, kutilgan):
    assert toshkent(s.comex_open(int(kun.timestamp()))) == kutilgan


@pytest.mark.parametrize("kun, kutilgan", [(QISH, "18:30"), (YOZ, "17:30")])
def test_aqsh_statistikasi_vaqti(kun, kutilgan):
    assert toshkent(s.us_data(int(kun.timestamp()))) == kutilgan


def test_kunlik_tanaffus_qish_va_yoz():
    # qo'llanma: 03:00-04:00 / 02:00-03:00 Toshkent vaqti
    assert s.market_open(utc(2026, 1, 14, 21, 59))
    assert not s.market_open(utc(2026, 1, 14, 22, 0))
    assert not s.market_open(utc(2026, 1, 14, 22, 59))
    assert s.market_open(utc(2026, 1, 14, 23, 0))
    assert not s.market_open(utc(2026, 7, 15, 21, 30))
    assert s.market_open(utc(2026, 7, 15, 22, 0))


def test_hafta_oxiri_yopiq():
    assert s.market_open(utc(2026, 1, 16, 21, 30))  # juma
    assert not s.market_open(utc(2026, 1, 16, 22, 30))
    assert not s.market_open(utc(2026, 1, 17, 12, 0))  # shanba
    assert not s.market_open(utc(2026, 1, 18, 22, 30))  # yakshanba, ochilishdan oldin
    assert s.market_open(utc(2026, 1, 18, 23, 0))


def test_kirish_taqiqi_sabablari():
    assert s.entry_block(utc(2026, 1, 14, 12, 0)) is None
    assert "tanaffus" in s.entry_block(utc(2026, 1, 14, 21, 40))
    assert "tanaffus" in s.entry_block(utc(2026, 1, 14, 23, 20))
    assert "juma" in s.entry_block(utc(2026, 1, 16, 19, 0))
    assert "yopiq" in s.entry_block(utc(2026, 1, 17, 12, 0))


def test_ochiq_vaqt_hafta_oxirini_hisoblamaydi():
    juma, yakshanba = utc(2026, 1, 16, 21, 0), utc(2026, 1, 18, 23, 30)
    # juma 21:00-22:00 (1 soat) va yakshanba 23:00-23:30 (0.5 soat)
    assert s.open_seconds(juma, yakshanba) == pytest.approx(5400, abs=300)
    assert s.open_seconds(yakshanba, juma) == 0


def test_kam_likvidlik_davri():
    assert not s.low_liquidity(utc(2026, 12, 23, 12))
    assert s.low_liquidity(utc(2026, 12, 24, 0))
    assert s.low_liquidity(utc(2027, 1, 2, 23))
    assert not s.low_liquidity(utc(2027, 1, 3, 0))


def test_mahalliy_daqiqa_massivda():
    t = np.array([utc(2026, 1, 14, 13, 20), utc(2026, 7, 15, 12, 20)])
    assert s.local_minute(t, s.NEW_YORK).tolist() == [500, 500]  # 08:20


def test_sessiya_nomi():
    assert s.session_name(utc(2026, 1, 14, 3)) == "Osiyo"
    assert s.session_name(utc(2026, 1, 14, 10)) == "London"
    assert s.session_name(utc(2026, 1, 14, 14)) == "London + Nyu-York"
    assert s.session_name(utc(2026, 1, 14, 19)) == "Nyu-York"
    assert s.session_name(utc(2026, 1, 17, 12)) == "Bozor yopiq"


# --- panel uchun savdo kuni ---------------------------------------------------------


def kun(*vaqt):
    return s.day_plan(utc(*vaqt))


def test_qishda_savdo_kuni_va_sessiyalar():
    d = kun(2026, 1, 14, 10)  # chorshanba
    assert (d["from"], d["to"]) == (utc(2026, 1, 13, 23), utc(2026, 1, 14, 22))
    assert [(x["name"], x["from"], x["to"]) for x in d["sessions"]] == [
        ("Osiyo", utc(2026, 1, 13, 23), utc(2026, 1, 14, 8)),
        ("London", utc(2026, 1, 14, 8), utc(2026, 1, 14, 17)),
        ("Nyu-York", utc(2026, 1, 14, 13), utc(2026, 1, 14, 22))]


def test_yozda_hammasi_bir_soat_oldin():
    d = kun(2026, 7, 15, 10)
    assert (d["from"], d["to"]) == (utc(2026, 7, 14, 22), utc(2026, 7, 15, 21))
    assert [x["from"] for x in d["sessions"]] == [utc(2026, 7, 14, 22), utc(2026, 7, 15, 7), utc(2026, 7, 15, 12)]


def test_tanaffusda_va_dam_olish_kunida_keyingi_savdo_kuni():
    assert kun(2026, 1, 14, 22)["from"] == kun(2026, 1, 14, 22, 30)["from"] == utc(2026, 1, 14, 23)  # tanaffus: ertangi kun
    for t in ((2026, 1, 9, 22, 5), (2026, 1, 10, 12), (2026, 1, 11, 12)):  # juma kechqurun, shanba, yakshanba
        assert (kun(*t)["from"], kun(*t)["to"]) == (utc(2026, 1, 11, 23), utc(2026, 1, 12, 22))


@pytest.mark.parametrize("bosh", [utc(2026, 1, 12), utc(2026, 7, 13), utc(2026, 3, 8), utc(2026, 3, 27),
                                  utc(2026, 1, 18), utc(2026, 11, 23), utc(2026, 12, 21), utc(2026, 12, 28)])
def test_kun_rejasi_savdo_qoidalariga_mos(bosh):
    """Paneldagi chiziq robotning haqiqiy qoidalaridan farq qilmasin: har 5 daqiqada solishtiriladi."""
    for t in range(bosh, bosh + 7 * 86400, 300):
        if not s.market_open(t):
            continue
        d = s.day_plan(t)
        assert d["from"] <= t < d["to"]
        taqiq = [x["why"] for x in d["quiet"] if x["from"] <= t < x["to"]]
        assert bool(taqiq) == (s.entry_block(t) is not None), t
        ochiq = [x["name"] for x in d["sessions"] if x["from"] <= t < x["to"]]
        assert " + ".join(x for x in ochiq if x != "Osiyo") == s.session_name(t).replace("Osiyo", "") and ochiq, t
