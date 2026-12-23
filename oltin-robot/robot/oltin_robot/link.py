"""Hosting bilan aloqa.

Har bir xabar maxfiy kalit bilan imzolanadi, kalitning o'zi hech qachon yuborilmaydi.
Aloqa bo'lmasa, sababi va nima qilish kerakligi oddiy tilda aytiladi.
"""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import math
import secrets
import socket
import ssl
import time
import urllib.error
import urllib.request
from urllib.parse import urljoin

from . import VERSION

MAX_ANSWER = 5_000_000
HTML = ("Hosting javob o'rniga HTML sahifa qaytardi. Bepul hostinglarda (masalan, InfinityFree) robotlarni to'sadigan "
        "himoya bo'ladi, ularda panel ishlamaydi. Oddiy pullik hosting kerak.")
CODES = {
    403: "Hosting himoyasi (mod_security, Cloudflare yoki shunga o'xshash) robotni to'sdi. Hosting yordam xizmatidan "
         "robot.php manziliga ruxsat berishni so'rang.",
    404: "Hostingda robot.php topilmadi. Panel fayllari joyidami va sozlama.ini dagi manzil to'g'rimi, tekshiring.",
    429: "Hosting so'rovlar sonini chekladi, birozdan keyin qayta urinaman.",
    500: "Hostingda ichki xato chiqdi. Panelni brauzerda oching, sababi o'sha yerda yozilgan bo'ladi.",
    503: "Hosting vaqtincha band, birozdan keyin qayta urinaman.",
    508: "Hosting resurs chegarasi to'lgan, birozdan keyin qayta urinaman.",
}


class LinkError(Exception):
    """Aloqa bo'lmadi. Matni foydalanuvchiga ko'rsatiladi."""

    def __init__(self, text: str, clock: bool = False):
        super().__init__(text)
        self.clock = clock  # sababi: kompyuter soati noto'g'ri


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Yo'naltirishda POST so'rov GET ga aylanib qoladi, shuning uchun to'g'ri manzilni aytib to'xtaymiz."""

    def redirect_request(self, *args, **kw):
        return None


def _plain(x):
    """JSON ga sig'maydigan qiymatlarni almashtiradi: NaN o'rniga null, numpy soni o'rniga oddiy son."""
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, float):
        return float(x) if math.isfinite(x) else None
    return x.item() if hasattr(x, "item") else x


class Link:
    def __init__(self, url: str, key: str, timeout: float = 20, clock=time.time):
        self.url, self.timeout, self.clock = url, timeout, clock
        self._key = key
        self._opener = urllib.request.build_opener(_NoRedirect)

    @property
    def fingerprint(self) -> str:
        """Kalitni oshkor qilmaydigan belgi: panel almashganini bilish uchun."""
        return hashlib.sha256(f"belgi|{self._key}".encode()).hexdigest()[:12]

    def _sign(self, who: str, t: int, n: str, d: str) -> str:
        return hmac.new(self._key.encode(), f"{who}|{t}|{n}|{d}".encode(), hashlib.sha256).hexdigest()

    def exchange(self, data: dict) -> dict:
        d = json.dumps(_plain(data), ensure_ascii=False).encode("utf-8", "replace").decode()
        t, n = int(self.clock()), secrets.token_hex(16)
        body = json.dumps({"t": t, "n": n, "d": d, "s": self._sign("robot", t, n, d)}).encode()
        code, location, raw = self._post(body)
        try:
            answer = json.loads(raw)
        except ValueError:
            answer = None
        if isinstance(answer, dict) and "xato" in answer:
            raise self._refusal(answer, t)
        if 300 <= code < 400:
            place = urljoin(self.url, location or "").rsplit("/", 1)[0]
            raise LinkError(f"Sayt boshqa manzilga yo'naltiryapti. sozlama.ini faylida shunday yozing: manzil = {place}")
        if code != 200:
            raise LinkError(CODES.get(code, f"Hosting {code} xatosini qaytardi."))
        if not isinstance(answer, dict):
            raise LinkError(HTML if raw.strip() else "Hosting bo'sh javob qaytardi. Panelni brauzerda ochib ko'ring.")
        return self._verified(answer, n)

    def _post(self, body: bytes) -> tuple[int, str | None, bytes]:
        request = urllib.request.Request(self.url, body, {"Content-Type": "application/json",
                                                          "User-Agent": f"OltinRobot/{VERSION}"})
        try:
            with self._opener.open(request, timeout=self.timeout) as r:
                return r.status, None, r.read(MAX_ANSWER)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.headers.get("Location"), e.read(MAX_ANSWER)
        except (OSError, http.client.HTTPException) as e:
            raise LinkError(self._explain(getattr(e, "reason", e))) from None

    def _explain(self, reason) -> str:
        if isinstance(reason, TimeoutError):
            return f"Hosting {self.timeout:g} soniyada javob bermadi."
        if isinstance(reason, ssl.SSLError):
            return "Saytning SSL sertifikati yaroqsiz. Hostingda SSL ni yoqing (cPanel > SSL/TLS Status) va kutib turing."
        if isinstance(reason, socket.gaierror):
            return "Sayt topilmadi. Internet bormi va sozlama.ini dagi manzil to'g'rimi, tekshiring."
        return f"Hostingga ulanib bo'lmadi: {reason}"

    @staticmethod
    def _refusal(answer: dict, t: int) -> LinkError:
        there = answer.get("server_time")
        if answer["xato"] == "vaqt" and isinstance(there, int):
            minutes = round((t - there) / 60)
            side = "oldinda" if minutes > 0 else "orqada"
            return LinkError(f"Kompyuter soati {abs(minutes)} daqiqa {side}. Windows'da Settings > Time & language > "
                             "Date & time bo'limida vaqtni avtomatik qiling.", clock=True)
        return LinkError(str(answer.get("matn") or answer["xato"]))

    def _verified(self, answer: dict, n: str) -> dict:
        """Javob haqiqatan panelniki va aynan shu so'rovga ekanini tekshiradi: imzoga so'rovning n belgisi ham kiradi."""
        d = answer.get("d")
        if isinstance(d, str):
            expected = self._sign("panel", answer.get("t"), n, d)
            if hmac.compare_digest(expected.encode(), str(answer.get("s")).encode()):
                return json.loads(d)
        raise LinkError("Javobdagi imzo mos kelmadi. sozlama.ini faylini paneldan qaytadan yuklab oling.")
