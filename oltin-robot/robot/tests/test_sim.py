"""Simulyator broker: narx noaniq bo'lganda doim yomonroq variant olinadi."""
import pytest

from oltin_robot.brokers.base import BrokerError
from oltin_robot.brokers.sim import SimBroker

from yasash import bars, utc

T = utc(2026, 1, 14, 10)


def sim(rows, spread=0.2, **kw):
    s = SimBroker(bars("M5", T, rows, spread), 10_000, **kw)
    s.advance(0)
    return s


TINCH = (100, 100.5, 99.5, 100)


def test_buy_ask_da_ochiladi_va_sl_birinchi():
    s = sim([TINCH, (100, 110, 95, 108)])
    ticket, narx = s.market(1, 0.1, sl=96, tp=105, magic=1, comment="")
    assert narx == pytest.approx(100.2)
    s.advance(1)  # shu shamda SL ham, TP ham bor
    done = s.closed(ticket)
    assert done.reason == "sl" and done.price == 96
    assert done.profit == pytest.approx((96 - 100.2) * 0.1 * 100)
    assert s.account().balance == pytest.approx(10_000 + done.profit)


def test_sell_sl_ask_boyicha_ishlaydi():
    s = sim([TINCH, (100, 101.9, 99, 100), (100, 101.7, 99, 100)], spread=0.3)
    ticket, narx = s.market(-1, 0.1, sl=102.1, tp=90, magic=1, comment="")
    assert narx == 100
    s.advance(1)  # High 101.9 + spred 0.3 = 102.2
    assert s.closed(ticket).price == pytest.approx(102.1)


def test_gep_sl_dan_sakrasa_yomonroq_narxda_yopiladi():
    s = sim([TINCH, TINCH, (92, 93, 91, 92)])
    ticket, _ = s.market(1, 0.1, sl=96, tp=105, magic=1, comment="")
    s.advance(1)
    s.advance(2)
    assert s.closed(ticket).price == 92


def test_buy_stop_spred_bilan_ishlaydi():
    s = sim([TINCH, (100, 102.9, 99.8, 102), (102, 104, 101.8, 103.5)], spread=0.2)
    t = s.stop_order(1, 0.1, 103, sl=99, tp=110, expires=T + 9000, magic=1, comment="")
    s.advance(1)
    assert [p.ticket for p in s.positions()] == [t]  # 102.9 + 0.2 >= 103
    assert s.positions()[0].entry == 103
    s2 = sim([TINCH, (100, 102.7, 99.8, 102)], spread=0.2)
    s2.stop_order(1, 0.1, 103, sl=99, tp=110, expires=T + 9000, magic=1, comment="")
    s2.advance(1)
    assert not s2.positions() and len(s2.orders()) == 1


def test_oco_biri_ishlasa_ikkinchisi_ochadi():
    s = sim([TINCH, (100, 106, 94, 100)])
    s.stop_order(1, 0.1, 103, sl=97, tp=120, expires=T + 9000, magic=1, comment="", oco="x")
    s.stop_order(-1, 0.1, 97, sl=103, tp=80, expires=T + 9000, magic=1, comment="", oco="x")
    s.advance(1)
    assert not s.orders() and len(s.positions()) + len(s.history) == 1


def test_svop_va_komissiya():
    kun = utc(2026, 1, 13, 21, 50)  # seshanba, Nyu-York 16:50
    s = SimBroker(bars("M5", kun, [TINCH] * 16), 10_000, commission=7.0, swap_long=-30.0, swap_short=5.0)
    s.advance(0)
    ticket, _ = s.market(1, 0.1, sl=90, tp=120, magic=1, comment="")
    for i in range(1, 16):
        s.advance(i)
    s.close(ticket)
    # narx farqi: 100 - 100.2; svop bir kecha; komissiya 0.1 lotga
    assert s.closed(ticket).profit == pytest.approx(-0.2 * 10 - 3.0 - 0.7)


def test_notogri_order_rad_etiladi():
    s = sim([TINCH, TINCH])
    with pytest.raises(BrokerError):
        s.market(1, 0.1, sl=101, tp=105, magic=1, comment="")  # SL narxdan yuqorida
    with pytest.raises(BrokerError):
        s.stop_order(1, 0.1, 99, sl=98, tp=105, expires=T + 900, magic=1, comment="")
