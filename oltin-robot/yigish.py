"""Hostingga yuklanadigan oltin-panel.zip ni yasaydi. Ichida panel va paneldan yuklab olinadigan robot dasturi bor.

Ishlatish: python3 yigish.py
"""
import io
import time
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
READY = ROOT / "oltin-panel.zip"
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


def panel_zip() -> bytes:
    """Hamma narsa bitta «oltin» papkasida: saytning o'z fayllariga tegmaydi."""
    files = _files(ROOT / "hosting", PANEL)
    files["oltin-robot.zip"] = _zip(_files(ROOT / "robot", ROBOT))
    return _zip({f"oltin/{name}": body for name, body in files.items()})


if __name__ == "__main__":
    READY.write_bytes(panel_zip())
    print(f"{READY.name}: {READY.stat().st_size / 1024:.0f} KB")
