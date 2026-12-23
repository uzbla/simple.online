"""Simulyator broker: backtest va testlar uchun.

M5 shamlar bid narxida, ask = bid + spred. Sham ichida nima oldin bo'lgani noma'lum,
shuning uchun har doim yomonroq variant olinadi: SL va TP bir shamda bo'lsa - SL,
narx SL dan sakrab o'tsa - ochilish narxi.
"""
from __future__ import annotations

from ..bars import DAY, Bars
from ..sessions import NEW_YORK, offsets
from .base import Account, BrokerError, Closed, Order, Position, Symbol, Tick

ROLLOVER = 7 * 3600  # broker kuni Nyu-York vaqti bilan 17:00 da almashadi


class SimBroker:
    def __init__(self, bars: Bars, balance: float = 10_000.0, *, commission: float = 0.0, swap_long: float = 0.0,
                 swap_short: float = 0.0, slippage: float = 0.0, symbol: Symbol | None = None):
        self.bars, self.balance = bars, float(balance)
        self.commission, self.slippage = commission, slippage
        self.swap = {1: swap_long, -1: swap_short}
        self.symbol = symbol or Symbol()
        self.history: dict[int, Closed] = {}
        self._open: dict[int, Position] = {}
        self._orders: dict[int, Order] = {}
        self._swaps: dict[int, float] = {}
        self._o, self._h, self._l, self._c = (x.tolist() for x in (bars.o, bars.h, bars.l, bars.c))
        self._spread, self._t, self._end = bars.spread.tolist(), bars.t.tolist(), bars.end.tolist()
        self._day = ((bars.t + offsets(bars.t, NEW_YORK) + ROLLOVER) // DAY).tolist()
        self.i, self._last, self._n = 0, 0, 1000

    # --- vaqt ---------------------------------------------------------------

    def advance(self, i: int) -> None:
        """i-shamni oxirigacha yurgizadi."""
        self.i = i
        if self._open:
            self._charge_swap(i)
            for p in list(self._open.values()):
                self._hit(p, i, at_open=True)
        if self._orders:
            self._trigger(i)
        self._last = i

    def _charge_swap(self, i: int) -> None:
        for k in range(self._last + 1, i + 1):
            if self._day[k] != self._day[k - 1]:
                nights = 3 if (self._day[k - 1] + 3) % 7 == 2 else 1  # chorshanba uch barobar
                for p in self._open.values():
                    self._swaps[p.ticket] += self.swap[p.side] * p.lots * nights

    def _trigger(self, i: int) -> None:
        o, ask_gap = self._o[i], self._spread[i]
        for order in sorted(self._orders.values(), key=lambda x: abs(x.price - o)):
            if order.ticket not in self._orders:
                continue  # juftining ishlashi bilan o'chgan
            if self._t[i] >= order.expires:
                del self._orders[order.ticket]
                continue
            buy = order.side > 0
            reached = self._h[i] + ask_gap >= order.price if buy else self._l[i] <= order.price
            if not reached:
                continue
            fill = max(order.price, o + ask_gap) if buy else min(order.price, o)
            del self._orders[order.ticket]
            if order.oco is not None:
                self._orders = {k: x for k, x in self._orders.items() if x.oco != order.oco}
            p = self._add(order.ticket, order.side, order.lots, fill + order.side * self.slippage, order.sl, order.tp,
                          order.magic, order.comment, self._t[i])
            self._hit(p, i, at_open=False)

    def _hit(self, p: Position, i: int, at_open: bool) -> None:
        """Shu shamda SL yoki TP ishladimi."""
        shift = 0.0 if p.side > 0 else self._spread[i]  # SELL ask narxida yopiladi
        worst, best = (self._l[i], self._h[i]) if p.side > 0 else (self._h[i] + shift, self._l[i] + shift)
        if p.side * (worst - p.sl) <= 0:
            price = p.sl
            if at_open and p.side * (self._o[i] + shift - p.sl) < 0:
                price = self._o[i] + shift
            self._finish(p, price - p.side * self.slippage, "sl", self._end[i])
        elif p.tp is not None and p.side * (best - p.tp) >= 0:
            self._finish(p, p.tp, "tp", self._end[i])

    # --- ichki --------------------------------------------------------------

    def _add(self, ticket, side, lots, entry, sl, tp, magic, comment, opened) -> Position:
        p = Position(ticket, side, lots, entry, sl, tp, opened, 0.0, magic, comment)
        self._open[ticket], self._swaps[ticket] = p, 0.0
        return p

    def _finish(self, p: Position, price: float, reason: str, time: int) -> None:
        profit = p.side * (price - p.entry) * p.lots * self.symbol.value
        profit += self._swaps.pop(p.ticket) - self.commission * p.lots
        self.balance += profit
        self.history[p.ticket] = Closed(price, profit, time, reason, p.entry, p.opened)
        del self._open[p.ticket]

    def _check(self, side, ref, sl, tp) -> None:
        if side * (ref - sl) <= 0 or (tp is not None and side * (tp - ref) <= 0):
            raise BrokerError(10016, "SL yoki TP noto'g'ri tomonda")

    def _ticket(self) -> int:
        self._n += 1
        return self._n

    # --- broker amallari ------------------------------------------------------

    def now(self) -> int:
        return self._end[self.i]

    def tick(self) -> Tick:
        """Sham yopilgandan keyingi birinchi narx: keyingi sham ochilishi."""
        k = self.i + 1
        if k < len(self._o):
            return Tick(self._o[k], self._o[k] + self._spread[k])
        return Tick(self._c[self.i], self._c[self.i] + self._spread[self.i])

    def account(self) -> Account:
        return Account(self.balance, self.balance + sum(p.profit for p in self.positions()))

    def positions(self) -> list[Position]:
        if not self._open:
            return []
        tick = self.tick()
        for p in self._open.values():
            price = tick.bid if p.side > 0 else tick.ask
            p.profit = p.side * (price - p.entry) * p.lots * self.symbol.value + self._swaps[p.ticket]
        return list(self._open.values())

    def orders(self) -> list[Order]:
        return list(self._orders.values())

    def market(self, side, lots, sl, tp, magic, comment):
        tick = self.tick()
        price = (tick.ask if side > 0 else tick.bid) + side * self.slippage
        self._check(side, price, sl, tp)
        ticket = self._ticket()
        self._add(ticket, side, lots, price, sl, tp, magic, comment, self.now())
        return ticket, price

    def stop_order(self, side, lots, price, sl, tp, expires, magic, comment, oco=None):
        tick = self.tick()
        if side * (price - (tick.ask if side > 0 else tick.bid)) <= 0:
            raise BrokerError(10015, "Order narxi bozor narxining noto'g'ri tomonida")
        self._check(side, price, sl, tp)
        ticket = self._ticket()
        self._orders[ticket] = Order(ticket, side, lots, price, sl, tp, expires, magic, comment, oco)
        return ticket

    def modify(self, ticket, sl, tp):
        p = self._open.get(ticket)
        if p is None:
            raise BrokerError(10036, "Pozitsiya allaqachon yopilgan")
        tick = self.tick()
        self._check(p.side, tick.bid if p.side > 0 else tick.ask, sl, tp)
        p.sl, p.tp = sl, tp

    def close(self, ticket, reason="robot"):
        p = self._open.get(ticket)
        if p is None:
            raise BrokerError(10036, "Pozitsiya allaqachon yopilgan")
        tick = self.tick()
        self._finish(p, (tick.bid if p.side > 0 else tick.ask) - p.side * self.slippage, reason, self.now())

    def cancel(self, ticket):
        if self._orders.pop(ticket, None) is None:
            raise BrokerError(10013, "Order topilmadi")

    def closed(self, ticket):
        return self.history.get(ticket)

    def gone(self, ticket):
        return not any(ticket in x for x in (self._orders, self._open, self.history))

