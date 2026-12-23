"""Savdo dvigateli: signaldan natijagacha bo'lgan butun yo'l.

Bitta qadam (step) quyidagilarni bajaradi:
1. brokerdagi haqiqiy holatni o'qiydi (nima yopildi, qaysi order ishladi);
2. limitlarni tekshiradi, to'lgan bo'lsa hammasini yopadi;
3. ochiq savdolarni kuzatadi (trailing, chiqish qoidasi, vaqt);
4. yangi signallar bo'yicha savdo ochadi.

Qadamni istalgan paytda takrorlash mumkin: hamma holat brokerda va bazada turadi.
Jonli savdo ham, backtest ham shu kodni ishlatadi.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from .bars import TF_SEC
from .brokers.base import MAGIC, BrokerError
from .catalog import STRATEGIES
from .risk import RiskBook, lot_size, min_balance
from .sessions import entry_block, is_friday_close, open_seconds
from .settings import Settings
from .signals import Idea

INTRADAY = {"M5", "M15", "M30", "H1"}  # juma yopilishidan oldin yopiladi
MIN_TARGET_R = 0.8  # narx bilan berilgan nishon riskdan juda yaqin bo'lmasin
MIN_FIRST_R = 0.5
LOST_AFTER = 30  # shuncha qadamda natijasi topilmasa, savdo jurnalda belgilab yopiladi
ANSWER_WAIT = 60  # javobi kelmagan order shuncha soniya brokerdan qidiriladi
CLOSE_REASONS = {"sl": "SL", "tp": "TP", "qo'lda": "Qo'lda yopildi", "stopout": "Marja yetmadi (stop-out)"}


def tolerance(tf: str) -> int:
    """Signaldan keyin necha soniya ichida kirish mumkin."""
    return max(60, min(TF_SEC[tf] // 10, 5400))


class Skip(Exception):
    """Signal bor, lekin savdo ochilmaydi."""

    def __init__(self, reason: str, final: bool = True):
        super().__init__(reason)
        self.final = final  # False: shart o'zgarsa, shu signalga yana urinib ko'riladi


@dataclass
class Leg:
    """Savdoning bitta bo'lagi: brokerda alohida pozitsiya yoki order."""

    lots: float
    tp: float | None
    state: str = "yuborilmoqda"
    ticket: int | None = None
    price: float | None = None  # yopilgan narx
    profit: float = 0.0
    reason: str = ""
    lost: int = 0


@dataclass
class Trade:
    sid: int
    tf: str
    side: int
    signal_at: int
    created: int
    entry: float
    sl0: float
    sl: float
    tp: float | None
    tp1: float | None
    lots: float
    risk_usd: float
    risk_pct: float
    value: float
    spread: float
    legs: list[Leg]
    until: int | None = None
    close_at: int | None = None
    state: str = "yuborilmoqda"  # kutmoqda, ochiq, yopildi, bekor
    id: int = 0
    opened: int | None = None
    closed: int | None = None
    breakeven: bool = False
    checked: int = 0  # chiqish qoidasi shu vaqtgacha tekshirilgan
    closing: str = ""  # yopishga buyruq berilgan bo'lsa, sababi
    result_usd: float = 0.0
    result_r: float = 0.0
    reason: str = ""
    note: str = ""

    @classmethod
    def load(cls, raw: dict) -> "Trade":
        return cls(**{**raw, "legs": [Leg(**x) for x in raw["legs"]]})

    @property
    def key(self) -> str:
        return f"{self.sid}:{self.tf}"

    @property
    def title(self) -> str:
        return f"{self.sid}-strategiya ({STRATEGIES[self.sid].name}, {self.tf}) {side_name(self.side)}"

    @property
    def open_lots(self) -> float:
        return sum(x.lots for x in self.legs if x.state in ("ochiq", "kutmoqda"))

    @property
    def open_risk(self) -> float:
        return self.open_lots * max(0.0, self.side * (self.entry - self.sl)) * self.value


def side_name(side: int) -> str:
    return "BUY" if side > 0 else "SELL"


class Engine:
    def __init__(self, broker, signals, store, settings: Settings | None = None, news=None, running: bool = False):
        self.broker, self.signals, self.store, self.news = broker, signals, store, news
        self.settings, self.running = settings or Settings(), running
        self.book = RiskBook(store.get("risk"))
        self.seen: dict[str, int] = store.get("seen", {})
        self.trades = [Trade.load(t) for t in store.active_trades()]
        self.halt = None
        self.obstacle: str | None = None  # tashqi to'siq: AutoTrading o'chiq, narx kelmayapti va h.k.
        self.block: str | None = None  # hozir yangi savdo ochilmasligining sababi
        self.floating = 0.0
        self._bare: set[int] = set()  # hozir SL siz turgan pozitsiyalar
        self._noted: set[tuple] = set()
        self._saved_risk = None

    # --- asosiy qadam ---------------------------------------------------------

    def step(self) -> None:
        now = self.broker.now()
        if self.trades:
            self._sync(now)
        balance = self.broker.account().balance
        self.book.mark(now, balance, self.floating)
        halt = self.book.halt(self.settings)
        if halt and (self.halt is None or self.halt.reason != halt.reason):
            self.store.log("ogoh", halt.reason, now)
        self.halt = halt
        if halt and halt.close_all:
            self.close_all(halt.reason)
        if self.trades:
            self._manage(now)
        self.block = self._entry_block(now)
        if self.running and not halt:
            self._enter(now, balance)
        self._save_risk()

    def _entry_block(self, now: int) -> str | None:
        return entry_block(now) or self.obstacle or (self.news.block(now, self.settings) if self.news else None)

    def _save_risk(self) -> None:
        state = self.book.state()
        if state != self._saved_risk:
            self.store.set("risk", state)
            self._saved_risk = {k: dict(v) if isinstance(v, dict) else v for k, v in state.items()}

    # --- 1. haqiqiy holat -------------------------------------------------------

    def _sync(self, now: int) -> None:
        orders = {o.ticket: o for o in self.broker.orders()}  # avval orderlar: shu orada ishlagani pozitsiyalarda chiqadi
        positions = {p.ticket: p for p in self.broker.positions()}
        self.floating = 0.0
        self._bare = {ticket for ticket, p in positions.items() if not p.sl}
        for t in list(self.trades):
            before = [(x.state, x.ticket) for x in t.legs]
            for k, leg in enumerate(t.legs):
                self._sync_leg(t, k, leg, positions, orders, now)
            if [(x.state, x.ticket) for x in t.legs] != before:
                self._settle(t, now)
            if t.state == "ochiq":
                self.floating += sum(x.profit for x in t.legs)
                self._move_to_breakeven(t)

    def _sync_leg(self, t: Trade, k: int, leg: Leg, positions, orders, now: int) -> None:
        if leg.state in ("yopildi", "bekor"):
            return
        if leg.ticket is None:  # yuborilgan, lekin javobi yozilmay qolgan
            mark = self._comment(t, k)
            found = next((x for x in (*positions.values(), *orders.values()) if x.comment == mark), None)
            if found is None:
                if now - t.created >= ANSWER_WAIT:
                    leg.state = "bekor"
                return
            leg.ticket = found.ticket
        if leg.ticket in positions:
            p = positions[leg.ticket]
            if leg.state != "ochiq":
                leg.state = "ochiq"
                self._filled(t, p.entry, p.opened)
            leg.profit, leg.lost = p.profit, 0
        elif leg.ticket in orders:
            leg.state = "kutmoqda"
        else:
            done = self.broker.closed(leg.ticket)
            if done:
                if leg.state != "ochiq":
                    self._filled(t, done.entry, done.opened)
                leg.state, leg.price, leg.profit = "yopildi", done.price, done.profit
                leg.reason = t.closing if done.reason == "robot" and t.closing else CLOSE_REASONS.get(
                    done.reason, "Robot yopdi")
                t.closed = done.time
            elif leg.state == "kutmoqda" and self.broker.gone(leg.ticket):
                leg.state = "bekor"
            else:
                leg.lost += 1  # savdo tarixi terminalga kechroq tushishi mumkin
                if leg.lost > LOST_AFTER:
                    leg.state, leg.reason = "yopildi" if leg.state == "ochiq" else "bekor", "Natijasi terminalda topilmadi"
                    t.closed = now

    def _filled(self, t: Trade, entry: float, opened: int) -> None:
        if t.opened is None:
            t.opened, t.entry = opened, entry
            t.risk_usd = t.lots * abs(entry - t.sl0) * t.value
            for other in list(self.trades):  # juft orderning ikkinchisi endi kerak emas
                if other is not t and other.key == t.key and other.state == "kutmoqda":
                    self._cancel(other, "Juft orderning biri ishladi")

    def _settle(self, t: Trade, now: int) -> None:
        """Bo'laklar holatidan savdoning umumiy holatini chiqaradi."""
        states = {x.state for x in t.legs}
        was = t.state
        if "ochiq" in states:
            t.state = "ochiq"
            if was != "ochiq":
                tp = t.tp1 if t.tp1 is not None else t.tp
                target = "yo'q" if tp is None else f"{tp:.2f}"
                self.store.log("savdo", f"{t.title} ochildi: {t.lots:g} lot, kirish {t.entry:.2f}, SL {t.sl:.2f}, "
                               f"TP {target}, risk {t.risk_usd:.2f}{self.broker.symbol.unit} ({t.risk_pct:.2f}%)", now)
        elif "kutmoqda" in states:
            t.state = "kutmoqda"
        elif "yopildi" in states:
            t.state = "yopildi"
            done = [x for x in t.legs if x.state == "yopildi"]
            t.result_usd = round(sum(x.profit for x in done), 2)
            t.result_r = round(t.result_usd / t.risk_usd, 3) if t.risk_usd else 0.0
            t.reason = done[-1].reason
            self.book.closed(now, t.result_usd, t.result_r)
            self.store.log("savdo", f"{t.title} yopildi: {t.result_usd:+.2f}{self.broker.symbol.unit} "
                           f"({t.result_r:+.1f}R), sabab: {t.reason}", now)
        elif "yuborilmoqda" not in states:
            t.state = "bekor"
            t.closed = now
        if t.state in ("yopildi", "bekor"):
            self.trades.remove(t)
        self._save(t)

    def _move_to_breakeven(self, t: Trade) -> None:
        if t.breakeven or len(t.legs) < 2 or t.legs[0].reason != "TP" or t.legs[1].state != "ochiq":
            return
        if t.side * (t.entry - t.sl) <= 0 or self._move_sl(t, t.entry):
            t.breakeven = True
            self._save(t)

    # --- 3. ochiq savdolarni kuzatish --------------------------------------------

    def _manage(self, now: int) -> None:
        for t in list(self.trades):
            if t.closing:
                self._close(t, t.closing)  # oldingi urinish o'tmagan bo'lsa
            elif t.state == "kutmoqda":
                if t.until is not None and now >= t.until:
                    self._cancel(t, "Muddati tugadi")
                elif not self.running or self.halt:
                    self._cancel(t, "Robot to'xtatilgan")
                elif t.key not in self.settings.strategies:
                    self._cancel(t, "Strategiya o'chirilgan")
            elif t.close_at is not None and now >= t.close_at:
                self._close(t, "Savdo vaqti tugadi")
            elif t.tf in INTRADAY and is_friday_close(now):
                self._close(t, "Juma yopilishi")
            elif self._bare & {x.ticket for x in t.legs}:
                self._restore_sl(t)
            else:
                self._follow(t, now)

    def _restore_sl(self, t: Trade) -> None:
        """SL siz qolgan savdo yana himoyalanadi: uni MT5 da adashib o'chirib yuborish mumkin."""
        tick = self.broker.tick()
        if t.side * ((tick.bid if t.side > 0 else tick.ask) - t.sl) <= 0:
            self._close(t, "SL")
        elif self._move_sl(t, t.sl):
            self.store.log("ogoh", f"{t.title}: SL yo'q edi, {t.sl:.2f} ga qayta qo'yildi", self.broker.now())

    def _follow(self, t: Trade, now: int) -> None:
        """Yangi yopilgan shamlarda chiqish qoidasi va trailing."""
        s = (self.signals.get(t.key) or {}).get(t.side)
        if s is None:
            return
        i = s.row(now)
        if i < 0 or s.end[i] <= t.checked:
            return
        first = s.row(t.checked) + 1
        t.checked = int(s.end[i])
        if s.exit is not None and s.exit[first: i + 1].any():
            self._close(t, "Chiqish qoidasi")
            return
        if s.trail is None or (s.setup.trail_after_tp1 and not t.breakeven):
            return
        levels = [t.side * x for x in s.trail[first: i + 1].tolist() if x == x]
        if not levels:
            return
        target = t.side * max(levels) + (self.broker.tick().spread if t.side < 0 else 0)
        if t.side * (target - t.sl) > 0.02 * abs(t.entry - t.sl0):
            tick = self.broker.tick()
            price = tick.bid if t.side > 0 else tick.ask
            if t.side * (price - target) <= 0:
                self._close(t, "Trailing")
            elif t.side * (price - target) > self.broker.symbol.stops:
                self._move_sl(t, target)

    def _move_sl(self, t: Trade, price: float) -> bool:
        price = round(price, self.broker.symbol.digits)
        try:
            for leg in t.legs:
                if leg.state == "ochiq":
                    self.broker.modify(leg.ticket, price, leg.tp)
        except BrokerError as e:
            self._note(("sl", t.id, e.code), "ogoh", f"{t.title}: SL ko'chmadi. {e}")
            return False
        t.sl = price
        self._save(t)
        return True

    # --- 4. yangi savdo --------------------------------------------------------------

    def _enter(self, now: int, balance: float) -> None:
        for key in self.settings.strategies:
            for s in (self.signals.get(key) or {}).values():
                i = s.row(now)
                if i < 0 or not s.signal[i]:
                    continue
                end, name = int(s.end[i]), f"{key}:{s.side}"
                if self.seen.get(name, 0) >= end or (end < now and open_seconds(end, now) > tolerance(s.tf)):
                    continue
                idea = s.idea(i)
                try:
                    if self.block:
                        raise Skip(self.block, final=False)
                    if any(t.key == key and t.state == "ochiq" for t in self.trades):
                        raise Skip("shu strategiyaning savdosi hali ochiq")
                    self._open(idea, now, balance)
                except Skip as e:
                    text = f"{idea.sid}-strategiya {idea.tf} {side_name(idea.side)} o'tkazib yuborildi: {e}"
                    self._note((name, end, str(e)[:12]), "signal", text)
                    if not e.final:
                        continue
                self.seen[name] = end
                self.store.set("seen", self.seen)

    def _open(self, idea: Idea, now: int, balance: float) -> None:
        for t in list(self.trades):  # eski kutuvchi order o'rniga yangisi
            if t.key == idea.key and t.state == "kutmoqda" and t.signal_at != idea.end:
                self._cancel(t, "Yangi signal bilan almashtirildi")
        t = self._plan(idea, now, balance)
        self._save(t)  # avval yozamiz: robot shu yerda o'chib qolsa ham savdo yo'qolmaydi
        self.trades.append(t)
        for k, leg in enumerate(t.legs):
            args = (t.side, leg.lots), (MAGIC + t.sid, self._comment(t, k))
            try:
                if idea.stop is None:
                    leg.ticket, price = self.broker.market(*args[0], t.sl, leg.tp, *args[1])
                    leg.state = "ochiq"
                    self._filled(t, price, now)
                else:
                    leg.ticket = self.broker.stop_order(*args[0], t.entry, t.sl, leg.tp, t.until, *args[1], oco=t.key)
                    leg.state = "kutmoqda"
            except BrokerError as e:
                t.note = str(e)
                if e.unknown:  # keyingi qadamda brokerdan qidiriladi
                    self.store.log("ogoh", f"{t.title}: order javobi noaniq, tekshiraman. {e}", now)
                else:
                    leg.state = "bekor"
                    self.store.log("xato", f"{t.title}: broker orderni qabul qilmadi. {e}", now)
        sent = sum(x.lots for x in t.legs if x.state != "bekor")
        if 0 < sent < t.lots:
            t.risk_usd, t.risk_pct, t.lots = t.risk_usd * sent / t.lots, t.risk_pct * sent / t.lots, round(sent, 8)
        self._settle(t, now)

    def _plan(self, idea: Idea, now: int, balance: float) -> Trade:
        """Narx, SL, TP va lotni hisoblaydi. Biror qoida buzilsa Skip beradi."""
        s, sym, tick, side = self.settings, self.broker.symbol, self.broker.tick(), idea.side
        spread, market = tick.spread, tick.ask if side > 0 else tick.bid
        entry = market
        if idea.stop is not None:
            entry = idea.stop + (spread if side > 0 else 0)
            if side * (entry - market) <= sym.stops:
                raise Skip("narx order darajasidan o'tib ketgan")
        sl = idea.sl + (spread if side < 0 else 0)
        entry, sl = round(entry, sym.digits), round(sl, sym.digits)
        dist = side * (entry - sl)
        if dist <= max(sym.stops, 0):
            raise Skip("narx SL darajasiga yetib bo'lgan")
        if spread > s.spread_pct_of_sl / 100 * dist:
            raise Skip(f"spred keng ({spread:.2f}$, SL masofasi {dist:.2f}$)", final=False)
        far = lambda price, r: self._target(price, r, entry, dist, side, sym.digits)
        tp, tp1 = far(idea.tp, idea.tp_r), far(idea.tp1, idea.tp1_r)
        if tp1 is not None and tp is not None and side * (tp - tp1) <= 0:
            tp, tp1 = tp1, None
        for price, least in ((tp, MIN_TARGET_R), (tp1, MIN_FIRST_R)):
            if price is not None and side * (price - entry) < least * dist:
                raise Skip("nishon riskka nisbatan juda yaqin")
        lots = self._lots(idea, balance, dist, entry, now)
        half = math.floor(lots / 2 / sym.vol_step + 1e-9) * sym.vol_step
        if tp1 is not None and half >= sym.vol_min - 1e-9:
            legs = [Leg(round(half, 8), tp1), Leg(round(lots - half, 8), tp)]
        else:
            legs = [Leg(lots, tp if tp1 is None else tp1)]
        risk = lots * dist * sym.value
        return Trade(idea.sid, idea.tf, side, idea.end, now, entry, sl, sl, tp, tp1, lots, risk, risk / balance * 100,
                     sym.value, spread, legs, idea.until, idea.close_at, checked=idea.end)

    @staticmethod
    def _target(price, r, entry, dist, side, digits):
        """Narx va R ikkalasi berilsa, uzoqrog'i olinadi."""
        options = [x for x in (price, None if r is None else entry + side * r * dist) if x is not None]
        return round(side * max(side * x for x in options), digits) if options else None

    def _lots(self, idea: Idea, balance: float, dist: float, entry: float, now: int) -> float:
        s, sym = self.settings, self.broker.symbol
        if sum(t.side == idea.side for t in self.trades) >= s.same_side_max:
            raise Skip(f"bir tomonga allaqachon {s.same_side_max} ta savdo bor")
        risk_pct = self.book.risk_pct(s, now)
        lots = lot_size(balance, risk_pct, dist, sym.value, sym.vol_min, sym.vol_step, sym.vol_max)
        if not lots:
            need = math.ceil(min_balance(dist, risk_pct, sym.value, sym.vol_min) - 1e-6)
            raise Skip(f"lot {sym.vol_min:g} dan kichik chiqdi, bunga kamida {need}{sym.unit} balans kerak")
        room = s.max_leverage * balance / (sym.value * entry) - sum(t.open_lots for t in self.trades)
        lots = min(lots, math.floor(room / sym.vol_step + 1e-9) * sym.vol_step)
        if lots < sym.vol_min - 1e-9:
            raise Skip("pozitsiyalar qiymati chegarasi to'lgan")
        groups: dict = {}
        for t in self.trades:  # juft orderlardan faqat bittasi ishlaydi, riski bir marta hisoblanadi
            pair = (t.key, t.signal_at)
            groups[pair] = max(groups.get(pair, 0.0), t.open_risk)
        groups.pop((idea.key, idea.end), None)
        if sum(groups.values()) + lots * dist * sym.value > s.total_risk_pct / 100 * balance + 1e-6:
            raise Skip(f"ochiq savdolarning jami riski {s.total_risk_pct:g}% dan oshadi")
        return round(lots, 8)

    # --- yopish va bekor qilish ---------------------------------------------------

    def close_all(self, reason: str) -> None:
        for t in list(self.trades):
            if t.state == "kutmoqda":
                self._cancel(t, reason)
            elif not t.closing:
                self._close(t, reason)

    def strangers(self) -> list:
        """Robot belgisi bor, lekin robot xotirasida yo'q pozitsiyalar (masalan, baza o'chirilgan)."""
        known = {x.ticket for t in self.trades for x in t.legs}
        return [p for p in self.broker.positions() if 0 < p.magic - MAGIC <= 100 and p.ticket not in known]

    def close_everything(self, reason: str) -> None:
        """Robotga tegishli hamma narsa. Foydalanuvchi o'zi ochgan savdolarga tegilmaydi."""
        self.close_all(reason)
        for p in self.strangers():
            try:
                self.broker.close(p.ticket)
            except BrokerError as e:
                self.store.log("xato", f"#{p.ticket} pozitsiya yopilmadi. {e}", self.broker.now())

    def close_trade(self, trade_id: int, reason: str) -> bool:
        t = next((x for x in self.trades if x.id == trade_id), None)
        if t is None:
            return False
        self._cancel(t, reason) if t.state == "kutmoqda" else self._close(t, reason)
        return True

    def _close(self, t: Trade, reason: str) -> None:
        t.closing = reason
        self._save(t)
        for leg in t.legs:
            if leg.state != "ochiq":
                continue
            try:
                self.broker.close(leg.ticket)
            except BrokerError as e:
                self._note(("close", t.id, e.code), "xato", f"{t.title} hali yopilmadi, qayta urinaman. {e}")
        self._sync(self.broker.now())

    def _cancel(self, t: Trade, reason: str) -> None:
        for leg in t.legs:
            if leg.state != "kutmoqda":
                continue
            try:
                self.broker.cancel(leg.ticket)
                leg.state = "bekor"
            except BrokerError:
                return  # order shu lahzada ishlagan bo'lishi mumkin, keyingi qadamda aniqlanadi
        t.reason = reason
        self._settle(t, self.broker.now())

    # --- yordamchilar -----------------------------------------------------------------

    @staticmethod
    def _comment(t: Trade, k: int) -> str:
        return f"OR{t.id}-{k + 1}"

    def _save(self, t: Trade) -> None:
        raw = asdict(t)
        self.store.save_trade(raw)
        t.id = raw["id"]

    def _note(self, mark: tuple, level: str, text: str) -> None:
        """Bir xil xabarni qayta-qayta yozmaydi."""
        if mark in self._noted:
            return
        if len(self._noted) > 500:
            self._noted.clear()
        self._noted.add(mark)
        self.store.log(level, text, self.broker.now())
