import json

import pytest

from oltin_robot.news import Calendar
from oltin_robot.sessions import day_plan
from oltin_robot.settings import Settings
from yasash import utc

S = Settings()
CPI = utc(2026, 1, 13, 13, 30)  # seshanba, 08:30 Nyu-York
XOM = [
    {"title": "CPI m/m", "country": "USD", "date": "2026-01-13T08:30:00-05:00", "impact": "High"},
    {"title": "Retail Sales", "country": "USD", "date": "2026-01-14T08:30:00-05:00", "impact": "Medium"},
    {"title": "GDP m/m", "country": "GBP", "date": "2026-01-15T02:00:00-05:00", "impact": "High"},
    {"title": "FOMC Statement", "country": "USD", "date": "2026-01-14T14:00:00-05:00", "impact": "High"},
    {"title": "Buzuq", "country": "USD", "date": "All Day", "impact": "High"},
]


class Yuklagich:
    def __init__(self, javob):
        self.javob, self.soni = javob, 0

    def __call__(self):
        self.soni += 1
        if isinstance(self.javob, Exception):
            raise self.javob
        return self.javob


def taqvim(javob=None, now=utc(2026, 1, 12, 1), cache=None):
    y = Yuklagich(json.dumps(XOM) if javob is None else javob)
    c = Calendar(y, cache)
    c.refresh(now)
    return c, y


def test_faqat_dollar_boyicha_muhim_yangilik():
    c, _ = taqvim()
    assert [e["title"] for e in c.events] == ["CPI m/m", "FOMC Statement"]
    assert c.events[0]["ts"] == CPI


@pytest.mark.parametrize("daqiqa, toxtaydi", [(-31, False), (-30, True), (0, True), (30, True), (31, False)])
def test_yangilikdan_30_daqiqa_oldin_va_keyin(daqiqa, toxtaydi):
    c, _ = taqvim()
    sabab = c.block(CPI + daqiqa * 60, S)
    assert (sabab is not None) == toxtaydi
    if toxtaydi:
        assert "CPI m/m" in sabab


def test_filtr_ochirilsa_va_oraliq_ozgartirilsa():
    c, _ = taqvim()
    assert c.block(CPI, Settings(news_filter=False)) is None
    assert c.block(CPI - 50 * 60, Settings(news_before=60)) is not None


@pytest.mark.parametrize("javob", [OSError("internet yo'q"), "<html>Rate limited</html>", "[]", '{"a":1}', "null", "[1,2]"])
def test_taqvim_bolmasa_odatiy_vaqtlarda_toxtaydi(javob):
    """Taqvimsiz ham xavfli soatlarda savdo ochilmasin: 08:00-09:00, chorshanba 13:30-14:30 (Nyu-York)."""
    c, _ = taqvim(javob)
    assert c.ready(CPI) is False
    assert c.block(CPI, S) is not None
    assert c.block(CPI + 3 * 3600, S) is None
    assert c.block(utc(2026, 1, 14, 19, 0), S) is not None and c.block(utc(2026, 1, 15, 19, 0), S) is None
    assert c.block(utc(2026, 1, 18, 13, 30), S) is None  # yakshanba


def test_otgan_hafta_taqvimi_bu_haftaga_yaramaydi():
    c, _ = taqvim()
    assert c.ready(utc(2026, 1, 16, 12)) and not c.ready(utc(2026, 1, 20, 12))
    assert c.block(utc(2026, 1, 20, 13, 30), S) is not None


def test_saytni_bezovta_qilmaydi():
    c, y = taqvim()
    for soat in range(4):
        c.refresh(utc(2026, 1, 12, 1) + soat * 3600)
    assert y.soni == 1
    c.refresh(utc(2026, 1, 12, 8))
    assert y.soni == 2
    c, y = taqvim(OSError())
    c.refresh(utc(2026, 1, 12, 1) + 600)
    assert y.soni == 1  # xatodan keyin ham bir soat kutadi
    c.refresh(utc(2026, 1, 12, 2, 1))
    assert y.soni == 2


def test_kompyuter_soati_oldinga_ketib_qaytsa_taqvim_qotib_qolmaydi():
    c, y = taqvim(now=utc(2026, 3, 1))
    c.refresh(utc(2026, 1, 12, 1))
    assert y.soni == 2


def test_mintaqasi_yozilmagan_vaqtga_ishonilmaydi():
    soat = [e | {"date": e["date"][:19]} for e in XOM]
    assert not taqvim(json.dumps(soat))[0].ready(CPI)


def test_qayta_yonganda_saqlangan_taqvimdan_foydalanadi():
    c, _ = taqvim()
    c2, y2 = taqvim(OSError(), now=utc(2026, 1, 12, 3), cache=json.loads(json.dumps(c.cache())))
    assert c2.ready(CPI) and "CPI" in c2.block(CPI, S)


def test_xato_bolsa_eski_shu_haftalik_taqvim_qoladi():
    c, y = taqvim()
    y.javob = OSError()
    c.refresh(utc(2026, 1, 13, 1))
    assert c.ready(CPI) and len(c.listing(day_plan(utc(2026, 1, 13, 1)))) == 2


def test_panel_uchun_royxat_shu_savdo_kunidan_boshlanadi():
    """Bugun chiqib bo'lgan yangilik ham kun chizig'ida ko'rinadi, kechagisi ko'rinmaydi."""
    c, _ = taqvim()
    assert [e["title"] for e in c.listing(day_plan(CPI + 7200))] == ["CPI m/m", "FOMC Statement"]
    assert [e["title"] for e in c.listing(day_plan(CPI + 86400))] == ["FOMC Statement"]


def test_taqvim_bolmasa_royxatda_odatiy_vaqtlar():
    c, _ = taqvim(OSError())
    chorshanba = day_plan(utc(2026, 1, 13, 23, 30))  # savdo kuni chorshanba, UTC da hali seshanba
    assert [e["ts"] for e in c.listing(chorshanba)] == [utc(2026, 1, 14, 13, 30), utc(2026, 1, 14, 19)]
