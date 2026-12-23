from datetime import datetime, timezone

import numpy as np
import pytest

from oltin_robot.bars import Bars, Market, align, resample, trading_day


def utc(y, m, d, hh=0, mm=0):
    return int(datetime(y, m, d, hh, mm, tzinfo=timezone.utc).timestamp())


def h1(times, highs=None):
    n = len(times)
    c = np.arange(n, dtype=float) + 100
    h = c + 1 if highs is None else np.array(highs, float)
    return Bars("H1", np.array(times), o=c, h=h, l=c - 1, c=c, v=np.ones(n), spread=np.zeros(n))


def test_m5_dan_m15():
    t0 = utc(2026, 1, 14, 10)
    t = t0 + np.arange(7) * 300
    o = np.array([10, 11, 12, 13, 14, 15, 16.0])
    b = Bars("M5", t, o=o, h=o + 2, l=o - 2, c=o + 1, v=np.full(7, 5.0), spread=np.full(7, 0.2))
    m15 = resample(b, "M15")
    # oxirgi (chala) sham kirmaydi
    assert len(m15) == 2
    assert m15.o.tolist() == [10, 13]
    assert m15.h.tolist() == [14, 17]
    assert m15.l.tolist() == [8, 11]
    assert m15.c.tolist() == [13, 16]
    assert m15.v.tolist() == [15, 15]
    assert m15.end.tolist() == [t0 + 900, t0 + 1800]


def test_yakshanba_shami_dushanbaga_qoshiladi():
    juma = [utc(2026, 1, 16, h) for h in range(20, 22)]
    yakshanba = [utc(2026, 1, 18, 23)]
    dushanba = [utc(2026, 1, 19, h) for h in range(0, 24) if h != 22]
    seshanba = [utc(2026, 1, 20, 0)]
    t = juma + yakshanba + dushanba + seshanba
    d1 = resample(h1(t), "D1")
    assert len(d1) == 2  # juma va dushanba, alohida yakshanba yo'q
    assert d1.o[1] == 102  # dushanba shami yakshanba ochilishidan boshlanadi
    assert trading_day(np.array(yakshanba))[0] == trading_day(np.array(dushanba))[0]


def test_hafta_shami():
    t = [utc(2026, 1, 11, 23), utc(2026, 1, 12, 10), utc(2026, 1, 16, 21), utc(2026, 1, 18, 23), utc(2026, 1, 19, 1)]
    w1 = resample(h1(t), "W1")
    assert len(w1) == 1
    assert (w1.o[0], w1.c[0]) == (100, 102)
    assert w1.end[0] == utc(2026, 1, 17)


def test_kun_yopilishi_soatga_qarab_malum_boladi():
    b = h1([utc(2026, 1, 14, h) for h in range(24)])
    assert len(resample(b.head(23), "D1")) == 0
    assert len(resample(b, "D1")) == 1


def test_align_kelajakni_kormaydi():
    b = h1([utc(2026, 1, 13, h) for h in range(24)] + [utc(2026, 1, 14, h) for h in range(24)])
    d1 = resample(b, "D1")
    out = align(np.array([1.0, 2.0]), d1, b)
    assert np.isnan(out[:23]).all()  # 13-yanvar tugamaguncha qiymat yo'q
    assert out[23] == 1.0  # 23:00 shami yopilganda kun ham yopiladi
    assert out[24:47].tolist() == [1.0] * 23
    assert out[47] == 2.0


def test_kozgu_ikki_marta_aslini_beradi():
    b = h1([utc(2026, 1, 13, h) for h in range(5)])
    m = b.mirror()
    assert m.h.tolist() == (-b.l).tolist()
    assert m.l.tolist() == (-b.h).tolist()
    assert m.mirror() is b


def test_market_taymfreymlar(market):
    assert set(market.get("H4").end % 14400) == {0}
    assert market.get("M30").tf == "M30"
    assert market.get("D1") is market.get("D1")  # keshlanadi
    with pytest.raises(KeyError):
        market.get("M2")


def test_market_m5_bolmasa_xato_tushunarli(market):
    faqat_h1 = Market(None, market.h1)
    assert len(faqat_h1.get("H4")) > 0
    with pytest.raises(ValueError, match="M5"):
        faqat_h1.get("M15")
