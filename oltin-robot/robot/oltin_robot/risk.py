"""Pul hisobi va limitlar (qo'llanmaning 3-qismi)."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone

from .bars import DAY, trading_day
from .sessions import low_liquidity
from .settings import Settings

FLAT_R = 0.1  # natija shundan kichik bo'lsa, zarar ham, foyda ham hisoblanmaydi
DRAWDOWN_HALF = 10.0  # balans cho'qqidan shuncha % tushsa, risk ikki barobar kamayadi


def lot_size(balance: float, risk_pct: float, sl_distance: float, contract: float = 100.0,
             vol_min: float = 0.01, vol_step: float = 0.01, vol_max: float = 100.0) -> float:
    """Lot = (balans x risk%) / (SL $ x kontrakt), pastga yaxlitlangan. Yetmasa 0."""
    if sl_distance <= 0 or balance <= 0:
        return 0.0
    raw = balance * risk_pct / 100 / (sl_distance * contract)
    lots = math.floor(raw / vol_step + 1e-9) * vol_step
    if lots < vol_min - 1e-9:
        return 0.0
    return round(min(lots, vol_max), 8)


def min_balance(sl_distance: float, risk_pct: float, contract: float = 100.0, vol_min: float = 0.01) -> float:
    """Shu SL bilan eng kichik lotni ochish uchun kerakli balans."""
    return sl_distance * contract * vol_min / (risk_pct / 100)


@dataclass(frozen=True)
class Halt:
    reason: str
    close_all: bool


PERIODS = {
    "day": ("day_loss_pct", "Kunlik zarar limiti ({:g}%) to'ldi, savdo ertaga davom etadi"),
    "week": ("week_loss_pct", "Hafta uchun zarar limiti ({:g}%) to'ldi, savdo keyingi hafta davom etadi"),
    "month": ("month_loss_pct", "Oylik zarar limiti ({:g}%) to'ldi, savdo keyingi oy davom etadi"),
}


def period_keys(now: int) -> dict[str, int]:
    day = int(trading_day(now))
    date = datetime.fromtimestamp(day * DAY, timezone.utc)
    return {"day": day, "week": (day + 3) // 7, "month": date.year * 12 + date.month}


class RiskBook:
    """Robot savdolarining kunlik, haftalik va oylik hisobi.

    Faqat robotning o'z natijasi hisoblanadi: hisobga pul solish, yechish yoki
    qo'lda qilingan savdo limitlarni buzmaydi.
    """

    def __init__(self, state: dict | None = None):
        s = state or {}
        self.total = s.get("total", 0.0)  # yopilgan savdolarning jami natijasi, $
        self.peak = s.get("peak", 0.0)
        self.periods = s.get("periods", {})  # {davr: [raqami, boshidagi natija, boshidagi balans]}
        self.halted = s.get("halted", {})  # {davr: limit to'lgan davr raqami}
        self.streak = s.get("streak", [0, 0])  # [kun, ketma-ket zararlar]
        self.balance = s.get("balance", 0.0)
        self.floating = 0.0

    def state(self) -> dict:
        return {k: getattr(self, k) for k in ("total", "peak", "periods", "halted", "streak", "balance")}

    def mark(self, now: int, balance: float, floating: float) -> None:
        """Har qadamda chaqiriladi: yangi davr boshlansa, hisob noldan boshlanadi."""
        self.balance, self.floating = balance, floating
        for name, key in period_keys(now).items():
            if self.periods.get(name, [None])[0] != key:
                self.periods[name] = [key, self.total + floating, balance]
        if self.streak[0] != self.periods["day"][0]:
            self.streak = [self.periods["day"][0], 0]

    def closed(self, now: int, usd: float, r: float) -> None:
        self.total += usd
        self.peak = max(self.peak, self.total)
        day = period_keys(now)["day"]
        count = self.streak[1] if self.streak[0] == day else 0
        if r <= -FLAT_R:
            count += 1
        elif r >= FLAT_R:
            count = 0
        self.streak = [day, count]

    def loss_pct(self, period: str) -> float:
        if period not in self.periods:
            return 0.0
        _, start, balance = self.periods[period]
        lost = start - (self.total + self.floating)
        return max(0.0, lost / balance * 100) if balance > 0 else 0.0

    def halt(self, s: Settings) -> Halt | None:
        """Limit to'lgan bo'lsa sababi. To'lgan limit shu davr tugaguncha o'chmaydi."""
        for name in ("month", "week", "day"):
            field, text = PERIODS[name]
            limit, key = getattr(s, field), self.periods.get(name, [None])[0]
            if self.loss_pct(name) >= limit:
                self.halted[name] = key
            if key is not None and self.halted.get(name) == key:
                return Halt(text.format(limit), True)
        if self.streak[1] >= s.loss_streak:
            return Halt(f"Ketma-ket {self.streak[1]} ta zarar, bugun yangi savdo ochilmaydi", False)
        return None

    def drawdown_pct(self) -> float:
        drop = self.peak - self.total
        return drop / (self.balance + drop) * 100 if self.balance + drop > 0 else 0.0

    def risk_pct(self, s: Settings, now: int) -> float:
        risk = s.risk_pct
        if self.drawdown_pct() >= DRAWDOWN_HALF - 1e-9:
            risk /= 2
        if s.holiday_half and low_liquidity(now):
            risk /= 2
        return risk

    def status(self, s: Settings) -> dict:
        out = {name: {"loss_pct": round(self.loss_pct(name), 2), "limit_pct": getattr(s, field)}
               for name, (field, _) in PERIODS.items()}
        for name in PERIODS:
            _, start, _ = self.periods.get(name, [0, 0.0, 0])
            out[name]["result"] = round(self.total + self.floating - start, 2)
        return out | {"streak": self.streak[1], "streak_limit": s.loss_streak,
                      "drawdown_pct": round(self.drawdown_pct(), 2)}
