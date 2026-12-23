"""Hostingga yuklanadigan oltin-panel.zip ni yasaydi. Ichida panel va paneldan yuklab olinadigan robot dasturi bor.

Ishlatish: python3 yigish.py
"""
import io
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
READY = ROOT / "oltin-panel.zip"
ROBOT = ("*.bat", "requirements.txt", "oltin_robot/**/*.py")
PANEL = ("*.php", "assets/*", "lib/*", "data/.htaccess", "data/index.html")


def _files(folder: Path, patterns) -> dict[str, bytes]:
    found = {f for p in patterns for f in folder.glob(p) if f.is_file()}
    return {f.relative_to(folder).as_posix(): f.read_bytes() for f in found}


def _zip(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))  # kod o'zgarmasa, ZIP ham o'zgarmaydi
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
