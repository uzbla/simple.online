"""Robot, haqiqiy PHP panel va soxta MT5 birga: foydalanuvchi ko'radigan to'liq yo'l."""
import shutil
import time

import numpy as np
import pytest
from panel_server import Brauzer, PanelServer
from soxta_mt5 import SoxtaMT5

from oltin_robot.bars import Market, resample
from oltin_robot.brokers.mt5 import MT5Broker
from oltin_robot.link import Link
from oltin_robot.panel import PanelSync
from oltin_robot.runner import Runner
from oltin_robot.store import Store
from oltin_robot.tester import Tester as Sinovchi
from yasash import Fixed, m5_bars, one_signal, utc

pytestmark = pytest.mark.skipif(shutil.which("php") is None, reason="PHP o'rnatilmagan")
T = utc(2026, 1, 14, 10)


class Muhit:
    signallar = None

    def __init__(self, tmp_path, bozor=None):
        self.server = PanelServer(tmp_path)
        self.egasi = Brauzer(self.server)
        self.egasi.install()
        self.kalit = self.egasi.get("api.php?q=sozlama_ini").text.split("kalit = ")[1][:64]
        self.db = tmp_path / "robot.db"
        if bozor:
            self.mt5 = SoxtaMT5(bozor)
            self.yoq()
            return
        narx = [3600.0] * 8 + [3600 + k for k in range(1, 13)] + [3612.0] * 200
        b = m5_bars(T, narx, spread=0.2)
        self.mt5 = SoxtaMT5(Market(b, resample(b, "H1")))
        self.signallar = Fixed(one_signal(b, [2, 30], key="1:H1", sl=3590, tp_r=5),
                               one_signal(b, [2], key="28:M15", sl=3590, tp1_r=1, tp_r=5))
        self.yoq()

    def yoq(self):
        """Robotni (qayta) ishga tushirish."""
        broker = MT5Broker(self.mt5, clock=self.mt5.sim.now, sleep=lambda s: None)
        broker.connect()
        store = Store(self.db)
        self.sync = PanelSync(Link(f"{self.server.url}/robot.php", self.kalit), Store(self.db))
        self.tester = Sinovchi(self.db.parent / "tarix" / "xauusd.npz", self.sync.add_report)
        self.robot = Runner(broker, store, self.sync, self.tester, signals=self.signallar, clock=self.mt5.sim.now)
        self.sync.exchange_once()
        self.robot.cycle()

    def qadam(self, i):
        self.mt5.sim.advance(i)
        self.robot.cycle()
        self.sync.exchange_once()
        self.robot.cycle()
        self.sync.exchange_once()
        return self.egasi.holat()

    def buyruq(self):
        return self.egasi.holat()["commands"][0]


@pytest.fixture
def m(tmp_path):
    x = Muhit(tmp_path)
    yield x
    errors = x.server.php_errors()
    x.server.stop()
    assert errors == ""


def test_ulangach_panel_hamma_narsani_biladi(m):
    h = m.qadam(0)
    assert h["status"]["state"] == "toxtatilgan" and h["status"]["account"]["balance"] == 10_000
    assert h["status"]["account"]["demo"] is True and h["status"]["price"]["spread"] == pytest.approx(0.2)
    assert "login" not in str(h["status"]) and "1234567" not in str(h)
    k = m.egasi.get("api.php?q=katalog").json["catalog"]
    assert len(k["strategies"]) == 69 and "28:M15" in k["keys"] and k["defaults"]["risk_pct"] == 0.5
    assert h["catalog"] == k["version"]


def test_yoqish_savdo_yopish_va_jurnal(m):
    m.qadam(0)
    assert m.qadam(1)["trades"] == []
    m.egasi.do("yurish", on=True)
    h = m.qadam(1)
    assert h["status"]["state"] == "ishlayapti" and h["status"]["running"] is True
    h = m.qadam(2)
    assert {(t["sid"], t["state"]) for t in h["trades"]} == {(1, "ochiq"), (28, "ochiq")}
    h = m.qadam(12)
    foyda = {x["id"]: x["profit"] for x in h["status"]["open"]}
    assert len(foyda) == 2 and all(p > 0 for p in foyda.values())
    assert m.egasi.do("yop", savdo=1).status == 200
    m.qadam(13)
    h = m.egasi.holat()
    t = next(t for t in h["trades"] if t["id"] == 1)
    assert t["state"] == "yopildi" and t["reason"] == "Paneldan yopildi" and t["result_usd"] > 0
    assert m.buyruq()["state"] == "bajarildi"
    assert any("yopildi" in e["text"] for e in h["events"])


def test_hammasini_yopib_toxtatish(m):
    m.egasi.do("yurish", on=True)
    for i in range(4):
        m.qadam(i)
    assert len(m.mt5.sim.positions()) >= 2
    m.egasi.do("hammasini_yop")
    h = m.qadam(5)
    assert m.mt5.sim.positions() == [] and h["status"]["state"] == "toxtatilgan"
    m.qadam(30)  # yangi signal bor, lekin robot to'xtatilgan
    assert m.mt5.sim.positions() == []


def test_sozlama_qollanadi_va_robotda_qayta_tekshiriladi(m):
    m.qadam(0)
    assert m.egasi.do("sozlama", values={"risk_pct": 1.0, "strategies": ["1:H1"]}).status == 200
    h = m.qadam(1)
    assert h["status"]["settings"]["values"]["risk_pct"] == 1.0
    assert h["status"]["settings"]["version"] == h["settings"]["version"]
    assert m.robot.engine.settings.strategies == ("1:H1",) and m.robot.engine.settings.day_loss_pct == 3.0


def test_panel_ochib_qolsa_robot_ishlayveradi_keyin_hammasi_yetib_boradi(m):
    m.egasi.do("yurish", on=True)
    m.qadam(0)
    asl, m.sync.link.url = m.sync.link.url, "http://127.0.0.1:9/robot.php"
    for i in range(1, 13):
        m.mt5.sim.advance(i)
        m.robot.cycle()
        m.sync.exchange_once()
    assert m.sync.error and len(m.mt5.sim.positions()) >= 2
    assert m.egasi.holat()["trades"] == []
    m.sync.link.url = asl
    h = m.qadam(13)
    matn = [e["text"] for e in m.qadam(14)["events"]]
    assert len(h["trades"]) == 2 and sum("aloqa yo'q" in x for x in matn) == 1 and sum("tiklandi" in x for x in matn) == 1


def test_robot_qayta_yonsa_holatini_eslaydi(m):
    m.qadam(0)
    m.egasi.do("yurish", on=True)
    assert m.egasi.do("sozlama", values={"risk_pct": 0.3, "strategies": ["1:H1", "28:M15"]}).status == 200
    for i in range(4):
        m.qadam(i)
    soni = len(m.mt5.sim.positions())
    m.sync.link.url = "http://127.0.0.1:9/robot.php"
    asl_url, m.server.url = m.server.url, "http://127.0.0.1:9"
    jurnal = m.sync.journal
    m.yoq()  # panel ishlamayotgan paytda qayta yoqildi
    assert m.sync.journal == jurnal  # aks holda paneldagi savdolar tarixi yo'qolgandek ko'rinadi
    assert m.robot.engine.running is True and m.robot.engine.settings.risk_pct == 0.3
    m.mt5.sim.advance(5)
    m.robot.cycle()
    assert len(m.mt5.sim.positions()) == soni and len(m.robot.engine.trades) == 2
    m.server.url = asl_url


def test_buyruq_ikki_marta_bajarilmaydi(m):
    m.egasi.do("yurish", on=True)
    for i in range(4):
        m.qadam(i)
    m.egasi.do("yop", savdo=1)
    m.sync.exchange_once()
    m.robot.cycle()  # bajarildi, lekin javob panelga yetmadi: robot shu yerda o'chib yondi
    yopilgan = []
    m.yoq()
    asl = m.robot.engine.close_trade
    m.robot.engine.close_trade = lambda *a: yopilgan.append(a) or asl(*a)
    m.qadam(5)
    assert yopilgan == [] and m.buyruq()["state"] == "bajarildi"


def test_eskirgan_buyruq_bajarilmaydi(m):
    m.egasi.do("yurish", on=True)
    for i in range(4):
        m.qadam(i)
    m.egasi.do("hammasini_yop")
    m.sync.exchange_once()
    navbat = m.sync.inbox
    xabarlar = [navbat.get_nowait() for _ in range(navbat.qsize())]
    for tur, x in xabarlar:
        if tur == "command":
            x["received"] -= 700  # MT5 11 daqiqa javob bermagan bo'lsa
        navbat.put((tur, x))
    m.robot.cycle()
    assert len(m.mt5.sim.positions()) >= 2
    m.sync.exchange_once()
    assert m.buyruq()["state"] == "xato" and "eski" in m.buyruq()["result"].lower()


def test_mt5_muammosi_panelda_korinadi_va_order_yuborilmaydi(m):
    m.egasi.do("yurish", on=True)
    m.qadam(0)
    m.mt5.terminal.trade_allowed = False
    yuborilgan = len(m.mt5.sent)
    h = m.qadam(2)
    assert h["status"]["state"] == "xato" and "AutoTrading" in h["status"]["reasons"][0]
    assert len(m.mt5.sent) == yuborilgan
    m.mt5.terminal.trade_allowed = True
    m.robot._checked = 0
    assert m.qadam(2)["status"]["state"] == "ishlayapti"
    assert len(m.mt5.sim.positions()) >= 2  # signal hali yangi edi


def test_mt5_yopilib_qolsa_qayta_ulanadi(m):
    m.egasi.do("yurish", on=True)
    for i in range(4):
        m.qadam(i)
    m.mt5.error, asl = (-10004, "No IPC connection"), m.mt5.account_info
    m.mt5.account_info = lambda: None
    h = m.qadam(5)
    assert h["status"]["state"] == "xato"
    m.mt5.error, m.mt5.account_info = (1, "Success"), asl
    m.robot._checked = 0
    h = m.qadam(6)
    assert h["status"]["state"] == "ishlayapti" and len(m.robot.engine.trades) == 2


def test_boshqa_hisobga_otilsa_savdo_qilmaydi(m):
    m.egasi.do("yurish", on=True)
    m.qadam(0)
    m.mt5.account.login = 999
    for i in range(1, 5):
        h = m.qadam(i)
    assert m.mt5.sim.positions() == [] and h["status"]["state"] == "xato"
    assert "boshqa hisob" in h["status"]["reasons"][0]


def test_boshqa_hisobda_yopish_buyrugi_bajarilmaydi(m):
    """Boshqa hisobdagi savdolarga tegib bo'lmaydi, hatto «hammasini yop» bosilgan bo'lsa ham."""
    m.egasi.do("yurish", on=True)
    for i in range(4):
        m.qadam(i)
    soni = len(m.mt5.sim.positions())
    m.mt5.account.login = 999
    m.egasi.do("hammasini_yop")
    m.qadam(4)
    assert len(m.mt5.sim.positions()) == soni and m.buyruq()["state"] == "yuborildi"
    m.mt5.account.login = 1234567  # o'z hisobiga qaytildi
    m.qadam(5)
    assert m.mt5.sim.positions() == [] and m.buyruq()["state"] == "bajarildi"


def test_mt5_dasturi_yopilsa_uni_qayta_ochadi(m):
    m.egasi.do("yurish", on=True)
    for i in range(4):
        m.qadam(i)
    ulangan, asl = [False], m.mt5.account_info

    def initialize(*a):
        ulangan[0], m.mt5.error = True, (1, "Success")
        return True

    m.mt5.initialize, m.mt5.error = initialize, (-10004, "No IPC connection")
    m.mt5.account_info = lambda: asl() if ulangan[0] else None
    m.robot.cycle()
    assert m.sync.status["state"] == "xato"
    m.robot._checked = 0
    assert m.qadam(5)["status"]["state"] == "ishlayapti" and ulangan[0]


def test_internet_uzilsa_mt5_qayta_ochilmaydi(m):
    """Terminal o'zi qayta ulanadi, uni yopib-ochish faqat vaqt oladi."""
    m.qadam(0)
    ochildi = []
    m.mt5.initialize = lambda *a: ochildi.append(1) or True
    m.mt5.terminal.connected = False
    m.qadam(1)
    m.qadam(2)
    assert ochildi == []


def test_kompyuter_soati_notogri_bolsa_yangi_savdo_yoq(m):
    m.egasi.do("yurish", on=True)
    m.qadam(0)
    m.sync.link.clock = lambda: time.time() + 3 * 3600
    m.sync.exchange_once()
    m.mt5.sim.advance(2)
    m.robot.cycle()
    assert m.mt5.sim.positions() == [] and "soat" in m.sync.status["reasons"][0].lower()


def test_ichki_xato_robotni_toxtatmaydi(m):
    m.egasi.do("yurish", on=True)
    m.qadam(0)
    asl = m.robot.engine.step
    m.robot.engine.step = lambda: 1 / 0
    h = m.qadam(1)
    assert h["status"]["state"] == "xato" and any("ZeroDivisionError" in e["text"] for e in h["events"])
    m.robot.engine.step = asl
    assert m.qadam(2)["status"]["state"] == "ishlayapti"
    assert sum("ZeroDivisionError" in e["text"] for e in m.egasi.holat()["events"]) == 1


def test_narx_kelmay_qolsa_kutadi(m):
    """Bayramda jadval bo'yicha bozor ochiq ko'rinadi, lekin broker narx yubormaydi."""
    m.egasi.do("yurish", on=True)
    m.qadam(0)
    eski = m.mt5.symbol_info_tick("XAUUSDm")
    m.mt5.symbol_info_tick = lambda name: eski
    h = m.qadam(2)
    assert m.mt5.sim.positions() == [] and h["status"]["state"] == "kutmoqda" and "narx" in h["status"]["reasons"][0]


def test_mt5_uzuq_paytda_berilgan_yopish_buyrugi_kutib_turadi(m):
    m.egasi.do("yurish", on=True)
    for i in range(4):
        m.qadam(i)
    m.mt5.terminal.connected = False
    m.egasi.do("hammasini_yop")
    m.qadam(4)
    assert m.buyruq()["state"] == "yuborildi" and len(m.mt5.sim.positions()) >= 2
    m.mt5.terminal.connected = True
    m.qadam(5)
    assert m.buyruq()["state"] == "bajarildi" and m.mt5.sim.positions() == []


def test_yopilmagan_savdo_haqida_togri_aytadi(m):
    m.egasi.do("yurish", on=True)
    for i in range(4):
        m.qadam(i)
    m.mt5.next_codes = [10018] * 20  # bozor yopiq
    m.egasi.do("hammasini_yop")
    m.qadam(4)
    assert m.buyruq()["state"] == "xato" and "2 ta savdo hali yopilmadi" in m.buyruq()["result"]
    m.mt5.next_codes = []
    m.qadam(5)
    assert m.mt5.sim.positions() == []


def test_xotirada_yoq_robot_savdosi_haqida_ogohlantiradi(m):
    from oltin_robot.brokers.base import MAGIC

    m.mt5.sim.market(1, 0.01, 3000.0, None, MAGIC + 5, "OR99-1")
    m.mt5.sim.market(1, 0.01, 3000.0, None, 0, "qo'lda")
    h = m.qadam(1)
    assert any("1 ta savdo" in r for r in h["status"]["reasons"])
    m.egasi.do("hammasini_yop")
    m.qadam(2)
    assert [p.comment for p in m.mt5.sim.positions()] == ["qo'lda"]


def test_panel_almashsa_buyruq_raqamlari_boshidan_boshlanadi(m, tmp_path):
    """Yangi o'rnatilgan panelda birinchi buyruq yana 1 raqamini oladi, robot uni eski deb o'ylamasin."""
    m.egasi.do("yop", savdo=1)
    m.egasi.do("test_toxtat")
    m.qadam(0)
    assert m.buyruq()["state"] == "bajarildi"
    (tmp_path / "yangi").mkdir()
    eski, m.server = m.server, PanelServer(tmp_path / "yangi")
    eski.stop()
    m.egasi = Brauzer(m.server)
    m.egasi.install()
    m.kalit = m.egasi.get("api.php?q=sozlama_ini").text.split("kalit = ")[1][:64]
    m.yoq()
    m.egasi.do("yurish", on=True)
    for i in range(1, 4):
        m.qadam(i)
    m.egasi.do("hammasini_yop")
    m.qadam(4)
    assert m.buyruq()["id"] == 1 and m.mt5.sim.positions() == []


def test_kop_savdo_va_hodisa_bolib_yuboriladi(m):
    from panel_server import savdo

    store = Store(m.db)
    for k in range(450):
        store.log("tizim", f"hodisa {k}")
        store.save_trade(savdo(0, "yopildi", closed=1_766_003_600 + k))
    for _ in range(5):
        m.sync.exchange_once()
    assert m.server.db().execute("SELECT COUNT(*), MAX(id) FROM trades").fetchone() == (450, 450)
    assert m.server.db().execute("SELECT COUNT(*) FROM events WHERE text LIKE 'hodisa%'").fetchone()[0] == 450


def test_kop_hisobot_va_javoblar_bir_martadan_yuboriladi(m):
    m.qadam(0)
    for k in range(25):
        m.sync.add_report({"key": f"{k}:H1", "verdict": "kam"})
    m.egasi.do("yurish", on=True)
    m.egasi.do("hammasini_yop")
    m.egasi.do("test_toxtat")
    m.sync.exchange_once()
    m.robot.cycle()
    yuborilgan, asl = [], m.sync.link.exchange
    m.sync.link.exchange = lambda data: yuborilgan.append(data) or asl(data)
    for _ in range(5):
        m.sync.exchange_once()
    assert len(m.egasi.get("api.php?q=hisobot").json["reports"]) == 25
    assert [len(d["reports"]) for d in yuborilgan][-1] == 0
    assert [len(d["acks"]) for d in yuborilgan] == [2, 0, 0, 0, 0]
    assert {c["state"] for c in m.egasi.holat()["commands"]} == {"bajarildi"}


def test_holat_ozgarsa_panelga_darhol_aytadi(m):
    m.qadam(0)
    m.sync.wake.clear()
    m.robot.cycle()
    assert not m.sync.wake.is_set()  # o'zgarish yo'q, hostingni bekorga bezovta qilmaydi
    m.mt5.terminal.connected, m.robot._checked = False, 0
    m.robot.cycle()
    assert m.sync.wake.is_set()


def test_sozlama_ozgargani_jurnalga_yoziladi(m):
    m.qadam(0)
    m.egasi.do("sozlama", values={"risk_pct": 1.0, "news_filter": False})
    m.egasi.do("yurish", on=True)
    h = m.qadam(1)
    matn = " | ".join(e["text"] for e in h["events"])
    assert "Bir savdodagi risk: 0.5 → 1" in matn and "yangilik" in matn.lower() and "ishga tushirildi" in matn


def test_haqiqiy_strategiya_signalidan_paneldagi_savdogacha(tmp_path, market):
    """Hech narsa almashtirilmagan: shamlar MT5 dan, signal qo'llanmadagi 28-strategiyadan, savdo panelda."""
    from oltin_robot import backtest as bt
    from oltin_robot.settings import Settings

    boshi = 60_000
    qism = Market(market.m5[boshi: boshi + 1500], market.h1[: int(np.searchsorted(market.h1.end, market.m5.t[boshi + 1500]))])
    kutilgan = bt.run(qism, ["28:M15"], Settings(), costs=bt.Costs(slippage=0), real_lots=True).trades[0]
    x = Muhit(tmp_path, qism)
    try:
        ochilish, yopilish = np.searchsorted(qism.m5.end, [kutilgan["opened"], kutilgan["closed"]])
        x.qadam(int(ochilish) - 40)
        assert x.egasi.do("sozlama", values={"strategies": ["28:M15"]}).status == 200
        x.egasi.do("yurish", on=True)
        for i in range(int(ochilish) - 40, int(yopilish) + 2):
            x.mt5.sim.advance(i)
            x.robot.cycle()
            if i % 40 == 0:
                x.sync.exchange_once()
        h = x.qadam(int(yopilish) + 2)
        t = next(t for t in h["trades"] if t["state"] == "yopildi")
        assert all(t[k] == kutilgan[k] for k in ("sid", "tf", "side", "opened", "closed", "reason", "lots"))
        assert x.server.php_errors() == ""
    finally:
        x.server.stop()


# --- fondagi test ---------------------------------------------------------------------------


def kut(m, shart, soniya=40):
    oxiri = time.monotonic() + soniya
    while time.monotonic() < oxiri:
        m.robot.cycle()
        m.sync.exchange_once()
        h = m.egasi.holat()
        if shart(h):
            return h
        if (h["status"]["test"] or {}).get("state") == "xato":
            break
        time.sleep(0.05)
    raise AssertionError(h["status"]["test"])


def test_testni_paneldan_ishga_tushirish(m):
    m.qadam(100)
    assert m.egasi.do("test", kalitlar=["28:M15", "1:H1"]).status == 200
    h = kut(m, lambda h: (h["status"]["test"] or {}).get("state") == "tugadi")
    assert h["status"]["test"]["done"] == h["status"]["test"]["total"] == 2
    natija = m.egasi.get("api.php?q=hisobot").json["reports"]
    assert {r["key"] for r in natija} == {"28:M15", "1:H1"} and all(r["verdict"] == "kam" for r in natija)
    assert h["commands"][0]["state"] == "bajarildi"


def test_testni_toxtatish_va_ikkinchisini_boshlamaslik(m):
    m.qadam(100)
    hammasi = m.egasi.get("api.php?q=katalog").json["catalog"]["keys"]
    m.egasi.do("test", kalitlar=hammasi)
    kut(m, lambda h: (h["status"]["test"] or {}).get("state") == "hisoblanmoqda")
    m.egasi.do("test", kalitlar=["1:H1"])
    h = kut(m, lambda h: h["commands"][0]["state"] != "navbatda" and h["commands"][0]["state"] != "yuborildi")
    assert h["commands"][0]["state"] == "xato" and "ketmoqda" in h["commands"][0]["result"]
    m.egasi.do("test_toxtat")
    h = kut(m, lambda h: h["status"]["test"]["state"] == "to'xtatildi")
    assert h["status"]["test"]["done"] < h["status"]["test"]["total"]


def test_tarix_olinmasa_test_xato_beradi_robot_ishlayveradi(m):
    m.egasi.do("yurish", on=True)
    m.qadam(1)
    asl = m.mt5.copy_rates_from_pos
    m.mt5.copy_rates_from_pos = lambda name, tf, start, count: None if count > 15_000 else asl(name, tf, start, count)
    m.egasi.do("test", kalitlar=["1:H1"])
    h = kut(m, lambda h: (h["status"]["test"] or {}).get("state") == "xato")
    assert "tarixi olinmadi" in h["status"]["test"]["text"] and h["status"]["state"] == "ishlayapti"
