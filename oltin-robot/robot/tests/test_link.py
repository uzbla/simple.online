"""Robot va hosting aloqasi: xatolar foydalanuvchiga tushunarli tilda aytilishi kerak."""
import json
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from panel_server import Brauzer, PanelServer

from oltin_robot.link import Link, LinkError


@pytest.fixture
def yolgon():
    """Istalgan javobni qaytaradigan soxta sayt."""
    javob = {"code": 200, "body": b"", "headers": {}, "sorovlar": []}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            javob["sorovlar"].append((dict(self.headers), body))
            time.sleep(javob.get("kutish", 0))
            out = javob["body"](body) if callable(javob["body"]) else javob["body"]
            self.send_response(javob["code"])
            for k, v in javob["headers"].items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    javob["link"] = Link(f"http://127.0.0.1:{s.server_port}/robot.php", "a" * 64, timeout=2)
    yield javob
    s.shutdown()
    s.server_close()


def xato(link):
    with pytest.raises(LinkError) as e:
        link.exchange({"journal": "a" * 16, "status": {}})
    return str(e.value)


@pytest.mark.skipif(shutil.which("php") is None, reason="PHP o'rnatilmagan")
def test_haqiqiy_php_bilan(tmp_path):
    s = PanelServer(tmp_path)
    try:
        b = Brauzer(s)
        b.install()
        kalit = b.get("api.php?q=sozlama_ini").text.split("kalit = ")[1][:64]
        link = Link(f"{s.url}/robot.php", kalit)
        r = link.exchange({"journal": "a" * 16, "status": {"matn": "O‘zbekiston «oltin» 100% \ud83d", "son": float("nan")}})
        assert r["commands"] == [] and r["poll"] > 0
        holat = b.holat()["status"]
        assert holat["matn"].startswith("O‘zbekiston «oltin» 100%") and holat["son"] is None
        assert "Kalit" in xato(Link(f"{s.url}/robot.php", "b" * 64))
        orqada = Link(f"{s.url}/robot.php", kalit, clock=lambda: time.time() - 7200)
        with pytest.raises(LinkError) as e:
            orqada.exchange({"journal": "a" * 16, "status": {}})
        assert e.value.clock and "120 daqiqa orqada" in str(e.value)
        assert "topilmadi" in xato(Link(f"{s.url}/yoq/robot.php", kalit))
        assert s.php_errors() == ""
    finally:
        s.stop()


def test_bepul_hosting_html_qaytarsa(yolgon):
    yolgon["body"] = b"<html><script src='/aes.js'></script><noscript>Enable JavaScript</noscript></html>"
    matn = xato(yolgon["link"])
    assert "HTML" in matn and "bepul" in matn.lower()


@pytest.mark.parametrize("kod, soz", [(403, "himoya"), (500, "ichki xato"), (503, "band"), (404, "topilmadi")])
def test_http_xatolari(yolgon, kod, soz):
    yolgon["code"], yolgon["body"] = kod, b"<html>Error</html>"
    assert soz in xato(yolgon["link"]).lower()


def test_boshqa_manzilga_yonaltirsa_aytadi(yolgon):
    yolgon["code"], yolgon["headers"] = 301, {"Location": "https://www.boshqa.example/robot/robot.php"}
    matn = xato(yolgon["link"])
    assert "https://www.boshqa.example/robot" in matn and len(yolgon["sorovlar"]) == 1


def test_javob_kechiksa_va_sayt_yoq_bolsa(yolgon):
    yolgon["kutish"] = 3
    assert "javob bermadi" in xato(yolgon["link"])
    assert "ulanib bo'lmadi" in xato(Link("http://127.0.0.1:9/robot.php", "a" * 64, timeout=2))


def test_sayt_nomi_xato_yozilgan_bolsa(monkeypatch):
    monkeypatch.setenv("no_proxy", "*")
    assert "sayt topilmadi" in xato(Link("https://bunday-sayt-yoq.invalid/robot.php", "a" * 64, timeout=5)).lower()


def test_soxta_javob_qabul_qilinmaydi(yolgon):
    link = yolgon["link"]

    def yasa(imzo_kalit, kim="panel", nonce=None):
        def f(body):
            e = json.loads(body)
            d, t, n = json.dumps({"commands": [{"name": "hammasini_yop"}]}), int(time.time()), nonce or e["n"]
            return json.dumps({"t": t, "n": n, "d": d, "s": Link("http://x", imzo_kalit)._sign(kim, t, n, d)}).encode()
        return f

    yolgon["body"] = yasa("a" * 64)
    assert link.exchange({"journal": "a" * 16})["commands"][0]["name"] == "hammasini_yop"
    for soxta in (yasa("b" * 64), yasa("a" * 64, kim="robot"), yasa("a" * 64, nonce="0" * 32)):
        yolgon["body"] = soxta
        assert "imzo" in xato(link).lower()


def test_foydalanuvchi_haqida_ortiqcha_malumot_yuborilmaydi(yolgon):
    yolgon["body"] = b"{}"
    xato(yolgon["link"])
    headers, body = yolgon["sorovlar"][0]
    assert headers["User-Agent"].startswith("OltinRobot/") and "Python" not in headers["User-Agent"]
    assert "a" * 64 not in body.decode()  # kalitning o'zi hech qachon yuborilmaydi
