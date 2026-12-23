"""install.php: foydalanuvchi hostingga faqat shu faylni yuklaydi, qolganini uning o'zi o'rnatadi."""
import html
import io
import re
import shutil
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from panel_server import PAROL, Brauzer, PanelServer

from oltin_robot import VERSION

LOYIHA = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(LOYIHA))
import yigish  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("php") is None, reason="PHP o'rnatilmagan")
FORMA = {"Content-Type": "application/x-www-form-urlencoded"}


class Sayt:
    """Hosting: saytning o'z fayllari va yoniga yuklangan install.php."""

    def __init__(self, papka, php=()):
        yuklangan = papka / "yuklangan"
        yuklangan.mkdir()
        (yuklangan / "index.html").write_text("mening saytim")
        (yuklangan / "install.php").write_bytes(yigish.installer())
        self.server = PanelServer(papka, yuklangan, php, umask=0o077)  # ba'zi hostinglarda yangi fayl shunday yopiq ochiladi
        self.papka, self.panel = self.server.root, self.server.root / "oltin"
        self.b = Brauzer(self.server)

    def yukla(self, papka=None, mazmun=None):
        ((papka or self.papka) / "install.php").write_bytes(mazmun or yigish.installer())

    def och(self, **h):
        return self.b.request("GET", "install.php", headers=h)

    def matn(self, r=None):
        return html.unescape((r or self.och()).text)

    def bos(self, b=None, parol=PAROL):
        """Sahifadagi tugma. 307 bo'lsa, brauzer xuddi shu formani panelning o'ziga yuboradi."""
        b, forma = b or self.b, f"amal=ornatish&parol={parol}&parol2={parol}"
        r = b.request("POST", "install.php", forma, FORMA)
        if r.status == 307:
            assert r.headers["Location"] == "oltin/"
            r = b.request("POST", "oltin/", forma, FORMA)
            assert r.status == 303, r.text
        return r

    def kirganmi(self, b=None):
        return "data-csrf=" in (b or self.b).get("oltin/").text

    def fayllar(self):
        return {f.relative_to(self.panel).as_posix(): f.read_bytes() for f in self.panel.rglob("*")
                if f.is_file() and not re.search(r"sqlite|baza", f.name)}


@pytest.fixture
def sayt(tmp_path):
    s = Sayt(tmp_path)
    yield s
    xatolar = s.server.php_errors()
    s.server.stop()
    assert xatolar == ""


# --- o'rnatish -------------------------------------------------------------------------


def test_bitta_fayl_bilan_ornatiladi(sayt):
    r = sayt.och()
    assert r.status == 200 and "Hosting mos" in r.text and 'name="parol2"' in r.text and VERSION in r.text
    assert "no-store" in r.headers["Cache-Control"] and not sayt.panel.exists()
    assert sayt.bos().status == 303
    assert sayt.kirganmi()
    assert sayt.fayllar() == yigish.panel_files()
    assert (sayt.papka / "index.html").read_text() == "mening saytim"
    assert [oct((sayt.panel / x).stat().st_mode)[-3:] for x in ("assets", "assets/app.css")] == ["755", "644"]
    assert Brauzer(sayt.server).install("boshqa-uzun-parol").status == 404  # /robot/ da panel yo'q, u faqat oltin ichida


def test_panel_ochilgach_ornatgich_ochib_ketadi(sayt):
    sayt.b.request("POST", "install.php", f"amal=ornatish&parol={PAROL}&parol2={PAROL}x", FORMA)
    r = sayt.b.request("POST", "oltin/", f"amal=ornatish&parol={PAROL}&parol2={PAROL}x", FORMA)
    assert r.status == 400 and "bir xil emas" in r.text
    assert (sayt.papka / "install.php").exists()  # hali kirilmadi: nimadir xato bo'lsa, qayta ochish mumkin
    assert "Qayta o'rnatish" in sayt.matn()
    sayt.b.request("POST", "oltin/", f"amal=ornatish&parol={PAROL}&parol2={PAROL}", FORMA)
    assert sayt.kirganmi() and not (sayt.papka / "install.php").exists()


def test_boshqa_dasturning_install_fayli_ochirilmaydi(sayt):
    sayt.bos()
    (sayt.papka / "install.php").write_text("<?php // WordPress o'rnatgichi")
    assert sayt.kirganmi() and (sayt.papka / "install.php").exists()


def test_tugma_ikki_marta_bosilsa_ham_ornatiladi(sayt):
    forma = f"amal=ornatish&parol={PAROL}&parol2={PAROL}"
    assert [sayt.b.request("POST", "install.php", forma, FORMA).status for _ in range(2)] == [307, 303]
    assert sayt.b.request("POST", "oltin/", forma, FORMA).status == 303 and sayt.kirganmi()


def test_bir_vaqtda_kelgan_sorovlar_bir_biriga_xalal_bermaydi(sayt):
    """Sekin hostingda tugma qayta bosilsa, ikki o'rnatish ustma-ust tushadi."""
    b = Brauzer(sayt.server)
    with ThreadPoolExecutor(4) as p:
        for _ in range(12):
            shutil.rmtree(sayt.panel, ignore_errors=True)
            javoblar = {r.status for r in p.map(lambda _: b.request("POST", "install.php", "", FORMA), range(8))}
            assert javoblar <= {303, 307} and sayt.fayllar() == yigish.panel_files()
        assert all("<button" in r.text for r in p.map(lambda _: b.request("GET", "install.php"), range(300)))
    assert {f.name for f in sayt.papka.iterdir()} == {"index.html", "install.php", "oltin"}  # vaqtinchalik fayl qolmagan


# --- yangilash -------------------------------------------------------------------------


def eskirt(sayt, versiya):
    fayl = sayt.panel / "index.php"
    fayl.write_text(fayl.read_text().replace(f"'{VERSION}'", f"'{versiya}'"))
    (sayt.panel / "assets" / "app.js").write_text("eski kod")


def test_yangilaganda_parol_va_kalit_qoladi(sayt):
    sayt.bos()
    kalit = sayt.b.get("oltin/api.php?q=sozlama_ini").text
    eskirt(sayt, "1.0.0")
    sayt.yukla()
    r = sayt.och()
    assert "1.0.0" in r.text and VERSION in r.text and "parol2" not in r.text
    assert sayt.bos().status == 303 and sayt.fayllar() == yigish.panel_files()
    assert sayt.kirganmi() and sayt.b.get("oltin/api.php?q=sozlama_ini").text == kalit
    assert not (sayt.papka / "install.php").exists()


def test_yangilangan_kod_darhol_ishlaydi(sayt):
    """Hosting PHP kodini xotirada saqlaydi (opcache): yangilangandan keyin birinchi ochilishdayoq yangisi ishlasin."""
    for nom, mazmun in yigish.panel_files().items():
        (sayt.panel / nom).parent.mkdir(parents=True, exist_ok=True)
        (sayt.panel / nom).write_bytes(mazmun.replace(f"'{VERSION}'".encode(), b"'1.0.0'") if nom == "index.php" else mazmun)
    versiya = lambda: re.search('data-version="(.+?)"', sayt.b.get("oltin/").text).group(1)
    forma = f"amal=ornatish&parol={PAROL}&parol2={PAROL}"
    sayt.b.request("POST", "oltin/", forma, FORMA)
    (sayt.papka / "install.php").write_bytes(b"")  # panel uni o'chirib yubormasin
    assert versiya() == "1.0.0"
    sayt.yukla()
    assert sayt.b.request("POST", "install.php", "", FORMA).status == 303 and versiya() == VERSION


def test_panel_fayllari_ochib_ketsa_malumotlari_bilan_tiklanadi(sayt):
    sayt.bos()
    for f in sayt.panel.glob("*.php"):
        f.unlink()
    sayt.yukla()
    r = sayt.b.request("POST", "install.php", "amal=ornatish&parol=boshqa-uzun-parol&parol2=boshqa-uzun-parol", FORMA)
    assert r.status == 307 and sayt.kirganmi()  # sessiya ham joyida
    assert sayt.b.request("POST", "oltin/", "amal=kirish&parol=boshqa-uzun-parol", FORMA).status == 401  # parol o'sha-o'sha


def test_yangi_ornatgich_ishlatilguncha_ochirilmaydi(sayt):
    """Yangi install.php ni yuklagan odam avval odatdagidek panelni ochib qo'yishi mumkin: fayl yo'qolib qolmasin."""
    sayt.bos()
    eskirt(sayt, "1.0.0")
    sayt.yukla()
    assert sayt.kirganmi() and (sayt.papka / "install.php").exists()
    sayt.bos()
    assert sayt.kirganmi() and not (sayt.papka / "install.php").exists()


def test_boshqa_nomli_panel_tepasidagi_ornatgichga_tegmaydi(sayt):
    """install.php faqat «oltin» papkasiga o'rnatadi, demak tepadagi fayl bu panelniki emas."""
    sayt.bos()
    sayt.panel.rename(sayt.papka / "robotim")
    sayt.yukla()
    assert "data-csrf=" in sayt.b.get("robotim/").text and (sayt.papka / "install.php").exists()


def test_begona_ornatgichni_ochsa_ham_panelga_kira_olmaydi(sayt):
    sayt.bos()
    sayt.yukla()
    begona = Brauzer(sayt.server)
    assert sayt.bos(begona, "begonaning-paroli").status == 303
    assert not sayt.kirganmi(begona) and sayt.kirganmi()


def test_eski_ornatgich_yangi_panelni_buzmaydi(sayt):
    sayt.bos()
    eskirt(sayt, "99.0.0")
    sayt.yukla()
    r = sayt.och()
    assert "yangiroq versiya" in r.text and "<button" not in r.text and 'href="oltin/"' in r.text
    sayt.b.request("POST", "install.php", "", FORMA)
    assert (sayt.panel / "assets" / "app.js").read_text() == "eski kod"


def test_panelning_oz_papkasiga_yuklansa_oshani_yangilaydi(sayt):
    """ZIP bilan boshqa nomda o'rnatilgan panel ham shunday yangilanadi: ichida ikkinchi panel paydo bo'lib qolmasin."""
    sayt.bos()
    eskirt(sayt, "1.0.0")
    sayt.yukla(sayt.panel)
    r = sayt.b.request("POST", "oltin/install.php", "", FORMA)
    assert r.status == 303 and r.headers["Location"] == "./" and not (sayt.panel / "oltin").exists()
    assert sayt.kirganmi() and sayt.fayllar() == yigish.panel_files()


# --- hosting mos kelmasa -----------------------------------------------------------------


def test_begona_oltin_papkasiga_tegmaydi(sayt):
    sayt.panel.mkdir()
    (sayt.panel / "index.php").write_text("<?php // mening sahifam")
    assert "boshqa papka bor" in sayt.och().text and "<button" not in sayt.och().text
    sayt.b.request("POST", "install.php", "", FORMA)
    assert [f.name for f in sayt.panel.iterdir()] == ["index.php"]
    (sayt.panel / "index.php").rename(sayt.panel / "index.php.123.tmp")  # o'zimizdan qolgan chala fayl begona emas
    assert "<button" in sayt.och().text


@pytest.mark.parametrize("ulush", [0.3, 0.9, 0.9999])
def test_chala_yuklangan_fayl_hech_narsa_ornatmaydi(sayt, ulush):
    butun = yigish.installer()
    sayt.yukla(mazmun=butun[:int(len(butun) * ulush)])
    r = sayt.och()
    assert "to'liq yuklanmagan" in sayt.matn(r) and "<button" not in r.text
    sayt.b.request("POST", "install.php", "", FORMA)
    assert not sayt.panel.exists()


def test_qator_oxirlari_ozgarib_qolsa_ham_ishlaydi(sayt):
    """Ba'zi FTP dasturlari matn fayllarida qator oxirini almashtirib yuboradi."""
    sayt.yukla(mazmun=yigish.installer().replace(b"\n", b"\r\n"))
    sayt.bos()
    assert sayt.kirganmi() and sayt.fayllar() == yigish.panel_files()


def test_sqlite_yoq_hostingda_nima_qilish_aytiladi(tmp_path):
    s = Sayt(tmp_path, php=("-n",))
    r = s.och()
    s.b.request("POST", "install.php", "", FORMA)
    s.server.stop()
    assert "pdo_sqlite" in r.text and "Extensions" in r.text and "<button" not in r.text and not s.panel.exists()


def test_papkaga_yozib_bolmasa_nima_qilish_aytiladi(tmp_path):
    fayl = tmp_path / "robot" / "install.php"
    s = Sayt(tmp_path, php=("-d", f"open_basedir={fayl}"))
    r = s.och()
    s.server.stop()
    assert "yoza olmayapti" in r.text and "oltin-panel.zip" in r.text and "<button" not in r.text


@pytest.mark.parametrize("tosiq", ["assets", "assets/app.js"])
def test_yozish_yarmida_uzilsa_qayta_urinsa_boladi(sayt, tosiq):
    joy = sayt.panel / tosiq
    joy.mkdir(parents=True)  # fayl o'rnida papka, papka o'rnida fayl
    if tosiq == "assets":
        joy.rmdir()
        joy.write_text("papka emas")
    (sayt.panel / "index.php").write_bytes(yigish.panel_files()["index.php"])
    r = sayt.b.request("POST", "install.php", "", FORMA)
    assert r.status == 500 and "Yozib bo'lmadi: oltin/assets/" in sayt.matn(r) and "Permissions: 755" in sayt.matn(r)
    assert list(sayt.panel.rglob("*.tmp")) == []
    joy.unlink() if joy.is_file() else joy.rmdir()
    assert sayt.b.request("POST", "install.php", "", FORMA).status == 303
    assert sayt.fayllar() == yigish.panel_files()


@pytest.mark.parametrize("sarlavha, ogohlantirish", [({"Host": "saytim.uz"}, True), ({}, False),
                                                     ({"Host": "saytim.uz", "X-Forwarded-Proto": "https"}, False)])
def test_https_siz_ochilsa_aytadi(sayt, sarlavha, ogohlantirish):
    r = sayt.och(**sarlavha)
    assert ('href="https://saytim.uz/robot/install.php"' in r.text) == ogohlantirish and "<button" in r.text


def test_soxta_host_sarlavhasi_sahifaga_tushmaydi(sayt):
    assert "<script" not in sayt.och(Host='a"><script>alert(1)</script>').text


# --- faylning o'zi -------------------------------------------------------------------------


def test_eski_php_ham_oqiy_oladi():
    """PHP 5 yoki 7 turgan hostingda ham oq sahifa emas, tushuntirish chiqishi kerak."""
    kod = (LOYIHA / "ornatgich.php").read_text()
    yangi = re.findall(r"\?\?|\?->|<=>|\bfn\s*\(|\bmatch\s*\(|\bstr_(?:contains|starts_with|ends_with)|\)\s*:\s*\??\w+\s*\{?$"
                       r"|^[ \t]+HTML;?|\bfunction \w+\((?:\w+ |.*, \w+ )\$|(?<!\w)\[\$\w+(?:, \$\w+)*\] =", kod, re.M)
    assert yangi == []
    assert kod.index("PHP_VERSION_ID") > 0 and kod.endswith("__halt_compiler();\n")


def test_faylda_faqat_kod_va_panel_fayllari_bor():
    fayl = yigish.installer()
    assert fayl.startswith(b"<?php\n") and fayl == yigish.installer() and fayl.splitlines()[-1].isascii()
    assert subprocess.run(["php", "-l"], input=fayl, capture_output=True).returncode == 0
    with zipfile.ZipFile(io.BytesIO(yigish.panel_zip())) as z:
        assert yigish.panel_files() == {x.filename.removeprefix("oltin/"): z.read(x) for x in z.infolist()}
    parol = re.search(r"const MIN_PASSWORD = (\d+);", yigish.panel_files()["lib/common.php"].decode()).group(1)
    assert f'minlength="{parol}"' in (LOYIHA / "ornatgich.php").read_text()


def test_tayyor_install_php_eskirib_qolmagan():
    assert (LOYIHA / "install.php").read_bytes() == yigish.installer(), "Kod o'zgargan: python3 yigish.py"
