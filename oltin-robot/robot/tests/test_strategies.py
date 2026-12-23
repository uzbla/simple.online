import numpy as np
import pytest

from oltin_robot import sessions
from oltin_robot.bars import Market
from oltin_robot.catalog import DEFAULT_ON, STRATEGIES
from oltin_robot.signals import build
from yasash import cut, day_market, only_h1, path, utc

COMBOS = [(sid, tf) for sid, s in STRATEGIES.items() for tf in s.tfs]
IDS = [f"{sid}-{tf}" for sid, tf in COMBOS]
RARE = {"2:D1", "97:D1", "100:D1"}  # yilda bir necha marta signal beradi
RARE |= {"19:H4", "86:H1"}  # sun'iy bozorda bunday holat bo'lmaydi, pastda alohida tekshiriladi
ARRAYS = ("signal", "sl", "stop", "tp", "tp1", "trail", "exit")


def at(sig):
    return np.flatnonzero(sig.signal).tolist()


# --- katalog --------------------------------------------------------------


def test_katalog_toliq():
    assert len(STRATEGIES) >= 40
    assert {1, 12, 23, 28, 31} <= set(STRATEGIES)
    # tashqi ma'lumot kerak bo'lganlari yo'q
    assert not {74, 79, 87, 89, 92, 93, 94, 95, 96} & set(STRATEGIES)
    for sid, s in STRATEGIES.items():
        assert s.sid == sid and s.group in "ABCDEFGHI"
        assert s.name and s.rule and s.plan and s.tfs


def test_boshida_beshta_oddiy_strategiya_yoqiq():
    assert {int(k.split(":")[0]) for k in DEFAULT_ON} == {1, 12, 23, 28, 31}
    for key in DEFAULT_ON:
        sid, tf = key.split(":")
        assert tf in STRATEGIES[int(sid)].tfs


# --- hamma strategiyaga umumiy qoidalar -----------------------------------


@pytest.fixture(scope="session")
def jonli(market):
    """Jonli savdodagi kabi: M5 qisqa, H1 uzun."""
    return Market(market.m5[-24000:], market.h1)


@pytest.mark.parametrize("sid, tf", COMBOS, ids=IDS)
def test_kelajakni_kormaydi(jonli, sid, tf):
    """Tarix qayerda uzilsa ham, o'sha paytgacha signallar bir xil chiqadi."""
    toliq = build(jonli, sid, tf)
    oxiri = int(jonli.m5.end[-1])
    for orqaga in (9 * 86400 + 5 * 3600 + 35 * 60, 40 * 86400 + 13 * 3600 + 10 * 60):
        t = oxiri - orqaga
        qisqa = build(cut(jonli, t), sid, tf)
        for side, q in qisqa.items():
            n = len(q.end)
            assert n > 0 and q.end[-1] <= t
            for nom in ARRAYS:
                a, b = getattr(toliq[side], nom), getattr(q, nom)
                assert (a is None) == (b is None), nom
                if a is not None:
                    np.testing.assert_allclose(a[:n].astype(float), b.astype(float), equal_nan=True,
                                               atol=1e-6, err_msg=nom)


@pytest.mark.parametrize("sid, tf", COMBOS, ids=IDS)
def test_sl_va_tp_togri_tomonda(market, sid, tf):
    spec = STRATEGIES[sid]
    sides = build(market, sid, tf)
    assert set(sides) == set(spec.sides)
    for side, s in sides.items():
        rows = at(s)
        if f"{sid}:{tf}" not in RARE:
            assert rows, f"{side} tomonga birorta ham signal yo'q"
        for i in rows[:400]:
            idea = s.idea(i)
            kirish = idea.stop if idea.stop is not None else idea.price
            assert idea.side == side
            assert side * (kirish - idea.sl) > 0, "SL noto'g'ri tomonda"
            assert idea.tp is not None or idea.tp_r or s.exit is not None or s.trail is not None or idea.close_at
            for tp in (idea.tp, idea.tp1):
                if tp is not None:
                    assert side * (tp - kirish) > 0, "TP noto'g'ri tomonda"
            if idea.stop is not None:
                assert side * (idea.stop - idea.price) >= 0
                assert idea.until > idea.end


def test_sell_buy_ning_aynan_aksi(jonli):
    for sid, tf in [(1, "H1"), (23, "M15"), (28, "M15"), (43, "M15")]:
        asl, aks = build(jonli, sid, tf), build(jonli.mirror(), sid, tf)
        np.testing.assert_array_equal(asl[-1].signal, aks[1].signal)
        np.testing.assert_allclose(asl[-1].sl, -aks[1].sl)


# --- 1: EMA 50/200 + pullback ---------------------------------------------


def test_1_ema50_ga_qaytish():
    rows, p = [], 3000.0
    for _ in range(320):  # barqaror o'sish
        rows.append((p, p + 1.5, p - 0.5, p + 1))
        p += 1
    m = only_h1(rows)
    assert at(build(m, 1, "H1")[1]) == []  # EMA50 ga tegmagan, signal yo'q
    ema = m.get("H1").ema(50)[-1]
    for _ in range(6):  # EMA50 yaqinigacha tushish
        step = (p - ema - 3) / 6
        rows.append((p, p + 0.5, p - step - 0.5, p - step))
        p -= step
    n = len(rows)
    ema = only_h1(rows).get("H1").ema(50)[-1]
    rows.append((ema + 1, ema + 5, ema - 2, ema + 4))  # tegib, ustida yashil yopildi
    m = only_h1(rows)
    s = build(m, 1, "H1")
    assert at(s[1]) == [n]
    assert at(s[-1]) == []
    b, idea = m.get("H1"), s[1].idea(n)
    assert idea.sl == pytest.approx(b.c[-1] - 1.5 * b.atr()[-1])
    assert idea.tp_r == 2 and idea.stop is None


# --- 12: Donchian ----------------------------------------------------------


def test_12_yigirma_shamlik_tepa_yorilishi():
    tekis = [(100, 101, 99, 100)] * 4 * 30
    soya = [(100, 105, 99.5, 100)] + [(100, 101, 99, 100)] * 3  # faqat soya chiqdi
    m = only_h1(tekis + soya)
    assert at(build(m, 12, "H4")[1]) == []
    tekis2 = [(100, 101, 99, 100)] * 4 * 21
    yorish = [(100, 101, 99.5, 101), (101, 102, 100.5, 102), (102, 103, 101.5, 103), (103, 104, 102.5, 103.5)]
    m = only_h1(tekis + yorish)
    s = build(m, 12, "H4")
    assert at(s[1]) == [30] and at(s[-1]) == []
    b = m.get("H4")
    assert s[1].idea(30).sl == pytest.approx(103.5 - 2 * b.atr()[30])
    assert s[1].trail[30] == 99  # 10 shamlik Low
    pastga = [(100, 100.5, 97, 98)] * 4
    assert at(build(only_h1(tekis2 + pastga), 12, "H4")[-1]) == [21]


# --- 23: breakout + retest -------------------------------------------------


def _yorish(retest):
    tepaga = [(100 + i, 101.2 + i, 99.8 + i, 101 + i) for i in range(10)]  # tepasi 110.2
    pastga = [(110 - i, 110.2 - i, 108.8 - i, 109 - i) for i in range(8)]
    kutish = [(102, 103, 101, 102)] * 25
    chiqish = [(102 + 2 * i, 104.2 + 2 * i, 101.8 + 2 * i, 104 + 2 * i) for i in range(5)]  # 112 da yopildi
    old = [(100, 101, 99, 100)] * 20 + tepaga + pastga + kutish + chiqish
    return old, old + retest


def test_23_yorilgan_darajaga_qaytish():
    old, rows = _yorish([(112, 113, 112, 113), (113, 113.2, 110.4, 110.6), (110.5, 112, 110.1, 111.8)])
    m = only_h1(rows)
    s = build(m, 23, "H1", regime=False)[1]
    assert at(s) == [len(old) + 2]  # yashil sham bilan ushlagan joyda
    b = m.get("H1")
    assert s.idea(len(old) + 2).sl == pytest.approx(110.2 - b.atr()[-1])


def test_23_retest_bolmasa_kirmaydi():
    _, rows = _yorish([(112 + 2 * i, 115 + 2 * i, 111.9 + 2 * i, 114 + 2 * i) for i in range(20)])
    assert at(build(only_h1(rows), 23, "H1", regime=False)[1]) == []


def test_23_daraja_ushlamasa_goya_bekor():
    _, rows = _yorish([(112, 112.5, 107, 107.5), (107.5, 111, 107, 110.8), (110.8, 112, 110.5, 111.9)])
    assert at(build(only_h1(rows), 23, "H1", regime=False)[1]) == []


# --- 28: Osiyo diapazoni ---------------------------------------------------

KUN = utc(2026, 1, 14)  # chorshanba, qish: London 08:00 UTC da ochiladi


def _osiyo(keyin, tepa=3610.0, past=3590.0):
    oldin = [(0, 3600), (60, tepa - 0.1), (180, past + 0.1), (300, 3600), (420, 3600)]
    return path(KUN, oldin + keyin)


def test_28_osiyo_tepasi_londonda_yoriladi():
    m5 = _osiyo([(480, 3605), (510, 3608), (540, 3614), (600, 3616)])
    m = day_market(m5)
    s = build(m, 28, "M15")
    b = m.get("M15")
    kutilgan = next(i for i in range(len(b)) if b.c[i] > 3610 and b.end[i] > KUN + 8 * 3600)
    assert at(s[1]) == [kutilgan] and at(s[-1]) == []
    idea = s[1].idea(kutilgan)
    assert idea.sl == pytest.approx(3600, abs=0.01)  # diapazon o'rtasi
    assert idea.tp == pytest.approx(3610 + 1.25 * 20, abs=0.01)
    assert idea.close_at == sessions.day_close(KUN + 12 * 3600)


def test_28_londondan_oldin_yorilsa_kirmaydi():
    m5 = _osiyo([(435, 3612), (470, 3612), (479, 3604), (540, 3604)])
    s = build(day_market(m5), 28, "M15")
    assert at(s[1]) == []


def test_28_juda_keng_diapazon_otkazib_yuboriladi():
    keng = _osiyo([(480, 3640), (540, 3670)], tepa=3645, past=3555)  # 90$ > ATR ning yarmi
    assert at(build(day_market(keng), 28, "M15")[1]) == []


# --- 31: kechagi High/Low --------------------------------------------------


def _kechagi(drift):
    kecha = utc(2026, 1, 13)
    m5 = path(kecha, [(0, 3600), (300, 3640), (600, 3580), (1440, 3600), (1740, 3630), (1980, 3650), (2100, 3655)])
    return day_market(m5, drift=drift)


def test_31_kechagi_tepa_trend_boyicha():
    m = _kechagi(drift=4)
    b = m.get("H1")
    s = build(m, 31, "H1")
    kutilgan = next(i for i in range(len(b)) if b.t[i] >= KUN and b.c[i] > 3640.1)
    assert at(s[1])[-1] == kutilgan
    assert b.t[at(s[1])[-1]] >= KUN
    assert s[1].idea(kutilgan).sl == pytest.approx(3640.1 - b.atr()[kutilgan])


def test_31_trendga_qarshi_kirmaydi():
    m = _kechagi(drift=-4)
    b = m.get("H1")
    assert not [i for i in at(build(m, 31, "H1")[1]) if b.t[i] >= KUN]


# --- vaqtga bog'liq boshqa strategiyalar ------------------------------------


def test_29_ikki_tomonga_kutuvchi_order():
    m5 = path(KUN, [(360, 3600), (430, 3606), (460, 3596), (480, 3601), (500, 3601)])
    s = build(day_market(m5), 29, "M5")
    b_i = at(s[1])
    assert b_i == at(s[-1]) and len(b_i) == 1
    buy, sell = s[1].idea(b_i[0]), s[-1].idea(b_i[0])
    assert buy.end == KUN + 8 * 3600
    assert buy.stop > 3606 > 3596 > sell.stop
    assert buy.sl < 3596 and sell.sl > 3606
    assert buy.until == sell.until == KUN + 10 * 3600


def test_36_nr7_ertasi_kuni_ikki_order():
    rows = []
    for size in [10, 12, 14, 12, 11] * 5 + [13, 10, 12, 11, 4]:  # oxirgi kun (seshanba) eng tor
        rows += [(100, 100 + size / 2, 100 - size / 2, 100)] * 24
    m = only_h1(rows)
    s = build(m, 36, "D1")
    oxirgi = len(m.get("D1")) - 1
    assert at(s[1])[-1] == at(s[-1])[-1] == oxirgi
    buy, sell = s[1].idea(oxirgi), s[-1].idea(oxirgi)
    assert buy.stop > 102 > 98 > sell.stop
    assert buy.until == buy.close_at == sessions.day_close(buy.end)  # faqat ertasi kuni amal qiladi


def test_bozor_holati_filtri(market):
    """Trend strategiyalari yon bozorda, qaytish strategiyalari kuchli trendda ishlamaydi."""
    from oltin_robot.bars import align

    h4 = market.get("H4")
    for sid, tf, ruxsat in [(1, "H1", lambda x: x >= 20), (44, "M30", lambda x: x <= 25)]:
        adx = align(h4.adx()[0], h4, market.get(tf))
        hammasi, filtrli = build(market, sid, tf, regime=False)[1], build(market, sid, tf)[1]
        assert set(at(filtrli)) == {i for i in at(hammasi) if ruxsat(adx[i])}
        assert len(at(filtrli)) < len(at(hammasi))


def test_99_dushanba_gepi_yopilishi():
    juma, yakshanba = utc(2026, 1, 16), utc(2026, 1, 18)
    juma_m5 = path(juma, [(0, 3600), (1320, 3600)])
    past = path(yakshanba, [(1380, 3562), (1400, 3558), (1440, 3566), (1500, 3568)])  # 38$ gep, ATR ~120$
    from yasash import join

    m = day_market(join(juma_m5, past))
    s = build(m, 99, "M15")
    assert at(s[-1]) == []
    (i,) = at(s[1])
    idea = s[1].idea(i)
    assert idea.end == yakshanba + 24 * 3600  # birinchi soatdan keyin
    assert idea.tp == pytest.approx(3600, abs=0.01)
    assert idea.sl < 3558
