"""Hostingga yuklanadigan fayllarni yasaydi: install.php va oltin-panel.zip.

Ikkalasining ichida ham bir narsa bor: panel va paneldan yuklab olinadigan robot dasturi. install.php o'zi o'rnatadi,
ZIP esa PHP papkaga yoza olmaydigan hostinglar uchun. Ishlatish: python3 yigish.py
"""
import base64
import hashlib
import io
import json
import time
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ROBOT = ("*.bat", "requirements.txt", "oltin_robot/**/*.py")
PANEL = ("*.php", "assets/*", "lib/*", "data/.htaccess", "data/index.html")


def _files(folder: Path, patterns) -> dict[str, bytes]:
    found = {f for p in patterns for f in folder.glob(p) if f.is_file()}
    return {f.relative_to(folder).as_posix(): f.read_bytes() for f in found}


def _date(body: bytes) -> tuple:
    """Fayl sanasi mazmunidan chiqadi: kod o'zgarmasa ZIP ham o'zgarmaydi, o'zgarsa sanasi ham boshqa bo'ladi.

    PHP va Python fayl yangilanganini sanasidan biladi. Sana bir xil tursa, ustidan yangilanganda eski kod ishlayveradi.
    """
    year2025 = 1_735_689_600
    return time.gmtime(year2025 + zlib.crc32(body) % 15_000_000 * 2)[:6]  # ZIP soniyani juft qilib saqlaydi


def _zip(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, _date(files[name]))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16  # aks holda ba'zi hostinglar rasm va uslub fayllarini ocha olmaydi
            z.writestr(info, files[name])
    return out.getvalue()


def panel_files() -> dict[str, bytes]:
    return _files(ROOT / "hosting", PANEL) | {"oltin-robot.zip": _zip(_files(ROOT / "robot", ROBOT))}


def panel_zip() -> bytes:
    """Hamma narsa bitta «oltin» papkasida: saytning o'z fayllariga tegmaydi."""
    return _zip({f"oltin/{name}": body for name, body in panel_files().items()})


def installer() -> bytes:
    """ornatgich.php va uning oxirida panel fayllari: bitta qatorda nazorat xeshi, bittasida JSON.

    Kod ochiq matn bo'lib turadi: base64 ichiga yashirilgan PHP ni hostingning antivirusi zararli deb o'ylashi mumkin.
    """
    names = sorted(files := panel_files(), key=lambda name: (name != "index.php", name))
    data = json.dumps({n: [base64.b64encode(files[n]).decode()] if n.endswith(".zip") else files[n].decode() for n in names})
    return (ROOT / "ornatgich.php").read_bytes() + f"{hashlib.md5(data.encode()).hexdigest()}\n{data}\n".encode()


if __name__ == "__main__":
    for name, body in (("install.php", installer()), ("oltin-panel.zip", panel_zip())):
        (ROOT / name).write_bytes(body)
        print(f"{name}: {len(body) / 1024:.0f} KB")
