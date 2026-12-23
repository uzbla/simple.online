"""Robot brokerdan nimani kutadi: MT5 va simulyator uchun umumiy shakl."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

MAGIC = 770_000  # robot orderlarining belgisi, unga strategiya raqami qo'shiladi
UNKNOWN = {10011, 10012, 10031}  # javob kelmadi: order o'tgan ham bo'lishi mumkin


class BrokerError(Exception):
    """Broker amalni bajarmadi. Matni foydalanuvchiga ko'rsatiladi."""

    def __init__(self, code: int, text: str):
        super().__init__(f"{text} (kod {code})")
        self.code = code

    @property
    def unknown(self) -> bool:
        """Order o'tgan-o'tmagani noma'lum, brokerdagi holatni tekshirish kerak."""
        return self.code in UNKNOWN or self.code < 0


@dataclass(frozen=True)
class Symbol:
    name: str = "XAUUSD"
    digits: int = 2
    value: float = 100.0  # narx 1$ yurganda 1 lot necha pul beradi (hisob valyutasida)
    vol_min: float = 0.01
    vol_step: float = 0.01
    vol_max: float = 100.0
    stops: float = 0.0  # SL, TP va kutuvchi order narxdan kamida shuncha uzoqda bo'lishi kerak
    unit: str = "$"  # hisob valyutasi, matnlarda puldan keyin yoziladi


@dataclass(frozen=True)
class Account:
    balance: float
    equity: float
    currency: str = "USD"
    login: int = 0
    server: str = ""
    demo: bool = True


@dataclass(frozen=True)
class Tick:
    bid: float
    ask: float

    @property
    def spread(self) -> float:
        return self.ask - self.bid


@dataclass
class Position:
    ticket: int
    side: int
    lots: float
    entry: float
    sl: float
    tp: float | None
    opened: int
    profit: float
    magic: int
    comment: str


@dataclass
class Order:
    ticket: int
    side: int
    lots: float
    price: float
    sl: float
    tp: float | None
    expires: int
    magic: int
    comment: str
    oco: str | None = None


@dataclass(frozen=True)
class Closed:
    """Yopilgan pozitsiya natijasi: foyda svop va komissiya bilan birga."""

    price: float
    profit: float
    time: int
    reason: str  # sl, tp, robot, qo'lda, stopout
    entry: float = 0.0
    opened: int = 0


class Broker(Protocol):
    symbol: Symbol

    def now(self) -> int: ...
    def account(self) -> Account: ...
    def tick(self) -> Tick: ...
    def positions(self) -> list[Position]: ...
    def orders(self) -> list[Order]: ...
    def market(self, side: int, lots: float, sl: float, tp: float | None, magic: int, comment: str
               ) -> tuple[int, float]: ...
    def stop_order(self, side: int, lots: float, price: float, sl: float, tp: float | None, expires: int,
                   magic: int, comment: str, oco: str | None = None) -> int: ...
    def modify(self, ticket: int, sl: float, tp: float | None) -> None: ...
    def close(self, ticket: int) -> None: ...
    def cancel(self, ticket: int) -> None: ...
    def closed(self, ticket: int) -> Closed | None: ...
    def gone(self, ticket: int) -> bool: ...  # kutuvchi order ishlamasdan o'chgani aniqmi
