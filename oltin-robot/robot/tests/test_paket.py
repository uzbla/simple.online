"""Foydalanuvchi oladigan fayllar: hostingga yuklanadigan ZIP, uning ichidagi robot va .bat fayllar."""
import io
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest
from panel_server import HOSTING, PAROL, Brauzer, PanelServer

from oltin_robot import VERSION

ROBOT = Path(__file__).resolve().parents[1]
LOYIHA = ROBOT.parent
BATLAR = ["1-ornatish.bat", "2-tekshirish.bat", "3-ishga-tushirish.bat"]
php = pytest.mark.skipif(shutil.which("php") is None, reason="PHP o'rnatilmagan")

sys.path.insert(0, str(LOYIHA))
import yigish  # noqa: E402


def ichi(zip_fayl: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(zip_fayl)) as z:
        assert z.testzip() is None
        return {x.filename: z.read(x) for x in z.infolist()}


@pytest.fixture(scope="module")
def panel():
    return ichi(yigish.panel_zip())


@pytest.fixture(scope="module")
def robot(panel):
    return ichi(panel["oltin/oltin-robot.zip"])


# --- ZIP ------------------------------------------------------------------------------------


def test_zip_ichida_kerakli_hamma_narsa_bor(panel, robot):
    kod = [f for f in HOSTING.rglob("*") if f.is_file() and f.parent.name != "data"]
    assert {f"oltin/{f.relative_to(HOSTING).as_posix()}" for f in kod} < set(panel)
    assert {"oltin/data/.htaccess", "oltin/data/index.html", "oltin/lib/.htaccess"} < set(panel)
    assert {f"oltin_robot/{f.name}" for f in (ROBOT / "oltin_robot").glob("*.py")} < set(robot)
    assert {*BATLAR, "requirements.txt", "oltin_robot/brokers/mt5.py"} < set(robot)


def test_zip_ichida_ortiqcha_va_maxfiy_narsa_yoq(panel, robot):
    ortiqcha = re.compile(r"\.ini|\.db|sqlite|baza\.php|\.log|\.lock|__pycache__|\.pyc|tests?/|tarix/|\.venv|ruff|\.zip$")
    assert [f for f in [*panel, *robot] if ortiqcha.search(f)] == ["oltin/oltin-robot.zip"]


def test_hostingda_ochilganda_fayllarni_sayt_oqiy_oladi():
    with zipfile.ZipFile(io.BytesIO(yigish.panel_zip())) as z:
        assert {x.external_attr >> 16 & 0o777 for x in z.infolist()} == {0o644}


def test_fayl_ozgarsa_sanasi_ham_ozgaradi():
    """PHP (opcache) va Python (.pyc) fayl yangilanganini sanasidan biladi. Sana bir xil bo'lsa, panel yoki robot ustidan
    yangilanganda eski kod ishlab qolaveradi."""
    sana = lambda mazmun: zipfile.ZipFile(io.BytesIO(yigish._zip({"a.py": mazmun}))).infolist()[0].date_time
    assert sana(b'VERSION = "1.0.0"') != sana(b'VERSION = "1.1.0"')
    assert sana(b'VERSION = "1.0.0"') == sana(b'VERSION = "1.0.0"')  # kod o'zgarmasa, ZIP ham o'zgarmaydi
    bugun = time.gmtime()[:6]
    with zipfile.ZipFile(io.BytesIO(yigish.panel_zip())) as z:
        assert all((2025, 1, 1) <= x.date_time < bugun and x.date_time != (2026, 1, 1, 0, 0, 0) for x in z.infolist())


def test_ustidan_yangilanganda_malumotlar_qoladi(panel, robot):
    """Yangi ZIP eskisining ustiga ochiladi: parol, savdolar, kalit va sozlama ZIP ichida bo'lmasa, o'z joyida qoladi."""
    assert {f for f in panel if f.startswith("oltin/data/")} == {"oltin/data/.htaccess", "oltin/data/index.html"}
    assert {f.split("/")[0] for f in robot} == {*BATLAR, "requirements.txt", "oltin_robot"}


def test_panel_va_robot_versiyasi_bir_xil(panel):
    assert f"define('PANEL_VERSION', '{VERSION}');" in panel["oltin/index.php"].decode()


def test_tayyor_zip_eskirib_qolmagan(panel, robot):
    tayyor = ichi((LOYIHA / "oltin-panel.zip").read_bytes())
    ichki = "oltin/oltin-robot.zip"
    farq = [f for f in {*tayyor, *panel} - {ichki} if tayyor.get(f) != panel.get(f)]
    eski = ichi(tayyor[ichki])
    farq += [f for f in {*eski, *robot} if eski.get(f) != robot.get(f)]
    assert farq == [], "Kod o'zgargan: python3 yigish.py"


@pytest.fixture
def server(tmp_path):
    """Hosting: ZIP ochilgan, egasi parol qo'ygan."""
    with zipfile.ZipFile(io.BytesIO(yigish.panel_zip())) as z:
        z.extractall(tmp_path / "zip")
    s = PanelServer(tmp_path, tmp_path / "zip" / "oltin")
    s.egasi = Brauzer(s)
    s.egasi.install()
    yield s
    xatolar = s.php_errors()
    s.stop()
    assert xatolar == ""


@php
def test_paneldan_olingan_robot_unga_ulanadi(tmp_path, server):
    """Foydalanuvchining yo'li: panelni o'rnatadi, robotni paneldan yuklab, ochadi. Boshqa fayl ko'chirish yo'q."""
    assert 'data-robot="oltin-robot.zip?v=' in server.egasi.get("").text
    with zipfile.ZipFile(io.BytesIO(server.egasi.get("api.php?q=robot").body)) as z:
        z.extractall(tmp_path / "kompyuter")
    yopiq = {"https_proxy": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9"}  # test internetga chiqmasin
    r = subprocess.run([sys.executable, "-m", "oltin_robot", "tekshir"], cwd=tmp_path / "kompyuter", timeout=60,
                       env={**os.environ, **yopiq}, capture_output=True, encoding="utf-8")
    assert "[OK]      Panel bilan aloqa bor" in r.stdout and r.stderr == ""


@php
def test_robot_zip_ichida_shu_panelning_kaliti_bor(tmp_path, server, robot):
    egasi = server.egasi
    r = egasi.get("api.php?q=robot")
    assert r.status == 200 and r.headers["Content-Type"] == "application/zip" and "no-store" in r.headers["Cache-Control"]
    assert 'filename="oltin-robot.zip"' in r.headers["Content-Disposition"]
    assert int(r.headers["Content-Length"]) == len(r.body)
    sozlama = egasi.get("api.php?q=sozlama_ini").body
    assert b"kalit = " in sozlama and ichi(r.body) == robot | {"sozlama.ini": sozlama}
    with zipfile.ZipFile(io.BytesIO(r.body)) as z:
        yoshi = time.time() - time.mktime((*z.getinfo("sozlama.ini").date_time, 0, 0, -1))
        assert abs(yoshi) < 15 * 3600  # sanasi yaroqli va bugungi (hosting boshqa vaqt mintaqasida bo'lishi mumkin)
    if shutil.which("unzip"):  # Python'nikidan boshqa dastur ham xatosiz ochsin
        (tmp_path / "robot.zip").write_bytes(r.body)
        assert subprocess.run(["unzip", "-tq", tmp_path / "robot.zip"], capture_output=True).returncode == 0
    egasi.do("kalit", parol=PAROL)
    assert ichi(egasi.get("api.php?q=robot").body)["sozlama.ini"] not in (sozlama, b"")


@php
def test_robot_kaliti_begonaga_berilmaydi(server):
    r = Brauzer(server).get("api.php?q=robot")
    assert r.status == 401 and b"PK" not in r.body
    (server.root / "oltin-robot.zip").unlink()
    r = server.egasi.get("api.php?q=robot")
    assert r.status == 404 and "install.php" in r.json["matn"]


# --- .bat fayllar: Windows'siz tekshirib bo'ladigan qismi ------------------------------------------


@pytest.mark.parametrize("nom", BATLAR)
def test_bat_fayl_windows_tushunadigan_holda(nom):
    xom = (ROBOT / nom).read_bytes()
    assert xom.isascii()  # cmd boshqa harflarda adashadi
    assert xom.count(b"\n") == xom.count(b"\r\n") and xom.endswith(b"\r\n")  # faqat \n bo'lsa, goto belgini topolmaydi
    qatorlar = xom.decode().splitlines()
    belgilar = [q[1:] for q in qatorlar if q.startswith(":")]
    nishonlar = re.findall(r"\bgoto (\w+)|\bcall :(\w+)", xom.decode())
    assert {a or b for a, b in nishonlar} == set(belgilar) and len(belgilar) == len(set(belgilar))
    assert 'cd /d "%~dp0"' in qatorlar
    assert all(q.count('"') % 2 == 0 for q in qatorlar)


def test_bat_fayllar_mavjud_buyruqni_chaqiradi():
    buyruqlar = re.findall(r"-m oltin_robot (.+?)\s*(?:\|\||$)", "".join((ROBOT / b).read_text() for b in BATLAR), re.M)
    assert set(buyruqlar) == {"tayyorla", "tekshir", "tekshir --savdo", "ishga"}


def test_ornatuvchi_robotni_ozi_ochadi():
    """Tekshiruvdan o'tmasa, robot ochilmaydi. "call" siz: ochiq oyna ustidan yangilansa, cmd eski faylga qaytmaydi."""
    qatorlar = (ROBOT / "1-ornatish.bat").read_text().splitlines()
    i = qatorlar.index("%VPY% -m oltin_robot tayyorla || goto tamom")
    assert qatorlar[i + 1] == '".\\3-ishga-tushirish.bat"' and (ROBOT / "3-ishga-tushirish.bat").exists()
    kutubxona = next(n for n, q in enumerate(qatorlar) if '-c "import MetaTrader5"' in q)
    assert qatorlar.index(":tayyor") < i and kutubxona < i


def test_yoriqnomadagi_fayl_nomlari_haqiqiy():
    readme = (LOYIHA / "README.md").read_text()
    for matn in (readme, (HOSTING / "assets" / "app.js").read_text()):
        assert set(re.findall(r"\d-[\w-]+\.bat", matn)) == set(BATLAR)
    havolalar = re.findall(r"\]\((?!https?:|#)(.+?)\)", readme)
    assert {"install.php", "oltin-panel.zip"} < set(havolalar) and all((LOYIHA / x).exists() for x in havolalar)


@pytest.mark.parametrize("python, mos", [("python3.13", True), ("python3.12", True), ("python3.11", True)])
def test_ornatuvchi_mos_pythonni_taniydi(python, mos):
    if not shutil.which(python):
        pytest.skip(f"{python} yo'q")
    kod = re.search(r'^%\* -c "(.+?)"', (ROBOT / "1-ornatish.bat").read_text(), re.M).group(1)
    assert (subprocess.run([python, "-c", kod]).returncode == 0) is mos
    eski = kod.replace("sys.version_info", "(3, 9)")
    juda_yangi = kod.replace("sys.version_info", "(3, 15)")
    bit32 = kod.replace("struct.calcsize('P')", "4")
    assert [subprocess.run([python, "-c", x]).returncode for x in (eski, juda_yangi, bit32)] == [1, 1, 1]
