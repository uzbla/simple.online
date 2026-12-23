"""Jonli savdo: signallarni yangi shamlar bilan yangilab turish."""
from __future__ import annotations

from .bars import Market
from .settings import Settings
from .signals import build


class LiveSignals:
    """Yangi sham yopilganda signallarni qayta hisoblaydi.

    Shamlar har safar broker terminalidan to'liq olinadi: aloqa uzilib qolgan paytdagi
    shamlar ham o'z joyiga tushadi, bizda alohida nusxa eskirib qolmaydi.
    """

    def __init__(self, broker, m5_count: int = 12_000, h1_count: int = 12_000):
        self.broker, self.counts = broker, (m5_count, h1_count)
        self.market: Market | None = None
        self.regime = True
        self._mark: tuple | None = None
        self._ready: dict[str, tuple[int, dict]] = {}

    def refresh(self, settings: Settings) -> bool:
        """Yangi sham bormi. Bo'lsa, bozor rasmini yangilaydi."""
        now = self.broker.now()
        mark = (int(self.broker.bars("M5", 1).end[-1]), now // 300)
        if settings.regime_filter != self.regime:
            self.regime, self._ready = settings.regime_filter, {}
        if mark == self._mark:
            return False
        self.market = Market(self.broker.bars("M5", self.counts[0]), self.broker.bars("H1", self.counts[1]), now)
        self._mark = mark
        return True

    def get(self, key: str) -> dict:
        if self.market is None:
            return {}
        sid, tf = key.split(":")
        bars = self.market.get(tf)
        last = int(bars.end[-1]) if len(bars) else 0
        if self._ready.get(key, (None,))[0] != last:
            self._ready[key] = (last, build(self.market, int(sid), tf, self.regime) if last else {})
        return self._ready[key][1]
