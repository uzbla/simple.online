"""Buyruqlar: foydalanuvchi .bat fayllar orqali ishga tushiradigan narsaning o'zi."""
import json
import os
import re
import shutil
import sys
import threading
import time

import pytest
from panel_server import Brauzer, PanelServer
from soxta_mt5 import SoxtaMT5

from oltin_robot import cli
from oltin_robot.bars import Market, resample
from oltin_robot.brokers.mt5 import SetupError
from oltin_robot.config import Config
from oltin_robot.engine import Engine
from oltin_robot.link import Link, LinkError
from yasash import m5_bars, utc

pytestmark = pytest.mark.skipif(shutil.which("php") is None, reason="PHP o'rnatilmagan")
T = utc(2026, 1, 14, 10)
TAQVIM = json.dumps([{"title": "CPI m/m", "country": "USD", "date": "2026-01-14T08:30:00-05:00", "impact": "High"}])


class Kompyuter:
    """Foydalanuvchi kompyuteri: sozlama.ini, MT5 va konsol oynasi."""

    def __init__(self, papka):
        self.papka = papka / "robot-papkasi"
        self.papka.mkdir()
        self.server = PanelServer(papka)
        self.egasi = Brauzer(self.server)
        self.egasi.install()
        (self.papka / "sozlama.ini").write_text(self.egasi.get("api.php?q=sozlama_ini").text, encoding="utf-8")
        b = m5_bars(T, [3600.0 + k % 3 for k in range(200)], spread=0.2)
        self.mt5 = SoxtaMT5(Market(b, resample(b, "H1")))
        self.mt5.sim.advance(20)
        self.qatorlar = []

    @property
    def matn(self):
        return "\n".join(self.qatorlar)

    @property
    def muhit(self):
        return {"mt5": self.mt5, "out": self.qatorlar.append, "clock": self.mt5.sim.now, "fetch": lambda: TAQVIM,
                "sleep": lambda s: None}

    def buyruq(self, *args, **kw):
        kod = cli.main([*args, "--sozlama", str(self.papka / "sozlama.ini")], **self.muhit | kw)
        assert self.server.php_errors() == ""
        return kod

    def ishlat(self, shart, soniya=15, har_qadamda=lambda: None):
        """Robotni shart bajarilguncha ishlatadi, keyin Ctrl+C bosadi."""
        self.egasi.holat()  # panel ochiq turibdi: robot uni tez-tez so'raydi
        oxiri = time.monotonic() + soniya

        def sleep(s):
            if s < 1:
                return
            har_qadamda()
            if shart():
                raise KeyboardInterrupt
            if time.monotonic() > oxiri:
                raise AssertionError(f"vaqt tugadi:\n{self.matn}")
            time.sleep(0.05)

        return self.buyruq("ishga", sleep=sleep)


class Namuna:
    """Faqat konsol oynasi, server va MT5 siz."""

    def __init__(self):
        self.qatorlar = []


@pytest.fixture
def k(tmp_path):
    x = Kompyuter(tmp_path)
    yield x
    x.server.stop()


# --- tekshir --------------------------------------------------------------------------


def test_tekshir_hammasi_joyida(k):
    assert k.buyruq("tekshir") == 0
    assert "[OK]      Panel" in k.matn and "Taqvim" in k.matn and "XAUUSDm" in k.matn and "[XATO]" not in k.matn
    assert "Hammasi tayyor" in k.matn
    assert k.matn.index("Taqvim") < k.matn.index("MT5 ga ulanyapman") < k.matn.index("MT5 hisobi")  # MT5 sekin ochiladi
    assert k.egasi.holat()["seen"] == 0  # tekshirish paneldagi holatga tegmaydi
    assert "1234567" not in k.matn and Config.load(k.papka / "sozlama.ini").key not in k.matn


def test_tekshir_kalit_eskirgan(k):
    k.egasi.do("kalit", parol="juda-uzun-parol-1")
    assert k.buyruq("tekshir") == 1
    assert "[XATO]    Panel" in k.matn and "qaytadan yuklab oling" in k.matn
    assert "XAUUSDm" in k.matn  # bitta xato qolgan tekshiruvlarni to'xtatmaydi


def test_tekshir_savdo_bilan(k):
    assert k.buyruq("tekshir", "--savdo") == 0
    assert "Savdo ochildi" in k.matn and k.mt5.sim.positions() == []


def test_taqvim_olinmasa_faqat_ogohlantiradi(k):
    def xato():
        raise OSError("internet yo'q")

    assert k.buyruq("tekshir", fetch=xato) == 0
    assert "[DIQQAT]" in k.matn and "odatiy" in k.matn


def test_sozlama_fayli_yoq(tmp_path):
    qatorlar = []
    assert cli.main(["ishga", "--sozlama", str(tmp_path / "sozlama.ini")], out=qatorlar.append) == cli.SETUP == 2
    assert "sozlama.ini topilmadi" in qatorlar[0] and "Traceback" not in "\n".join(qatorlar)


def test_metatrader_kutubxonasi_yoq(k, monkeypatch):
    monkeypatch.setitem(sys.modules, "MetaTrader5", None)
    assert k.buyruq("ishga", mt5=None) == cli.SETUP
    assert "Windows" in k.matn and "MetaTrader5" in k.matn


# --- tayyorla: 1-ornatish.bat shu bilan tugaydi, keyin robot ochiladi ------------------------


class Odam:
    """Oyna oldidagi odam: savollarga navbat bilan javob beradi. Javob o'rnida funksiya bo'lsa, avval shu ishni qiladi."""

    def __init__(self, k, *javoblar):
        self.k, self.javoblar = k, list(javoblar)

    def __call__(self, savol):
        self.k.qatorlar.append(savol)
        soz, javob = self.javoblar.pop(0)
        assert soz in savol, savol
        return javob if isinstance(javob, str) else javob() or ""


@pytest.fixture
def startup(tmp_path, monkeypatch):
    """Windows ochilganda ishga tushadigan fayllar papkasi."""
    papka = tmp_path / "AppData" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    papka.mkdir(parents=True)
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))
    return papka / "oltin-robot.bat"


def test_tayyorla_hammasini_ketma_ket_qiladi(k, startup):
    odam = Odam(k, ("sinov savdosi", "h"), ("o'zi ochilsinmi", " Ha "))
    assert k.buyruq("tayyorla", ask=odam) == 0 and odam.javoblar == []
    assert "[OK]      Panel" in k.matn and "XAUUSDm" in k.matn and "[XATO]" not in k.matn
    assert "Savdo ochildi" in k.matn and "Savdo yopildi" in k.matn and k.mt5.sim.positions() == []
    assert str(k.papka / "3-ishga-tushirish.bat") in startup.read_text(encoding="utf-8")
    assert "oynani yopmang" in k.qatorlar[-1]


def test_tayyorla_xato_tuzatilguncha_kutadi(k, startup):
    """Odam xatoni o'qiydi, tuzatadi va Enter ni bosadi. Qaytadan o'rnatish shart emas."""
    ini, chetda = k.papka / "sozlama.ini", k.papka / "yuklamalar"
    ini.rename(chetda)
    k.mt5.terminal.trade_allowed = False
    odam = Odam(k, ("Enter", lambda: chetda.rename(ini) and None),
                ("Enter", lambda: setattr(k.mt5.terminal, "trade_allowed", True)),
                ("sinov savdosi", "nima?"), ("sinov savdosi", "y"), ("o'zi ochilsinmi", "yo'q"))
    assert k.buyruq("tayyorla", ask=odam) == 0 and odam.javoblar == []
    assert "[XATO]    sozlama.ini topilmadi" in k.matn and "Algo Trading" in k.matn and k.matn.count("Hammasi tayyor") <= 1
    assert "Savdo ochildi" not in k.matn and not startup.exists()


def test_tayyorla_sinov_savdosi_otmasa_ham_kutadi(k, startup):
    k.mt5.next_codes = [10017]
    odam = Odam(k, ("sinov savdosi", "h"), ("Enter", ""), ("sinov savdosi", "h"), ("o'zi ochilsinmi", "y"))
    assert k.buyruq("tayyorla", ask=odam) == 0 and odam.javoblar == []
    assert k.matn.count("[XATO]    Sinov savdosi") == 1 and "Savdo yopildi" in k.matn


def test_tayyorla_toxtatilsa_robot_ochilmaydi(k, startup):
    """1-ornatish.bat faqat 0 qaytsa robotni ochadi."""
    k.mt5.terminal.trade_allowed = False

    def ctrl_c(savol):
        raise KeyboardInterrupt

    assert k.buyruq("tayyorla", ask=ctrl_c) == 1 and not startup.exists()


def test_tayyorla_haqiqiy_hisobda_sinov_savdosini_taklif_qilmaydi(k, startup):
    ini = k.papka / "sozlama.ini"
    ini.write_text(ini.read_text(encoding="utf-8").replace("haqiqiy_hisob = yo'q", "haqiqiy_hisob = ha"), encoding="utf-8")
    k.mt5.account.trade_mode = 2
    odam = Odam(k, ("o'zi ochilsinmi", "y"))
    assert k.buyruq("tayyorla", ask=odam) == 0 and odam.javoblar == [] and "HAQIQIY PUL" in k.matn


def test_tayyorla_bozor_yopiq_bolsa_sinov_savdosini_taklif_qilmaydi(k, startup):
    odam = Odam(k, ("o'zi ochilsinmi", "y"))
    assert k.buyruq("tayyorla", ask=odam, clock=lambda: utc(2026, 1, 17, 10)) == 0 and odam.javoblar == []  # shanba
    k.mt5.symbol_info_tick = lambda name, t=k.mt5.symbol_info_tick("XAUUSDm"): t  # ish kuni, lekin yangi narx yo'q
    odam = Odam(k, ("o'zi ochilsinmi", "y"))
    assert k.buyruq("tayyorla", ask=odam) == 0 and odam.javoblar == [] and "Yangi narx kelmadi" in k.matn


def test_avtomatik_ochilish_fayli_windows_tushunadigan_holda(tmp_path, startup):
    papka, k = tmp_path / "Робот 100% & (2)", Namuna()
    cli.autostart(papka, Odam(k, ("o'zi ochilsinmi", "h")), k.qatorlar.append)
    # "call" bo'lsa, cmd yo'ldagi foiz belgisini ikkinchi marta ochib, papkani topolmay qoladi
    yol = str(papka / "3-ishga-tushirish.bat").replace("%", "%%")
    assert startup.read_bytes() == f'@echo off\r\nchcp 65001 >nul\r\n"{yol}"\r\n'.encode()
    assert "shell:startup" in k.qatorlar[-1]
    k.qatorlar.clear()
    cli.autostart(papka, Odam(k), k.qatorlar.append)  # yoqilgan bo'lsa, qayta so'ramaydi
    assert len(k.qatorlar) == 1 and "o'zi ochiladi" in k.qatorlar[0]
    cli.autostart(tmp_path / "yangi", Odam(k, ("o'zi ochilsinmi", "h")), k.qatorlar.append)  # papka ko'chirilgan
    assert "yangi" in startup.read_text(encoding="utf-8") and "100" not in startup.read_text(encoding="utf-8")


def test_avtomatik_ochilishni_yozib_bolmasa_robot_baribir_ochiladi(tmp_path, startup):
    startup.mkdir()  # yozish xatosi
    k = Namuna()
    cli.autostart(tmp_path, Odam(k, ("o'zi ochilsinmi", "h")), k.qatorlar.append)
    assert "[DIQQAT]" in k.qatorlar[-1] and "shell:startup" in k.qatorlar[-1]


def test_windows_bolmasa_avtomatik_ochilish_soralmaydi(tmp_path, monkeypatch):
    monkeypatch.delenv("APPDATA", raising=False)
    k = Namuna()
    cli.autostart(tmp_path, Odam(k), k.qatorlar.append)
    assert k.qatorlar == []


def test_savol_oldingi_qatorlardan_keyin_chiqadi(monkeypatch):
    ekran = []
    konsol = cli.Console(lambda s: (time.sleep(0.05), ekran.append(s)))
    monkeypatch.setattr("builtins.input", lambda savol: ekran.append(savol) or "h")
    konsol("a")
    konsol("b")
    assert konsol.ask("savol? ") == "h" and ekran == ["a", "b", "savol? "]

    def oyna_yopildi(savol):
        raise EOFError

    monkeypatch.setattr("builtins.input", oyna_yopildi)
    with pytest.raises(KeyboardInterrupt):  # bo'sh javob deb olinsa, tekshiruv to'xtovsiz qaytarilaverardi
        konsol.ask("savol? ")
    konsol.close()


# --- ishga ------------------------------------------------------------------------------


def test_robot_ishga_tushadi_va_paneldan_boshqariladi(k):
    k.egasi.do("yurish", on=True)
    tayyor = lambda s: s and s["state"] == "ishlayapti" and s["news"]["ready"]
    assert k.ishlat(lambda: tayyor(k.egasi.holat()["status"])) == 0
    h = k.egasi.holat()
    assert h["status"]["news"] == {"ready": True, "events": [{"title": "CPI m/m", "ts": utc(2026, 1, 14, 13, 30)}]}
    assert h["status"]["day"]["to"] == utc(2026, 1, 14, 22)
    assert "Robot paneldan ishga tushirildi" in k.matn and "to'xtatildi" in k.qatorlar[-1]
    assert [p.name for p in k.papka.glob("*.db")] == ["robot-1234567.db"]


def test_robot_ochiq_emasligida_toxtatilgan_bolsa_yoqilganda_savdo_ochmaydi(k, monkeypatch):
    k.egasi.do("yurish", on=True)
    k.ishlat(lambda: (k.egasi.holat()["status"] or {}).get("state") == "ishlayapti")
    k.egasi.do("yurish", on=False)
    yurgan, asl = [], Engine.step
    monkeypatch.setattr(Engine, "step", lambda self: yurgan.append(self.running) or asl(self))
    k.ishlat(lambda: yurgan)
    assert yurgan[0] is False


def test_haqiqiy_hisobga_otilganda_savdo_ozi_boshlanib_ketmaydi(k, monkeypatch):
    k.egasi.do("yurish", on=True)
    k.ishlat(lambda: (k.egasi.holat()["status"] or {}).get("state") == "ishlayapti")
    ini = k.papka / "sozlama.ini"
    matn = ini.read_text(encoding="utf-8")
    assert "haqiqiy_hisob = yo'q" in matn
    ini.write_text(matn.replace("haqiqiy_hisob = yo'q", "haqiqiy_hisob = ha"), encoding="utf-8")
    k.mt5.account.login, k.mt5.account.trade_mode = 7654321, 2
    yurgan, asl = [], Engine.step
    monkeypatch.setattr(Engine, "step", lambda self: yurgan.append(self.running) or asl(self))
    haqiqiymi = lambda: ((k.egasi.holat()["status"] or {}).get("account") or {}).get("demo") is False
    k.ishlat(lambda: haqiqiymi() and len(yurgan) > 5)
    assert set(yurgan) == {False} and k.egasi.holat()["status"]["state"] == "toxtatilgan"
    assert sorted(p.name for p in k.papka.glob("*.db")) == ["robot-1234567.db", "robot-7654321.db"]
    k.egasi.do("yurish", on=True)  # egasi ogohlantirishni o'qib, o'zi yoqadi
    k.ishlat(lambda: yurgan[-1] and k.egasi.holat()["status"]["state"] == "ishlayapti")
    yurgan.clear()
    k.ishlat(lambda: len(yurgan) > 2)  # shu hisobda robot qayta yonsa, davom etadi
    assert set(yurgan) == {True}


def test_hisobga_qaytilganda_panel_javob_bermasa_ham_savdo_boshlanmaydi(k, monkeypatch):
    """Haqiqiy hisobda yurgan robot demoga o'tib qaytdi, hosting esa shu payt ishlamayapti."""
    ini = k.papka / "sozlama.ini"
    ini.write_text(ini.read_text(encoding="utf-8").replace("haqiqiy_hisob = yo'q", "haqiqiy_hisob = ha"), encoding="utf-8")
    yurgan, asl, aloqa = [], Engine.step, Link.exchange
    monkeypatch.setattr(Engine, "step", lambda self: yurgan.append(self.running) or asl(self))
    demo, haqiqiy = (1234567, 0), (7654321, 2)

    def seans(hisob, panel=True):
        k.mt5.account.login, k.mt5.account.trade_mode = hisob
        monkeypatch.setattr(Link, "exchange", aloqa if panel else uzilgan)
        yurgan.clear()
        k.ishlat(lambda: len(yurgan) > 5)
        return set(yurgan)

    def uzilgan(self, data):
        raise LinkError("hosting javob bermayapti")

    seans(haqiqiy)
    k.egasi.do("yurish", on=True)
    assert True in seans(haqiqiy) and seans(haqiqiy, panel=False) == {True}  # o'sha hisobda hosting uzilsa ham davom etadi
    assert seans(demo) == {False}
    assert seans(haqiqiy, panel=False) == {False}
    assert seans(haqiqiy) == {False}
    k.egasi.do("yurish", on=True)
    assert True in seans(haqiqiy) and seans(haqiqiy) == {True}
    seans(demo, panel=False)  # panel demoga o'tilganini ko'rmay qoldi va hisobni «yurgan» deb turibdi
    assert True in seans(haqiqiy) and k.egasi.holat()["status"]["running"] is True  # robot va panel bir xil holatda


def test_panel_doim_toliq_holat_oladi(k):
    korilgan, asl = [], cli.PanelSync.exchange_once
    try:
        cli.PanelSync.exchange_once = lambda self: korilgan.append(self.status) or asl(self)
        k.ishlat(lambda: len(korilgan) > 2)
    finally:
        cli.PanelSync.exchange_once = asl
    assert korilgan[0]["state"] == "yoqilmoqda" and all("news" in s and "account" in s for s in korilgan)


def test_qayta_yoqilganda_taqvim_saytga_qayta_soralmaydi(k):
    soralgan = []
    k.ishlat(lambda: (k.egasi.holat()["status"] or {}).get("news", {}).get("ready"))

    def fetch():
        soralgan.append(1)
        return TAQVIM

    asl = Kompyuter.muhit.fget
    k.__class__ = type("Boshqa", (Kompyuter,), {"muhit": property(lambda self: asl(self) | {"fetch": fetch})})
    k.ishlat(lambda: k.egasi.holat()["status"]["news"]["ready"])
    assert soralgan == []


def test_mt5_ochiq_bolmasa_kutadi(k):
    k.mt5.opens = False
    urinish = []

    def ochish():
        urinish.append(1)
        k.mt5.opens = len(urinish) > 3

    assert k.ishlat(lambda: k.egasi.holat()["status"], har_qadamda=ochish) == 0
    assert k.matn.count("MT5 dasturiga ulanib bo'lmadi") == 1  # bir xil gap qaytarilmaydi


def test_keyingi_safar_mt5_ochilmasa_panel_sababini_korsatadi(k):
    k.ishlat(lambda: k.egasi.holat()["status"])
    k.mt5.logged_in = False
    assert k.ishlat(lambda: k.egasi.holat()["status"]["state"] == "xato") == 0
    assert "hisobga kirilmagan" in k.egasi.holat()["status"]["reasons"][0]


@pytest.mark.parametrize("eski_versiya", [False, True])
def test_mt5_ochilmasa_xabar_oxirgi_hisob_nomidan_boradi(k, eski_versiya):
    """Boshqa hisobning bazasidan yuborilsa, panel hisob almashdi deb o'ylab, savdoni to'xtatib qo'yadi."""
    k.ishlat(lambda: k.egasi.holat()["status"])
    k.mt5.account.login = 7654321
    k.ishlat(lambda: k.egasi.holat()["switched"])
    k.egasi.do("yurish", on=True)
    if eski_versiya:  # 1.0.0 oxirgi hisobni yozib qo'ymas edi
        (k.papka / "oxirgi-hisob.txt").unlink()
    else:
        os.utime(k.papka / "robot-1234567.db")  # masalan zaxira nusxa dasturi eski bazaga tegib o'tdi
    k.mt5.logged_in = False
    k.ishlat(lambda: k.egasi.holat()["status"]["state"] == "xato")
    k.mt5.logged_in = True
    k.ishlat(lambda: k.egasi.holat()["status"]["state"] == "ishlayapti")
    assert k.egasi.holat()["switched"] is False


def test_dam_olish_kuni_yoqilsa_server_vaqti_oxirgisidan_olinadi(k):
    k.mt5.offset = 3 * 3600
    k.ishlat(lambda: k.egasi.holat()["status"])
    m = k.mt5
    m.symbol_info_tick = lambda name, t=m.symbol_info_tick("XAUUSDm"): t  # bozor yopiq, yangi narx yo'q
    farq = []
    asl = cli.Runner

    class Kuzatuvchi(asl):
        def __init__(self, broker, *a, **kw):
            farq.append((broker.synced, broker.offset))
            super().__init__(broker, *a, **kw)

    cli.Runner = Kuzatuvchi
    try:
        k.ishlat(lambda: farq)
    finally:
        cli.Runner = asl
    assert farq == [(False, 3 * 3600)]


def test_robot_ikki_marta_ochilmaydi(k):
    with cli.single_instance(k.papka / "robot.lock"):
        assert k.buyruq("ishga") == cli.SETUP
    assert "allaqachon ishlab turibdi" in k.matn


def test_qulf_robot_yopilganda_ochiladi(tmp_path):
    with cli.single_instance(tmp_path / "robot.lock"):
        with pytest.raises(SetupError), cli.single_instance(tmp_path / "robot.lock"):
            pass
    with cli.single_instance(tmp_path / "robot.lock"):
        pass


def test_ichki_xato_faylga_yoziladi(k):
    asl, k.mt5.positions_get, sikl = k.mt5.positions_get, lambda **kw: 1 / 0, []
    k.ishlat(lambda: sikl.append(1) or len(sikl) > 3)
    k.mt5.positions_get = asl
    assert k.matn.count("ZeroDivisionError") == 1
    jurnal = (k.papka / "robot.log").read_text(encoding="utf-8")
    assert jurnal.count("Traceback") == 1 and Config.load(k.papka / "sozlama.ini").key not in jurnal


def test_konsol_qotib_qolsa_ham_savdo_kutmaydi():
    yozilgan, qulf = [], threading.Event()
    konsol = cli.Console(lambda s: (qulf.wait(5), yozilgan.append(s)))  # oynada matn belgilab qo'yilgan
    boshi = time.monotonic()
    konsol("a")
    konsol("b")
    assert time.monotonic() - boshi < 1 and yozilgan == []
    qulf.set()
    konsol.close()
    assert yozilgan == ["a", "b"]


# --- test va yukla -----------------------------------------------------------------------


def test_tarixni_yuklab_sinash(k):
    k.mt5.sim.advance(150)
    assert k.buyruq("yukla") == 0
    assert (k.papka / "tarix" / "xauusd.npz").exists() and "M5: 151 ta sham" in k.matn
    k.mt5.opens = False  # test uchun MT5 kerak emas
    assert k.buyruq("test", "1:H1", "28:M15") == 0
    assert re.search(r"28:M15 .*kam", k.matn, re.I) and "1:H1" in k.matn


def test_tarix_yoq_bolsa_avval_yuklaydi_va_notogri_kalitni_aytadi(k):
    k.mt5.sim.advance(150)
    assert k.buyruq("test", "1:H1") == 0 and (k.papka / "tarix" / "xauusd.npz").exists()
    assert k.buyruq("test", "1:M1") == cli.SETUP and "1:M1" in k.qatorlar[-1]
