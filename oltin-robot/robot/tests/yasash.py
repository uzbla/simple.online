"""Testlar uchun qo'lda tuzilgan narxlar."""
from datetime import datetime, timezone

import numpy as np

from oltin_robot.bars import TF_SEC, Bars, Market, resample
from oltin_robot.sessions import market_open


def utc(y, m, d, hh=0, mm=0):
    return int(datetime(y, m, d, hh, mm, tzinfo=timezone.utc).timestamp())


def bars(tf, start, rows, spread=0.2):
    """rows: (open, high, low, close) ro'yxati, ketma-ket shamlar."""
    a = np.array(rows, float)
    t = start + np.arange(len(a)) * TF_SEC[tf]
    return Bars(tf, t, o=a[:, 0], h=a[:, 1], l=a[:, 2], c=a[:, 3],
                v=np.full(len(a), 100.0), spread=np.full(len(a), spread))


def only_h1(rows, start=utc(2025, 1, 6)):
    """Faqat H1 shamli bozor. Hafta oxirisiz, ketma-ket."""
    return Market(None, bars("H1", start, rows))


def path(start, points, tf="M5", wick=0.1, spread=0.2):
    """points: [(daqiqa, narx)], oradagi shamlar to'g'ri chiziq bo'ylab to'ldiriladi."""
    step = TF_SEC[tf] // 60
    mins, prices = zip(*points)
    grid = np.arange(mins[0], mins[-1] + 1, step)
    p = np.interp(grid, mins, prices)
    rows = [(a, max(a, b) + wick, min(a, b) - wick, b) for a, b in zip(p[:-1], p[1:])]
    return bars(tf, start + mins[0] * 60, rows, spread)


def calm_h1(until, days=120, mid=3600.0, size=120.0, drift=0.0):
    """Har kuni `size` dollar yuradigan H1 tarix, `until` gacha."""
    t = np.arange(until - days * 86400, until, 3600)
    t = t[market_open(t)]
    hour = t // 3600 % 24
    wave = np.sin(hour / 24 * 2 * np.pi) * size / 2
    base = mid + drift * (t - until) / 86400
    c = base + wave
    o = np.concatenate(([c[0]], c[:-1]))
    return Bars("H1", t, o=o, h=np.maximum(o, c) + 0.5, l=np.minimum(o, c) - 0.5, c=c,
                v=np.full(len(t), 100.0), spread=np.full(len(t), 0.2))


def join(*parts):
    cols = lambda k: np.concatenate([getattr(p, k) for p in parts])
    return Bars(parts[0].tf, cols("t"), cols("end"), o=cols("o"), h=cols("h"), l=cols("l"),
                c=cols("c"), v=cols("v"), spread=cols("spread"))


def day_market(m5, **kw):
    """Tinch H1 tarix + bitta kunning qo'lda chizilgan M5 shamlari."""
    history = calm_h1(int(m5.t[0]) // 3600 * 3600, **kw)
    return Market(m5, join(history, resample(m5, "H1")))


def cut(market, t):
    """Bozorning t paytidagi ko'rinishi."""
    part = lambda b: b and b[: int(np.searchsorted(b.end, t, side="right"))]
    return Market(part(market.m5), part(market.h1), now=t)


# --- dvigatel uchun ----------------------------------------------------------


def m5_bars(start, closes, wick=0.2, spread=0.2, first=None):
    """Yopilish narxlari bo'yicha M5 shamlar."""
    c = np.array(closes, float)
    o = np.concatenate(([closes[0] if first is None else first], c[:-1]))
    return bars("M5", start, list(zip(o, np.maximum(o, c) + wick, np.minimum(o, c) - wick, c)), spread)


def one_signal(b, i, side=1, *, key="1:H1", sl=None, stop=None, tp=None, tp1=None, trail=None, exit_at=(),
               atr=2.0, **setup):
    """b shamlarida faqat i-shamda signal beradigan strategiya."""
    from oltin_robot.setups import Setup
    from oltin_robot.signals import Signals

    n = len(b)
    fill = lambda x: None if x is None else np.full(n, float(x))
    signal = np.zeros(n, bool)
    signal[list(np.atleast_1d(i))] = True
    leave = np.zeros(n, bool)
    leave[list(exit_at)] = True
    sid, tf = key.split(":")
    trail = None if trail is None else np.asarray(trail, float)
    return Signals(int(sid), tf, side, b.end, b.c, np.full(n, atr), signal, fill(sl), fill(stop), fill(tp), fill(tp1),
                   trail, leave if len(exit_at) else None, Setup(signal, sl=fill(sl), **setup))


class Fixed:
    """Tayyor signallar manbasi."""

    def __init__(self, *signals):
        self.by_key = {}
        for s in signals:
            self.by_key.setdefault(s.key, {})[s.side] = s

    def refresh(self, settings):
        return False

    def get(self, key):
        return self.by_key.get(key)


def make_engine(b, *signals, balance=10_000, store=None, running=True, news=None, sim=None, **settings):
    from oltin_robot.brokers.sim import SimBroker
    from oltin_robot.engine import Engine
    from oltin_robot.settings import Settings
    from oltin_robot.store import Store

    sim = sim or SimBroker(b, balance)
    keys = tuple(dict.fromkeys(s.key for s in signals))
    engine = Engine(sim, Fixed(*signals), store or Store(), Settings(strategies=keys, **settings), news, running)
    return engine, sim


def play(engine, start=0, end=None):
    sim = engine.broker
    for i in range(start, len(sim.bars) if end is None else end):
        sim.advance(i)
        engine.step()
    return engine


def journal(engine):
    return [t for _, t in engine.store.trades_after(0, 10_000)]


def log_text(engine):
    return " | ".join(e["text"] for e in engine.store.events_after(0, 10_000))
