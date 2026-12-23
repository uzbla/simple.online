"""Robotning mahalliy sozlamasi: sozlama.ini. Uni panelning o'zi tayyorlab beradi."""
from __future__ import annotations

import configparser
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from .brokers.mt5 import SetupError

YES = {"ha", "1", "yes", "true", "on"}


@dataclass(frozen=True)
class Config:
    url: str = ""
    key: str = field(default="", repr=False)  # xato matnlarida kalit ko'rinib qolmasin
    mt5_path: str = ""
    symbol: str = ""
    allow_real: bool = False
    folder: Path = Path(".")

    @classmethod
    def load(cls, path: str | Path) -> "Config":
        path = Path(path)
        if not path.exists():
            for other in sorted(path.parent.glob("sozlama*.ini*")):  # brauzer «sozlama (1).ini» deb saqlagan bo'lishi mumkin
                raise SetupError(f"{path.name} topilmadi, lekin papkada «{other.name}» bor. Uning nomini {path.name} ga "
                                 "o'zgartiring.")
            raise SetupError(f"{path.name} topilmadi. Paneldagi «Robotni ulash» bo'limidan yuklab oling va robot "
                             "papkasiga qo'ying.")
        ini = configparser.ConfigParser(interpolation=None)
        try:
            ini.read_string(path.read_text(encoding="utf-8-sig"))
        except (configparser.Error, UnicodeDecodeError) as e:
            raise SetupError(f"sozlama.ini buzilgan. Uni paneldan qaytadan yuklab oling. ({type(e).__name__})") from None
        read = lambda part, name: ini.get(part, name, fallback="").strip()
        key = read("hosting", "kalit").lower()
        url = _robot_url(read("hosting", "manzil"))
        if not re.fullmatch(r"[0-9a-f]{64}", key):
            raise SetupError("sozlama.ini dagi kalit to'liq emas. Faylni paneldan qaytadan yuklab oling.")
        return cls(url, key, read("mt5", "yol"), read("mt5", "belgi"), read("mt5", "haqiqiy_hisob").lower() in YES,
                   path.resolve().parent)


def _robot_url(raw: str) -> str:
    if not raw:
        raise SetupError("sozlama.ini da hosting manzili yo'q. Faylni paneldan qaytadan yuklab oling.")
    parts = urlsplit(raw)
    local = parts.hostname in ("localhost", "127.0.0.1")
    if parts.scheme != "https" and not (parts.scheme == "http" and local):
        raise SetupError("sozlama.ini dagi manzil https:// bilan boshlanishi kerak, masalan https://saytingiz.uz/robot")
    folder = parts.path
    if folder.endswith(".php"):
        folder = folder.rsplit("/", 1)[0]
    return f"{parts.scheme}://{parts.netloc}{folder.rstrip('/')}/robot.php"
