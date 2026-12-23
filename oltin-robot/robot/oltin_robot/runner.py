"""Asosiy sikl: har soniyada bir marta bozorni ko'radi, paneldan kelganini bajaradi, holatini aytadi.

MT5 kutubxonasi bir vaqtda faqat bitta ipdan chaqirilishi mumkin, shuning uchun brokerga
tegadigan hamma ish shu yerda, bitta ipda.
"""
from __future__ import annotations

import logging
import queue
import time

from . import VERSION
from .backtest import COMBINED
from .brokers.base import BrokerError
from .brokers.mt5 import NO_PRICE, SetupError
from .catalog import ALL_KEYS
from .engine import Engine
from .live import LiveSignals
from .sessions import day_plan, market_open, session_name
from .settings import FIELDS, Settings

CHECK_EVERY = 5  # MT5 holati tekshiriladigan oraliq, soniya
SYMBOL_EVERY = 600
RECONNECT_EVERY = 20
QUIET_AFTER = 180  # shuncha soniya yangi narx kelmasa, savdo ochilmaydi
COMMAND_LIFE = 600  # bundan eski buyruq bajarilmaydi
KEEP_DONE = 50

log = logging.getLogger("oltin_robot")


def describe_changes(old: Settings, new: Settings) -> list[str]:
    """Jurnal uchun: qaysi sozlama nimadan nimaga o'zgardi."""
    show = lambda x: ("yoqilgan" if x else "o'chirilgan") if isinstance(x, bool) else f"{x:g}"
    out = [f"{f.label}: {show(getattr(old, f.key))} → {show(getattr(new, f.key))}"
           for f in FIELDS if getattr(old, f.key) != getattr(new, f.key)]
    for word, a, b in (("yoqildi", new, old), ("o'chirildi", old, new)):
        keys = [k for k in a.strategies if k not in b.strategies]
        if keys:
            out.append(f"strategiya {word}: {', '.join(keys)}")
    return out


class Runner:
    def __init__(self, broker, store, sync, tester, *, signals=None, news=None, mt5_path: str = "", clock=time.monotonic):
        self.broker, self.store, self.sync, self.tester, self.news = broker, store, sync, tester, news
        self.signals = signals or LiveSignals(broker)
        self.mt5_path, self.clock = mt5_path, clock
        saved = store.get("panel", {})
        settings, self._notes = Settings.load(saved.get("values", {}))
        self.engine = Engine(broker, self.signals, store, settings, news, bool(saved.get("running")))
        sync.settings_version = saved.get("version")
        past = store.get("commands", {})
        self._done: dict[str, list] = past["done"] if past.get("panel") == sync.link.fingerprint else {}
        self._pending: dict[int, dict] = {}
        self._checked = self._symbol_at = self._tried = float("-inf")
        self._problems: list[str] = []
        self._lost_trades = 0
        self._seen: dict = {"account": None, "price": None}
        self._told: str | None = None
        self._log("tizim", f"Robot ishga tushdi, versiya {VERSION}")
        self.sync.status = self._describe([]) | {"state": "yoqilmoqda"}

    def _log(self, level: str, text: str) -> None:
        self.store.log(level, text, self.broker.now())

    # --- bitta sikl -------------------------------------------------------------------

    def cycle(self) -> None:
        self._receive()
        try:
            trouble = self._work()
        except (BrokerError, SetupError) as e:
            trouble = [self._reconnect(e)]
        except Exception as e:  # bitta xato butun robotni o'chirmasin: SL brokerda turibdi, lekin kuzatuv davom etsin
            text = f"Ichki xato: {type(e).__name__}: {e}"
            if text != self._told:
                log.exception("asosiy sikl")
            trouble = [text]
        self._drop_old_commands()
        self._tell(trouble[0] if trouble else None)
        before, self.sync.status = self.sync.status["state"], self._describe(trouble)
        if self.sync.status["state"] != before:
            self.sync.wake.set()  # muhim o'zgarish panelga darhol yetsin

    def _work(self) -> list[str]:
        t, e = self.clock(), self.engine
        fresh = t - self._checked >= CHECK_EVERY
        if fresh:
            self._problems = self.broker.problems()
        if t - self._symbol_at >= SYMBOL_EVERY:
            self.broker.refresh_symbol()
            self._symbol_at = t
        account = self.broker.account()  # boshqa hisob ochilgan bo'lsa, shu yerda to'xtaydi
        self._run_commands()
        trouble = list(self._problems)
        if self.sync.clock_wrong:  # savdo soatlari kompyuter soatidan hisoblanadi
            trouble.append(self.sync.error)
        tick = self._tick()
        try:
            self.signals.refresh(e.settings)
        except BrokerError as error:
            trouble.append(str(error))
        e.obstacle = trouble[0] if trouble else self._quiet(tick)
        e.step()
        if fresh:
            self._lost_trades = len(e.strangers())
            if self.broker.synced and self.store.get("offset") != self.broker.offset:
                self.store.set("offset", self.broker.offset)
        self._checked = t if fresh else self._checked
        self.tester.advance()
        self._seen = {
            "account": {"balance": account.balance, "equity": account.equity, "currency": account.currency,
                        "demo": account.demo, "server": account.server},
            "price": tick and {"bid": tick.bid, "ask": tick.ask, "spread": round(tick.spread, 5),
                               "symbol": self.broker.symbol.name},
        }
        return trouble

    def _tick(self):
        try:
            return self.broker.tick()
        except BrokerError as e:
            if e.code != NO_PRICE:
                raise
            return None

    def _quiet(self, tick) -> str | None:
        if tick is None or not self.broker.synced:
            return "yangi narx kutilmoqda"
        silence = self.broker.silence()
        return f"broker {silence / 60:.0f} daqiqadan beri yangi narx yubormayapti" if silence > QUIET_AFTER else None

    def _reconnect(self, error: Exception) -> str:
        """MT5 yopilib qolgan bo'lsa, uni qayta ochib ulanadi."""
        t = self.clock()
        if getattr(error, "code", 0) < 0 and t - self._tried >= RECONNECT_EVERY:
            self._tried = t
            try:
                self.broker.connect(self.mt5_path)
            except (BrokerError, SetupError) as e:
                return str(e)
        return str(error)

    def _tell(self, trouble: str | None) -> None:
        """Muammo paydo bo'lganda va yo'qolganda jurnalga bir marta yozadi."""
        if trouble != self._told:
            self._told = trouble
            self._log(*("xato", trouble) if trouble else ("tizim", "Muammo bartaraf bo'ldi, robot ishini davom ettirdi"))

    # --- paneldan kelganlar ---------------------------------------------------------------

    def _receive(self) -> None:
        while True:
            try:
                kind, x = self.sync.inbox.get_nowait()
            except queue.Empty:
                return
            if kind == "settings":
                self._apply(x)
            elif str(x["id"]) in self._done:  # bajarilgan, lekin javobi panelga yetmagan
                self.sync.ack(x["id"], *self._done[str(x["id"])])
            else:
                self._pending[x["id"]] = x

    def _apply(self, x: dict) -> None:
        e = self.engine
        settings, self._notes = Settings.load(x["values"])
        changes = describe_changes(e.settings, settings)
        if changes:
            self._log("tizim", "Sozlama o'zgardi. " + "; ".join(changes))
        if x["running"] != e.running:
            self._log("tizim", "Robot paneldan " + ("ishga tushirildi" if x["running"] else
                                                    "to'xtatildi, ochiq savdolar kuzatib boriladi"))
        e.settings, e.running = settings, x["running"]
        self.store.set("panel", x)
        self.sync.settings_version = x["version"]

    def _age(self, c: dict) -> float:
        return c["age"] + time.monotonic() - c["received"]

    def _drop_old_commands(self) -> None:
        for c in [c for c in self._pending.values() if self._age(c) > COMMAND_LIFE]:
            self._finish(c, False, "Buyruq eskirgan: MT5 bilan aloqa bo'lmagani uchun vaqtida bajarilmadi")

    def _run_commands(self) -> None:
        for _, c in sorted(self._pending.items()):
            if self._age(c) <= COMMAND_LIFE:
                self._finish(c, *self._execute(c["name"], c["args"]))

    def _finish(self, c: dict, ok: bool, text: str) -> None:
        """Avval yozadi, keyin javob beradi: robot o'chib yonsa ham buyruq ikkinchi marta bajarilmaydi."""
        self._done[str(c["id"])] = [ok, text]
        self._done = dict(list(self._done.items())[-KEEP_DONE:])
        self.store.set("commands", {"panel": self.sync.link.fingerprint, "done": self._done})
        self._pending.pop(c["id"], None)
        self.sync.ack(c["id"], ok, text)

    def _execute(self, name: str, args: dict) -> tuple[bool, str]:
        e = self.engine
        if name == "yop":
            if not e.close_trade(args["savdo"], "Paneldan yopildi"):
                return False, "Bu savdo allaqachon yopilgan"
            if any(t.id == args["savdo"] for t in e.trades):
                return False, "Savdo hali yopilmadi (bozor yopiq bo'lishi mumkin), robot qayta urinib turadi"
            return True, "Savdo yopildi"
        if name == "hammasini_yop":
            e.close_everything("Paneldan yopildi")
            left = len(e.trades) + len(e.strangers())
            if left:
                return False, f"{left} ta savdo hali yopilmadi (bozor yopiq bo'lishi mumkin), robot qayta urinib turadi"
            return True, "Hamma savdo yopildi"
        if name == "test":
            if self.tester.busy:
                return False, "Boshqa test ketmoqda. Tugashini kuting yoki uni to'xtating"
            keys = [k for k in args["kalitlar"] if k in ALL_KEYS or k == COMBINED]
            self.tester.start(self.broker, keys, e.settings, self.broker.account().balance)
            return True, f"Test boshlandi: {len(keys)} ta"
        if name == "test_toxtat":
            self.tester.stop()
            return True, "Test to'xtatildi"
        return False, "Robot bu buyruqni bilmaydi. Robot papkasini ham yangilang"

    # --- panel uchun holat ---------------------------------------------------------------------

    def _describe(self, trouble: list[str]) -> dict:
        e, now = self.engine, self.broker.now()
        day = day_plan(now)
        block = None if trouble else e.block
        if trouble:
            state = "xato"
        elif not e.running:
            state = "toxtatilgan"
        elif e.halt:
            state = "limit"
        else:
            state = "kutmoqda" if block else "ishlayapti"
        reasons = [*trouble, e.halt and e.halt.reason, block]
        if self._lost_trades:
            reasons.append(f"MT5 da robot ochgan, lekin jurnalida yo'q {self._lost_trades} ta savdo bor. Robot ularni "
                           "kuzatmaydi: MT5 da o'zingiz yoping yoki «Hammasini yopish» tugmasini bosing")
        return {
            "ts": now, "version": VERSION, "state": state, "reasons": [r for r in reasons if r], "running": e.running,
            **self._seen,
            "session": session_name(now), "market_open": bool(market_open(now)), "day": day,
            "risk": e.book.status(e.settings) | {"risk_pct": e.book.risk_pct(e.settings, now)},
            "settings": {"version": self.sync.settings_version, "values": e.settings.dump(), "notes": self._notes},
            "news": self.news and {"ready": self.news.ready(now), "events": self.news.listing(day)[:12]},
            "open": [{"id": t.id, "profit": round(sum(x.profit for x in t.legs), 2)} for t in e.trades if t.state == "ochiq"],
            "test": self.tester.progress,
        }
