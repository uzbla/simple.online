"""Rasmiy MetaTrader5 kutubxonasining soxta nusxasi (Linux'da test uchun).

Shakllar, raqamli kodlar va injiqliklar hujjatdagidek: vaqtlar broker soatida, tikilmagan
turlar rad etiladi, xatoda None qaytadi, to'ldirish rejimi noto'g'ri bo'lsa 10030.
"""
from __future__ import annotations

from types import SimpleNamespace as NS

import numpy as np

from oltin_robot.bars import Bars, Market, resample
from oltin_robot.brokers.base import BrokerError
from oltin_robot.brokers.sim import SimBroker

RATES = np.dtype([("time", "<i8"), ("open", "<f8"), ("high", "<f8"), ("low", "<f8"), ("close", "<f8"),
                  ("tick_volume", "<u8"), ("spread", "<i4"), ("real_volume", "<u8")])
KEYS = {"action", "magic", "order", "symbol", "volume", "price", "sl", "tp", "deviation", "type", "type_filling",
        "type_time", "expiration", "comment", "position"}
REASONS = {"sl": 4, "tp": 5, "robot": 3, "stopout": 6, "qo'lda": 0}


class SoxtaMT5:
    TIMEFRAME_M5, TIMEFRAME_H1 = 5, 16385
    TRADE_ACTION_DEAL, TRADE_ACTION_PENDING, TRADE_ACTION_SLTP, TRADE_ACTION_REMOVE = 1, 5, 6, 8

    def __init__(self, market: Market, *, offset: int = 0, balance: float = 10_000.0, name: str = "XAUUSDm",
                 filling: int = 2, sim: SimBroker | None = None):
        self.market, self.offset, self.name = market, offset, name
        self.sim = sim or SimBroker(market.m5, balance)
        self.sim.advance(0)
        self.error = (1, "Success")
        self.terminal = NS(connected=True, trade_allowed=True, tradeapi_disabled=False, maxbars=100_000,
                           build=5000, name="MetaTrader 5", path=r"C:\MT5")
        self.account = NS(login=1234567, trade_mode=0, margin_mode=2, trade_allowed=True, trade_expert=True,
                          server="Exness-MT5Trial", currency="USD", leverage=200)
        self.symbol = NS(name=name, digits=3, point=0.001, trade_mode=4, visible=True, filling_mode=filling,
                         expiration_mode=15, trade_stops_level=0, trade_tick_value=0.1, trade_tick_size=0.001,
                         trade_contract_size=100.0, volume_min=0.01, volume_max=200.0, volume_step=0.01,
                         swap_mode=1, swap_long=-300.0, swap_short=0.0, trade_exemode=2)
        self.others = [NS(name="XAUEURm", trade_mode=4, visible=True), NS(name="XAUUSD_eski", trade_mode=0, visible=False)]
        self.next_codes: list[int] = []  # navbatdagi order_send javoblari
        self.sent: list[dict] = []
        self.logged_in = self.opens = True
        self.open_error = (-10003, "IPC initialize failed, MetaTrader 5 x64 not found")
        self.closed = 0
        self.ticks = 0
        self.hide_deals = False
        self.placed: dict[int, bool] = {}  # kutuvchi orderlar: {chipta: robot o'chirganmi}
        self.quick_robot = True
        self.pending_filling = 2

    # --- ulanish -----------------------------------------------------------------

    def initialize(self, path=None, **kw):
        assert path is None or type(path) is str
        if not self.opens:
            self.error = self.open_error
        return self.opens

    def shutdown(self):
        self.closed += 1
        self.error = (1, "Success")

    def last_error(self):
        return self.error

    def terminal_info(self):
        return self.terminal

    def account_info(self):
        if not self.logged_in:
            self.error = (-6, "Terminal: Authorization failed")
            return None
        self.error = (1, "Success")
        a = self.sim.account()
        self.account.balance, self.account.equity = a.balance, a.equity
        self.account.margin_free = a.equity
        return self.account

    # --- belgi va narx --------------------------------------------------------------

    def symbols_get(self, group="*"):
        return tuple(s for s in [*self.others, self.symbol] if s is not None)

    def symbol_select(self, name, enable=True):
        return name == self.name

    def symbol_info(self, name):
        return self.symbol if name == self.name else None

    def symbol_info_tick(self, name):
        tick = self.sim.tick()
        self.ticks += 1
        stamp = self.sim.now() + self.offset + self.ticks * 0.001
        return NS(time=int(stamp), time_msc=round(stamp * 1000), bid=tick.bid, ask=tick.ask)

    def _visible(self, tf) -> Bars:
        """Yopilgan shamlar va oxirida hali yopilmagan bitta sham."""
        m5, i = self.market.m5, self.sim.i
        n = min(i + 2, len(m5))
        b = m5[:n]
        if n == i + 2:
            for x in (b.h, b.l, b.c):  # slice nusxa emas, shuning uchun ko'chiramiz
                assert x.base is not None
            b = Bars("M5", b.t, b.end, o=b.o, h=np.append(b.h[:-1], b.o[-1]), l=np.append(b.l[:-1], b.o[-1]),
                     c=np.append(b.c[:-1], b.o[-1]), v=np.append(b.v[:-1], 1), spread=b.spread)
        if tf == self.TIMEFRAME_M5:
            return b
        h = resample(b, "H1", now=2**40)
        old = self.market.h1[: int(np.searchsorted(self.market.h1.end, m5.t[0], side="right"))]
        join = lambda x: np.concatenate((getattr(old, x), getattr(h, x)))
        return Bars("H1", join("t"), o=join("o"), h=join("h"), l=join("l"), c=join("c"), v=join("v"), spread=join("spread"))

    def copy_rates_from_pos(self, name, tf, start, count):
        assert type(start) is int and type(count) is int
        if start + count > self.terminal.maxbars:
            self.error = (-2, "Terminal: Invalid params")
            return None
        b = self._visible(tf)
        z = len(b) - start
        b = b[max(0, z - count): max(0, z)]
        out = np.zeros(len(b), RATES)
        out["time"] = b.t + self.offset
        for k, x in (("open", b.o), ("high", b.h), ("low", b.l), ("close", b.c), ("tick_volume", b.v)):
            out[k] = x
        out["spread"] = np.round(b.spread / self.symbol.point)
        return out

    def order_calc_margin(self, action, name, volume, price):
        return volume * price * 100 / self.account.leverage

    # --- savdo -------------------------------------------------------------------------

    def _bad_type(self, r):
        for k, kind in (("volume", float), ("price", float), ("sl", float), ("tp", float), ("order", int), ("type", int),
                        ("position", int), ("magic", int), ("expiration", int), ("deviation", int), ("comment", str)):
            if k in r and type(r[k]) is not kind:
                return k
        return "comment" if len(r.get("comment", "")) > 27 else None

    def order_send(self, r):
        assert set(r) <= KEYS, set(r) - KEYS
        self.sent.append(dict(r))
        bad = self._bad_type(r)
        if bad:
            self.error = (-2, f'Invalid "{bad}" argument')
            return None
        result = lambda code, order=0, price=0.0: NS(retcode=code, order=order, deal=0, price=price, volume=r.get("volume"),
                                                     comment="", bid=0.0, ask=0.0)
        if self.next_codes:
            code = self.next_codes.pop(0)
            if code is None:
                self.error = (-10005, "IPC timeout")
                return None
            if code != 10009:
                return result(code)
        if not self.terminal.trade_allowed:
            return result(10027)
        if r["action"] == self.TRADE_ACTION_DEAL and not (1 << r["type_filling"]) & self.symbol.filling_mode:
            return result(10030)
        for k in ("price", "sl", "tp"):  # narx belgi aniqligida bo'lishi shart
            if k in r and abs(r[k] - round(r[k], self.symbol.digits)) > 1e-9:
                return result(10015)
        side = 1 if r.get("type", 0) % 2 == 0 else -1
        tp = r.get("tp") or None
        try:
            if r["action"] == self.TRADE_ACTION_DEAL and "position" in r:
                p = next((p for p in self.sim.positions() if p.ticket == r["position"]), None)
                if p is None:
                    return result(10036)
                assert side == -p.side and r["volume"] == p.lots, "yopish order turi yoki hajmi noto'g'ri"
                self.sim.close(p.ticket)
                return result(10009, 9000)
            if r["action"] == self.TRADE_ACTION_DEAL:
                ticket, price = self.sim.market(side, r["volume"], r["sl"], tp, r["magic"], r["comment"])
                return result(10009, ticket)
            if r["action"] == self.TRADE_ACTION_PENDING:
                assert r["type"] in (4, 5) and r["type_time"] == 2
                if r["type_filling"] != self.pending_filling:
                    return result(10030)
                expires = r["expiration"] - self.offset
                if expires <= self.sim.now():
                    return result(10022)
                # MT5 da juft (OCO) order yo'q, ikkinchisini robot o'zi 1-2 soniyada o'chiradi. Bu yerda esa vaqt
                # 5 daqiqalab yuradi, shuning uchun o'sha tezlik simulyator juftligi bilan almashtirilgan.
                ticket = self.sim.stop_order(side, r["volume"], r["price"], r["sl"], tp, expires, r["magic"], r["comment"],
                                             oco=str(r["magic"]) if self.quick_robot else None)
                self.placed[ticket] = False
                return result(10008, ticket)
            if r["action"] == self.TRADE_ACTION_SLTP:
                p = next((p for p in self.sim.positions() if p.ticket == r["position"]), None)
                if p is not None and p.sl == r["sl"] and p.tp == tp:
                    return result(10025)
                self.sim.modify(r["position"], r["sl"], tp)
                return result(10009)
            self.sim.cancel(r["order"])
            self.placed[r["order"]] = True
            return result(10009)
        except BrokerError as e:
            return result(e.code)

    def _pick(self, rows, ticket):
        return tuple(x for x in rows if ticket is None or x.ticket == ticket)

    def positions_get(self, symbol=None, ticket=None):
        if self.error[0] < 0 and self.error[0] != -2:
            return None
        rows = [NS(ticket=p.ticket, time=p.opened + self.offset, type=0 if p.side > 0 else 1, magic=p.magic, volume=p.lots,
                   price_open=p.entry, sl=p.sl, tp=p.tp or 0.0, swap=-1.5, profit=p.profit + 1.5, symbol=self.name,
                   comment=p.comment) for p in self.sim.positions()]
        return self._pick(rows, ticket)

    def orders_get(self, symbol=None, ticket=None):
        rows = [NS(ticket=o.ticket, type=4 if o.side > 0 else 5, magic=o.magic, volume_current=o.lots, price_open=o.price,
                   sl=o.sl, tp=o.tp or 0.0, time_expiration=o.expires + self.offset, symbol=self.name, comment=o.comment)
                for o in self.sim.orders()]
        return self._pick(rows, ticket)

    def history_orders_get(self, *, ticket):
        """Order ro'yxatdan chiqqach tarixga tushadi: 4 ishlagan, 2 bekor qilingan, 6 muddati tugagan."""
        self.error = (1, "Success")
        if ticket not in self.placed or any(o.ticket == ticket for o in self.sim.orders()):
            return None
        filled = ticket in self.sim.history or any(p.ticket == ticket for p in self.sim.positions())
        return (NS(ticket=ticket, state=4 if filled else 2 if self.placed[ticket] else 6),)

    def history_deals_get(self, *dates, position=None):
        """Yopilgan pozitsiyaning ikki bitimi: kirish va chiqish. Foyda bo'laklarga ajratilgan."""
        out = []
        for ticket, c in self.sim.history.items():
            if position not in (None, ticket) or self.hide_deals:
                continue
            common = {"position_id": ticket, "symbol": self.name, "volume": 0.1, "fee": 0.0, "commission": -0.25}
            out.append(NS(entry=0, time=c.opened + self.offset, price=c.entry, profit=0.0, swap=0.0, reason=3, **common))
            out.append(NS(entry=1, time=c.time + self.offset, price=c.price, profit=c.profit + 2.0, swap=-1.5,
                          reason=REASONS[c.reason], **common))
        if not out:  # rasmiy kutubxona ma'lumot yo'q bo'lsa ham None qaytarishi mumkin
            self.error = (1, "Success")
            return None
        return tuple(out)
