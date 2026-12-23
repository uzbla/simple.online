from types import SimpleNamespace as NS

from soxta_mt5 import SoxtaMT5

from oltin_robot.bars import Market, resample
from oltin_robot.config import Config
from oltin_robot.selfcheck import Checklist, check_mt5, trading_now, trial_trade
from yasash import m5_bars, utc

T = utc(2026, 1, 14, 10)


def tekshir(buz=None, savdo=False, **kw):
    b = m5_bars(T, [3600.0] * 60, spread=0.2)
    m = SoxtaMT5(Market(b, resample(b, "H1")), **kw)
    m.sim.advance(30)
    if buz:
        buz(m)
    qatorlar = []
    log = Checklist(qatorlar.append)
    broker = check_mt5(m, Config(), log, clock=m.sim.now, sleep=lambda s: None)
    if savdo and broker:
        trial_trade(broker, log, sleep=lambda s: None)
    return m, log, "\n".join(qatorlar)


def test_hammasi_joyida():
    m, log, matn = tekshir()
    assert log.failed == 0
    assert "XAUUSDm" in matn and "demo" in matn and "10000.00" in matn
    assert "1234567" not in matn  # skrinshot yuborsa, hisob raqami ko'rinmasin


def test_autotrading_ochiq_emas():
    m, log, matn = tekshir(lambda m: setattr(m.terminal, "trade_allowed", False))
    assert log.failed == 1 and "[XATO]" in matn and "AutoTrading" in matn


def test_mt5_yoq():
    m, log, matn = tekshir(lambda m: setattr(m, "opens", False))
    assert log.failed == 1 and "MT5 ni oching" in matn


def test_exness_soati_utc_bolmasa_ogohlantiradi():
    _, log, matn = tekshir(offset=5 * 3600)
    assert log.warned >= 1 and "mintaqa" in matn


def test_marja_yetmasa_aytadi():
    _, log, matn = tekshir(balance=10.0)
    assert log.failed == 1 and "marja" in matn.lower()


def test_sinov_savdosi_iz_qoldirmaydi():
    m, log, matn = tekshir(savdo=True)
    assert log.failed == 0, matn
    assert m.sim.positions() == [] and m.sim.orders() == []
    assert {r["action"] for r in m.sent} == {1, 5, 6, 8}  # ochish, order, SL ko'chirish, bekor qilish
    assert all(r.get("volume", 0.01) == 0.01 for r in m.sent)


def test_sinov_savdosi_yarim_yolda_xato_bersa_ham_yopiladi():
    def buz(m):
        asl = m.order_send
        m.order_send = lambda r: asl(r) if r["action"] != 5 else asl({**r, "price": 1.0})

    m, log, matn = tekshir(buz, savdo=True)
    assert log.failed == 1 and m.sim.positions() == [] and m.sim.orders() == []


def narx_qotgan(m):
    """Bozor yopiq: oxirgi narx o'zgarmaydi."""
    m.symbol_info_tick = lambda name, t=m.symbol_info_tick("XAUUSDm"): t


def test_bozor_kutilmaganda_yopiq_bolsa_sinov_savdosi_xato_emas():
    """Jadval bo'yicha ochiq, lekin narx yurmayapti yoki broker «bozor yopiq» deyapti: tuzatadigan narsa yo'q."""
    for buz in (narx_qotgan, lambda m: setattr(m, "next_codes", [10018])):
        m, log, matn = tekshir(buz, savdo=True)
        assert log.failed == 0 and "[DIQQAT]  Bozor yopiq, sinov savdosini bozor ochilganda qiling" in matn
        assert m.sim.positions() == [] and "Savdo ochildi" not in matn


def test_sinov_ortasida_bozor_yopilsa_ochiq_qolgan_savdo_aytiladi():
    m, log, matn = tekshir(lambda m: setattr(m, "next_codes", [10009, 10018, 10018]), savdo=True)
    (qolgan,) = m.sim.positions()
    assert log.failed == 1 and f"[XATO]    #{qolgan.ticket} yopilmadi, MT5 da qo'lda yoping" in matn


def test_savdo_vaqti_jadval_va_yuryotgan_narxdan_bilinadi():
    holat = {(narx, t): trading_now(NS(synced=narx, now=lambda t=t: t)) for narx in (True, False) for t in (T, T + 12 * 3600)}
    assert [k for k, ochiq in holat.items() if ochiq] == [(True, T)]  # 22:00 UTC da kunlik tanaffus


def test_haqiqiy_hisobda_sinov_savdosi_yoq():
    b = m5_bars(T, [3600.0] * 60, spread=0.2)
    m = SoxtaMT5(Market(b, resample(b, "H1")))
    m.account.trade_mode = 2
    log = Checklist(lambda s: None)
    broker = check_mt5(m, Config(allow_real=True), log, clock=m.sim.now, sleep=lambda s: None)
    trial_trade(broker, log, sleep=lambda s: None)
    assert log.failed == 1 and m.sent == []
