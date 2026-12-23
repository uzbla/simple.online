"""Paneldan so'ralgan testlar. Robot savdo qilib turgan paytda fonda bajariladi."""
from __future__ import annotations

import logging
import threading
from pathlib import Path

from . import history
from .backtest import run_many
from .bars import Market
from .brokers.base import BrokerError
from .settings import Settings

log = logging.getLogger("oltin_robot")


class Tester:
    """MT5 dan tarixni asosiy ip oladi (har siklda bitta bo'lak), hisob esa alohida jarayonlarda ketadi."""

    def __init__(self, path: str | Path, publish):
        self.path, self.publish = Path(path), publish
        self.progress: dict | None = None  # panelda ko'rsatiladi
        self._loader = None
        self._worker: threading.Thread | None = None
        self._stop = threading.Event()

    @property
    def loading(self) -> bool:
        return self._loader is not None

    @property
    def busy(self) -> bool:
        return self.loading or (self._worker is not None and self._worker.is_alive())

    def start(self, broker, keys: list[str], settings: Settings, balance: float) -> None:
        self._stop.clear()
        self.progress = {"state": "tarix", "done": 0, "total": len(keys), "bars": 0, "text": ""}
        self._loader = self._load(broker, keys, settings, balance)

    def stop(self) -> None:
        self._stop.set()
        if self.loading:
            self._loader = None
            self._show(state="to'xtatildi")

    def advance(self) -> None:
        """Asosiy ip har siklda chaqiradi."""
        if not self.loading:
            return
        try:
            self._show(bars=next(self._loader))
        except StopIteration:
            self._loader = None
        except BrokerError as e:
            self._loader = None
            self._show(state="xato", text=str(e))

    def _show(self, **changes) -> None:
        self.progress = {**self.progress, **changes}

    def _load(self, broker, keys, settings, balance):
        m5 = yield from broker.history_parts("M5")
        h1 = yield from broker.history_parts("H1")
        meta = {"symbol": broker.symbol.name, "costs": broker.costs(m5)}
        self._show(state="hisoblanmoqda", bars=len(m5))
        self._worker = threading.Thread(target=self._work, args=(Market(m5, h1), meta, keys, settings, balance), daemon=True)
        self._worker.start()

    def _work(self, market: Market, meta: dict, keys, settings: Settings, balance: float) -> None:
        try:
            history.save(self.path, market, meta)
            jobs = run_many(self.path, keys, settings, balance=balance)
            for done, (_, report) in enumerate(jobs, 1):
                self.publish(report)
                self._show(done=done)
                if self._stop.is_set():
                    jobs.close()
                    break
            self._show(state="tugadi" if self.progress["done"] == len(keys) else "to'xtatildi")
        except Exception as e:
            log.exception("test")
            self._show(state="xato", text=f"{type(e).__name__}: {e}")
