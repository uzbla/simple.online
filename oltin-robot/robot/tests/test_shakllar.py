"""Murakkab shakllar: qo'lda chizilgan narxda signal aynan kerakli shamda chiqishi kerak."""
import numpy as np
import pytest

from oltin_robot.signals import build
from oltin_robot.strategies import breakout, momentum, patterns, smart
from yasash import bars, day_market, path, utc

BOSH = utc(2025, 1, 6)
KUN = utc(2026, 1, 14)


def run(fn, rows, tf="H1", **cols):
    b = bars(tf, BOSH, rows)
    for k, v in cols.items():
        getattr(b, k)[:] = v
    s = fn(None, b)
    return np.flatnonzero(s.signal).tolist(), s, b


def leg(a, z, n, wick=0.3):
    """a dan z gacha n ta teng sham."""
    x = np.linspace(a, z, n + 1)
    return [(p, max(p, q) + wick, min(p, q) - wick, q) for p, q in zip(x[:-1], x[1:])]


def test_58_double_bottom():
    rows = leg(130, 100, 20) + leg(100, 110, 8) + leg(110, 100.2, 8) + leg(100.2, 114, 14)
    hit, s, b = run(patterns.double_bottom, rows)
    boyin = 110.3
    assert hit == [next(i for i in range(36, 50) if b.c[i] > boyin)]
    i = hit[0]
    assert s.sl[i] == pytest.approx((boyin + 99.7) / 2)
    assert s.tp[i] == pytest.approx(2 * boyin - 99.7)


def test_58_ikkinchi_past_ancha_chuqur_bolsa_signal_yoq():
    rows = leg(130, 100, 20) + leg(100, 110, 8) + leg(110, 94, 8) + leg(94, 114, 14)
    assert run(patterns.double_bottom, rows)[0] == []


def test_62_bir_ikki_uch():
    rows = leg(140, 100, 45) + leg(100, 110, 8) + leg(110, 104, 6) + leg(104, 116, 10)
    hit, s, b = run(patterns.one_two_three, rows)
    assert len(hit) == 1 and b.c[hit[0]] > 110.3 and b.c[hit[0] - 1] <= 110.3
    i = hit[0]
    assert s.tp1[i] == pytest.approx(110.3 + (110.3 - 99.7))
    assert 99.7 < s.sl[i] < 103.7


def test_72_fvg_yarmiga_qaytish():
    rows = leg(100, 420, 320)
    rows += [(420, 421, 419.5, 420.8), (420.8, 433, 420.5, 432), (432, 435, 429, 434)]  # 421-429 bo'shliq
    rows += [(434, 434.5, 430, 430.5), (430.5, 431, 424, 426), (426, 433, 425.5, 432)]
    hit, s, b = run(smart.fair_value_gap, rows)
    assert hit == [324]  # Low 424 <= o'rtasi 425
    assert s.sl[324] == pytest.approx(419.5 - 0.15 * b.atr()[324])


def test_71_turtle_soup():
    rows = [(110, 111, 109, 110)] * 15 + [(105, 106, 100, 105)] + [(110, 111, 109, 110)] * 8
    hit, s, _ = run(smart.turtle_soup, rows + [(106, 107, 99, 103)], "H4")
    assert hit == [24] and s.sl[24] < 99
    assert run(smart.turtle_soup, rows + [(106, 107, 99, 99.5)], "H4")[0] == []  # qaytmadi
    keyingi = rows + [(106, 107, 99, 99.5), (99.5, 104, 99.2, 103)]
    hit, s, _ = run(smart.turtle_soup, keyingi, "H4")
    assert hit == [25] and s.sl[25] < 99


def test_56_fakey():
    tinch = [(100, 103, 97, 100)] * 16
    shakl = [(100, 108, 92, 104), (103, 106, 96, 102), (102, 103, 90, 95)]  # ona, ichki, soxta yorilish
    hit, s, _ = run(patterns.fakey, tinch + shakl, "H4")
    assert hit == [18]
    assert s.stop[18] > 106 and s.sl[18] < 90
    assert run(patterns.fakey, tinch + shakl[:2] + [(102, 103, 90, 91)], "H4")[0] == []


def test_41_darvas_qutisi():
    rows = leg(80, 100, 60) + [(100, 105, 99, 103), (103, 104, 101, 102), (102, 104, 100, 101), (101, 103, 98, 100)]
    rows += [(100, 102, 98.5, 101), (101, 103, 99, 102), (102, 104, 99.5, 103), (103, 107, 102, 106)]
    top, low = breakout._darvas(bars("H4", BOSH, rows))
    assert (top[-2], low[-2]) == (105, 98)
    hit, s, _ = run(breakout.darvas, rows, "H4")
    assert hit == [len(rows) - 1]
    assert s.sl[-1] < 98


def test_86_hajm_kulminatsiyasi():
    rows = leg(200, 140, 60) + [(140, 140.5, 128, 137), (137, 143, 136.5, 142)]
    hajm = np.full(len(rows), 100.0)
    hajm[60] = 400
    hit, s, _ = run(momentum.volume_climax, rows, v=hajm)
    assert hit == [61] and s.sl[61] < 128
    assert run(momentum.volume_climax, rows)[0] == []  # hajm oddiy bo'lsa signal yo'q


def test_82_gistogramma_divergensiyasi():
    rows = leg(200, 200, 40) + leg(200, 150, 14) + leg(150, 176, 14) + leg(176, 162, 12) + leg(162, 147, 5) + leg(147, 152, 4)
    hit, s, b = run(momentum.macd_divergence, rows)
    assert len(hit) == 1
    hist = b.macd()[2]
    i = hit[0]
    assert hist[i] > hist[i - 1] and hist[i] < 0 and i > 75
    assert s.sl[i] < b.l[68:i + 1].min()


def test_68_order_block():
    low, top, peak, _ = smart._order_blocks(bars("H1", BOSH, (
        leg(110, 100, 10) + leg(100, 106, 6) + leg(106, 102, 5) + leg(102, 112, 5) + leg(112, 104, 6))))
    i = np.flatnonzero(~np.isnan(low))
    assert len(i) and i[0] == next(k for k in range(21, 26) if 102 + 2 * (k - 20) > 106.3)
    assert (low[i[0]], top[i[0]]) == pytest.approx((101.7, 103.1))  # 102 da yopilgan oxirgi qizil sham


def test_70_kechagi_past_supurilishi():
    kecha = utc(2026, 1, 13)
    m5 = path(kecha, [(0, 3600), (300, 3640), (600, 3580), (1440, 3600), (1860, 3587), (1880, 3591), (1900, 3581.5)])
    from yasash import bars as qator
    from yasash import join

    t = int(m5.end[-1])
    supurish = qator("M5", t, [(3581.5, 3582, 3577, 3581), (3581, 3585, 3580.8, 3584.5), (3584.5, 3589, 3584, 3588.5),
                               (3588.5, 3593, 3588, 3592.5), (3592.5, 3594, 3591, 3593)])
    s = build(day_market(join(m5, supurish)), 70, "M5")[1]
    b_end = s.end[np.flatnonzero(s.signal)]
    assert t + 4 * 300 in b_end  # 3591 dagi kichik tepa ustida yopilgan sham
    idea = s.idea(int(np.searchsorted(s.end, t + 4 * 300)))
    assert idea.sl < 3577 and idea.tp == pytest.approx(3640.1, abs=0.01)


def test_75_judas_swing():
    kun = [(0, 3600), (60, 3610), (180, 3590), (420, 3600), (480, 3598), (510, 3585), (540, 3595), (600, 3600)]
    s = build(day_market(path(KUN, kun), drift=4), 75, "M15")
    hit = np.flatnonzero(s[1].signal)
    assert len(hit) == 1 and not s[-1].signal[hit[0]]
    idea = s[1].idea(int(hit[0]))
    assert KUN + 510 * 60 < idea.end <= KUN + 540 * 60
    assert idea.sl < 3585 and idea.tp1 == pytest.approx(3610.1, abs=0.01)
    assert not build(day_market(path(KUN, kun), drift=-4), 75, "M15")[1].signal.any()  # D1 trend pastga
