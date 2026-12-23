"""PHP panel: haqiqiy PHP serverda."""
import json
import re
import shutil
import time

import pytest
from panel_server import KATALOG, PAROL, Brauzer, PanelServer, SoxtaRobot, savdo

from oltin_robot.config import Config

pytestmark = pytest.mark.skipif(shutil.which("php") is None, reason="PHP o'rnatilmagan")


@pytest.fixture
def server(tmp_path):
    s = PanelServer(tmp_path)
    yield s
    errors = s.php_errors()
    s.stop()
    assert errors == ""


@pytest.fixture
def egasi(server):
    b = Brauzer(server)
    b.install()
    return b


def kalit(b):
    return re.search(r"kalit = ([0-9a-f]{64})", b.get("api.php?q=sozlama_ini").text).group(1)


@pytest.fixture
def robot(server, egasi):
    r = SoxtaRobot(server, kalit(egasi))
    r.send(status={"state": "toxtatilgan"}, catalog=KATALOG)
    return r


# --- kirish ----------------------------------------------------------------------------


def test_birinchi_ochilishda_parol_qoyiladi(server):
    b = Brauzer(server)
    assert 'name="parol2"' in b.load().text and b.csrf is None
    assert b.get("api.php?q=holat").status == 401
    assert b.form(amal="ornatish", parol="qisqa", parol2="qisqa").status == 400
    assert b.form(amal="ornatish", parol=PAROL, parol2=PAROL + "x").status == 400
    r = b.install()
    assert r.status == 303 and b.csrf
    assert b.get("api.php?q=holat").status == 200
    begona = Brauzer(server)
    assert begona.install("boshqa-uzun-parol").status == 403  # parol qo'yilgach, qayta o'rnatib bo'lmaydi
    assert begona.csrf is None


def test_cookie_himoyalangan(server):
    b = Brauzer(server)
    b.request("POST", "index.php", f"amal=ornatish&parol={PAROL}&parol2={PAROL}",
              {"Content-Type": "application/x-www-form-urlencoded"})
    (c,) = b.set_cookie
    assert "httponly" in c.lower() and "samesite=strict" in c.lower()


def test_parol_urinishlari_cheklangan(server, egasi):
    b = Brauzer(server)
    for _ in range(5):
        assert b.login("notogri-parol-0").status == 401
    r = b.login()  # endi to'g'ri parol ham vaqtincha qabul qilinmaydi
    assert r.status == 429 and b.csrf is None
    assert egasi.get("api.php?q=holat").status == 200  # kirib turgan odamga ta'sir qilmaydi


def test_togri_parol_bilan_kirish_va_chiqish(server, egasi):
    b = Brauzer(server)
    assert b.login().status == 303 and b.csrf
    eski = dict(b.cookies)
    assert b.do("chiqish").status == 200
    b.cookies = eski
    assert b.get("api.php?q=holat").status == 401  # eski cookie serverda ham o'chgan


def test_csrf_belgisisiz_amal_bajarilmaydi(egasi):
    assert egasi.do("yurish", csrf=False, on=True).status == 403
    egasi.csrf = "0" * 64
    assert egasi.do("yurish", on=True).status == 403


def test_parol_almashsa_boshqa_qurilmalar_chiqib_ketadi(server, egasi):
    telefon = Brauzer(server)
    telefon.login()
    assert egasi.do("parol", eski="xato-parol-xato", yangi="yangi-uzun-parol").status == 403
    assert egasi.do("parol", eski=PAROL, yangi="kalta").status == 400
    assert egasi.do("parol", eski=PAROL, yangi="yangi-uzun-parol").status == 200
    assert telefon.get("api.php?q=holat").status == 401
    assert egasi.get("api.php?q=holat").status == 200
    assert Brauzer(server).login("yangi-uzun-parol").status == 303


def test_unutilgan_parol_fayl_orqali_tiklanadi(server, egasi, robot):
    (server.root / "data" / "parolni-tiklash.txt").write_text("")
    b = Brauzer(server)
    assert 'name="parol2"' in b.load().text
    assert b.install("tiklangan-uzun-parol").status == 303
    assert not (server.root / "data" / "parolni-tiklash.txt").exists()
    assert egasi.get("api.php?q=holat").status == 401
    assert robot.send(status={})["poll"]  # robot kaliti va ma'lumotlar joyida


# --- robot imzosi --------------------------------------------------------------------------


def test_imzo_va_takror_sorov(server, robot):
    e = robot.envelope({"status": {}})
    assert robot.post(e).status == 200
    r = robot.post(e)
    assert r.status == 409 and r.json["xato"] == "takror"
    buzilgan = robot.envelope({"status": {}})
    buzilgan["d"] = buzilgan["d"].replace("status", "statuz")
    assert robot.post(buzilgan).status == 403
    begona = SoxtaRobot(server, "f" * 64)
    assert begona.post(begona.envelope({"status": {}})).status == 403


def test_soat_farqi_tushuntiriladi(robot):
    r = robot.post(robot.envelope({"status": {}}, t=int(time.time()) - 3600))
    assert r.status == 400 and r.json["xato"] == "vaqt"
    assert abs(r.json["server_time"] - time.time()) < 5


@pytest.mark.parametrize("body", ["", "salom", "[]", '{"t":1}', '{"t":"x","n":[],"d":{},"s":null}', "null",
                                  '{"t":1,"n":"a","d":"b","s":"c"}'])
def test_yaroqsiz_sorov_serverni_yiqitmaydi(robot, body):
    r = robot.brauzer.request("POST", "robot.php", body, {"Content-Type": "application/json"})
    assert r.status in (400, 403) and "xato" in r.json


def test_robot_manzilini_brauzerda_ochsa(robot):
    assert robot.brauzer.get("robot.php").status == 405


def test_kalit_yangilansa_eskisi_ishlamaydi(egasi, robot):
    assert egasi.do("kalit", parol="xato-parol-xato").status == 403
    assert egasi.do("kalit", parol=PAROL).status == 200
    assert robot.post(robot.envelope({"status": {}})).status == 403
    robot.key = kalit(egasi)
    assert robot.send(status={})["poll"]


# --- ma'lumot oqimi ---------------------------------------------------------------------------


def test_holat_savdo_va_hodisalar_panelga_yetadi(egasi, robot):
    robot.send(status={"state": "ishlayapti", "account": {"balance": 10_000}},
               trades=[[1, savdo(1)], [2, savdo(2)]],
               events=[{"id": 1, "ts": 1_766_000_000, "level": "savdo", "text": "<b>x</b>"}])
    h = egasi.holat()
    assert h["status"]["account"]["balance"] == 10_000 and time.time() - h["seen"] < 5
    assert {t["id"] for t in h["trades"]} == {1, 2} and h["rev"] == 2
    assert h["events"][0]["text"] == "<b>x</b>" and h["event"] == 1
    robot.send(status={}, trades=[[3, savdo(1, "yopildi", result_usd=52.5, result_r=1.0, closed=1_766_003_600)]])
    h = egasi.holat(rev=h["rev"], event=h["event"])
    assert [(t["id"], t["state"]) for t in h["trades"]] == [(1, "yopildi")] and h["events"] == [] and h["rev"] == 3


def test_kursor_faqat_yangisini_soraydi(robot):
    r = robot.send(status={}, trades=[[7, savdo(3)]], events=[{"id": 5, "ts": 1, "level": "x", "text": "y"}])
    assert r["cursor"] == {"trades": 7, "events": 5}
    robot.journal = "b" * 16  # yangi kompyuter yoki yangi hisob: raqamlar boshidan boshlanadi
    assert robot.send(status={})["cursor"] == {"trades": 0, "events": 0}


def test_yangi_jurnal_eskisi_bilan_aralashmaydi(egasi, robot):
    robot.send(status={}, trades=[[1, savdo(1, note="eski")]])
    robot.journal = "b" * 16
    robot.send(status={}, trades=[[1, savdo(1, note="yangi")]])
    assert [t["note"] for t in egasi.holat()["trades"]] == ["yangi"]


def test_boshqa_hisob_ulansa_ishga_tushirish_qayta_soraladi(egasi, robot):
    """Demo uchun bosilgan «Ishga tushirish» haqiqiy pulli hisobga o'zi o'tib ketmasin."""
    yurish = lambda: robot.send(status={}, settings_version=None)["settings"]["running"]
    egasi.do("yurish", on=True)
    assert yurish() is True and yurish() is True  # shu hisobda robot qayta yonsa ham savdo davom etadi
    robot.journal = "b" * 16
    assert yurish() is False and egasi.holat()["settings"]["running"] is False
    egasi.do("yurish", on=True)
    assert yurish() is True and yurish() is True
    robot.journal = "a" * 16
    assert yurish() is False


def test_birinchi_ulangan_robot_boshqa_hisob_hisoblanmaydi(server, egasi):
    egasi.do("yurish", on=True)
    assert SoxtaRobot(server, kalit(egasi)).send(status={})["settings"]["running"] is True
    assert egasi.holat()["switched"] is False


def test_hisob_almashgani_ishga_tushirguncha_aytib_turiladi(egasi, robot):
    almashgan = lambda: egasi.holat()["switched"]
    egasi.do("yurish", on=True)
    assert almashgan() is False
    robot.journal = "b" * 16
    robot.send(status={})
    egasi.do("yurish", on=False)
    robot.send(status={})
    assert almashgan() is True
    egasi.do("yurish", on=True)
    robot.send(status={})
    assert almashgan() is False


def test_boshqa_hisobga_oldingisining_buyrugi_bormaydi(egasi, robot):
    robot.send(status={}, trades=[[1, savdo(id=1)]])
    assert egasi.do("yop", savdo=1).status == 200  # savdo raqami faqat o'sha hisobniki
    robot.journal = "b" * 16
    assert robot.send(status={})["commands"] == []
    c = egasi.holat()["commands"][0]
    assert c["state"] == "eskirdi" and "Boshqa hisob" in c["result"]


def test_hodisalar_cheksiz_yigilmaydi(server, robot):
    for k in range(0, 5200, 400):
        robot.send(status={}, events=[{"id": k + j + 1, "ts": 1, "level": "x", "text": "y"} for j in range(400)])
    n, oxirgi = server.db().execute("SELECT COUNT(*), MAX(id) FROM events").fetchone()
    assert n <= 5000 and oxirgi == 5200


# --- sozlama ------------------------------------------------------------------------------------


def test_sozlama_robotga_bir_marta_boradi(egasi, robot):
    assert robot.send(status={}, settings_version=None)["settings"]["running"] is False
    values = {"risk_pct": 0.75, "loss_streak": 4, "news_filter": False, "strategies": ["28:M15", "1:H4"]}
    assert egasi.do("sozlama", values=values).status == 200
    s = robot.send(status={}, settings_version=None)["settings"]
    assert s["values"] == values
    assert robot.send(status={}, settings_version=s["version"]).get("settings") is None
    assert egasi.holat()["settings"]["values"]["risk_pct"] == 0.75


@pytest.mark.parametrize("values", [
    {"risk_pct": "1"}, {"risk_pct": 5}, {"risk_pct": None}, {"loss_streak": 2.5}, {"loss_streak": 9}, {"news_filter": 1},
    {"nomalum": 1},
    {"strategies": ["99:H1"]}, {"strategies": "28:M15"}, {"strategies": [["28:M15"]]}, [], "x", {"risk_pct": True},
])
def test_yaroqsiz_sozlama_saqlanmaydi(egasi, robot, values):
    assert egasi.do("sozlama", values=values).status == 400
    assert egasi.holat()["settings"]["values"] == {}


def test_robot_ulanmaguncha_sozlama_yoq(egasi):
    assert egasi.do("sozlama", values={"risk_pct": 0.5}).status == 409


def test_yoqish_va_toxtatish(egasi, robot):
    v0 = robot.send(status={}, settings_version=None)["settings"]["version"]
    assert egasi.do("yurish", on=True).status == 200
    s = robot.send(status={}, settings_version=v0)["settings"]
    assert s["running"] is True
    assert egasi.do("yurish", on="ha").status == 400
    egasi.do("yurish", on=False)
    assert robot.send(status={}, settings_version=s["version"])["settings"]["running"] is False


# --- buyruqlar -------------------------------------------------------------------------------------


def test_buyruq_bajarilguncha_qayta_yuboriladi(egasi, robot):
    robot.send(status={}, trades=[[1, savdo(1)]])
    assert egasi.do("yop", savdo=1).status == 200
    (c,) = robot.send(status={})["commands"]
    assert c["name"] == "yop" and c["args"] == {"savdo": 1} and 0 <= c["age"] < 5
    assert robot.send(status={})["commands"][0]["id"] == c["id"]  # javob yo'qolgan bo'lishi mumkin
    r = robot.send(status={}, acks=[{"id": c["id"], "ok": True, "text": "Yopildi"}])
    assert r["commands"] == []
    (x,) = egasi.holat()["commands"]
    assert (x["state"], x["result"]) == ("bajarildi", "Yopildi")


def test_yopish_buyrugi_10_daqiqadan_keyin_bajarilmaydi(server, egasi, robot):
    robot.send(status={}, trades=[[1, savdo(1)]])
    egasi.do("yop", savdo=1)
    with server.db() as db:
        db.execute("UPDATE commands SET created = created - 601")
    assert robot.send(status={})["commands"] == []
    assert egasi.holat()["commands"][0]["state"] == "eskirdi"
    robot.send(status={}, acks=[{"id": 1, "ok": True, "text": "kech"}])
    assert egasi.holat()["commands"][0]["state"] == "eskirdi"  # kech kelgan javob tarixni o'zgartirmaydi


def test_hammasini_yopish_robotni_ham_toxtatadi(egasi, robot):
    egasi.do("yurish", on=True)
    assert egasi.do("hammasini_yop").status == 200
    r = robot.send(status={}, settings_version=None)
    assert r["settings"]["running"] is False and [c["name"] for c in r["commands"]] == ["hammasini_yop"]
    egasi.do("hammasini_yop")
    assert len(robot.send(status={})["commands"]) == 1  # ikki marta bossa ham bitta buyruq


def test_test_buyrugi(egasi, robot):
    assert egasi.do("test", kalitlar=["1:H1", "28:M15"]).status == 200
    assert egasi.do("test", kalitlar=["99:H1"]).status == 400
    assert egasi.do("test", kalitlar=[]).status == 400
    assert egasi.do("nomalum").status == 400
    (c,) = robot.send(status={})["commands"]
    assert c["args"] == {"kalitlar": ["1:H1", "28:M15"]}
    versiya = [egasi.holat()["reports"]]
    for key, verdict in (("1:H1", "otdi"), ("1:H1", "kam"), ("1:H4", "kam")):
        robot.send(status={}, reports=[{"key": key, "verdict": verdict, "all": {"trades": 20}}])
        versiya.append(egasi.holat()["reports"])
    assert versiya == sorted(set(versiya))  # bir soniya ichida kelgan bo'lsa ham brauzer yangisini oladi
    h = next(x for x in egasi.get("api.php?q=hisobot").json["reports"] if x["key"] == "1:H1")
    assert h["verdict"] == "kam" and h["at"] > 0


def test_sinov_shu_hisobda_otganmi_bilinadi(egasi, robot):
    """Spred va komissiya hisobga qarab har xil: demoda olingan natija haqiqiy hisobniki emas."""
    shu = lambda: {r["key"]: r["here"] for r in egasi.get("api.php?q=hisobot").json["reports"]}
    robot.send(status={}, reports=[{"key": "1:H1", "verdict": "otdi"}, {"key": "1:H4", "verdict": "otdi"}])
    assert shu() == {"1:H1": True, "1:H4": True}
    robot.journal = "b" * 16
    robot.send(status={})
    assert shu() == {"1:H1": False, "1:H4": False}
    robot.send(status={}, reports=[{"key": "1:H1", "verdict": "kam"}])
    assert shu() == {"1:H1": True, "1:H4": False}


def test_yopilgan_savdoga_yopish_buyrugi_yoq(egasi, robot):
    robot.send(status={}, trades=[[1, savdo(1, "yopildi")]])
    assert egasi.do("yop", savdo=1).status == 404
    assert egasi.do("yop", savdo=77).status == 404


def test_panel_ochiq_paytda_robot_tez_tez_soraydi(server, egasi, robot):
    egasi.holat()
    assert robot.send(status={})["poll"] <= 3
    with server.db() as db:
        db.execute("UPDATE kv SET v = ? WHERE k = 'viewed'", (json.dumps(int(time.time()) - 120),))
    assert robot.send(status={})["poll"] == 10  # panelni shoshib ochgan odam ko'p kutmasin


# --- fayllar -------------------------------------------------------------------------------------------


def test_sozlama_fayli_robotga_mos(server, egasi, tmp_path):
    assert Brauzer(server).get("api.php?q=sozlama_ini").status == 401
    r = egasi.get("api.php?q=sozlama_ini")
    assert "attachment" in r.headers["Content-Disposition"] and "no-store" in r.headers["Cache-Control"]
    f = tmp_path / "sozlama.ini"
    f.write_bytes(r.body)
    c = Config.load(f)
    assert c.url == f"{server.url}/robot.php" and len(c.key) == 64 and c.allow_real is False


def test_baza_yuklab_olinmaydi(server, egasi):
    baza = [f.name for f in (server.root / "data").iterdir() if f.suffix == ".sqlite"]
    assert len(baza) == 1 and re.fullmatch(r"[0-9a-f]{32}\.sqlite", baza[0])
    begona = Brauzer(server)
    assert baza[0][:32] not in begona.get("data/baza.php").text + begona.get("data/").text + begona.load().text
    assert "denied" in (server.root / "data" / ".htaccess").read_text()
    for f in (server.root / "lib").glob("*.php"):
        assert begona.get(f"lib/{f.name}").text == ""


def test_csv(egasi, robot):
    zarar = savdo(1, "yopildi", closed=1_766_003_600, result_usd=-12.5, result_r=-0.5, reason="SL")
    robot.send(status={}, trades=[[1, zarar], [2, savdo(2, "bekor")]])
    r = egasi.get("api.php?q=csv&tz=300")
    qatorlar = r.text.splitlines()
    assert qatorlar[0] == "sep=;" and len(qatorlar) == 3
    ustun = dict(zip(qatorlar[1].split(";"), qatorlar[2].split(";")))
    assert ustun["Natija, USD"] == "-12,5" and ustun["Yopildi"] == "2025-12-18 01:33" and ustun["Tomon"] == "BUY"
    robot.send(status={"account": {"currency": "UZS"}})
    assert "Risk, UZS;Natija, UZS;" in egasi.get("api.php?q=csv").text


def test_strategiyalar_boyicha_jonli_natija(egasi, robot):
    y = lambda i, r, **k: [i, savdo(i, "yopildi", result_r=r, result_usd=r * 50, closed=1_766_000_000 + i * 100, **k)]
    robot.send(status={}, trades=[y(1, 2), y(2, -1), y(3, 1, sid=28, tf="M15"), [4, savdo(4)]])
    j = {x["key"]: x for x in egasi.get("api.php?q=natija").json["strategies"]}
    assert j["1:H1"] == {"key": "1:H1", "trades": 2, "wins": 1, "r": 1.0, "usd": 50.0, "first": 1_766_000_100}
    assert j["28:M15"]["trades"] == 1
    assert [p[1] for p in egasi.get("api.php?q=natija").json["curve"]] == [100.0, 50.0, 100.0]


def test_xavfsizlik_sarlavhalari(egasi):
    r = egasi.get("index.php")
    csp = r.headers["Content-Security-Policy"]
    assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert egasi.get("api.php?q=holat").headers["Content-Type"].startswith("application/json")
    assert "X-Powered-By" not in r.headers


def test_data_papkasiga_yozib_bolmasa_tushuntiradi(tmp_path):
    s = PanelServer(tmp_path)
    shutil.rmtree(s.root / "data")
    (s.root / "data").write_text("papka emas")
    r = Brauzer(s).get("index.php")
    s.stop()
    assert r.status == 500 and "data" in r.text and "ruxsat" in r.text


def test_sinov_sorovi_hech_narsani_ozgartirmaydi(egasi, robot):
    """`tekshir` buyrug'i kalit va soatni tekshiradi, lekin paneldagi holat robotniki bo'lib qoladi."""
    robot.send(status={"state": "ishlayapti"}, trades=[[1, savdo(1)]])
    oldin = egasi.holat()
    boshqa = SoxtaRobot(egasi.server, robot.key, journal="yaroqsiz")
    javob = boshqa.send(ping=True)
    assert set(javob) == {"now"} and abs(javob["now"] - time.time()) < 5
    keyin = egasi.holat()
    assert (keyin["journal"], keyin["status"], keyin["seen"]) == (oldin["journal"], oldin["status"], oldin["seen"])
    e = boshqa.envelope({"ping": True})
    assert boshqa.post(e).status == 200 and boshqa.post(e).status == 409


def test_bir_vaqtda_kop_sorov(server, egasi, robot):
    """Bir necha qurilmada panel ochiq va robot ulanib turgan payt: baza band bo'lib xato chiqmasin."""
    from concurrent.futures import ThreadPoolExecutor

    def brauzer(k):
        b = Brauzer(server)
        b.cookies, b.csrf = dict(egasi.cookies), egasi.csrf
        return [b.get("api.php?q=holat").status for _ in range(8)] + [b.do("yurish", on=k % 2 == 0).status]

    def aloqa(k):
        r = SoxtaRobot(server, robot.key)
        return [r.post(r.envelope({"status": {}, "trades": [[k * 10 + j, savdo(j + 1)]]})).status for j in range(8)]

    with ThreadPoolExecutor(8) as p:
        ishlar = [p.submit(f, k) for k in range(4) for f in (brauzer, aloqa)]
        kodlar = [x for i in ishlar for x in i.result()]
    assert set(kodlar) == {200}


def test_csv_da_formula_ishlamaydi(egasi, robot):
    robot.send(status={}, trades=[[1, savdo(1, "yopildi", closed=1_766_003_600, reason='=HYPERLINK("http://x")')]])
    qator = egasi.get("api.php?q=csv&tz=0").text.splitlines()[2]
    assert "\"'=HYPERLINK(\"\"http://x\"\")\"" in qator


def test_soxta_host_sarlavhasi_sozlama_fayliga_tushmaydi(egasi):
    r = egasi.request("GET", "api.php?q=sozlama_ini", headers={"Host": "yomon.uz/yol\nkalit"[:12]})
    assert r.status == 400 or "yomon.uz/yol" not in r.text
