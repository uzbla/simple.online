"""Pul hisobi: qo'llanmaning 3-qismidagi jadvallar va limitlar."""
from datetime import datetime, timezone

import pytest

from oltin_robot.risk import RiskBook, lot_size, min_balance
from oltin_robot.settings import FIELDS, Settings


def utc(d, hh=12, m=1, y=2026):
    return int(datetime(y, m, d, hh, tzinfo=timezone.utc).timestamp())


# --- lot -------------------------------------------------------------------

JADVAL = [  # balans, SL $, lot (risk 1%), qo'llanma 3.2
    (1000, 5, 0.02), (1000, 10, 0.01), (1000, 20, 0),
    (2000, 5, 0.04), (2000, 10, 0.02), (2000, 20, 0.01),
    (5000, 5, 0.10), (5000, 10, 0.05), (5000, 20, 0.02),
    (10000, 5, 0.20), (10000, 10, 0.10), (10000, 20, 0.05),
]


@pytest.mark.parametrize("balans, sl, lot", JADVAL)
def test_tayyor_lotlar_jadvali(balans, sl, lot):
    assert lot_size(balans, 1.0, sl) == pytest.approx(lot)


def test_lot_doim_pastga_yaxlitlanadi():
    assert lot_size(10_000, 0.5, 13.0) == pytest.approx(0.03)  # 0.0384...
    assert lot_size(10_000, 0.5, 0.1, vol_max=2.0) == 2.0
    assert lot_size(10_000, 0.5, 0) == 0  # SL yo'q bo'lsa savdo ham yo'q


@pytest.mark.parametrize("sl, balans", [(10, 1000), (20, 2000), (30, 3000)])
def test_kerakli_eng_kichik_balans(sl, balans):
    assert min_balance(sl, 1.0) == pytest.approx(balans)


# --- sozlamalar ------------------------------------------------------------


def test_sozlama_chegaralari():
    s, izoh = Settings.load({"risk_pct": 50, "day_loss_pct": 0.1, "news_filter": False, "begona": 1})
    assert s.risk_pct == 2.0 and s.day_loss_pct == 1.0 and s.news_filter is False
    assert len(izoh) == 2
    assert Settings.load({})[0] == Settings()


@pytest.mark.parametrize("raw", [{"risk_pct": "abc"}, {"risk_pct": None}, {"risk_pct": float("nan")},
                                 {"risk_pct": True}, {"loss_streak": [3]}, {"news_filter": "ha"}])
def test_buzuq_sozlama_ornida_standart_qiymat(raw):
    s, izoh = Settings.load(raw)
    assert s == Settings() and izoh


def test_strategiyalar_royxati_tekshiriladi():
    s, izoh = Settings.load({"strategies": ["1:H4", "1:H4", "999:H1", "1:M5", 5]})
    assert s.strategies == ("1:H4",) and izoh
    assert Settings.load({"strategies": []})[0].strategies == ()


def test_har_bir_sozlama_maydoni_tavsiflangan():
    s = Settings()
    for f in FIELDS:
        assert hasattr(s, f.key) and f.label and f.hint
        if f.kind != "belgi":
            assert f.lo <= getattr(s, f.key) <= f.hi


# --- limitlar --------------------------------------------------------------


def kitob(balans=10_000, t=None):
    b = RiskBook()
    b.mark(t or utc(14), balans, 0)
    return b


def test_kunlik_limit_savdoni_toxtatadi_va_ertasi_ochiladi():
    b, s = kitob(), Settings()
    b.closed(utc(14, 13), -200, -1)
    b.mark(utc(14, 13), 9800, -99)
    assert b.halt(s) is None
    b.mark(utc(14, 14), 9800, -101)  # ochiq zarar bilan birga 3.01%
    h = b.halt(s)
    assert h.close_all and "kunlik" in h.reason.lower()
    b.mark(utc(14, 15), 9800, 500)  # shu kuni qaytib ochilmaydi
    assert b.halt(s).close_all
    b.mark(utc(15, 1), 9700, 0)
    assert b.halt(s) is None


def test_haftalik_limit():
    b, s = kitob(t=utc(12)), Settings()
    for kun in (12, 13, 14):
        b.mark(utc(kun, 1), 10_000, 0)
        b.closed(utc(kun, 13), -205, -1)
    b.mark(utc(14, 14), 9385, 0)
    assert "hafta" in b.halt(s).reason.lower()
    b.mark(utc(16, 14), 9385, 0)
    assert b.halt(s)
    b.mark(utc(19, 1), 9385, 0)  # yangi hafta
    assert b.halt(s) is None


def test_oylik_limit_keyingi_oygacha():
    b, s = kitob(t=utc(2)), Settings()
    for i, kun in enumerate((5, 12, 19, 26)):
        b.mark(utc(kun, 1), 10_000 - 255 * i, 0)
        b.closed(utc(kun, 13), -255, -1)
    b.mark(utc(26, 14), 8980, 0)
    assert "oylik" in b.halt(s).reason.lower()
    b.mark(utc(2, 1, m=2), 8980, 0)
    assert b.halt(s) is None


def test_ketma_ket_uch_zarar_shu_kunni_tugatadi():
    b, s = kitob(), Settings()
    for r in (-1, -1, 0.02, -1):  # nolga yaqin natija hisobga kirmaydi
        b.closed(utc(14, 13), r * 10, r)
    b.mark(utc(14, 13), 9970, 0)
    h = b.halt(s)
    assert "3" in h.reason and not h.close_all  # ochiq savdolar SL/TP bilan davom etadi
    b.mark(utc(15, 1), 9970, 0)
    assert b.halt(s) is None


def test_foydali_savdo_ketma_ketlikni_uzadi():
    b, s = kitob(), Settings()
    for r in (-1, -1, 2, -1, -1):
        b.closed(utc(14, 13), r * 10, r)
    assert b.halt(s) is None


def test_pul_solish_va_yechish_limitga_tasir_qilmaydi():
    b, s = kitob(), Settings()
    b.mark(utc(14, 13), 5_000, 0)  # 5000$ yechib olindi
    assert b.halt(s) is None
    assert b.status(s)["day"]["loss_pct"] == 0


def test_kecha_ochilgan_savdo_faqat_bugungi_harakati_bilan_hisoblanadi():
    b, s = kitob(), Settings()
    b.mark(utc(14, 20), 10_000, 250)
    b.mark(utc(15, 1), 10_000, 250)
    b.mark(utc(15, 5), 10_000, -40)  # foyda 250 dan -40 ga: 290$ = 2.9%
    assert b.status(s)["day"]["loss_pct"] == pytest.approx(2.9)
    assert b.halt(s) is None
    b.mark(utc(15, 6), 10_000, -60)
    assert b.halt(s)


def test_choqqidan_10_foiz_tushsa_risk_yarmi():
    b, s = kitob(), Settings()
    assert b.risk_pct(s, utc(14)) == 0.5
    b.closed(utc(14), 1000, 5)
    b.mark(utc(14), 11_000, 0)
    b.closed(utc(20), -1100, -5)
    b.mark(utc(20), 9_900, 0)
    assert b.risk_pct(s, utc(20)) == 0.25
    b.closed(utc(21), 200, 1)
    b.mark(utc(21), 10_100, 0)
    assert b.risk_pct(s, utc(21)) == 0.5


def test_bayram_kunlari_risk_yarmi():
    b, s = kitob(), Settings()
    assert b.risk_pct(s, utc(28, m=12)) == 0.25
    assert b.risk_pct(Settings(holiday_half=False), utc(28, m=12)) == 0.5


def test_holat_saqlanib_qayta_tiklanadi():
    b, s = kitob(), Settings()
    b.closed(utc(14, 13), -301, -1)
    b.mark(utc(14, 13), 9699, 0)
    assert b.halt(s)
    import json

    c = RiskBook(json.loads(json.dumps(b.state())))
    c.mark(utc(14, 14), 9699, 0)
    assert c.halt(s).reason == b.halt(s).reason
