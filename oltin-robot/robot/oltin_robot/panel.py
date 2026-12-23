"""Panel bilan almashinuv: holat va jurnal yuboriladi, sozlama va buyruqlar olinadi.

Alohida ipda ishlaydi va MT5 ga tegmaydi: hosting sekin yoki o'chiq bo'lsa ham savdo kutib qolmaydi.
"""
from __future__ import annotations

import hashlib
import json
import logging
import queue
import secrets
import threading
import time
from itertools import islice

from .catalog import ALL_KEYS, GROUPS, STRATEGIES
from .link import LinkError
from .settings import Settings, schema

ROWS = 200  # bir so'rovda ko'pi bilan shuncha savdo va shuncha hodisa
REPORTS = 10
RETRY = 10.0  # aloqa bo'lmasa, shuncha soniyadan keyin qayta uriniladi
QUIET_FAILS = 3  # bir-ikki marta uzilish jurnalga yozilmaydi

log = logging.getLogger("oltin_robot")


def catalog() -> dict:
    """Panel ko'rsatadigan hamma narsa: strategiyalar va sozlama maydonlari."""
    body = {
        "strategies": [{"sid": s.sid, "name": s.name, "group": s.group, "tfs": s.tfs, "rule": s.rule, "plan": s.plan,
                        "regime": s.regime, "sides": s.sides} for s in STRATEGIES.values()],
        "groups": GROUPS, "keys": ALL_KEYS, "fields": schema(), "defaults": Settings().dump(),
    }
    return {"version": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:12]} | body


class PanelSync:
    def __init__(self, link, store):
        self.link, self.store = link, store
        self.inbox: queue.Queue = queue.Queue()  # asosiy ip uchun: ("settings", …) va ("command", …)
        self.status: dict = {}  # asosiy ip har siklda yangisini qo'yadi
        self.settings_version: str | None = None
        self.error: str | None = None
        self.clock_wrong = False
        self.wake = threading.Event()
        self.journal = store.get("journal")
        if self.journal is None:
            self.journal = secrets.token_hex(8)
            store.set("journal", self.journal)
        self._catalog = catalog()
        self._send_catalog = False
        self._cursor: dict | None = None  # panelda nima borligini panelning o'zi aytadi
        self._lock = threading.Lock()
        self._acks: dict[int, dict] = {}
        self._reports: dict[str, dict] = {}
        self._fails, self._told = 0, False

    # --- asosiy ip chaqiradi ------------------------------------------------------

    def ack(self, command_id: int, ok: bool, text: str) -> None:
        with self._lock:
            self._acks[command_id] = {"id": command_id, "ok": ok, "text": text}
        self.wake.set()

    def add_report(self, report: dict) -> None:
        with self._lock:
            self._reports[report["key"]] = report

    # --- aloqa ipi ------------------------------------------------------------------

    def run(self, stopped: threading.Event) -> None:
        while not stopped.is_set():
            try:
                delay = self.exchange_once()
            except Exception as e:  # aloqa ipi jimgina o'lib qolmasin
                log.exception("panel bilan almashinuv")
                self._lost(f"Ichki xato: {type(e).__name__}: {e}")
                delay = RETRY
            self.wake.wait(delay)
            self.wake.clear()
        self.store.close()

    def exchange_once(self) -> float:
        """Bitta almashinuv. Keyingisigacha necha soniya kutishni qaytaradi."""
        with self._lock:
            acks, reports = dict(self._acks), dict(islice(self._reports.items(), REPORTS))
        trades = self.store.trades_after(self._cursor["trades"], ROWS) if self._cursor else []
        events = self.store.events_after(self._cursor["events"], ROWS) if self._cursor else []
        data = {"journal": self.journal, "status": self.status, "settings_version": self.settings_version,
                "acks": list(acks.values()), "reports": list(reports.values()), "trades": trades, "events": events}
        if self._send_catalog:
            data["catalog"] = self._catalog
        try:
            answer = self.link.exchange(data)
        except LinkError as e:
            self._lost(str(e), e.clock)
            return RETRY
        with self._lock:
            for sent, box in ((acks, self._acks), (reports, self._reports)):
                for k, x in sent.items():
                    if box.get(k) is x:
                        del box[k]
            waiting = bool(self._reports)
        first, self._cursor = self._cursor is None, answer["cursor"]
        self._send_catalog = answer["catalog"] != self._catalog["version"]
        self._found()
        if "settings" in answer:
            self.inbox.put(("settings", answer["settings"]))
        for c in answer["commands"]:
            self.inbox.put(("command", {**c, "received": time.monotonic()}))
        more = first or waiting or self._send_catalog or len(trades) == ROWS or len(events) == ROWS
        return 0.2 if more else float(answer["poll"])

    def _lost(self, text: str, clock: bool = False) -> None:
        self._fails += 1
        self.error, self.clock_wrong = text, clock
        if not self._told and (self._cursor is None or clock or self._fails >= QUIET_FAILS):
            self._told = True
            self.store.log("ogoh", f"Panel bilan aloqa yo'q. {text}")

    def _found(self) -> None:
        if self._told:
            self.store.log("tizim", "Panel bilan aloqa tiklandi")
        self._fails, self._told, self.error, self.clock_wrong = 0, False, None, False
