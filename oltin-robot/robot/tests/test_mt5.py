"""MT5 ulagichi. Soxta modul rasmiy kutubxona shaklini takrorlaydi."""
from types import SimpleNamespace as NS

import numpy as np
import pytest
from soxta_mt5 import SoxtaMT5

from oltin_robot.bars import Market, resample
from oltin_robot.brokers.base import BrokerError
from oltin_robot.brokers.mt5 import MT5Broker, SetupError
from yasash import m5_bars, utc

T = utc(2026, 1, 14, 10)


def ulagich(offset=0, clock_error=0, connect=True, n=60, tur=SoxtaMT5, **kw):
    b = m5_bars(T, [3600.0] * n, spread=0.2)
    soxta = tur(Market(b, resample(b, "H1")), offset=offset, **kw)
    broker = MT5Broker(soxta, clock=lambda: soxta.sim.now() + clock_error, sleep=lambda s: None)
    if connect:
        broker.connect()
    return broker, soxta


# --- ulanish -----------------------------------------------------------------------


def test_belgini_ozi_topadi():
    b, _ = ulagich()
    s = b.symbol
    assert (s.name, s.digits, s.value, s.vol_min, s.vol_step) == ("XAUUSDm", 3, pytest.approx(100), 0.01, 0.01)
    a = b.account()
    assert a.demo and a.balance == 10_000 and a.server == "Exness-MT5Trial"


@pytest.mark.parametrize("ozi", ["XAUUSD", "XAUUSDm", "XAUUSDc", "XAUUSD.r"])  # hisob turiga qarab nomi boshqacha
def test_xauusd247_boshqa_mahsulot(ozi):
    """Exness'da haftasiga 7 kun yuradigan XAUUSD247 ham bor: narxi, spredi va savdo vaqti boshqa."""
    boshqa = NS(name="XAUUSD247m", trade_mode=4, visible=True)
    b, m = ulagich(connect=False, name=ozi)
    m.others.append(boshqa)
    m.symbol.visible = False  # Market Watch da faqat XAUUSD247 turgan bo'lsa ham
    b.connect()
    assert b.symbol.name == ozi
    b, m = ulagich(connect=False)
    m.others.append(boshqa)
    m.symbol = None
    with pytest.raises(SetupError) as e:
        b.connect()
    assert "XAUUSD (oltin) topilmadi" in str(e.value)


@pytest.mark.parametrize("buz, matn", [
    (lambda m: setattr(m, "opens", False), "MT5 dasturi"),
    (lambda m: setattr(m, "logged_in", False), "hisob"),
    (lambda m: setattr(m.account, "trade_mode", 2), "haqiqiy"),
    (lambda m: setattr(m.account, "margin_mode", 0), "hedj"),
    (lambda m: setattr(m, "symbol", None), "XAUUSD"),
])
def test_ulanmasa_nima_qilishni_aytadi(buz, matn):
    b, m = ulagich(connect=False)
    buz(m)
    with pytest.raises(SetupError) as e:
        b.connect()
    assert matn.lower() in str(e.value).lower()


@pytest.mark.parametrize("xato, maslahat", [
    ((-10003, "IPC initialize failed, MetaTrader 5 x64 not found"), ["MT5 ni oching", "yol"]),
    ((-10005, "IPC timeout"), ["qo'lda kiring", "Expert Advisors", "Python"]),
])
def test_mt5_javob_bermasa_sababiga_qarab_maslahat_beradi(xato, maslahat):
    b, m = ulagich(connect=False)
    m.opens, m.open_error = False, xato
    with pytest.raises(SetupError) as e:
        b.connect()
    assert [x for x in [*maslahat, xato[1]] if x not in str(e.value)] == []
    assert m.closed == 1  # keyingi urinish toza boshlanadi


def test_haqiqiy_hisobga_faqat_ruxsat_bilan():
    b, m = ulagich(connect=False)
    m.account.trade_mode = 2
    b.allow_real = True
    b.connect()
    assert b.account().demo is False


def test_ish_paytida_hisob_almashsa_toxtaydi():
    b, m = ulagich()
    m.account.login = 7654321
    with pytest.raises(SetupError):
        b.account()


def test_hisob_valyutasi_va_lot_olchami_testga_ham_beriladi():
    b, m = ulagich(connect=False)
    m.account.currency, m.symbol.trade_tick_value = "UZS", 1200.0
    b.connect()
    assert b.symbol.unit == " UZS" and b.symbol.value == pytest.approx(1_200_000)
    shart = b.terms(b.bars("M5", 50))
    assert shart["symbol"] == "XAUUSDm" and shart["costs"] == b.costs(b.bars("M5", 50))
    assert shart["lot"] == {"value": pytest.approx(1_200_000), "vol_min": 0.01, "vol_step": 0.01, "vol_max": 200.0}
    assert ulagich()[0].symbol.unit == "$"


def test_muammolar_royxati():
    b, m = ulagich()
    assert b.problems() == []
    m.terminal.trade_allowed = False
    assert "AutoTrading" in b.problems()[0]
    m.terminal.trade_allowed, m.terminal.tradeapi_disabled = True, True
    assert "Python" in b.problems()[0]
    m.terminal.tradeapi_disabled, m.account.trade_allowed = False, False
    assert "parol" in b.problems()[0]


def test_terminal_ishlamasa_muammo_emas_xato():
    """Bu holatda brokerdagi savdolar ro'yxatiga ishonib bo'lmaydi, shuning uchun qadam qo'yilmaydi."""
    b, m = ulagich()
    m.terminal.connected = False
    with pytest.raises(BrokerError, match="aloqa") as e:
        b.problems()
    assert e.value.code > 0  # terminal ochiq, uni qayta ishga tushirish shart emas
    m.terminal.connected, m.terminal_info, m.error = True, lambda: None, (-10004, "No IPC connection")
    with pytest.raises(BrokerError) as e:
        b.problems()
    assert e.value.code < 0


def test_boshlanishda_narx_hali_kelmagan_bolsa_kutadi():
    asl, soni = SoxtaMT5.symbol_info_tick, []

    class Sekin(SoxtaMT5):
        def symbol_info_tick(self, name):
            t = asl(self, name)
            soni.append(t)
            if len(soni) < 4:
                t.bid = t.ask = 0.0
            return t

    b, _ = ulagich(tur=Sekin)
    assert b.synced and b.tick().bid > 0


def test_narx_qachondan_beri_kelmayapti():
    b, m = ulagich(offset=3 * 3600)
    b.tick()
    assert b.silence() < 2
    eski = m.symbol_info_tick("XAUUSDm")
    m.symbol_info_tick = lambda name: eski
    m.sim.advance(m.sim.i + 2)
    b.tick()
    assert 598 <= b.silence() <= 602


# --- vaqt -----------------------------------------------------------------------------


def test_server_soati_utc_ga_ogiriladi():
    b, m = ulagich(offset=3 * 3600)
    assert b.offset == 3 * 3600 and b.now() == m.sim.now()
    assert b.bars("M5", 10).t[0] == T
    ticket, _ = b.market(1, 0.1, 3590.0, 3620.0, 770_001, "OR1-1")
    assert b.positions()[0].opened == m.sim.now()


def test_kompyuter_soati_bir_necha_daqiqa_adashsa_ham_togri_vaqt():
    b, m = ulagich(clock_error=240)
    assert b.offset == 0
    assert abs(b.now() - m.sim.now()) <= 1


def test_eski_tik_farqni_buzmaydi():
    """Dam olish kuni oxirgi tik juma kunniki: undan vaqt farqini hisoblab bo'lmaydi."""
    b = m5_bars(T, [3600.0] * 10)
    m = SoxtaMT5(Market(b, resample(b, "H1")))
    m.symbol_info_tick = lambda name, t=m.symbol_info_tick("XAUUSDm"): t
    broker = MT5Broker(m, offset=7200, clock=lambda: m.sim.now() + 2 * 86400, sleep=lambda s: None)
    broker.connect()
    assert broker.offset == 7200 and broker.synced is False


# --- shamlar ------------------------------------------------------------------------------


def test_yopilmagan_sham_berilmaydi():
    b, m = ulagich()
    m.sim.advance(20)
    s = b.bars("M5", 5)
    assert len(s) == 5 and s.end[-1] == m.sim.now()
    assert s.spread[0] == pytest.approx(0.2)


def test_yangi_sham_boshlanmagan_bolsa_ham_vaqti_otgan_sham_yopilgan():
    """Tanaffus va hafta oxirida keyingi sham ochilmaydi, lekin oxirgisi yopilgan."""
    b, m = ulagich(n=30)
    m.sim.advance(29)
    b._clock = lambda: m.sim.now() + 1
    assert b.bars("M5", 5).end[-1] == m.sim.now() - 300
    b._clock = lambda: m.sim.now() + 60
    b._skew = 0
    assert b.bars("M5", 5).end[-1] == m.sim.now()


def test_tarix_bolib_yuklanadi(market):
    qism = Market(market.m5[-4000:], market.h1)
    m = SoxtaMT5(qism)
    m.sim.advance(len(qism.m5) - 2)
    broker = MT5Broker(m, clock=m.sim.now, sleep=lambda s: None)
    broker.connect()
    asl, soni = m.copy_rates_from_pos, []

    def sekin(name, tf, start, count):  # birinchi so'rovda ma'lumot hali yuklanmagan
        soni.append(start)
        if len(soni) == 1:
            m.error = (-1, "Terminal: Call failed")
            return None
        return asl(name, tf, start, count)

    m.copy_rates_from_pos = sekin
    s = broker.history("M5", chunk=700)
    np.testing.assert_array_equal(s.c, qism.m5.c[: len(s)])
    assert len(s) >= 3999
    m.terminal.maxbars = 1500
    assert 1499 <= len(broker.history("M5", chunk=700)) <= 1500


def test_tarixni_bolaklab_olish_savdoni_toxtatib_qoymaydi(market):
    """Jonli savdo paytida har siklda bitta bo'lak olinadi, oxirida hammasi bitta jadval bo'ladi."""
    m = SoxtaMT5(market)
    m.sim.advance(3000)
    broker = MT5Broker(m, clock=m.sim.now, sleep=lambda s: None)
    broker.connect()
    bolaklar, asl = [], broker.history("M5", chunk=1000)
    qadam = broker.history_parts("M5", chunk=1000)
    while True:
        try:
            bolaklar.append(next(qadam))
        except StopIteration as tugadi:
            np.testing.assert_array_equal(tugadi.value.c, asl.c)
            break
    assert bolaklar[:3] == [1000, 2000, 3000]


# --- orderlar -------------------------------------------------------------------------------


@pytest.mark.parametrize("ruxsat, kutilgan", [(1, 0), (2, 1), (3, 0)])
def test_toldirish_rejimi_broker_ruxsatidan(ruxsat, kutilgan):
    b, m = ulagich(filling=ruxsat)
    ticket, price = b.market(1, 0.1, 3590.0, 3620.0, 770_001, "OR1-1")
    assert m.sent[-1]["type_filling"] == kutilgan
    p = b.positions()[0]
    assert (p.ticket, p.side, p.lots, p.entry, p.sl, p.tp) == (ticket, 1, 0.1, price, 3590.0, 3620.0)
    assert price == pytest.approx(3600.2)


def test_numpy_va_butun_sonlar_ham_otadi():
    b, m = ulagich()
    b.market(-1, np.float64(1), np.float64(3610.12345), None, np.int64(770_001), "OR1-1")
    assert b.positions()[0].tp is None and b.positions()[0].sl == 3610.123


def test_narx_ozgarsa_qayta_urinadi_javob_kelmasa_takrorlamaydi():
    b, m = ulagich()
    m.next_codes = [10004, 10020]
    b.market(1, 0.1, 3590.0, None, 770_001, "OR1-1")
    assert len(m.sent) == 3 and len(b.positions()) == 1
    for kod in (10012, None):
        m.sent.clear()
        m.next_codes = [kod]
        with pytest.raises(BrokerError) as e:
            b.market(1, 0.1, 3590.0, None, 770_001, "OR2-1")
        assert e.value.unknown and len(m.sent) == 1  # ikkinchi marta yuborsa, ikkita savdo ochilishi mumkin
        m.error = (1, "Success")


def test_kutuvchi_order_va_bekor_qilish():
    b, m = ulagich(offset=7200)
    muddat = m.sim.now() + 3600
    t = b.stop_order(1, 0.05, 3605.0, 3595.0, 3620.0, muddat, 770_028, "OR3-1", oco="28:M15")
    (o,) = b.orders()
    assert (o.ticket, o.side, o.lots, o.price, o.expires, o.comment) == (t, 1, 0.05, 3605.0, muddat, "OR3-1")
    b.cancel(t)
    assert b.orders() == []


@pytest.mark.parametrize("holat", [None, 1, 2, 3, 4, 5, 6])
def test_order_ishlamay_ochgani_terminal_tarixidan_bilinadi(holat):
    """2 bekor qilingan, 5 rad etilgan, 6 muddati tugagan. 3 va 4 ishlagan: pozitsiya bor yoki bo'lgan."""
    b, m = ulagich()
    m.history_orders_get = lambda *, ticket: holat and (NS(ticket=ticket, state=holat),)
    assert b.gone(1001) is (holat in (2, 5, 6))


@pytest.mark.parametrize("rejim", [0, 1])
def test_kutuvchi_orderda_toldirish_rejimi_mos_kelmasa_boshqasini_sinaydi(rejim):
    b, m = ulagich()
    m.pending_filling = rejim
    b.stop_order(1, 0.05, 3605.0, 3595.0, None, m.sim.now() + 3600, 770_028, "OR3-1")
    birinchi = len(m.sent)
    b.stop_order(1, 0.05, 3606.0, 3595.0, None, m.sim.now() + 3600, 770_028, "OR4-1")
    assert birinchi > 1 and len(m.sent) == birinchi + 1  # ishlagan rejimni eslab qoladi


def test_qisman_yopilgan_savdo_hali_yopilgan_emas():
    b, m = ulagich()
    t, _ = b.market(1, 0.1, 3590.0, 3620.0, 770_001, "OR1-1")
    m.sim.close(t)
    asl = m.history_deals_get

    def yarmi(*a, position=None):
        kirish, chiqish = asl(position=position)
        chiqish.volume = 0.04
        return kirish, chiqish

    m.history_deals_get = yarmi
    assert b.closed(t) is None


def test_bitta_kechikkan_tik_server_vaqtini_buzmaydi():
    b, m = ulagich(offset=7200)
    b._observe(m.sim.now() + 7200 - 2400)  # aloqa uzilishidan keyin 40 daqiqa eski tik
    assert b.offset == 7200 and b.now() == m.sim.now()


def test_tik_bir_necha_daqiqa_kechiksa_robot_soati_orqaga_ketmaydi():
    b, m = ulagich(offset=7200)
    b._observe(m.sim.now() + 7200 - 600)
    assert b.now() == m.sim.now()


def test_kompyuter_soati_togrilansa_robot_yangi_farqqa_otadi():
    b, m = ulagich(clock_error=300)
    b._clock = m.sim.now  # Windows soatni internet bilan moslab, 5 daqiqa orqaga oldi
    b.tick()
    assert b.now() == m.sim.now()
    b._clock = lambda: m.sim.now() + 300  # endi oldinga surildi
    for _ in range(25):
        b.tick()
    assert b.now() == m.sim.now()


def test_sl_kochirish_va_yopish():
    b, m = ulagich()
    t, _ = b.market(1, 0.1, 3590.0, 3620.0, 770_001, "OR1-1")
    b.modify(t, 3595.0, 3620.0)
    b.modify(t, 3595.0, 3620.0)  # o'zgarish yo'q: xato emas
    assert b.positions()[0].sl == 3595.0
    b.close(t)
    assert b.positions() == []
    with pytest.raises(BrokerError):
        b.close(t)


@pytest.mark.parametrize("sabab, kutilgan", [("robot", "robot"), ("qo'lda", "qo'lda"), ("stopout", "stopout")])
def test_yopilgan_savdo_natijasi_svop_va_komissiya_bilan(sabab, kutilgan):
    b, m = ulagich(offset=3600)
    t, narx = b.market(1, 0.1, 3590.0, 3620.0, 770_001, "OR1-1")
    ochildi = m.sim.now()
    assert b.closed(t) is None
    m.sim.advance(5)
    m.sim.close(t, reason=sabab)
    m.hide_deals = True
    assert b.closed(t) is None  # terminal tarixi hali yangilanmagan
    m.hide_deals = False
    c = b.closed(t)
    assert c.profit == pytest.approx(m.sim.history[t].profit) and c.price == 3600.0
    assert (c.reason, c.time, c.opened, c.entry) == (kutilgan, m.sim.now(), ochildi, narx)


def test_aloqa_uzilsa_bosh_royxat_emas_xato():
    """Bo'sh ro'yxat qaytsa, robot hamma savdo yopilgan deb o'ylaydi."""
    b, m = ulagich()
    b.market(1, 0.1, 3590.0, 3620.0, 770_001, "OR1-1")
    m.error = (-10004, "No IPC connection")
    with pytest.raises(BrokerError):
        b.positions()


def test_xarajatlar_terminaldan_olinadi():
    b, m = ulagich()
    t, _ = b.market(1, 0.1, 3590.0, 3620.0, 770_001, "OR1-1")
    m.sim.close(t)
    c = b.costs(b.bars("M5", 50))
    assert c["swap_long"] == pytest.approx(-300 * 0.001 * 100) and c["swap_short"] == 0
    assert c["commission"] == pytest.approx(0.5 / 0.1)  # 0.1 lotga 0.25 + 0.25
    assert c["min_spread"] == pytest.approx(0.2)


# --- jonli rejim = backtest -------------------------------------------------------------------


@pytest.mark.parametrize("offset, boshi, kalit", [
    (0, 60_000, ("28:M15", "29:M5", "31:H1", "43:M15", "12:H4", "88:M5")),
    (10800, 90_000, ("90:M5", "9:M30", "15:H1", "10:H4", "36:D1")),
])
def test_jonli_rejim_backtest_bilan_bir_xil_savdo_qiladi(market, monkeypatch, offset, boshi, kalit):
    """MT5 ulagichi, jonli signallar va dvigatel birga: savdolar backtestdagidan farq qilmasligi kerak."""
    from oltin_robot import backtest as bt
    from oltin_robot.engine import Engine
    from oltin_robot.live import LiveSignals
    from oltin_robot.settings import Settings
    from oltin_robot.store import Store

    s = Settings(strategies=kalit, same_side_max=5, total_risk_pct=3)
    oxiri = boshi + 1500
    qism = Market(market.m5[boshi:oxiri], market.h1[: int(np.searchsorted(market.h1.end, market.m5.t[oxiri]))])
    monkeypatch.setattr(bt, "_sim_bars", lambda m, keys, spread: m.m5)
    kutilgan = bt.run(qism, kalit, s, costs=bt.Costs(slippage=0), real_lots=True).trades

    m = SoxtaMT5(qism, offset=offset)
    m.symbol.digits, m.symbol.point, m.symbol.trade_tick_value, m.symbol.trade_tick_size = 2, 0.01, 1.0, 0.01
    broker = MT5Broker(m, clock=m.sim.now, sleep=lambda x: None)
    broker.connect()
    signals = LiveSignals(broker, m5_count=20_000, h1_count=50_000)
    engine = Engine(broker, signals, Store(), s, None, True)
    for i in range(len(qism.m5)):
        m.sim.advance(i)
        signals.refresh(engine.settings)
        engine.step()
    engine.close_all("Tarix tugadi")
    olingan = [t for _, t in engine.store.trades_after(0, 10_000) if t["state"] == "yopildi"]
    kerak = ("sid", "tf", "side", "opened", "closed", "reason", "lots")
    tartib = lambda rows: sorted(tuple(t[k] for k in kerak) for t in rows)
    assert len(kutilgan) > 15
    assert tartib(olingan) == tartib(kutilgan)
    assert sum(t["result_usd"] for t in olingan) == pytest.approx(sum(t["result_usd"] for t in kutilgan), abs=0.5)


def test_terminal_qayta_ochilganda_hisob_vaqtincha_korinmasa_bu_boshqa_hisob_emas():
    b, m = ulagich()
    m.account.login = 0
    with pytest.raises(BrokerError):
        b.account()
    m.account.login = 7654321
    with pytest.raises(SetupError):
        b.connect()
