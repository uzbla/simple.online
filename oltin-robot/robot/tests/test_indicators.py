"""Indikatorlar mustaqil, sodda hisob bilan solishtiriladi."""
import math

import numpy as np
import pytest

from oltin_robot import indicators as ind


def eq(a, b, tol=1e-9):
    a, b = np.asarray(a, float), np.asarray(b, float)
    assert a.shape == b.shape
    np.testing.assert_allclose(a, b, atol=tol, rtol=1e-9, equal_nan=True)


NAN = math.nan


def test_sma_ema_wma():
    x = np.array([1, 2, 3, 4, 5.0])
    eq(ind.sma(x, 3), [NAN, NAN, 2, 3, 4])
    eq(ind.ema(x, 3), [NAN, NAN, 2, 3, 4])
    eq(ind.wma(x, 3), [NAN, NAN, 14 / 6, 20 / 6, 26 / 6])
    eq(ind.ema(np.array([1, 1, 1, 5.0]), 3), [NAN, NAN, 1, 3])


def test_ema_boshidagi_nan_ni_otkazadi():
    eq(ind.ema(np.array([NAN, NAN, 1, 2, 3.0]), 2), [NAN, NAN, NAN, 1.5, 2.5])


def test_rsi_malum_misol():
    # StockCharts'ning mashhur RSI(14) misoli
    c = np.array([44.3389, 44.0902, 44.1497, 43.6124, 44.3278, 44.8264, 45.0955, 45.4245, 45.8433,
                  46.0826, 45.8931, 46.0328, 45.6140, 46.2820, 46.2820, 46.0028, 46.0328, 46.4116,
                  46.2222, 45.6439])
    r = ind.rsi(c, 14)
    assert np.isnan(r[:14]).all()
    eq(r[14:], [70.53, 66.32, 66.55, 69.41, 66.36, 57.97], tol=0.06)


def test_atr_mt5_kabi_oddiy_ortacha():
    h, l, c = np.array([10, 12, 11, 15.0]), np.array([8, 9, 9, 10.0]), np.array([9, 11, 10, 14.0])
    # TR: 2, 3, 2, 5
    eq(ind.atr(h, l, c, 2), [NAN, 2.5, 2.5, 3.5])


def test_adx_sodda_hisob_bilan(m5):
    h, l, c = m5.h[:400], m5.l[:400], m5.c[:400]
    n = 14
    tr, pdm, mdm = [], [], []
    for i in range(1, 400):
        up, dn = h[i] - h[i - 1], l[i - 1] - l[i]
        pdm.append(up if up > dn and up > 0 else 0.0)
        mdm.append(dn if dn > up and dn > 0 else 0.0)
        tr.append(max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])))
    st, sp, sm = sum(tr[:n]), sum(pdm[:n]), sum(mdm[:n])
    dx, pdi, mdi = [], [], []
    for k in range(n - 1, 399):
        if k >= n:
            st, sp, sm = st - st / n + tr[k], sp - sp / n + pdm[k], sm - sm / n + mdm[k]
        p, m = 100 * sp / st, 100 * sm / st
        pdi.append(p)
        mdi.append(m)
        dx.append(100 * abs(p - m) / (p + m))
    a = sum(dx[:n]) / n
    adx = [a]
    for d in dx[n:]:
        a = (a * (n - 1) + d) / n
        adx.append(a)
    got, gp, gm = ind.adx(h, l, c, n)
    eq(got[-len(adx):], adx, 1e-7)
    eq(gp[-len(pdi):], pdi, 1e-7)
    eq(gm[-len(mdi):], mdi, 1e-7)
    assert np.isnan(got[: 400 - len(adx)]).all()


def test_stochastic_sodda_hisob_bilan(m5):
    h, l, c = m5.h[:120], m5.l[:120], m5.c[:120]
    k, d = ind.stoch(h, l, c, 14, 3, 3)
    i = 80
    num = sum(c[j] - l[j - 13:j + 1].min() for j in range(i - 2, i + 1))
    den = sum(h[j - 13:j + 1].max() - l[j - 13:j + 1].min() for j in range(i - 2, i + 1))
    assert k[i] == pytest.approx(100 * num / den)
    assert d[i] == pytest.approx(np.mean(k[i - 2:i + 1]))


def test_bollinger_va_zscore(m5):
    c = m5.c[:60]
    mid, up, lo = ind.bollinger(c, 20, 2)
    w = c[40:60]
    assert mid[59] == pytest.approx(w.mean())
    assert up[59] == pytest.approx(w.mean() + 2 * w.std())
    assert ind.zscore(c, 50)[59] == pytest.approx((c[59] - c[10:60].mean()) / c[10:60].std())


def test_cci(m5):
    h, l, c = m5.h[:40], m5.l[:40], m5.c[:40]
    tp = (h + l + c)[20:40] / 3
    kutilgan = (tp[-1] - tp.mean()) / (0.015 * np.abs(tp - tp.mean()).mean())
    assert ind.cci(h, l, c, 20)[39] == pytest.approx(kutilgan)


def test_supertrend_qoidalari(m5):
    h, l, c = m5.h[:3000], m5.l[:3000], m5.c[:3000]
    line, d = ind.supertrend(h, l, c, 10, 3)
    ok = ~np.isnan(line)
    assert set(np.unique(d[ok])) == {-1.0, 1.0}
    assert (line[ok & (d == 1)] <= c[ok & (d == 1)]).all()
    assert (line[ok & (d == -1)] >= c[ok & (d == -1)]).all()
    same_up = ok[1:] & ok[:-1] & (d[1:] == 1) & (d[:-1] == 1)
    assert (np.diff(line)[same_up] >= -1e-9).all()  # o'sishda chiziq pastga tushmaydi


def test_sar_narxning_narigi_tomonida(m5):
    h, l = m5.h[:3000], m5.l[:3000]
    sar, d = ind.psar(h, l, 0.02, 0.2)
    assert (sar[1:][d[1:] == 1] <= l[1:][d[1:] == 1]).all()
    assert (sar[1:][d[1:] == -1] >= h[1:][d[1:] == -1]).all()
    assert (d[1:] != d[:-1]).sum() > 10


def test_ichimoku_bulut_surilgan(m5):
    h, l, c = m5.h[:300], m5.l[:300], m5.c[:300]
    ich = ind.ichimoku(h, l, c)
    mid = lambda i, n: (h[i - n + 1:i + 1].max() + l[i - n + 1:i + 1].min()) / 2
    i = 200
    assert ich.tenkan[i] == pytest.approx(mid(i, 9))
    assert ich.kijun[i] == pytest.approx(mid(i, 26))
    assert ich.next_a[i] == pytest.approx((mid(i, 9) + mid(i, 26)) / 2)
    assert ich.next_b[i] == pytest.approx(mid(i, 52))
    assert ich.cloud_a[i] == pytest.approx(ich.next_a[i - 26])
    assert ich.cloud_b[i] == pytest.approx(ich.next_b[i - 26])


def test_hma_formula():
    x = np.array([3, 5, 4, 6, 8, 7, 9, 12, 11, 13, 15, 14.0])
    raw = 2 * ind.wma(x, 4) - ind.wma(x, 9)
    eq(ind.hma(x, 9), ind.wma(raw, 3))


def test_heikin_ashi():
    o, h, l, c = (np.array(v, float) for v in ([10, 12], [13, 15], [9, 11], [12, 14]))
    ho, hh, hl, hc = ind.heikin_ashi(o, h, l, c)
    eq(hc, [11, 13])
    eq(ho, [11, 11])
    eq(hh, [13, 15])
    eq(hl, [9, 11])


def test_pivot_faqat_tasdiqlangach_korinadi():
    h = np.array([1, 2, 5, 3, 2, 4, 3, 1.0])
    l = h - 0.5
    p = ind.pivots(h, l, 2, 2)
    assert np.isnan(p.hi1[:4]).all()  # 2-shamdagi tepa faqat 4-shamda ma'lum
    assert p.hi1[4] == 5 and p.hi1_i[4] == 2
    assert p.hi1[7] == 4 and p.hi2[7] == 5  # keyingi tepa 5-shamda, 7 da tasdiqlanadi


def test_kunlik_vwap_har_kuni_yangilanadi():
    h = np.array([2, 4, 10.0])
    l = np.array([0, 2, 8.0])
    c = np.array([1, 3, 9.0])
    v = np.array([1, 3, 2.0])
    day = np.array([1, 1, 2])
    vw, sd = ind.vwap(h, l, c, v, day)
    eq(vw, [1, 2.5, 9])
    assert sd[1] == pytest.approx(math.sqrt((1 * 1.5**2 + 3 * 0.5**2) / 4))


def test_rolling_va_yordamchilar():
    x = np.array([3, 1, 4, 1, 5.0])
    eq(ind.highest(x, 3), [NAN, NAN, 4, 4, 5])
    eq(ind.lowest(x, 3), [NAN, NAN, 1, 1, 1])
    eq(ind.shift(x, 2), [NAN, NAN, 3, 1, 4])
    a, b = np.array([1, 3, 1.0]), np.array([2, 2, 2.0])
    assert ind.cross_up(a, b).tolist() == [False, True, False]
    assert ind.cross_down(a, b).tolist() == [False, False, True]
    assert ind.recent(np.array([0, 1, 0, 0, 0], bool), 3).tolist() == [False, True, True, True, False]


KOZGU = {
    "ema": (lambda b: ind.ema(b.c, 20), lambda x: -x),
    "rsi": (lambda b: ind.rsi(b.c, 14), lambda x: 100 - x),
    "stoch": (lambda b: ind.stoch(b.h, b.l, b.c, 14, 3, 3)[0], lambda x: 100 - x),
    "atr": (lambda b: ind.atr(b.h, b.l, b.c, 14), lambda x: x),
    "adx": (lambda b: ind.adx(b.h, b.l, b.c, 14)[0], lambda x: x),
    "cci": (lambda b: ind.cci(b.h, b.l, b.c, 20), lambda x: -x),
    "supertrend": (lambda b: ind.supertrend(b.h, b.l, b.c, 10, 3)[0], lambda x: -x),
    "psar": (lambda b: ind.psar(b.h, b.l, 0.02, 0.2)[0], lambda x: -x),
    "hma": (lambda b: ind.hma(b.c, 55), lambda x: -x),
    "ttm": (lambda b: ind.ttm_momentum(b.h, b.l, b.c, 20), lambda x: -x),
}


@pytest.mark.parametrize("nom", KOZGU)
def test_kozguda_simmetrik(m5, nom):
    f, aks = KOZGU[nom]
    b = m5.head(3000)
    a, m = f(b), aks(f(b.mirror()))
    ok = ~np.isnan(a) & ~np.isnan(m)
    assert ok.sum() > 2000
    np.testing.assert_allclose(a[ok][300:], m[ok][300:], atol=1e-6)


@pytest.mark.parametrize("nom", KOZGU)
def test_keyingi_shamlar_eski_qiymatni_ozgartirmaydi(m5, nom):
    f = KOZGU[nom][0]
    toliq, qisqa = f(m5.head(3000)), f(m5.head(2000))
    np.testing.assert_allclose(toliq[:2000], qisqa, equal_nan=True)
