"""Buyruqlar: ishga (savdo), tayyorla (birinchi ochilishga tayyorlash), tekshir (hammasi joyidami), yukla (tarix),
test (strategiyalarni tarixda sinash)."""
from __future__ import annotations

import argparse
import contextlib
import logging
import os
import queue
import sqlite3
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import VERSION, history
from .backtest import COMBINED, run_many
from .bars import Market
from .brokers.base import BrokerError
from .brokers.mt5 import MT5Broker, SetupError
from .catalog import ALL_KEYS
from .config import Config
from .link import Link, LinkError
from .news import Calendar, download
from .panel import PanelSync
from .runner import Runner
from .selfcheck import Checklist, check_mt5, trial_trade
from .sessions import market_open
from .settings import Settings
from .store import Store
from .tester import Tester

SETUP = 2  # sozlashda xato: odam tuzatmaguncha qayta urinishdan foyda yo'q (3-ishga-tushirish.bat shunga qaraydi)
VERDICTS = {"otdi": "O'TDI", "otmadi": "o'tmadi", "kam": "savdo kam"}
LAST = "oxirgi-hisob.txt"  # robot oxirgi ishlagan hisob raqami


class Console:
    """Konsolga alohida ipda yozadi.

    Windows'da oynadagi matn sichqoncha bilan belgilansa, print to'xtab qoladi. Savdo to'xtamasligi kerak.
    """

    def __init__(self, write=print):
        self._lines: queue.Queue = queue.Queue()
        self._thread = threading.Thread(target=self._run, args=(write,), daemon=True)
        self._thread.start()

    def _run(self, write) -> None:
        while (line := self._lines.get()) is not None:
            write(line)
            self._lines.task_done()

    def __call__(self, text: str) -> None:
        self._lines.put(text)

    def ask(self, question: str) -> str:
        """Savol berib, javobni kutadi. Navbatdagi qatorlar savoldan oldin chiqib bo'ladi."""
        self._lines.join()
        try:
            return input(question)
        except EOFError:  # javob beradigan odam yo'q
            raise KeyboardInterrupt from None

    def close(self) -> None:
        self._lines.put(None)
        self._thread.join(2)


def main(argv=None, *, mt5=None, out=None, ask=None, sleep=time.sleep, clock=time.time, fetch=download) -> int:
    p = argparse.ArgumentParser(prog="oltin_robot", description=__doc__)
    p.add_argument("buyruq", choices=("ishga", "tayyorla", "tekshir", "yukla", "test"))
    p.add_argument("kalitlar", nargs="*", help="test uchun: 28:M15 1:H1 ... (bo'sh bo'lsa hammasi)")
    p.add_argument("--savdo", action="store_true", help="tekshir: demo hisobda 0.01 lotlik sinov savdosini ham qilish")
    p.add_argument("--sozlama", default="sozlama.ini")
    args = p.parse_args(argv)
    screen = out or Console()
    tools = {"out": screen, "sleep": sleep, "clock": clock, "fetch": fetch}
    try:
        if args.buyruq == "tayyorla":
            prepare(Path(args.sozlama), mt5, ask or screen.ask, **tools)
            return 0
        config = Config.load(args.sozlama)
        if args.buyruq == "tekshir":
            if not check(config, mt5, args.savdo, **tools):
                return 1
            screen("Hammasi tayyor. Endi robotni ishga tushirishingiz mumkin.")
        elif args.buyruq == "ishga":
            start(config, mt5, **tools)
        elif args.buyruq == "yukla":
            fetch_history(config, mt5, **tools)
        else:
            backtest(config, mt5, args.kalitlar, **tools)
        return 0
    except (SetupError, BrokerError) as e:
        screen(str(e))
        return SETUP if isinstance(e, SetupError) else 1
    except KeyboardInterrupt:
        return int(args.buyruq == "tayyorla")  # 1-ornatish.bat 0 olsa, robotni ochib yuboradi
    finally:
        if out is None:
            screen.close()


# --- umumiy -------------------------------------------------------------------------------


def load_mt5():
    try:
        import MetaTrader5
    except ImportError:
        raise SetupError("MetaTrader5 kutubxonasi topilmadi. Robot faqat Windows'da, MT5 o'rnatilgan kompyuterda ishlaydi. "
                         "Windows'da bo'lsangiz, 1-ornatish.bat faylini ishga tushiring.") from None
    return MetaTrader5


@contextlib.contextmanager
def single_instance(path: Path):
    """Bitta papkadagi robot faqat bir marta ochilsin: ikkitasi bitta signalga ikki savdo ochadi.

    Qulf sifatida SQLite tranzaksiyasi ishlatiladi: dastur qanday yopilishidan qat'i nazar o'zi yechiladi.
    """
    lock = sqlite3.connect(path, timeout=0, isolation_level=None)
    try:
        try:
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError:
            raise SetupError("Robot allaqachon ishlab turibdi, ikkinchisi ochilmaydi. Oldingi oynani toping yoki "
                             "yoping.") from None
        yield
    finally:
        lock.close()


@contextlib.contextmanager
def _errors_to(path: Path):
    """Ichki xatolarning to'liq matni faylga yoziladi."""
    log = logging.getLogger("oltin_robot")
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=1, encoding="utf-8", delay=True)
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(handler)
    try:
        yield
    finally:
        log.removeHandler(handler)
        handler.close()


def _keep_awake() -> None:
    """Robot ishlab turganda kompyuter uyquga ketmasin (ekran o'chishi mumkin)."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(0x80000001))  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED


# --- ishga ----------------------------------------------------------------------------------


def start(config: Config, mt5, *, out, sleep, clock, fetch) -> None:
    link = Link(config.url, config.key)
    with single_instance(config.folder / "robot.lock"), _errors_to(config.folder / "robot.log"):
        mt5 = mt5 or load_mt5()
        _keep_awake()
        out(f"Oltin robot {VERSION}. Panel: {config.url.rsplit('/', 1)[0]}/")
        broker = MT5Broker(mt5, config.symbol, config.allow_real, clock=clock, sleep=sleep)
        login = _wait_for_mt5(broker, config, link, out, sleep)
        path, last = config.folder / f"robot-{login}.db", _last_db(config.folder)
        store = Store(path)
        if path != last:  # boshqa hisobdan o'tildi: bu yerdagi eski ruxsat o'tmaydi, savdoni faqat panel boshlaydi
            store.set("panel", store.get("panel", {}) | {"running": False, "version": None})
        (config.folder / LAST).write_text(str(login), encoding="utf-8")
        if not broker.synced:  # bozor yopiq: server vaqti farqini oxirgi safargidan olamiz
            broker.offset = store.get("offset", broker.offset)
        news = Calendar(fetch, store.get("news"))
        sync = PanelSync(link, Store(path))
        runner = Runner(broker, store, sync, Tester(config.folder / "tarix" / "xauusd.npz", sync.add_report), news=news,
                        mt5_path=config.mt5_path)
        stopped = threading.Event()
        threads = [threading.Thread(target=sync.run, args=(stopped,), daemon=True),
                   threading.Thread(target=_watch_news, args=(news, path, clock, stopped), daemon=True)]
        sync.exchange_once()  # avval panelni eshitamiz: robot o'chiq paytda to'xtatilgan bo'lishi mumkin
        for t in threads:
            t.start()
        try:
            _loop(runner, store, out, sleep)
        except KeyboardInterrupt:
            out("Robot to'xtatildi. Ochiq savdolarning SL va TP si brokerda turibdi, lekin robot yoqilmaguncha SL "
                "ko'chirilmaydi va savdolar vaqti bilan yopilmaydi.")
        finally:
            stopped.set()
            sync.wake.set()
            for t in threads:
                t.join(2)
            store.close()
            mt5.shutdown()


def _last_db(folder: Path) -> Path | None:
    """Robot oxirgi marta ishlagan hisobning bazasi."""
    if (folder / LAST).exists():
        path = folder / f"robot-{(folder / LAST).read_text(encoding='utf-8').strip()}.db"
        return path if path.exists() else None
    return max(folder.glob("robot-*.db"), key=lambda f: f.stat().st_mtime, default=None)  # 1.0.0 dan yangilangan robot


def _loop(runner: Runner, store: Store, out, sleep) -> None:
    last = store.last_event()
    if not runner.engine.running:
        out("Robot hozir to'xtatilgan holatda. Savdoni boshlash uchun panelda «Ishga tushirish» tugmasini bosing.")
    while True:
        runner.cycle()
        for e in store.events_after(last):
            out(f"{time.strftime('%d.%m %H:%M:%S', time.localtime(e['ts']))}  {e['text']}")
            last = e["id"]
        sleep(0.02 if runner.tester.loading else 1)


def _watch_news(news: Calendar, path: Path, clock, stopped: threading.Event) -> None:
    with contextlib.closing(Store(path)) as store:
        while not stopped.is_set():
            if news.refresh(int(clock())):
                store.set("news", news.cache())
            stopped.wait(60)


def _wait_for_mt5(broker: MT5Broker, config: Config, link: Link, out, sleep) -> int:
    """MT5 ochilib, hisobga kirilguncha kutadi. Hisob raqamini qaytaradi.

    Kompyuter o'chib yonganda MT5 robotdan keyinroq ochilishi mumkin. Shu paytda paneldagi odam
    ham sababini ko'rsin deb, oldingi baza bo'lsa, xabar panelga ham yuboriladi.
    """
    told, sync = None, None
    while True:
        try:
            broker.connect(config.mt5_path)
            login = broker.account().login
            break
        except (SetupError, BrokerError) as e:
            if str(e) != told:
                told = str(e)
                out(f"Kutyapman. {told}")
            last = _last_db(config.folder)
            if last:
                sync = sync or PanelSync(link, Store(last))
                sync.status = {"ts": broker.now(), "version": VERSION, "state": "xato", "reasons": [told], "running": False}
                sync.exchange_once()
            sleep(10)
    if sync:
        sync.store.close()
    return login


# --- tekshir ---------------------------------------------------------------------------------


def check(config: Config, mt5, trade: bool, *, out, sleep, clock, fetch) -> MT5Broker | None:
    """Hammasini tekshiradi. Xato bo'lmasa, ulangan brokerni qaytaradi."""
    log, broker = Checklist(out), None
    try:
        Link(config.url, config.key).exchange({"ping": True})
        log.ok("Panel bilan aloqa bor, kalit va kompyuter soati to'g'ri")
    except LinkError as e:
        log.fail(f"Panel: {e}")
    now, news = int(clock()), Calendar(fetch)
    if news.refresh(now) and news.ready(now):
        log.ok(f"Taqvim olindi: shu hafta dollar bo'yicha {len(news.events)} ta muhim yangilik")
    else:
        log.warn("Yangiliklar taqvimi hozir olinmadi. Robot yangiliklar odatiy chiqadigan soatlarda savdo ochmaydi")
    out("MT5 ga ulanyapman. U yopiq bo'lsa, ochilishi bir daqiqagacha cho'zilishi mumkin...")
    try:
        broker = check_mt5(mt5 or load_mt5(), config, log, clock=clock, sleep=sleep)
        if trade and broker:
            trial_trade(broker, log, sleep)
    except SetupError as e:
        log.fail(str(e))
    out("")
    if log.failed:
        out(f"{log.failed} ta xato bor. Yuqoridagi [XATO] qatorlarida nima qilish kerakligi yozilgan.")
        return None
    return broker


# --- tayyorla --------------------------------------------------------------------------------


def prepare(path: Path, mt5, ask, *, out, **tools) -> None:
    """1-ornatish.bat ning oxirgi qadami: xatolar tuzatilguncha kutadi, keyin robotni ochishga tayyorlaydi."""
    while not _ready(path, mt5, ask, out=out, **tools):
        ask("Xatoni tuzating va Enter ni bosing, yana tekshiraman. ")
        out("")
    autostart(path.resolve().parent, ask, out)
    out("Endi robot ochiladi. Savdoni panelda boshlaysiz, bu oynani yopmang.")


def _ready(path: Path, mt5, ask, *, out, sleep, clock, fetch) -> bool:
    log = Checklist(out)
    try:
        broker = check(Config.load(path), mt5, False, out=out, sleep=sleep, clock=clock, fetch=fetch)
        if broker is None:
            return False
        if broker.account().demo and market_open(broker.now()) and _yes(
                ask, "Demo hisobda 0.01 lotlik sinov savdosi ham qilinsinmi? U darhol yopiladi."):
            trial_trade(broker, log, sleep)
    except (SetupError, BrokerError) as e:
        log.fail(str(e))
    return not log.failed


def _yes(ask, question: str) -> bool:
    while (answer := ask(f"{question} [h = ha, y = yo'q] ").strip().lower()[:1]) not in ("h", "y"):
        pass
    return answer == "h"


def autostart(folder: Path, ask, out) -> None:
    """Windows ochilganda robot ham ochilsin: Startup papkasiga 3-ishga-tushirish.bat ni ochadigan fayl qo'yiladi."""
    file = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup/oltin-robot.bat"
    if not file.parent.is_dir():
        return
    target = str(folder / "3-ishga-tushirish.bat").replace("%", "%%")
    body = f'@echo off\r\nchcp 65001 >nul\r\n"{target}"\r\n'.encode()
    try:
        if file.is_file() and file.read_bytes() == body:
            out("Kompyuter yoqilganda robot o'zi ochiladi.")
        elif _yes(ask, "Kompyuter yoqilganda robot o'zi ochilsinmi?"):
            file.write_bytes(body)
            out("Tayyor. Bekor qilish uchun Win + R ni bosib, shell:startup deb yozing va oltin-robot.bat ni o'chiring.")
    except OSError as e:
        out(f"[DIQQAT]  Yozib bo'lmadi: {e.strerror}. Buni qo'lda qilsa bo'ladi: Win + R ni bosib, shell:startup deb yozing "
            "va ochilgan papkaga 3-ishga-tushirish.bat ning yorlig'ini qo'ying.")


# --- yukla va test ------------------------------------------------------------------------------


def fetch_history(config: Config, mt5, *, out, sleep, clock, fetch=None) -> Path:
    broker = MT5Broker(mt5 or load_mt5(), config.symbol, config.allow_real, clock=clock, sleep=sleep)
    broker.connect(config.mt5_path)
    out("Tarix MT5 dan olinyapti...")
    m5, h1 = broker.history("M5"), broker.history("H1")
    path = config.folder / "tarix" / "xauusd.npz"
    history.save(path, Market(m5, h1), broker.terms(m5))
    for b in (m5, h1):
        out(f"{b.tf}: {len(b)} ta sham, {_date(b.t[0])} dan {_date(b.end[-1])} gacha")
    return path


def backtest(config: Config, mt5, keys: list[str], *, out, sleep, clock, fetch=None) -> None:
    keys = keys or [*ALL_KEYS, COMBINED]
    wrong = [k for k in keys if k not in ALL_KEYS and k != COMBINED]
    if wrong:
        raise SetupError(f"Bunday strategiya yo'q: {', '.join(wrong)}. To'g'ri yozilishi: 28:M15")
    path = config.folder / "tarix" / "xauusd.npz"
    if not path.exists():
        fetch_history(config, mt5, out=out, sleep=sleep, clock=clock)
    out(f"{'Strategiya':<12}{'Savdo':>6}{'Yutuq':>8}{'O`rtacha':>10}{'PF':>7}{'Pasayish':>10}   Xulosa")
    for key, r in run_many(path, keys, Settings()):
        s = r["all"]
        out(f"{key:<12}{s['trades']:>6}{s['winrate']:>7.1f}%{s['avg_r']:>+9.2f}R{s['profit_factor']:>7.2f}"
            f"{s['drawdown_pct']:>9.1f}%   {VERDICTS[r['verdict']]}{': ' + r['why'] if r['why'] else ''}")


def _date(ts) -> str:
    return time.strftime("%d.%m.%Y", time.gmtime(int(ts)))
