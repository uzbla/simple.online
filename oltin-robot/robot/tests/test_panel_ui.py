"""Panel haqiqiy brauzerda: odam nima bossa va ko'rsa, shular tekshiriladi."""
import base64
import io
import json
import select
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest
from muhit import Muhit
from panel_server import KATALOG, PAROL, Brauzer, PanelServer, SoxtaRobot, savdo

from oltin_robot import VERSION

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import yigish  # noqa: E402

KERAK = shutil.which("php") and shutil.which("node") and subprocess.run(
    ["node", "-e", "require('playwright')"], capture_output=True).returncode == 0
pytestmark = pytest.mark.skipif(not KERAK, reason="PHP, Node yoki Playwright o'rnatilmagan")

KOMPYUTER = {"viewport": {"width": 1280, "height": 900}, "timezoneId": "Asia/Tashkent", "acceptDownloads": True}
TELEFON = KOMPYUTER | {"viewport": {"width": 360, "height": 740}, "hasTouch": True, "isMobile": True}
BOLIMLAR = ("Holat", "Savdolar", "Strategiyalar", "Xabarlar", "Sozlama")


class Oyna:
    """Brauzer oynasi. Sahifada kutilmagan xato chiqsa, test shu joyda yiqiladi."""

    def __init__(self):
        self.node = subprocess.Popen(["node", str(Path(__file__).with_name("brauzer.js"))], text=True,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.kutilgan_xatolar = ()

    def yubor(self, **x):
        self.node.stdin.write(json.dumps(x) + "\n")
        self.node.stdin.flush()
        if not select.select([self.node.stdout], [], [], 30)[0]:
            self.node.kill()
            raise AssertionError("brauzer 30 soniyada javob bermadi")
        javob = json.loads(self.node.stdout.readline())
        qolgan = [p for p in javob["problems"] if not any(k in p for k in self.kutilgan_xatolar)]
        assert "error" not in javob, javob["error"]
        assert qolgan == []
        return javob.get("value")

    def yangi(self, **options):
        self.kutilgan_xatolar = ()
        self.yubor(options=options)

    def __call__(self, code, arg=None):
        return self.yubor(code=code, arg=arg)

    def och(self, url):
        self("await page.goto(arg)", url + "/")

    def kir(self, url, parol=PAROL):
        self.och(url)
        self("await page.fill('[name=parol]', arg); await page.click('button'); await page.waitForSelector('#app h1')", parol)

    def bos(self, nomi, ichida="body", rol="button"):
        self("await page.locator(arg[0]).getByRole(arg[1], {name: arg[2], exact: true}).first().click()", [ichida, rol, nomi])

    def bolim(self, nomi):
        self("""await page.getByRole('navigation').getByRole('link', {name: arg, exact: true}).click();
                await page.locator(`main[data-key=${arg.toLowerCase()}]`).waitFor()""", nomi)

    def yangila(self):
        """Navbatdagi so'rovni kutmasdan, panelni hozir yangilaydi."""
        self("await page.evaluate(() => refresh())")

    def _matn(self, joy):
        return self("return await page.locator(arg).first().innerText()", joy)

    def kor(self, matn, ichida="body"):
        """Matn sahifada ko'rinishini kutadi."""
        self("await page.locator(arg[0]).getByText(arg[1]).filter({visible: true}).first().waitFor()", [ichida, matn])

    def matn(self, ichida="body"):
        return self._matn(ichida).replace("\u00a0", " ").replace("\u2212", "-")


@pytest.fixture(scope="session")
def brauzer():
    o = Oyna()
    yield o
    o.node.stdin.close()
    o.node.wait(10)


@pytest.fixture
def o(brauzer):
    brauzer.yangi(**KOMPYUTER)
    return brauzer


@pytest.fixture
def server(tmp_path):
    s = PanelServer(tmp_path)
    yield s
    errors = s.php_errors()
    s.stop()
    assert errors == ""


@pytest.fixture
def m(tmp_path, o):
    """Robot ulangan, odam panelga kirgan."""
    x = Muhit(tmp_path)
    x.qadam(0)
    o.kir(x.server.url)
    yield x
    errors = x.server.php_errors()
    x.server.stop()
    assert errors == ""


@pytest.fixture
def soxta(server):
    """Panelga istalgan narsani yubora oladigan robot."""
    egasi = Brauzer(server)
    egasi.install()
    kalit = egasi.get("api.php?q=sozlama_ini").text.split("kalit = ")[1][:64]
    return SoxtaRobot(server, kalit)


ISHLAYAPTI = {"ts": int(time.time()), "state": "ishlayapti", "running": True}
DEMO = ISHLAYAPTI | {"account": {"balance": 10_000.0, "equity": 10_000.0, "currency": "USD", "demo": True}}


def sinov(key, verdict="otdi", **x):
    olchov = {"trades": 120, "winrate": 45.0, "avg_r": 0.25, "profit_factor": 1.5, "total_r": 30.0, "drawdown_pct": 8.0}
    return {"key": key, "verdict": verdict, "why": "" if verdict == "otdi" else f"{key} sababi", "from": 1_700_000_000,
            "split": 1_707_000_000, "to": 1_710_000_000, "all": olchov, "first": olchov, "last": olchov,
            "min_balance": 100, "risk_pct": 0.5, "result_pct": 8.0, "curve": [[1_700_000_000, 1], [1_710_000_000, 30]]} | x


def birga(*keys, verdict="otdi", **settings):
    """Yoqilganlarining birga sinovi va u qaysi sozlama bilan o'tkazilgani."""
    return sinov("JAMI", verdict, settings={"strategies": list(keys), "risk_pct": 0.5} | settings)


def boshqa_oynadan(server, amal, **x):
    egasi = Brauzer(server)
    egasi.login()
    assert egasi.do(amal, **x).status == 200


def buyruqlar(soxta):
    """Robotga yetib borgan, hali bajarilmagan buyruqlar."""
    return [(c["name"], c["args"]) for c in soxta.send(status=ISHLAYAPTI)["commands"]]


# --- birinchi ochilish -----------------------------------------------------------------


def test_parol_qoyiladi_va_robotni_ulash_yoriqnomasi_chiqadi(server, o):
    o.och(server.url)
    assert "Panelga parol qo'ying" in o.matn()
    o.kutilgan_xatolar = ("400",)
    o("""await page.fill('[name=parol]', arg); await page.fill('[name=parol2]', 'boshqa-uzun-parol');
         await page.click('button')""", PAROL)
    o.kor("Ikkala parol bir xil emas")
    o("await page.fill('[name=parol]', arg); await page.fill('[name=parol2]', arg); await page.click('button')", PAROL)
    o.kor("Robot hali ulanmagan")
    fayl = o("""const [d] = await Promise.all([page.waitForEvent('download'),
                    page.getByRole('link', {name: 'sozlama.ini faylini yuklab oling'}).click()]);
                return [d.suggestedFilename(), require('fs').readFileSync(await d.path(), 'utf8')]""")
    assert fayl[0] == "sozlama.ini" and "kalit = " in fayl[1] and "manzil = http" in fayl[1]
    assert "Ishga tushirish" not in o.matn()  # robot yo'q, tugma hech narsa qilmaydi


@pytest.fixture
def sayt(tmp_path):
    """Hostingga faqat install.php yuklangan."""
    (tmp_path / "yuklangan").mkdir()
    (tmp_path / "yuklangan" / "install.php").write_bytes(yigish.installer())
    s = PanelServer(tmp_path, tmp_path / "yuklangan")
    yield s
    errors = s.php_errors()
    s.stop()
    assert errors == ""


@pytest.mark.parametrize("oyna, bosish", [(KOMPYUTER, "click"), (TELEFON, "tap"), (KOMPYUTER, "dblclick")])
def test_install_php_dan_panelgacha(sayt, o, oyna, bosish):
    o.yangi(**oyna)
    o("await page.goto(arg)", f"{sayt.url}/install.php")
    assert "Oltin robot panelini o'rnatish" in o.matn("h1") and "Hosting mos" in o.matn()
    assert o("return await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)")
    assert o("return await page.evaluate(() => getComputedStyle(document.body).backgroundColor)") == "rgb(20, 39, 90)"
    o("""await page.fill('[name=parol]', arg[0]); await page.fill('[name=parol2]', arg[0]);
         await page.getByRole('button', {name: "O'rnatish"})[arg[1]]()""", [PAROL, bosish])
    o.kor("Robot hali ulanmagan")
    assert o("return page.url()") == f"{sayt.url}/oltin/"
    o("await page.reload(); await page.waitForSelector('#app h1')")  # kirgan holda qoladi
    assert not (sayt.root / "install.php").exists()


def test_install_php_eski_panelni_yangilaydi(sayt, o):
    fayl = sayt.root / "install.php"
    o("await page.goto(arg)", f"{sayt.url}/install.php")
    o("""await page.fill('[name=parol]', arg); await page.fill('[name=parol2]', arg); await page.click('button')""", PAROL)
    o.kor("Robot hali ulanmagan")
    eski = sayt.root / "oltin" / "index.php"
    eski.write_text(eski.read_text().replace(VERSION, "1.0.0"))
    fayl.write_bytes(yigish.installer())
    o("await page.goto(arg)", f"{sayt.url}/install.php")
    assert "Hostingda 1.0.0 versiya turibdi" in o.matn() and VERSION in o.matn()
    o.bos("Yangilash")
    o.kor("Robot hali ulanmagan")
    assert o("return await page.evaluate(() => document.body.dataset.version)") == VERSION and not fayl.exists()


def test_robot_dasturi_paneldan_yuklab_olinadi(server, o):
    Brauzer(server).install()
    o.kir(server.url)
    o.kor("Panel bilan birga yuklab olgan robot papkasini")
    (server.root / "oltin-robot.zip").write_bytes(yigish.panel_files()["oltin-robot.zip"])
    o("await page.reload()")
    for bolim in ("Holat", "Sozlama"):
        o.bolim(bolim)
        nomi, xom = o("""const [f] = await Promise.all([page.waitForEvent('download'),
                             page.getByRole('link', {name: 'Robot dasturini yuklab oling'}).click()]);
                         return [f.suggestedFilename(), require('fs').readFileSync(await f.path(), 'base64')]""")
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(xom))) as z:  # kaliti ichida: alohida fayl ko'chirish shart emas
            assert nomi == "oltin-robot.zip" and {"sozlama.ini", "1-ornatish.bat"} < set(z.namelist())
    o.bolim("Holat")
    assert "sozlama.ini" not in o.matn(".guide") and o("return await page.locator('.guide li').count()") == 3


@pytest.mark.parametrize("fayl, tanlov, xossa", [("assets/app.js", "script[src*=app]", "src"),
                                                 ("assets/ui.js", "script[src*=ui]", "src"),
                                                 ("assets/app.css", "link[rel=stylesheet]", "href"),
                                                 ("oltin-robot.zip", "body", "data-robot")])
def test_panel_yangilansa_brauzer_eski_faylni_ishlatmaydi(server, o, fayl, tanlov, xossa):
    """Hosting bu fayllarni brauzerda uzoq saqlatishi mumkin, shuning uchun mazmuni o'zgarsa, manzili ham o'zgaradi."""
    Brauzer(server).install()
    (server.root / "oltin-robot.zip").write_bytes(b"zip")
    o.kir(server.url)
    manzil = lambda: o("return await page.locator(arg[0]).first().getAttribute(arg[1])", [tanlov, xossa])
    eski = manzil()
    o("await page.reload(); await page.waitForSelector('#app h1')")
    assert manzil() == eski
    with (server.root / fayl).open("ab") as f:
        f.write(b"\n")
    o("await page.reload(); await page.waitForSelector('#app h1')")
    assert manzil() != eski


@pytest.mark.parametrize("versiya, eskirgan", [("1.9.0", True), ("1.10.0", False), ("1.11.0", False)])
def test_robot_panelga_nisbatan_eskirgan_bolsa_aytiladi(server, o, soxta, versiya, eskirgan):
    """Haqiqiy pulni himoya qiladigan tuzatishlar robotda: panel yangilanib, robot eski qolib ketmasin."""
    (server.root / "oltin-robot.zip").write_bytes(b"zip")
    soxta.send(status=DEMO | {"version": versiya}, catalog=KATALOG)
    o.kir(server.url)
    assert o("return await page.evaluate(() => document.body.dataset.version)") == VERSION
    o("await page.evaluate(() => { document.body.dataset.version = '1.10.0'; render(); })")
    assert ("Robotni yangilang" in o.matn("main")) == eskirgan
    if eskirgan:
        assert "Kompyuterda 1.9.0 versiya turibdi, yangisi 1.10.0" in o.matn("#yangilash")
        # kalitsiz ZIP: aks holda u kompyuterdagi sozlama.ini ni almashtirib, haqiqiy hisobga berilgan ruxsatni o'chirardi
        assert o("return await page.locator('#yangilash a').getAttribute('href')").startswith("oltin-robot.zip?v=")


def test_robot_ulanishi_bilan_yoriqnoma_oddiy_panelga_aylanadi(server, o, soxta):
    o.kir(server.url)
    o.kor("Robot hali ulanmagan")
    soxta.send(status={"ts": int(time.time()), "state": "toxtatilgan", "running": False}, catalog=KATALOG)
    o.yangila()
    o.kor("To'xtatilgan")
    o.kor("Ishga tushirish")


# --- boshqarish -------------------------------------------------------------------------


def test_ishga_tushirish_savdo_kuzatish_va_bittasini_yopish(m, o):
    assert "To'xtatilgan" in o.matn("h1")
    o.bos("Ishga tushirish")
    o.kor("Robotga yuborildi")
    m.qadam(1)
    o.yangila()
    assert o.matn("h1") == "Ishlayapti"
    m.qadam(2)
    m.qadam(12)
    o.yangila()
    ochiq = o.matn("#ochiq")
    assert "EMA 50/200 + pullback" in ochiq and "BUY" in ochiq and "+" in ochiq
    soni = len(m.mt5.sim.positions())
    o.bos("Yopish", "[data-key=t1]")
    o.kor("bozor narxida yopiladi", "dialog")
    assert m.egasi.holat()["commands"] == []  # tasdiqlanmaguncha hech narsa yuborilmaydi
    o.bos("Savdoni yopish", "dialog")
    o.kor("Yopilyapti", "#ochiq")
    m.qadam(13)
    o.yangila()
    o.kor("Savdo yopildi")
    assert len(m.mt5.sim.positions()) < soni
    o.bolim("Savdolar")
    jurnal = o.matn("#yopilgan")
    assert "Paneldan yopildi" in jurnal and "EMA 50/200 + pullback" in jurnal and "R" in jurnal


def test_hammasini_yopish_avval_soraydi(m, o):
    m.egasi.do("yurish", on=True)
    for i in range(4):
        m.qadam(i)
    o.yangila()
    o.bos("Hammasini yopish")
    o.kor("Qo'lda ochgan savdolaringizga tegilmaydi", "dialog")
    o.bos("Bekor qilish", "dialog")
    m.qadam(5)
    assert len(m.mt5.sim.positions()) >= 2 and m.egasi.holat()["commands"] == []
    o.bos("Hammasini yopish")
    o.bos("Hammasini yopish", "dialog")
    o.kor("Robotga yuborildi")
    assert "Yopilyapti" in o.matn("[data-key=t1]") and "Yopilyapti" in o.matn("[data-key=t2]")
    m.qadam(6)
    o.yangila()
    assert m.mt5.sim.positions() == [] and o.matn("h1") == "To'xtatilgan"
    o.kor("Hamma savdo yopildi")
    o.kor("Ochiq savdo yo'q", "#ochiq")


def test_toxtatish_ochiq_savdolarga_tegmaydi(m, o):
    m.egasi.do("yurish", on=True)
    for i in range(4):
        m.qadam(i)
    o.yangila()
    o.bos("To'xtatish")
    m.qadam(5)
    o.yangila()
    assert o.matn("h1") == "To'xtatilgan" and len(m.mt5.sim.positions()) >= 2
    o.kor("Ochiq savdolar kuzatib boriladi")


def test_yopilayotgan_savdo_va_kutayotgan_order(server, o, soxta):
    soxta.send(status=ISHLAYAPTI, catalog=KATALOG)
    soxta.send(status=ISHLAYAPTI, trades=[[1, savdo(1, closing=True)], [2, savdo(2, "kutmoqda", opened=None)]])
    o.kir(server.url)
    assert "Yopilyapti" in o.matn("[data-key=t1]")
    assert "Order kutyapti: narx 4 300.50 ga yetsa ochiladi" in o.matn("[data-key=t2]")
    assert o("return await page.locator('#ochiq button').allInnerTexts()") == ["Bekor qilish"]
    o.bos("Bekor qilish", "#ochiq")
    o.bos("Orderni bekor qilish", "dialog")
    o.kor("Robotga yuborildi")
    assert buyruqlar(soxta) == [("yop", {"savdo": 2})]


def test_buyruq_natijasi_bir_marta_aytiladi(server, o, soxta):
    soxta.send(status=ISHLAYAPTI, catalog=KATALOG, trades=[[1, savdo(1)], [2, savdo(2)]])
    boshqa_oynadan(server, "yop", savdo=1)
    (c,) = soxta.send(status=ISHLAYAPTI)["commands"]
    soxta.send(status=ISHLAYAPTI, acks=[{"id": c["id"], "ok": True, "text": "Birinchisi yopildi"}])
    boshqa_oynadan(server, "yop", savdo=2)
    (c,) = soxta.send(status=ISHLAYAPTI)["commands"]
    o.kir(server.url)
    assert o("return await page.locator('.toast').count()") == 0  # panel ochilguncha bajarilgani xabar qilinmaydi
    soxta.send(status=ISHLAYAPTI, acks=[{"id": c["id"], "ok": False, "text": "Ikkinchisi yopilmadi"}])
    o.yangila()
    o.yangila()
    assert o("return await page.locator('.toast').allInnerTexts()") == ["Ikkinchisi yopilmadi"]
    assert o("return await page.locator('.toast.bad').count()") == 1


# --- sozlama ----------------------------------------------------------------------------


def test_sozlama_saqlanadi_va_yozilayotgan_qiymat_ochib_ketmaydi(m, o):
    o.bolim("Sozlama")
    o("await page.getByLabel('Bir savdodagi risk').fill('0,75')")
    m.qadam(1)
    o.yangila()  # shu paytda robotdan yangi holat keldi
    assert o("return await page.getByLabel('Bir savdodagi risk').inputValue()") == "0,75"
    assert o("return await page.evaluate(() => document.activeElement.id)") == "risk_pct"
    o.kor("1 ta o'zgarish saqlanmagan")
    o.bos("Saqlash")
    o.kor("Saqlandi")
    m.qadam(2)
    assert m.robot.engine.settings.risk_pct == 0.75 and m.robot.engine.settings.day_loss_pct == 3.0
    o.yangila()
    assert "saqlanmagan" not in o.matn()


def test_notogri_sozlama_yuborilmaydi(m, o):
    o.bolim("Sozlama")
    # yozish yo'lida "0.50" ham bo'ladi, u saqlangan 0.5 ga teng: shunda ham maydon odamning qo'lidan olinmaydi
    o("const m = page.getByLabel('Bir savdodagi risk'); await m.fill(''); await m.pressSequentially('0.505')")
    assert o("return await page.getByLabel('Bir savdodagi risk').inputValue()") == "0.505"
    for qiymat in ("5", "", "0"):
        o("await page.getByLabel('Bir savdodagi risk').fill(arg)", qiymat)
        o.kor("0.1 dan 2 gacha son yozing")
        o.kor("Bir savdodagi risk: 0.1 dan 2 gacha", ".save")  # maydon ekrandan tashqarida bo'lishi mumkin
        assert o("return await page.getByRole('button', {name: 'Saqlash', exact: true}).isDisabled()")
    o.bos("Bekor qilish")
    assert o("return await page.getByLabel('Bir savdodagi risk').inputValue()") == "0.5"
    assert "saqlanmagan" not in o.matn()


def test_robot_tuzatgan_sozlama_haqida_aytiladi(server, o, soxta):
    izoh = ["Bir savdodagi risk: 9 chegaradan tashqarida, 2 qo'yildi"]
    holat = {"ts": 1, "state": "toxtatilgan", "settings": {"version": None, "values": {}, "notes": izoh}}
    soxta.send(status=holat, catalog=KATALOG)
    o.kir(server.url)
    o.bolim("Sozlama")
    o.kor("9 chegaradan tashqarida, 2 qo'yildi")


def test_parolni_almashtirish(m, o):
    o.bolim("Sozlama")
    o("""await page.getByLabel('Hozirgi parol').fill('xato-parol-123');
         await page.getByLabel('Yangi parol').fill('yangi-uzun-parol')""")
    o.yangila()  # yozilgan parollar o'chib ketmaydi
    o.kutilgan_xatolar = ("403",)
    o.bos("Parolni almashtirish")
    o.kor("Parol noto'g'ri")
    o.kutilgan_xatolar = ()
    o("await page.getByLabel('Hozirgi parol').fill(arg)", PAROL)
    o.bos("Parolni almashtirish")
    o.kor("Parol almashtirildi")
    assert m.egasi.login("yangi-uzun-parol").status == 303
    o.bos("Ishga tushirish")
    o.kor("Robotga yuborildi")  # ochiq turgan sahifa ishlayveradi


def test_robot_kalitini_almashtirish(m, o):
    o.bolim("Sozlama")
    o.bos("Yangi kalit yaratish")
    o.kor("eski sozlama.ini ishlamay qoladi", "dialog")
    o.kutilgan_xatolar = ("403",)
    o("await page.getByLabel('Panel paroli').fill('xato-parol-123')")
    o.bos("Yangi kalit yaratish", "dialog")
    o.kor("Parol noto'g'ri", "dialog")
    o.kutilgan_xatolar = ()
    o("await page.getByLabel('Panel paroli').fill(arg)", PAROL)
    o.bos("Yangi kalit yaratish", "dialog")
    o.kor("Yangi kalit yaratildi")
    assert m.kalit not in m.egasi.get("api.php?q=sozlama_ini").text


# --- strategiyalar -----------------------------------------------------------------------


def test_strategiyani_topish_yoqish_va_filtr(m, o):
    o.bolim("Strategiyalar")
    assert o("return await page.locator('#strategiyalar li').count()") == 69
    o("await page.getByRole('searchbox').fill('osiyo')")
    topildi = o("return await page.locator('#strategiyalar li').count()")
    assert 0 < topildi < 20
    o("await page.getByRole('searchbox').fill('28')")
    assert "28" in o.matn("#strategiyalar")
    o("await page.getByRole('searchbox').fill('')")
    o.bos("Yoqilgan", rol="radio")
    assert o("return await page.locator('#strategiyalar li').count()") == 5
    o("await page.locator('#s28').getByRole('checkbox', {name: 'M15'}).uncheck()")
    o.kor("1 ta o'zgarish saqlanmagan")
    o.bos("Saqlash")
    o.kor("Saqlandi")
    m.qadam(1)
    o.yangila()
    assert o("return await page.locator('#strategiyalar li').count()") == 4
    assert "28:M15" not in m.robot.engine.settings.strategies and len(m.robot.engine.settings.strategies) == 4


def test_strategiyani_sinash_va_natijasi(m, o):
    o.bolim("Strategiyalar")
    o("await page.locator('#s1').getByRole('button', {name: 'EMA 50/200 + pullback'}).click()")
    o.kor("EMA50 EMA200 dan yuqorida", "#s1")
    o.kor("Hali sinalmagan", "#s1")
    o.bos("Tarixda sinash", "#s1")
    o.kor("Robotga yuborildi")
    m.qadam(1)
    o.yangila()
    assert "sham" in o.matn("#test") or "Hisoblanyapti" in o.matn("#test")
    for _ in range(200):
        m.robot.cycle()
        if m.tester.progress and m.tester.progress["state"] == "tugadi":
            break
        time.sleep(0.05)
    m.qadam(1)
    o.yangila()
    o.kor("Savdo kam", "#s1")
    assert "2 tasi tugadi" in o.matn("#test")


def test_sinov_hisoboti_ikki_davrni_ajratib_korsatadi(server, o, soxta):
    kun = 1_700_000_000
    yaxshi = {"trades": 80, "winrate": 45.0, "avg_r": 0.31, "profit_factor": 1.62, "total_r": 24.8, "drawdown_pct": 8.0}
    yomon = {"trades": 40, "winrate": 30.0, "avg_r": -0.12, "profit_factor": 0.84, "total_r": -4.8, "drawdown_pct": 9.0}
    hisobot = {"verdict": "otmadi", "why": "tekshiruv davrida o'rtacha natija -0.12R, foyda yo'q", "at": kun + 10**7,
               "from": kun, "split": kun + 7 * 10**6, "to": kun + 10**7, "all": yaxshi, "first": yaxshi, "last": yomon,
               "min_balance": 25_000, "result_pct": 8.0, "curve": [[kun + k * 10**6, k] for k in range(1, 11)]}
    holat = {"ts": int(time.time()), "state": "toxtatilgan", "running": False,
             "account": {"balance": 10_000, "equity": 10_000, "currency": "EUR", "demo": True}}
    soxta.send(status=holat, catalog=KATALOG)
    soxta.send(status=holat, reports=[hisobot | {"key": "1:H1"}, hisobot | {"key": "JAMI", "verdict": "otdi", "why": ""}])
    o.kir(server.url)
    o.bolim("Strategiyalar")
    o.kor("O'tdi", "#test")
    assert "✕" in o.matn("#s1") and "✕" not in o.matn("#s28")
    o("await page.locator('#s1 button').first().click()")
    matn = o.matn("#s1")
    assert "O'tmadi: tekshiruv davrida o'rtacha natija -0.12R" in matn
    assert "Savdolar\t80\t40" in matn and "Foyda / zarar\t1.62\t0.84" in matn and "O'rtacha natija\t+0.31R\t-0.12R" in matn
    assert "Kamida 25 000 EUR balans kerak" in matn
    o("await page.locator('#s1 .plot').focus(); await page.keyboard.press('ArrowLeft')")
    assert "Tekshiruv" in o.matn(".tip")  # oxirgi nuqta ikkinchi davrda
    o.bos("Sinovdan o'tgan", rol="radio")
    assert o("return await page.locator('#strategiyalar li').count()") == 0


def test_faqat_sinovdan_otganlarini_yoqish(server, o, soxta):
    soxta.send(status=DEMO, catalog=KATALOG)
    soxta.send(status=DEMO, reports=[sinov("1:H1"), sinov("1:H4", "otmadi"), sinov("28:M15")])
    boshqa_oynadan(server, "sozlama", values={"strategies": ["1:H4", "28:M15"]})
    o.kir(server.url)
    o.bolim("Strategiyalar")
    assert "Sinalgan 3 tadan 2 tasi o'tdi, 1 tasi o'tmadi" in o.matn("#test")
    o("await page.locator('#s28').getByRole('checkbox', {name: 'M15'}).uncheck()")  # saqlanmagan o'zgarish xalaqit bermaydi
    o.bos("Faqat o'tganlarini yoqish", "#test")
    o.kor("O'tgan 2 ta strategiya yoqiladi, qolganlari o'chiriladi", "dialog")
    assert "settings" not in soxta.send(status=DEMO, settings_version=soxta.send(status=DEMO)["settings"]["version"])
    o.bos("Yoqish", "dialog")
    o.kor("Robotga yuborildi", ".toast")
    r = soxta.send(status=DEMO)
    assert r["settings"]["values"]["strategies"] == ["1:H1", "28:M15"]
    assert [(c["name"], c["args"]) for c in r["commands"]] == [("test", {"kalitlar": ["JAMI"]})]
    assert "saqlanmagan" not in o.matn()
    assert o("return await page.getByRole('button', {name: \"Faqat o'tganlarini yoqish\"}).count()") == 0


def test_birortasi_otmasa_yoqish_taklif_qilinmaydi(server, o, soxta):
    soxta.send(status=DEMO, catalog=KATALOG)
    soxta.send(status=DEMO, reports=[sinov("1:H1", "otmadi"), sinov("1:H4", "otmadi"), sinov("28:M15", "kam")])
    boshqa_oynadan(server, "sozlama", values={"strategies": ["1:H1"]})
    o.kir(server.url)
    o.bolim("Strategiyalar")
    assert "Sinalgan 3 tadan o'tgani yo'q: 2 tasi o'tmadi, 1 tasida savdo kam" in o.matn("#test")
    assert o("return await page.getByRole('button', {name: \"Faqat o'tganlarini yoqish\"}).count()") == 0


@pytest.mark.parametrize("otgan, izoh", [(4, "Tasodifiy narxlarda ham 4 tagachasi o'tishi mumkin"),
                                         (5, "Bir qismi tasodifan o'tgan bo'lishi mumkin")])
def test_kop_variantdan_bir_nechtasi_tasodifan_otishi_aytiladi(server, o, soxta, otgan, izoh):
    """Omad bilan o'tgan strategiyani odam foyda dalili deb o'ylamasin."""
    katalog = KATALOG | {"strategies": [KATALOG["strategies"][0] | {"sid": k, "tfs": ["H1"]} for k in range(1, 31)],
                         "keys": [f"{k}:H1" for k in range(1, 31)]}
    yoqilgan = katalog["keys"][:otgan]
    soxta.send(status=DEMO, catalog=katalog)
    soxta.send(status=DEMO, reports=[*(sinov(k, "otdi" if k in yoqilgan else "otmadi") for k in katalog["keys"]),
                                     birga(*yoqilgan)])
    boshqa_oynadan(server, "sozlama", values={"strategies": yoqilgan})
    o.kir(server.url)
    assert yol(o)[0][0] == "✓" and ("tasodif" in o.matn("#otish").lower()) == (otgan == 4)
    o.bolim("Strategiyalar")
    assert izoh in o.matn("#test")


def test_boshqa_hisobda_otgan_sinov_bu_hisobga_otmaydi(server, o, soxta):
    soxta.send(status=DEMO, catalog=KATALOG)
    soxta.send(status=DEMO, reports=[sinov("1:H1"), sinov("28:M15")])
    o.kir(server.url)
    o.bolim("Strategiyalar")
    o.kor("Faqat o'tganlarini yoqish", "#test")
    soxta.journal = "b" * 16
    soxta.send(status=DEMO)
    o.yangila()
    assert "Natijalar boshqa hisobda olingan" in o.matn("#test") and "Faqat o'tganlarini yoqish" not in o.matn("#test")


@pytest.mark.parametrize("ozgargani", [{"strategies": ["1:H1"]}, {"risk_pct": 2.0}, {"news_filter": False}])
def test_sozlama_ozgarsa_birga_sinov_eskiradi(server, o, soxta, ozgargani):
    """Risk 4 barobar oshsa, pasayish ham shuncha oshadi: eski sinov endi hech narsani isbotlamaydi."""
    soxta.send(status=DEMO, catalog=KATALOG)
    soxta.send(status=DEMO, reports=[sinov("1:H1"), sinov("28:M15"), birga("28:M15", "1:H1")])
    boshqa_oynadan(server, "sozlama", values={"strategies": ["1:H1", "28:M15"]})
    o.kir(server.url)
    assert yol(o)[0][0] == "✓"
    o.bolim("Strategiyalar")
    assert "O'tdi" in o.matn("#test") and "eskirgan" not in o.matn("#test")
    boshqa_oynadan(server, "sozlama", values=ozgargani)
    o.yangila()
    eskirdi = "news_filter" not in ozgargani  # tarixdagi sinovda yangilik filtri yo'q
    assert ("Bu natija eskirgan" in o.matn("#test")) == eskirdi
    o.bolim("Holat")
    assert yol(o)[0][0] == ("1" if eskirdi else "✓") and ("Yoqilganlarini sinash" in o.matn("#otish")) == eskirdi


def test_yoqilganlarini_birga_sinash_va_toxtatish(server, o, soxta):
    soxta.send(status=ISHLAYAPTI, catalog=KATALOG)
    boshqa_oynadan(server, "sozlama", values={"strategies": ["1:H4", "28:M15"]})
    o.kir(server.url)
    o.bolim("Strategiyalar")
    o.bos("Yoqilganlarini sinash")
    o.kor("Robotga yuborildi")
    assert buyruqlar(soxta) == [("test", {"kalitlar": ["1:H4", "28:M15", "JAMI"]})]
    soxta.send(status=ISHLAYAPTI | {"test": {"state": "hisoblanmoqda", "done": 1, "total": 3, "bars": 9, "text": ""}})
    o.yangila()
    assert "Hisoblanyapti: 1 / 3" in o.matn("#test") and "Yoqilganlarini sinash" not in o.matn("#test")
    o.bos("Testni to'xtatish")
    o.kor("Robotga yuborildi")
    assert ("test_toxtat", {}) in buyruqlar(soxta)


# --- xabarlar va grafik --------------------------------------------------------------------


def test_xabarlar_va_ularni_saralash(m, o):
    o.bolim("Xabarlar")
    o.kor("Robot ishga tushdi")
    o.bos("Muammolar", rol="radio")
    assert "Robot ishga tushdi" not in o.matn("#xabarlar")
    o.kor("Muammo bo'lmagan", "#xabarlar")


def test_natija_grafigi_va_uning_yozuvi(server, o, soxta):
    kun = int(time.time()) // 86400 * 86400
    qator = [[k, savdo(k, "yopildi", opened=kun + k * 3600, closed=kun + k * 3600 + 1800, result_usd=u, result_r=u / 50,
                       reason="TP" if u > 0 else "SL")] for k, u in enumerate([100, -50, 75], 1)]
    soxta.send(status={"ts": kun, "state": "ishlayapti", "running": True}, catalog=KATALOG)
    soxta.send(status={"ts": kun, "state": "ishlayapti", "running": True}, trades=qator)
    o.kir(server.url)
    o.bolim("Savdolar")
    o.kor("+125.00 $")
    assert o("return await page.locator('#yopilgan tbody tr').count()") == 3
    assert o("return await page.locator('.chart .line').getAttribute('d')").count("L") == 3  # noldan boshlanadi
    o.yangila()
    o("""const box = await page.locator('.chart .plot').boundingBox();
         await page.mouse.move(box.x + box.width - 3, box.y + box.height / 2)""")
    assert "+125.00 $" in o.matn(".tip")
    o.yangila()
    assert o("return await page.locator('.chart .cross').isVisible()")  # yangilanish grafikni qayta chizmaydi
    o("await page.locator('.chart .plot').focus(); await page.keyboard.press('ArrowLeft')")
    assert "+50.00 $" in o.matn(".tip")


def test_uzun_jurnal_bolib_korsatiladi(server, o, soxta):
    qator = [[k, savdo(k, "yopildi", closed=1_766_000_000 + k)] for k in range(1, 61)]
    soxta.send(status=ISHLAYAPTI, catalog=KATALOG)
    soxta.send(status=ISHLAYAPTI, trades=qator)
    o.kir(server.url)
    o.bolim("Savdolar")
    assert o("return await page.locator('#yopilgan tbody tr').count()") == 50
    o.bos("Yana ko'rsatish")
    assert o("return await page.locator('#yopilgan tbody tr').count()") == 60
    assert o("return await page.getByRole('button', {name: \"Yana ko'rsatish\"}).count()") == 0
    fayl = o("""const [d] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', {name: /CSV/}).click()]);
                return require('fs').readFileSync(await d.path(), 'utf8')""")
    assert "2025-12-18 00:34" in fayl  # vaqtlar odamning o'z soatida


def test_zarar_limitlari_va_kamaytirilgan_risk(server, o, soxta):
    risk = {"day": {"loss_pct": 3.1, "limit_pct": 3.0, "result": -310.0},
            "week": {"loss_pct": 4.0, "limit_pct": 6.0, "result": -400.0},
            "month": {"loss_pct": 0.0, "limit_pct": 10.0, "result": 25.0},
            "streak": 2, "streak_limit": 3, "drawdown_pct": 12.0, "risk_pct": 0.25}
    sozlama = {"version": None, "values": {"risk_pct": 0.5}, "notes": []}
    soxta.send(status=ISHLAYAPTI | {"risk": risk, "settings": sozlama}, catalog=KATALOG)
    o.kir(server.url)
    matn = o.matn("#limitlar")
    assert "3.1% / 3%" in matn and "Ketma-ket zarar: 2 / 3" in matn
    assert "0.25% (balans 10% dan ko'p pasaygani uchun kamaytirilgan)" in matn
    ranglar = o("return await page.locator('.meter').evaluateAll(x => x.map(e => e.className.trim()))")
    assert ranglar == ["meter bad", "meter warn", "meter"]
    assert "-310.00 $" in o.matn(".figures") and "+25.00 $" in o.matn(".figures")


@pytest.mark.parametrize("filtr", [True, False])
def test_kun_chizigida_yangilik_va_savdo(server, o, soxta, filtr):
    now = int(time.time())
    katalog = KATALOG | {"defaults": {"news_before": 30, "news_after": 30}}
    kun = {"from": now - 6 * 3600, "to": now + 6 * 3600, "sessions": [], "quiet": []}
    yangilik = {"ready": True, "events": [{"ts": now + 3 * 3600, "title": "CPI y/y"}]}
    holat = ISHLAYAPTI | {"ts": now, "day": kun, "news": yangilik}
    soxta.send(status=holat, catalog=katalog)
    yopilgan = savdo(1, "yopildi", opened=now - 3 * 3600, closed=now - 2 * 3600, result_usd=80.0)
    soxta.send(status=holat, trades=[[1, yopilgan]])
    boshqa_oynadan(server, "sozlama", values={"news_filter": filtr})
    o.kir(server.url)
    assert "Keyingi muhim yangilik" in o.matn("#kun") and ": CPI y/y" in o.matn("#kun")
    izoh = """const box = await page.locator('#kun .plot').boundingBox();
              await page.mouse.move(box.x + box.width * arg, box.y + 5)"""
    o(izoh, 0.75)
    assert ("Savdo ochilmaydi: CPI y/y" in o.matn(".tip")) == filtr
    o(izoh, 0.29)
    assert "1. EMA, BUY +80.00 $" in o.matn(".tip")


def test_kun_chizigi_sessiya_yangilik_va_taqiqni_aytadi(m, o):
    o.kor("Osiyo", "#kun")
    o.kor("Nyu-York", "#kun")
    o("""const box = await page.locator('#kun .plot').boundingBox();
         await page.mouse.move(box.x + 2, box.y + box.height / 2)""")
    assert "spred keng" in o.matn(".tip")


def test_son_va_muddat_yozilishi(server, o):
    o.och(server.url)
    sonlar = o("return await page.evaluate(() => [num(-0.001), num(1234567.891), num(-5, 1), num(5, 0, true), num(null)])")
    assert sonlar == ["0.00", "1\u00a0234\u00a0567.89", "\u22125.0", "+5", "–"]
    muddat = o("return await page.evaluate(() => [59, 125, 7800, 5 * 86400].map(span))")
    assert muddat == ["59 soniya", "2 daqiqa", "2 soat 10 daqiqa", "5 kun"]


# --- yomon holatlar ----------------------------------------------------------------------------


def test_robot_jim_bolib_qolsa(m, o):
    with m.server.db() as db:
        db.execute("UPDATE kv SET v = ? WHERE k = 'seen'", (json.dumps(int(time.time()) - 185),))
    o.yangila()
    assert o.matn("h1") == "Robot javob bermayapti"
    o.kor("3 daqiqa oldin")
    o.kor("SL va TP si brokerda turibdi")
    o.bos("Hammasini yopish")
    o.kor("savdoni MT5 ning o'zida yoping", "dialog")


def test_panel_bilan_aloqa_uzilsa_oxirgi_malumot_qoladi(m, o):
    o.kutilgan_xatolar = ("ERR_FAILED",)
    o("await page.route(/api\\.php/, r => r.abort())")
    o.yangila()
    o.kor("Panel serveriga ulanib bo'lmadi")
    assert "To'xtatilgan" in o.matn("h1")
    o("await page.unroute(/api\\.php/)")
    o.kutilgan_xatolar = ()
    o.yangila()
    assert "Panel serveriga ulanib bo'lmadi" not in o.matn()


def test_sessiya_tugasa_kirish_sahifasiga_qaytadi(m, o):
    with m.server.db() as db:
        db.execute("DELETE FROM sessions")
    o.kutilgan_xatolar = ("401",)
    o("await page.evaluate(() => { refresh(); }); await page.waitForSelector('[name=parol]')")
    assert "Panelga kirish" in o.matn()


def test_yashirin_varaq_serverni_bezovta_qilmaydi(server, o, soxta):
    soxta.send(status=ISHLAYAPTI, catalog=KATALOG)
    o("await page.clock.install()")
    o.kir(server.url)
    o("""globalThis.sorovlar = 0;
         page.on('request', r => { if (r.url().includes('q=holat')) globalThis.sorovlar++; })""")
    korinish = """await page.evaluate(yashirin => {
                      Object.defineProperty(document, 'hidden', {get: () => yashirin, configurable: true});
                      document.dispatchEvent(new Event('visibilitychange'));
                  }, arg);"""
    o(korinish + "await page.evaluate(() => refresh()); globalThis.sorovlar = 0; await page.clock.runFor(30_000)", True)
    assert o("return globalThis.sorovlar") == 0
    o("const s = page.waitForRequest(/q=holat/);" + korinish + "await s", False)  # qaytib kelganda darrov yangilanadi


def test_limit_va_muammo_sababi_katta_yoziladi(server, o, soxta):
    soxta.send(status={"ts": 1, "state": "limit", "running": True,
                       "reasons": ["Kunlik zarar limiti (3%) to'ldi, savdo ertaga davom etadi"]}, catalog=KATALOG)
    o.kir(server.url)
    assert o.matn("h1") == "Limit to'ldi"
    o.kor("savdo ertaga davom etadi")
    soxta.send(status={"ts": 1, "state": "xato", "running": True, "reasons": ["MT5 da AutoTrading o'chiq"]})
    o.yangila()
    assert o.matn("h1") == "Savdo qila olmayapti"
    o.kor("AutoTrading o'chiq")


# --- haqiqiy hisob -------------------------------------------------------------------------------


def yol(o):
    """Haqiqiy hisobga o'tish yo'li: har qadamning belgisi va matni."""
    return [x.replace("\u00a0", " ").replace("\u2212", "-").split("\n") for x in
            o("return await page.locator('#otish li').evaluateAll(x => x.map(e => e.innerText))")]


def test_haqiqiy_hisobga_otish_yoli_sinovdan_boshlanadi(server, o, soxta):
    soxta.send(status=DEMO, catalog=KATALOG)
    boshqa_oynadan(server, "sozlama", values={"strategies": ["1:H1", "1:H4"]})
    o.kir(server.url)
    assert [q[0] for q in yol(o)] == ["1", "2", "3"]
    o.bos("Hammasini sinash", "#otish")
    o.kor("Robotga yuborildi", ".toast")
    (c,) = buyruqlar(soxta)
    assert c == ("test", {"kalitlar": ["1:H1", "1:H4", "28:M15", "JAMI"]})
    soxta.send(status=DEMO | {"test": {"state": "hisoblanmoqda", "done": 1, "total": 4, "bars": 9, "text": ""}})
    o.yangila()
    assert "Hisoblanyapti: 1 / 4" in o.matn("#otish") and "Hammasini sinash" not in o.matn("#otish")
    soxta.send(status=DEMO, reports=[sinov("1:H1", "otmadi"), sinov("1:H4", "kam")])
    o.yangila()
    assert "Sinalganlaridan o'tgani yo'q" in o.matn("#otish") and "Hammasini sinash" in o.matn("#otish")
    soxta.send(status=DEMO, reports=[sinov("28:M15", "otmadi")])
    o.yangila()
    assert "Birorta strategiya ham o'tmadi" in o.matn("#otish") and "Hammasini sinash" not in o.matn("#otish")
    soxta.send(status=DEMO, reports=[sinov("1:H1", min_balance=400), sinov("28:M15", min_balance=900, risk_pct=1.0)])
    o.yangila()
    assert "Yoqilgan 2 tadan 1 tasi sinovdan o'tmagan, hammasi bo'lib 2 tasi o'tgan" in o.matn("#otish")
    o.bos("Faqat o'tganlarini yoqish", "#otish")
    o.bos("Yoqish", "dialog")
    o.kor("Endi ularni birga sinang", "#otish")
    o.kor("Yoqilganlarini sinash", "#otish")
    soxta.send(status=DEMO, reports=[birga("1:H1", "28:M15", verdict="otmadi")])
    o.yangila()
    assert "birga esa yo'q: JAMI sababi" in o.matn("#otish") and yol(o)[0][0] == "1"
    assert "balans kerak" not in o.matn("#otish")
    soxta.send(status=DEMO, reports=[birga("1:H1", "28:M15")])
    o.yangila()
    assert yol(o)[0][0] == "✓" and "Yoqilgan 2 tasi alohida ham, birga ham o'tgan" in o.matn("#otish")
    assert [q[0] for q in yol(o)] == ["✓", "2", "3"]
    # 28:M15 1% riskda 900$ so'ragan edi, hozirgi 0.5% riskda bir xil lot uchun ikki barobar ko'p balans kerak
    assert "kamida 1 800 $ balans kerak" in o.matn("#otish")


@pytest.mark.parametrize("kun, soni, r, belgi, matn", [
    (12, 35, 0.2, "2", "12 kunda 35 ta savdo, o'rtacha +0.20R (sinovda +0.25R edi). Kamida 30 kun va 30 ta savdo"),
    (45, 10, 0.2, "2", "45 kunda 10 ta savdo, o'rtacha +0.20R (sinovda +0.25R edi). Kamida 30 kun va 30 ta savdo"),
    (45, 35, -0.1, "2", "45 kunda 35 ta savdo, o'rtacha -0.10R (sinovda +0.25R edi). Natija zararda"),
    (45, 35, 0.1, "2", "45 kunda 35 ta savdo, o'rtacha +0.10R (sinovda +0.25R edi). Sinovdagidan ancha past"),
    (45, 35, 0.2, "✓", "45 kunda 35 ta savdo, o'rtacha +0.20R (sinovda +0.25R edi)."),
])
def test_demo_natijasi_yetarlimi(server, o, soxta, kun, soni, r, belgi, matn):
    boshi = int(time.time()) - kun * 86400 - 60
    savdolar = [savdo(k, "yopildi", closed=boshi + k * 60, result_r=r, result_usd=r * 50) for k in range(soni)]
    begona = savdo(500, "yopildi", sid=28, tf="M15", closed=boshi - 90 * 86400, result_r=-50.0)  # o'chirilgan strategiyaniki
    soxta.send(status=DEMO, catalog=KATALOG)
    soxta.send(status=DEMO, trades=[[k + 1, t] for k, t in enumerate([*savdolar, begona])],
               reports=[sinov("1:H1"), birga("1:H1")])
    boshqa_oynadan(server, "sozlama", values={"strategies": ["1:H1"]})
    o.kir(server.url)
    qadam = yol(o)
    assert [q[0] for q in qadam] == ["✓", belgi, "3"] and matn in o.matn("#otish")
    assert o("return await page.locator('#otish [aria-current=step]').innerText()").startswith("2" if belgi == "2" else "3")


def test_demoda_foyda_bolsa_ham_sinovsiz_yol_ochilmaydi(server, o, soxta):
    boshi = int(time.time()) - 45 * 86400 - 60
    soxta.send(status=DEMO, catalog=KATALOG)
    soxta.send(status=DEMO, trades=[[k, savdo(k, "yopildi", closed=boshi + k, result_r=0.5)] for k in range(1, 36)])
    boshqa_oynadan(server, "sozlama", values={"strategies": ["1:H1"]})
    o.kir(server.url)
    assert [q[0] for q in yol(o)] == ["1", "2", "3"] and "45 kunda 35 ta savdo, o'rtacha +0.50R." in o.matn("#otish")


def test_haqiqiy_hisobda_sinalmagan_strategiya_aytiladi(server, o, soxta):
    haqiqiy = DEMO | {"running": False, "state": "toxtatilgan", "account": DEMO["account"] | {"demo": False}}
    soxta.send(status=haqiqiy, catalog=KATALOG)
    soxta.send(status=haqiqiy, reports=[sinov("1:H1"), sinov("1:H4", "otmadi")])
    boshqa_oynadan(server, "sozlama", values={"strategies": ["1:H1", "1:H4", "28:M15"]})
    o.kir(server.url)
    assert o("return await page.locator('#otish').count()") == 0
    o.bos("Ishga tushirish")
    o.kor("Yoqilgan 3 ta strategiyadan 2 tasi shu hisobda sinovdan o'tmagan", "dialog")
    o.bos("Bekor qilish", "dialog")
    boshqa_oynadan(server, "sozlama", values={"strategies": ["1:H1"]})
    o.yangila()
    o.bos("Ishga tushirish")
    o.kor("haqiqiy pul bilan savdo qiladi", "dialog")
    assert "sinovdan" not in o.matn("dialog")


def test_hisob_almashib_savdo_toxtagani_aytiladi(server, o, soxta):
    toxtagan = DEMO | {"running": False, "state": "toxtatilgan"}
    soxta.send(status=toxtagan, catalog=KATALOG)
    o.kir(server.url)
    assert "boshqa hisob" not in o.matn("header")
    soxta.journal = "b" * 16
    soxta.send(status=toxtagan)
    o.yangila()
    o.kor("Panelga boshqa hisob yoki boshqa kompyuterdagi robot ulandi, shuning uchun savdo to'xtatildi", "header")
    o.bos("Ishga tushirish")
    o.kor("Robotga yuborildi")
    soxta.send(status=toxtagan)
    o.yangila()
    assert "boshqa hisob" not in o.matn("header")


def test_haqiqiy_pulli_hisob_ogohlantiriladi(server, o, soxta):
    hisob = {"balance": 5000.0, "equity": 5000.0, "currency": "USD", "demo": False, "server": "Exness-MT5Real"}
    soxta.send(status={"ts": 1, "state": "toxtatilgan", "account": hisob}, catalog=KATALOG)
    o.kir(server.url)
    o.kor("Haqiqiy pulli hisob")
    o.bos("Ishga tushirish")
    o.kor("haqiqiy pul bilan savdo qiladi", "dialog")
    assert soxta.send(status={})["settings"]["running"] is False
    o.bos("Ishga tushirish", "dialog")
    o.kor("Robotga yuborildi")
    assert soxta.send(status={})["settings"]["running"] is True


@pytest.mark.parametrize("holat", [
    {}, {"state": "yoqilmoqda", "account": None, "price": None, "news": None, "test": None, "risk": None, "open": None},
    {"state": "nomalum", "reasons": None, "settings": None, "day": None, "ts": None},
])
def test_yarim_holat_kelsa_ham_panel_ochiladi(server, o, soxta, holat):
    """Robot bilan panel versiyasi farq qilishi mumkin. O.yubor sahifadagi har qanday xatoda yiqiladi."""
    soxta.send(status=holat, catalog=KATALOG)
    soxta.send(status=holat, trades=[[1, savdo(1)], [2, savdo(2, "kutmoqda", opened=None)]],
               reports=[{"key": "1:H1", "verdict": "kam"}], events=[{"id": 1, "ts": 1, "level": "?", "text": "x"}])
    o.kir(server.url)
    for b in BOLIMLAR:
        o.bolim(b)
        o.yangila()


def test_robot_yuborgan_matn_kod_bolib_ishlamaydi(server, o, soxta):
    yomon = "<img src=x onerror=\"window.buzildi=1\"><script>window.buzildi=1</script>"
    katalog = json.loads(json.dumps(KATALOG))
    katalog["strategies"][0] |= {"name": yomon, "rule": yomon, "plan": yomon}
    katalog["groups"]["A"] = katalog["fields"][0]["label"] = katalog["fields"][0]["hint"] = yomon
    now = int(time.time())
    holat = {"ts": now, "state": "xato", "running": True, "reasons": [yomon], "session": yomon,
             "account": {"balance": 1, "equity": 1, "currency": yomon, "demo": True, "server": yomon},
             "price": {"bid": 1, "ask": 2, "spread": 1, "symbol": yomon},
             "day": {"from": now - 3600, "to": now + 3600, "sessions": [{"name": yomon, "from": now - 3600, "to": now}],
                     "quiet": [{"from": now, "to": now + 60, "why": yomon}]},
             "news": {"ready": True, "events": [{"ts": now + 600, "title": yomon}]},
             "settings": {"version": None, "values": {}, "notes": [yomon]},
             "test": {"state": "xato", "done": 0, "total": 1, "bars": 0, "text": yomon}}
    soxta.send(status=holat, catalog=katalog)
    yopilgan = savdo(2, "yopildi", closed=now, reason=yomon, note=yomon)
    soxta.send(status=holat, trades=[[1, savdo(1, note=yomon)], [2, yopilgan]],
               events=[{"id": 1, "ts": now, "level": "xato", "text": yomon}],
               reports=[{"key": "1:H1", "verdict": "otmadi", "why": yomon}])
    o.kir(server.url)
    for b in BOLIMLAR:
        o.bolim(b)
        if b == "Strategiyalar":
            o("await page.locator('#s1 button').first().click()")
        o.yangila()
        assert o("return await page.evaluate(() => [window.buzildi, document.images.length])") == [None, 0], b
        assert "<img src=x" in o.matn() or b == "Savdolar", b


# --- ko'rinish -----------------------------------------------------------------------------------


@pytest.mark.parametrize("eni", [320, 360, 768])
def test_telefonda_yon_tomonga_surilmaydi(tmp_path, brauzer, eni):
    x = Muhit(tmp_path)
    try:
        x.egasi.do("yurish", on=True)
        for i in (0, 1, 2, 3, 12):
            x.qadam(i)
        x.egasi.do("yop", savdo=1)
        x.qadam(13)
        brauzer.yangi(**TELEFON | {"viewport": {"width": eni, "height": 740}})
        brauzer.kir(x.server.url)
        for b in BOLIMLAR:
            brauzer.bolim(b)
            brauzer.yangila()
            keng = brauzer("return await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)")
            assert keng <= 0, (b, keng)
            kichik = brauzer("""return await page.evaluate(() =>
                [...document.querySelectorAll('button, nav a, input:not([type=checkbox], [type=radio])')]
                .filter(e => e.checkVisibility() && e.getBoundingClientRect().height < 40)
                .map(e => e.outerHTML.slice(0, 80)))""")
            assert kichik == [], b  # barmoq bilan bosishga qulay
    finally:
        x.server.stop()


def test_klaviatura_bilan_boshqarish(m, o):
    m.egasi.do("yurish", on=True)
    for i in range(4):
        m.qadam(i)
    o.yangila()
    o("""await page.locator('#ochiq').getByRole('button', {name: 'Yopish'}).first().focus();
         await page.keyboard.press('Enter')""")
    o.kor("bozor narxida yopiladi", "dialog")
    # Enter ikki marta bosilib ketsa ham savdo yopilmasin
    assert o("return await page.evaluate(() => document.activeElement.textContent)") == "Bekor qilish"
    o("await page.keyboard.press('Escape'); await page.locator('dialog').waitFor({state: 'detached'})")
    assert o("return await page.evaluate(() => document.activeElement.textContent)") == "Yopish"


def test_bolim_manzilda_qoladi(m, o):
    o.bolim("Strategiyalar")
    o("await page.reload(); await page.waitForSelector('#strategiyalar')")
    o("await page.goBack(); await page.waitForSelector('#ochiq')")


def test_robot_almashsa_eski_savdolar_ketadi(server, o, soxta):
    soxta.send(status={"ts": 1, "state": "ishlayapti"}, catalog=KATALOG)
    soxta.send(status={"ts": 1, "state": "ishlayapti"}, trades=[[1, savdo(1, tf="H4")]], events=[
        {"id": 1, "ts": 1, "level": "savdo", "text": "eski xabar"}])
    o.kir(server.url)
    o.kor("H4", "#ochiq")
    soxta.journal = "b" * 16
    soxta.send(status={"ts": 1, "state": "ishlayapti"})
    soxta.send(status={"ts": 1, "state": "ishlayapti"}, trades=[[1, savdo(1, tf="D1")]])
    o.yangila()
    o.kor("D1", "#ochiq")
    assert "H4" not in o.matn("#ochiq") and "eski xabar" not in o.matn()
