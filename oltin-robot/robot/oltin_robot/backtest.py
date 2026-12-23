"""Strategiyalarni o'tgan narxlarda sinash.

Jonli savdodagi dvigatelning o'zi ishlaydi, faqat broker o'rnida simulyator turadi.
Tarix 70/30 ga bo'linadi: oxirgi 30% ga qarab hech narsa sozlanmaydi, u imtihon.
"""
from __future__ import annotations

import multiprocessing
import os
import signal
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass, replace

import numpy as np

from . import history
from .bars import TF_SEC, Bars, Market
from .brokers.base import Symbol
from .brokers.sim import SimBroker
from .engine import Engine, tolerance
from .risk import min_balance
from .sessions import market_open
from .settings import Settings
from .signals import build
from .store import MemoryStore

SPLIT = 0.7
MIN_TRADES, MIN_LAST = 100, 20
MIN_PF, MAX_DRAWDOWN = 1.3, 20.0
COMBINED = "JAMI"  # yoqilgan hamma strategiya birga
MAX_WORKERS = 8  # har jarayon tarixni o'z xotirasiga oladi


@dataclass(frozen=True)
class Costs:
    slippage: float = 0.05  # har bir bozor orderida narx shuncha yomonroq, $
    commission: float = 0.0  # 1 lot uchun, ochish va yopish birga, $
    swap_long: float = 0.0  # 1 lot uchun bir kechada, $
    swap_short: float = 0.0
    min_spread: float = 0.0  # tarixdagi spred bundan kichik bo'lsa, shu olinadi

    @classmethod
    def from_meta(cls, meta: dict) -> "Costs":
        given = meta.get("costs", {})
        return cls(**{k: float(given[k]) for k in cls.__dataclass_fields__ if k in given})


@dataclass(frozen=True)
class Stats:
    trades: int
    winrate: float
    avg_r: float
    profit_factor: float
    total_r: float
    drawdown_pct: float


@dataclass
class Run:
    trades: list[dict]
    t: np.ndarray  # kapital chizig'i: vaqt va qiymat (ochiq savdolar bilan)
    equity: np.ndarray
    start: int
    end: int


# --- hisob --------------------------------------------------------------------------


def max_drawdown(equity: np.ndarray) -> float:
    """Eng katta pasayish, cho'qqidan foizda."""
    if len(equity) == 0:
        return 0.0
    peak = np.maximum.accumulate(equity)
    return float(((peak - equity) / peak).max() * 100)


def summarize(trades: list[dict], drawdown_pct: float) -> Stats:
    r = np.array([t["result_r"] for t in trades], float)
    if len(r) == 0:
        return Stats(0, 0.0, 0.0, 0.0, 0.0, round(drawdown_pct, 2))
    won, lost = r[r > 0].sum(), -r[r < 0].sum()
    pf = min(99.0, won / lost) if lost > 0 else (99.0 if won > 0 else 0.0)
    return Stats(len(r), round(float((r > 0).mean() * 100), 1), round(float(r.mean()), 3), round(float(pf), 2),
                 round(float(r.sum()), 2), round(drawdown_pct, 2))


def judge(first: Stats, last: Stats) -> tuple[str, str]:
    """Qo'llanma mezoni. Ikkala davrda ham bajarilishi kerak."""
    total = first.trades + last.trades
    if total < MIN_TRADES:
        return "kam", f"{total} ta savdo chiqdi, xulosa uchun kamida {MIN_TRADES} ta kerak"
    if last.trades < MIN_LAST:
        return "kam", f"tekshiruv davrida {last.trades} ta savdo bor, kamida {MIN_LAST} ta kerak"
    for when, s in (("asosiy davrda", first), ("tekshiruv davrida", last)):
        if s.avg_r <= 0:
            return "otmadi", f"{when} o'rtacha natija {s.avg_r:+.2f}R, foyda yo'q"
        if s.profit_factor <= MIN_PF:
            return "otmadi", f"{when} foyda zarardan {s.profit_factor:.2f} barobar, {MIN_PF} dan katta bo'lishi kerak"
        if s.drawdown_pct >= MAX_DRAWDOWN:
            return "otmadi", f"{when} hisob {s.drawdown_pct:.0f}% pasaygan, {MAX_DRAWDOWN:.0f}% dan kam bo'lishi kerak"
    return "otdi", ""


# --- yugurtirish --------------------------------------------------------------------


def _sim_bars(market: Market, keys, min_spread: float) -> Bars:
    """Simulyator yuradigan shamlar.

    H4 va D1 strategiyalariga M5 boshlanishidan oldingi davr H1 shamlar bilan qo'shiladi:
    MT5 M5 tarixini odatda bir yilcha, H1 ni esa ancha uzoq beradi.
    """
    m5 = market.m5
    parts = [m5]
    if all(TF_SEC[k.split(":")[1]] > TF_SEC["H1"] for k in keys):
        early = market.h1[: int(np.searchsorted(market.h1.end, m5.t[0], side="right"))]
        parts = [early, m5]
    join = lambda name: np.concatenate([getattr(p, name) for p in parts])
    return Bars("M5", join("t"), join("end"), o=join("o"), h=join("h"), l=join("l"), c=join("c"), v=join("v"),
                spread=np.maximum(join("spread"), min_spread))


def _symbol(meta: dict) -> Symbol:
    """Lot o'lchamlari tarix olingan hisobniki: boshqa valyutadagi hisobda 1 lot boshqa pul turadi."""
    given = meta.get("lot", {})
    return Symbol(**{k: float(given[k]) for k in ("value", "vol_min", "vol_step", "vol_max") if k in given})


def _wake_up(bars: Bars, sets: dict) -> np.ndarray:
    """Ochiq savdo yo'q paytda qaralishi kerak bo'lgan shamlar: signal va undan keyingi bir necha sham.

    Taqvimda bozor yopiq paytdagi shamlar sanalmaydi, dvigatel ham ularni signalning yoshiga qo'shmaydi.
    """
    ready = np.flatnonzero(market_open(bars.end))
    marks = []
    for sides in sets.values():
        for s in sides.values():
            first = np.searchsorted(bars.end[ready], s.end[s.signal], side="left")
            marks += [first + k for k in range(tolerance(s.tf) // TF_SEC["M5"] + 2)]
    found = np.unique(np.concatenate(marks)) if marks else np.array([], int)
    return ready[found[found < len(ready)]]


def run(market: Market, keys, settings: Settings, *, costs: Costs = Costs(), balance: float = 10_000.0,
        symbol: Symbol = Symbol(), real_lots: bool = False, skip_idle: bool = True) -> Run:
    keys = tuple(keys)
    bars = _sim_bars(market, keys, costs.min_spread)
    sets = {}
    for key in keys:
        sid, tf = key.split(":")
        sets[key] = build(market, int(sid), tf, settings.regime_filter)
    if not real_lots:
        symbol = replace(symbol, vol_min=1e-6, vol_step=1e-6, vol_max=1e9)
    sim = SimBroker(bars, balance, commission=costs.commission, swap_long=costs.swap_long, swap_short=costs.swap_short,
                    slippage=costs.slippage, symbol=symbol)
    store = MemoryStore()
    engine = Engine(sim, sets, store, replace(settings, strategies=keys), None, True)
    wake = _wake_up(bars, sets).tolist()
    when, equity = [], []
    n, w, i = len(bars), 0, 0
    while True:
        if skip_idle and not engine.trades:
            while w < len(wake) and wake[w] < i:
                w += 1
            i = wake[w] if w < len(wake) else n
        if i >= n:
            break
        sim.advance(i)
        engine.step()
        when.append(sim.now())
        equity.append(sim.balance + engine.floating)
        i += 1
    if engine.trades:
        engine.close_all("Tarix tugadi")
        when.append(sim.now())
        equity.append(sim.balance)
    done = [t for t in store.trades.values() if t["state"] == "yopildi"]
    return Run(done, np.array(when, dtype=np.int64), np.array(equity), int(bars.t[0]), int(bars.end[-1]))


def _alone(settings: Settings) -> Settings:
    """Bitta strategiyaning o'zini o'lchash uchun umumiy limitlar olib tashlanadi."""
    return replace(settings, total_risk_pct=1e9, same_side_max=99, max_leverage=1e9, day_loss_pct=1e9, week_loss_pct=1e9,
                   month_loss_pct=1e9, loss_streak=10**9)


def _curve(trades: list[dict], points: int = 200) -> list[list]:
    """Panel uchun: yig'ilgan natija, R da."""
    rows = sorted(trades, key=lambda t: t["closed"])
    total = np.cumsum([t["result_r"] for t in rows])
    pick = np.unique(np.linspace(0, len(rows) - 1, min(points, len(rows))).round().astype(int)) if rows else []
    return [[int(rows[k]["closed"]), round(float(total[k]), 2)] for k in pick]


def _describe(key: str, r: Run, balance: float, risk_pct: float, symbol: Symbol) -> dict:
    split = int(r.start + SPLIT * (r.end - r.start))
    first = [t for t in r.trades if t["opened"] < split]
    last = [t for t in r.trades if t["opened"] >= split]
    parts = [summarize(first, max_drawdown(r.equity[r.t < split])), summarize(last, max_drawdown(r.equity[r.t >= split]))]
    verdict, why = judge(*parts)
    need = 0
    if r.trades:  # savdolarning 90 foizini ochish uchun yetadigan balans
        dist = np.quantile([abs(t["entry"] - t["sl0"]) for t in r.trades], 0.9)
        need = int(np.ceil(min_balance(float(dist), risk_pct, symbol.value, symbol.vol_min)))
    return {"key": key, "verdict": verdict, "why": why, "from": r.start, "split": split, "to": r.end,
            "all": asdict(summarize(r.trades, max_drawdown(r.equity))), "first": asdict(parts[0]), "last": asdict(parts[1]),
            "min_balance": need, "risk_pct": risk_pct, "curve": _curve(r.trades),
            "result_pct": round(sum(t["result_usd"] for t in r.trades) / balance * 100, 1)}


def report(market: Market, key: str, settings: Settings, *, costs: Costs = Costs(), balance: float = 10_000.0,
           symbol: Symbol = Symbol()) -> dict:
    """Bitta strategiya yoki JAMI: yoqilganlarning hammasi birga, haqiqiy lot va limitlar bilan."""
    if key == COMBINED:
        r = run(market, settings.strategies, settings, costs=costs, balance=balance, symbol=symbol, real_lots=True)
        tested = {k: v for k, v in settings.dump().items() if not k.startswith("news")}  # sinovda yangilik filtri yo'q
        return _describe(key, r, balance, settings.risk_pct, symbol) | {"settings": tested}
    r = run(market, [key], _alone(settings), costs=costs, balance=balance, symbol=symbol)
    return _describe(key, r, balance, settings.risk_pct, symbol)


# --- hammasini parallel sinash ---------------------------------------------------------

_loaded: tuple | None = None


def _start_worker(path: str) -> None:
    global _loaded
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C ni asosiy dastur hal qiladi
    _step_aside()
    _loaded = history.load(path)


def _step_aside() -> None:
    """Hisob jonli savdoga xalaqit bermasin: jarayon ustuvorligi pasaytiriladi."""
    if hasattr(os, "nice"):
        os.nice(10)
        return
    import ctypes

    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.SetPriorityClass.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x4000)  # BELOW_NORMAL_PRIORITY_CLASS


def _work(key: str, settings: Settings, balance: float) -> tuple[str, dict]:
    market, meta = _loaded
    return key, report(market, key, settings, costs=Costs.from_meta(meta), balance=balance, symbol=_symbol(meta))


def run_many(path, keys, settings: Settings, *, balance: float = 10_000.0, workers: int | None = None):
    """Natijalarni tayyor bo'lishi bilan birma-bir beradi: (kalit, hisobot).

    Yarim yo'lda yopilsa, boshlanmagan testlar bekor qilinadi.
    """
    workers = min(workers or min(MAX_WORKERS, max(1, (os.cpu_count() or 2) - 1)), max(1, len(keys)))
    # spawn: Windows'dagidek, savdo ipi va brokerga ulanish yangi jarayonga ko'chib o'tmaydi
    pool = ProcessPoolExecutor(workers, multiprocessing.get_context("spawn"), _start_worker, (str(path),))
    try:
        for job in as_completed([pool.submit(_work, k, settings, balance) for k in keys]):
            yield job.result()
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
