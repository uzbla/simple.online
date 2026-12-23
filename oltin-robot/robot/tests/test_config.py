import pytest

from oltin_robot.brokers.mt5 import SetupError
from oltin_robot.config import Config


def yoz(tmp_path, matn, kodlash="utf-8"):
    f = tmp_path / "sozlama.ini"
    f.write_bytes(matn.encode(kodlash))
    return f


def test_bloknot_saqlagan_fayl_oqiladi(tmp_path):
    yol = r"C:\Program Files\MetaTrader 5\terminal64.exe"
    f = yoz(tmp_path, f"[hosting]\nmanzil = https://sayt.uz/robot/\nkalit = {'a' * 64}\n"
                      f"[mt5]\nyol = {yol}\nbelgi = XAUUSDm\nhaqiqiy_hisob = Ha\n", "utf-8-sig")
    c = Config.load(f)
    assert c.url == "https://sayt.uz/robot/robot.php" and c.key == "a" * 64
    assert c.mt5_path == yol and c.symbol == "XAUUSDm" and c.allow_real is True


@pytest.mark.parametrize("manzil", ["https://sayt.uz/robot", "https://sayt.uz/robot/", "https://sayt.uz/robot/index.php",
                                    "https://sayt.uz/robot/robot.php"])
def test_manzil_turlicha_yozilsa_ham_tushunadi(tmp_path, manzil):
    f = yoz(tmp_path, f"[hosting]\nmanzil = {manzil}\nkalit = {'b' * 64}\n")
    assert Config.load(f).url == "https://sayt.uz/robot/robot.php"


@pytest.mark.parametrize("matn, soz", [
    ("", "manzil"),
    ("[hosting]\nmanzil = sayt.uz/robot\nkalit = " + "a" * 64, "https://"),
    ("[hosting]\nmanzil = http://sayt.uz/robot\nkalit = " + "a" * 64, "https://"),
    ("[hosting]\nmanzil = https://sayt.uz/robot\nkalit = qisqa", "kalit"),
    ("bu ini emas", "sozlama.ini"),
])
def test_xato_sozlama_tushunarli_xabar_beradi(tmp_path, matn, soz):
    with pytest.raises(SetupError) as e:
        Config.load(yoz(tmp_path, matn))
    assert soz in str(e.value)


def test_fayl_yoq(tmp_path):
    with pytest.raises(SetupError) as e:
        Config.load(tmp_path / "sozlama.ini")
    assert "panel" in str(e.value).lower()


@pytest.mark.parametrize("nom", ["sozlama (1).ini", "sozlama.ini.txt"])
def test_brauzer_fayl_nomini_ozgartirgan_bolsa_aytadi(tmp_path, nom):
    (tmp_path / nom).write_text("[hosting]")
    with pytest.raises(SetupError) as e:
        Config.load(tmp_path / "sozlama.ini")
    assert f"«{nom}»" in str(e.value) and "nomini" in str(e.value)


def test_mahalliy_kompyuterda_http_ham_boladi(tmp_path):
    f = yoz(tmp_path, f"[hosting]\nmanzil = http://127.0.0.1:8080\nkalit = {'c' * 64}\n")
    assert Config.load(f).url == "http://127.0.0.1:8080/robot.php"
