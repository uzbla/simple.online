"""Testlar uchun: hosting papkasining nusxasini haqiqiy PHP serverda ishga tushiradi."""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import time
from pathlib import Path

HOSTING = Path(__file__).resolve().parents[2] / "hosting"
PAROL = "juda-uzun-parol-1"


class Javob:
    def __init__(self, status, headers, body):
        self.status, self.headers, self.body = status, headers, body

    @property
    def text(self):
        return self.body.decode("utf-8", "replace")

    @property
    def json(self):
        return json.loads(self.body)


class PanelServer:
    def __init__(self, folder: Path, hosting: Path = HOSTING, php: tuple = (), umask: int = -1):
        self.root = folder / "robot"
        shutil.copytree(hosting, self.root, ignore=shutil.ignore_patterns("*.sqlite*", "baza.php"))
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.log = open(folder / "php.log", "w+")
        self.proc = subprocess.Popen(
            ["php", *php, "-d", "display_errors=0", "-d", "log_errors=1", "-S", f"127.0.0.1:{self.port}", "-t", str(folder)],
            stdout=self.log, stderr=self.log, env={**os.environ, "PHP_CLI_SERVER_WORKERS": "4"}, start_new_session=True,
            umask=umask)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", self.port), 0.2).close()
                break
            except OSError:
                time.sleep(0.05)
        self.url = f"http://127.0.0.1:{self.port}/robot"

    def stop(self):
        import signal

        os.killpg(self.proc.pid, signal.SIGTERM)  # faqat o'zimiz ochgan guruh
        self.proc.wait(5)
        self.log.close()

    def php_errors(self) -> str:
        self.log.flush()
        lines = Path(self.log.name).read_text().splitlines()
        return "\n".join(x for x in lines if "PHP " in x and "Development Server" not in x)

    def db(self):
        import sqlite3

        return sqlite3.connect(next((self.root / "data").glob("*.sqlite")))


class Brauzer:
    """Cookie saqlaydigan oddiy brauzer."""

    def __init__(self, server: PanelServer):
        self.server, self.cookies, self.csrf = server, {}, None

    def request(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=20)
        h = dict(headers or {})
        if self.cookies:
            h["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        c.request(method, f"/robot/{path}", body, h)
        r = c.getresponse()
        data = r.read()
        self.set_cookie = r.headers.get_all("Set-Cookie") or []
        for line in self.set_cookie:
            name, value = line.split(";")[0].split("=", 1)
            if value in ("", "deleted"):
                self.cookies.pop(name, None)
            else:
                self.cookies[name] = value
        c.close()
        return Javob(r.status, r.headers, data)

    def get(self, path):
        return self.request("GET", path)

    def form(self, **fields):
        from urllib.parse import urlencode

        r = self.request("POST", "index.php", urlencode(fields), {"Content-Type": "application/x-www-form-urlencoded"})
        self.load()
        return r

    def load(self):
        page = self.get("index.php")
        found = re.search(r'data-csrf="([0-9a-f]+)"', page.text)
        self.csrf = found.group(1) if found else None
        return page

    def install(self, parol=PAROL):
        return self.form(amal="ornatish", parol=parol, parol2=parol)

    def login(self, parol=PAROL):
        return self.form(amal="kirish", parol=parol)

    def do(self, amal, csrf=True, **data):
        headers = {"Content-Type": "application/json"}
        if csrf:
            headers["X-CSRF"] = self.csrf or ""
        return self.request("POST", "api.php", json.dumps({"amal": amal, **data}), headers)

    def holat(self, rev=0, event=0):
        r = self.get(f"api.php?q=holat&rev={rev}&event={event}")
        assert r.status == 200, r.text
        return r.json


class SoxtaRobot:
    """Protokolning mustaqil (test uchun) nusxasi."""

    def __init__(self, server, key, journal="a" * 16):
        self.server, self.key, self.journal = server, key, journal
        self.brauzer = Brauzer(server)

    def sign(self, who, t, n, d, key=None):
        return hmac.new((key or self.key).encode(), f"{who}|{t}|{n}|{d}".encode(), hashlib.sha256).hexdigest()

    def envelope(self, data, t=None, n=None):
        d = json.dumps({"journal": self.journal, **data})
        t, n = int(time.time()) if t is None else t, n or secrets.token_hex(16)
        return {"t": t, "n": n, "d": d, "s": self.sign("robot", t, n, d)}

    def post(self, envelope):
        return self.brauzer.request("POST", "robot.php", json.dumps(envelope), {"Content-Type": "application/json"})

    def send(self, **data):
        e = self.envelope(data)
        r = self.post(e)
        assert r.status == 200, (r.status, r.text)
        out = r.json
        assert out["n"] == e["n"]
        assert hmac.compare_digest(out["s"], self.sign("panel", out["t"], out["n"], out["d"]))
        return json.loads(out["d"])


KATALOG = {
    "version": "v1",
    "strategies": [{"sid": 1, "name": "EMA", "group": "A", "tfs": ["H1", "H4"], "rule": "r", "plan": "p"},
                   {"sid": 28, "name": "Osiyo", "group": "C", "tfs": ["M15"], "rule": "r", "plan": "p"}],
    "groups": {"A": "Trend", "C": "Yorib o'tish"},
    "keys": ["1:H1", "1:H4", "28:M15"],
    "fields": [{"key": "risk_pct", "kind": "son", "lo": 0.1, "hi": 2.0, "step": 0.05, "default": 0.5, "label": "Risk",
                "group": "Risk", "hint": "", "unit": "%"},
               {"key": "loss_streak", "kind": "butun", "lo": 2, "hi": 6, "step": 1, "default": 3, "label": "Ketma-ket",
                "group": "Limitlar", "hint": "", "unit": "ta"},
               {"key": "news_filter", "kind": "belgi", "lo": 0, "hi": 0, "step": 0, "default": True, "label": "Yangilik",
                "group": "Filtrlar", "hint": "", "unit": ""}],
    "defaults": {"risk_pct": 0.5, "loss_streak": 3, "news_filter": True, "strategies": []},
}


def savdo(id=1, state="ochiq", **kw):
    return {"id": id, "sid": 1, "tf": "H1", "side": 1, "state": state, "created": 1_766_000_000, "opened": 1_766_000_000,
            "closed": None,
            "entry": 4300.5, "sl": 4290.0, "sl0": 4290.0, "tp": 4320.0, "tp1": None, "lots": 0.05, "risk_usd": 52.5,
            "risk_pct": 0.52, "result_usd": 0.0, "result_r": 0.0, "reason": "", "note": "", "legs": []} | kw
