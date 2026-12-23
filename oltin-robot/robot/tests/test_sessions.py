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
