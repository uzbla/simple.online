"""MetaTrader 5 ulagichi: rasmiy `MetaTrader5` kutubxonasi orqali.

Kutubxona faqat Windows'da ishlaydi va shu kompyuterda ochiq turgan MT5 dasturiga
ulanadi. Login va parol so'ralmaydi: MT5 da qaysi hisob ochiq bo'lsa, o'sha ishlatiladi.
"""
from __future__ import annotations

import math
import re
import time
from collections import deque

import numpy as np

from ..bars import Bars
from .base import Account, BrokerError, Closed, Order, Position, Symbol, Tick

# MQL5 hujjatidagi raqamlar
DEAL, PENDING, SLTP, REMOVE = 1, 5, 6, 8
BUY, SELL, BUY_STOP, SELL_STOP = 0, 1, 4, 5
FOK, IOC, RETURN = 0, 1, 2
GTC, TODAY, SPECIFIED = 0, 1, 2
TIMEFRAMES = {"M5": 5, "H1": 16385}
OK = {10008, 10009, 10010, 10025}  # qo'yildi, bajarildi, qisman bajarildi, o'zgarish yo'q
MOVED = {10004, 10020, 10021}  # narx o'zgargan: yangi narx bilan qayta yuborish xavfsiz
BAD_FILLING = 10030
DEAL_REASONS = {3: "robot", 4: "sl", 5: "tp", 6: "stopout"}
NOT_FILLED = {2, 5, 6}  # tarixdagi order holati: bekor qilingan, rad etilgan, muddati tugagan

TEXTS = {
    10004: "Narx o'zgarib ketdi", 10006: "Broker so'rovni rad etdi", 10007: "So'rov bekor qilindi",
    10011: "Broker so'rovni bajara olmadi", 10012: "Broker javob bermadi", 10013: "So'rov noto'g'ri",
    10014: "Lot hajmi noto'g'ri", 10015: "Order narxi noto'g'ri", 10016: "SL yoki TP narxga juda yaqin",
    10017: "Bu hisobda savdo o'chirilgan", 10018: "Bozor yopiq", 10019: "Hisobda mablag' yetarli emas",
    10020: "Narx o'zgardi", 10021: "Brokerda hozir narx yo'q", 10022: "Order muddati noto'g'ri",
    10024: "So'rovlar juda ko'p", 10026: "Broker avtomatik savdoni o'chirib qo'ygan",
    10027: "MT5 da AutoTrading (Algo Trading) tugmasi o'chiq", 10029: "Order vaqtincha muzlatilgan",
    10030: "Broker order to'ldirish turini qabul qilmadi", 10031: "Broker serveri bilan aloqa yo'q",
    10034: "Hajm chegarasi to'lgan", 10036: "Pozitsiya allaqachon yopilgan", 10040: "Ochiq savdolar soni chegarasi to'lgan",
    10044: "Bu belgida faqat yopish mumkin",
}

CLOSE_DELAY = 3  # sham vaqti tugagach, kechikkan tiklar uchun kutish, soniya
MAX_OFFSET = 14 * 3600
VOTES = 3  # server vaqti farqini qabul qilish uchun ketma-ket nechta tik mos kelishi kerak


OTHER_ACCOUNT = ("MT5 da boshqa hisob ochilgan, robot xavfsizlik uchun savdo qilmayapti. Oldingi hisobga qayting yoki "
                 "yangi hisobda ishlash uchun robotni yopib qayta oching.")
NO_PRICE, MARKET_CLOSED = 10021, 10018
NO_TERMINAL = ("MT5 dasturiga ulanib bo'lmadi. MT5 ni oching va hisobingizga kiring. MT5 ochiq bo'lsa ham ulanmasa, "
               "sozlama.ini dagi yol qatoriga terminal64.exe ning to'liq yo'lini yozing.")
IPC_TIMEOUT = -10005
PYTHON_BAN = "Tools > Options > Expert Advisors bo'limida «Disable algorithmic trading via external Python API»"
SILENT_TERMINAL = ("MT5 dasturi robotga javob bermadi. MT5 da hisobga qo'lda kiring (File > Login to Trade Account) va "
                   f"narxlar yurayotganini ko'ring. {PYTHON_BAN} belgisi turgan bo'lsa, olib tashlang. Keyin MT5 ni yopib "
                   "qayta oching.")


class SetupError(Exception):
    """Robot ishlay olmaydi. Matnida foydalanuvchi nima qilishi yozilgan."""


class MT5Broker:
    def __init__(self, mt5, symbol: str = "", allow_real: bool = False, offset: int = 0, clock=time.time, sleep=time.sleep):
        self.mt5, self.wanted, self.allow_real = mt5, symbol, allow_real
        self.offset = offset  # server vaqti UTC dan necha soniya oldinda
        self.synced = False
        self.symbol: Symbol | None = None
        self._clock, self._sleep = clock, sleep
        self._skew = 0.0  # kompyuter soatining adashishi
        self._lags: deque[float] = deque(maxlen=20)
        self._stamp: float | None = None
        self._vote: tuple[int, int] = (0, 0)
        self._login: int | None = None
        self._unit = "$"
        self._filling: dict[bool, int] = {}

    # --- ulanish ---------------------------------------------------------------------

    def connect(self, path: str = "") -> None:
        if not (self.mt5.initialize(path) if path else self.mt5.initialize()):
            code, detail = self.mt5.last_error()
            self.mt5.shutdown()  # keyingi urinish yarim ochiq ulanishdan boshlanmasin
            raise SetupError(f"{SILENT_TERMINAL if code == IPC_TIMEOUT else NO_TERMINAL} ({detail})")
        info = self.mt5.account_info()
        if info is None or not info.login:
            raise SetupError("MT5 ochiq, lekin hisobga kirilmagan. MT5 da File > Login to Trade Account orqali kiring.")
        if info.trade_mode == 2 and not self.allow_real:
            raise SetupError("MT5 da haqiqiy pulli hisob ochiq, robotga esa unda ishlashga ruxsat berilmagan. Ruxsat berish "
                             "uchun sozlama.ini faylida haqiqiy_hisob = ha deb yozing va robotni qayta oching, yoki demo "
                             "hisobga o'ting.")
        if info.margin_mode != 2:
            raise SetupError("Hisob hedjlash turida emas. Robotga bir vaqtda bir necha savdo ochiladigan "
                             "(hedging) hisob kerak. Brokerda shu turdagi yangi MT5 hisob oching.")
        if self._login not in (None, int(info.login)):
            raise SetupError(OTHER_ACCOUNT)
        self._login, self._unit = int(info.login), "$" if info.currency == "USD" else f" {info.currency}"
        self._choose_symbol()
        for _ in range(40):  # server vaqtini aniqlash uchun bir necha yangi tik kerak
            try:
                self.tick()
            except BrokerError as e:
                if e.code != NO_PRICE:  # belgi endigina yoqilgan bo'lsa, narx bir ozdan keyin keladi
                    raise
            if self.synced:
                break
            self._sleep(0.25)

    def _choose_symbol(self) -> None:
        found = [s for s in self.mt5.symbols_get("*XAU*") or () if s.trade_mode == 4]
        if self.wanted:
            names = [s.name for s in found if s.name.lower() == self.wanted.lower()]
        else:
            # XAUUSD247 kabi raqamlilari boshqa mahsulot: narxi, spredi va savdo vaqti o'zgacha
            fit = [s for s in found if re.fullmatch(r"XAUUSD\D*", s.name.upper())]
            names = [s.name for s in sorted(fit, key=lambda s: (not s.visible, len(s.name)))]
        if not names:
            raise SetupError(f"MT5 da {self.wanted or 'XAUUSD (oltin)'} topilmadi. Market Watch oynasida o'ng tugma > "
                             "Symbols orqali XAUUSD ni yoqing.")
        self._name = names[0]
        self.mt5.symbol_select(self._name, True)
        self.refresh_symbol()

    def refresh_symbol(self) -> None:
        """Belgi xususiyatlari: tik qiymati va eng kichik lot vaqt o'tib o'zgarishi mumkin."""
        s = self.mt5.symbol_info(self._name)
        if s is None:
            raise self._failure("Belgi ma'lumoti olinmadi")
        value = s.trade_tick_value / s.trade_tick_size if s.trade_tick_value and s.trade_tick_size else s.trade_contract_size
        self._info = s
        self.symbol = Symbol(self._name, int(s.digits), float(value), float(s.volume_min), float(s.volume_step),
                             float(s.volume_max), float(s.trade_stops_level * s.point), self._unit)

    def problems(self) -> list[str]:
        """Savdoga to'sqinlik qilayotgan narsalar, panelda ko'rsatiladi.

        Terminal yoki uning broker bilan aloqasi yo'q bo'lsa BrokerError beradi: bunday paytda
        ochiq savdolar ro'yxatiga ham ishonib bo'lmaydi.
        """
        t, a = self.mt5.terminal_info(), self.mt5.account_info()
        if t is None or a is None:
            raise self._failure("MT5 dasturi javob bermayapti")
        if not t.connected:
            raise BrokerError(10031, "MT5 ning broker serveri bilan aloqasi uzilgan")
        out = []
        if not t.trade_allowed:
            out.append("MT5 da AutoTrading (Algo Trading) tugmasi o'chiq, uni yoqing")
        if getattr(t, "tradeapi_disabled", False):
            out.append(f"MT5 da Python orqali savdo taqiqlangan. {PYTHON_BAN} belgisini olib tashlang")
        if not a.trade_allowed:
            out.append("Hisobga faqat ko'rish paroli bilan kirilgan yoki savdo o'chirilgan. Asosiy parol bilan kiring")
        elif not a.trade_expert:
            out.append("Broker bu hisobda avtomatik savdoga ruxsat bermagan")
        return out

    # --- vaqt ------------------------------------------------------------------------

    def now(self) -> int:
        """Hozirgi UTC vaqt, broker soati bo'yicha."""
        return math.floor(self._clock() + self._skew)

    def silence(self) -> float:
        """Oxirgi yangi narxdan beri o'tgan soniyalar."""
        return math.inf if self._stamp is None else self.now() - (self._stamp - self.offset)

    def _observe(self, stamp: float) -> None:
        """Yangi tik kelganda server soati UTC dan qancha farq qilishini o'lchaydi."""
        if stamp == self._stamp:
            return
        self._stamp = stamp
        diff = stamp - self._clock()
        offset = round(diff / 1800) * 1800
        if abs(offset) > MAX_OFFSET:
            return
        same, count = self._vote
        self._vote = (offset, count + 1 if offset == same else 1)
        if offset != self.offset or not self.synced:
            if self._vote[1] < VOTES:
                return
            self.offset, self.synced = offset, True
            self._lags.clear()
        self._lags.append(diff - offset)
        self._skew = max(self._lags)  # tik kechikishi mumkin, vaqtidan oldin kelolmaydi

    # --- o'qish ----------------------------------------------------------------------

    def _failure(self, text: str) -> BrokerError:
        code, detail = self.mt5.last_error()
        return BrokerError(code if code != 1 else -1, f"{text}: {detail}")

    def _rows(self, rows, what: str) -> tuple:
        """Bo'sh natija ham, xato ham None bo'lib kelishi mumkin. Ikkalasini ajratish shart."""
        if rows is None:
            if self.mt5.last_error()[0] != 1:
                raise self._failure(f"MT5 dan {what} olinmadi")
            return ()
        return rows

    def account(self) -> Account:
        a = self.mt5.account_info()
        if a is None or not a.login:  # terminal qayta ulanayotgan bo'lishi mumkin
            raise self._failure("Hisob ma'lumoti olinmadi")
        if int(a.login) != self._login:
            raise SetupError(OTHER_ACCOUNT)
        return Account(float(a.balance), float(a.equity), a.currency, int(a.login), a.server, a.trade_mode != 2)

    def tick(self) -> Tick:
        t = self.mt5.symbol_info_tick(self._name)
        if t is None or not t.bid or not t.ask:
            raise BrokerError(NO_PRICE, TEXTS[NO_PRICE])
        self._observe(t.time_msc / 1000 if t.time_msc else float(t.time))
        return Tick(float(t.bid), float(t.ask))

    def positions(self) -> list[Position]:
        return [Position(int(p.ticket), 1 if p.type == BUY else -1, float(p.volume), float(p.price_open), float(p.sl),
                         float(p.tp) or None, int(p.time) - self.offset, float(p.profit + p.swap), int(p.magic), p.comment)
                for p in self._rows(self.mt5.positions_get(symbol=self._name), "ochiq savdolar")]

    def orders(self) -> list[Order]:
        return [Order(int(o.ticket), 1 if o.type % 2 == 0 else -1, float(o.volume_current), float(o.price_open), float(o.sl),
                      float(o.tp) or None, int(o.time_expiration) - self.offset, int(o.magic), o.comment)
                for o in self._rows(self.mt5.orders_get(symbol=self._name), "orderlar")]

    def closed(self, ticket: int) -> Closed | None:
        """Yopilgan pozitsiya natijasi. Tarix kechroq yangilansa None, keyingi qadamda yana so'raladi."""
        deals = self._rows(self.mt5.history_deals_get(position=int(ticket)), "savdolar tarixi")
        came = [d for d in deals if d.entry == 0]
        left = [d for d in deals if d.entry != 0]
        volume = lambda rows: sum(d.volume for d in rows)
        if not came or volume(left) < volume(came) - 1e-9:
            return None
        price = lambda rows: sum(d.price * d.volume for d in rows) / volume(rows)
        last = max(left, key=lambda d: d.time)
        profit = sum(d.profit + d.swap + d.commission + getattr(d, "fee", 0.0) for d in deals)
        return Closed(round(price(left), self.symbol.digits), float(profit), int(last.time) - self.offset,
                      DEAL_REASONS.get(int(last.reason), "qo'lda"), price(came), int(came[0].time) - self.offset)

    def gone(self, ticket: int) -> bool:
        """Kutuvchi order ishlamasdan o'chgani aniqmi. Tarixda hali ko'rinmasa, bu noma'lum degani."""
        found = self._rows(self.mt5.history_orders_get(ticket=int(ticket)), "orderlar tarixi")
        return any(o.state in NOT_FILLED for o in found)

    # --- shamlar ------------------------------------------------------------------------

    def _to_bars(self, tf: str, raw: np.ndarray) -> Bars:
        b = Bars(tf, raw["time"].astype(np.int64) - self.offset, o=raw["open"], h=raw["high"], l=raw["low"], c=raw["close"],
                 v=raw["tick_volume"], spread=raw["spread"] * self._info.point)
        if len(b) and self._clock() + self._skew < b.end[-1] + CLOSE_DELAY:
            b = b[:-1]  # oxirgi sham hali yopilmagan
        return b

    def _rates(self, tf: str, start: int, count: int, tries: int = 5):
        for k in range(tries):  # birinchi so'rovda terminal tarixni serverdan endi yuklay boshlaydi
            raw = self.mt5.copy_rates_from_pos(self._name, TIMEFRAMES[tf], int(start), int(count))
            if raw is not None and len(raw):
                return raw
            if k + 1 < tries:
                self._sleep(0.5)
        return None

    def bars(self, tf: str, count: int) -> Bars:
        """Oxirgi yopilgan shamlar."""
        limit = int(self.mt5.terminal_info().maxbars or 100_000)
        raw = self._rates(tf, 0, min(count + 1, limit))
        if raw is None:
            raise self._failure(f"{tf} shamlari olinmadi")
        return self._to_bars(tf, raw)[-count:]

    def history(self, tf: str, chunk: int = 20_000, progress=lambda count: None) -> Bars:
        """Terminal bera oladigan hamma tarix."""
        parts = self.history_parts(tf, chunk)
        while True:
            try:
                progress(next(parts))
            except StopIteration as done:
                return done.value

    def history_parts(self, tf: str, chunk: int = 20_000):
        """Tarixni bo'laklab oladi: har bo'lakdan keyin olingan shamlar sonini beradi, oxirida Bars qaytaradi."""
        limit = int(self.mt5.terminal_info().maxbars or 100_000)
        parts, start = [], 0
        while start < limit:
            raw = self._rates(tf, start, min(chunk, limit - start), tries=5 if start == 0 else 3)
            if raw is None:
                break
            parts.append(raw)
            start += len(raw)
            yield start
        if not parts:
            raise self._failure(f"{tf} tarixi olinmadi")
        rows = np.concatenate(parts)
        # Yuklash paytida yangi sham ochilsa, bitta sham ikki bo'lakka ham tushib qoladi
        _, first = np.unique(rows["time"], return_index=True)
        return self._to_bars(tf, rows[first])

    def costs(self, m5: Bars) -> dict:
        """Backtest uchun xarajatlar: shu hisobning o'z shartlaridan."""
        s, value = self._info, self.symbol.value
        price = float(m5.c[-1])
        if s.swap_mode == 1:  # punktda
            night = lambda x: float(x) * s.point * value
        elif s.swap_mode in (5, 6):  # yillik foizda
            night = lambda x: float(x) / 100 / 360 * price * value
        else:
            night = float
        deals = [d for d in self._rows(self.mt5.history_deals_get(0, int(self.now() + self.offset + 86400)), "tarix")
                 if d.symbol == self._name]
        lots = sum(d.volume for d in deals if d.entry == 0)
        paid = -sum(d.commission + getattr(d, "fee", 0.0) for d in deals)
        usual = m5.spread[-2000:]
        usual = usual[usual > 0]
        return {"slippage": 0.05, "commission": round(paid / lots, 2) if lots and paid > 0 else 0.0,
                "swap_long": night(s.swap_long), "swap_short": night(s.swap_short),
                "min_spread": round(float(np.median(usual)) if len(usual) else 0.3, 4)}

    def terms(self, m5: Bars) -> dict:
        """Tarix bilan birga saqlanadigan shartlar: backtest aynan shu hisobdagidek hisoblasin."""
        s = self.symbol
        return {"symbol": s.name, "costs": self.costs(m5),
                "lot": {"value": s.value, "vol_min": s.vol_min, "vol_step": s.vol_step, "vol_max": s.vol_max}}

    def margin(self, lots: float) -> float:
        """Shu lotni ochish uchun kerakli marja."""
        return float(self.mt5.order_calc_margin(BUY, self._name, float(lots), self.tick().ask) or 0.0)

    # --- savdo ----------------------------------------------------------------------------

    def _fillings(self, pending: bool) -> list[int]:
        """Ishlagan rejim birinchi, keyin qolganlari."""
        allowed = [f for f, bit in ((FOK, 1), (IOC, 2)) if self._info.filling_mode & bit]
        order = [RETURN, *allowed, FOK, IOC] if pending else [*allowed, RETURN, FOK, IOC]
        if pending in self._filling:
            order.insert(0, self._filling[pending])
        return list(dict.fromkeys(order))

    def _send(self, request: dict):
        """So'rovni yuboradi. Javob kelmasa takrorlamaydi: ikkinchi order ochilib qolishi mumkin."""
        kinds = {"volume": float, "price": float, "sl": float, "tp": float, "comment": str}
        request = {k: kinds.get(k, int)(v) if k != "symbol" else v for k, v in request.items()}
        action, pending = request["action"], request["action"] == PENDING
        fillings = self._fillings(pending) if action in (DEAL, PENDING) else [None]
        for filling in fillings:
            if filling is not None:
                request["type_filling"] = filling
            for attempt in range(3):
                if action == DEAL:
                    tick = self.tick()
                    request["price"] = round(tick.ask if request["type"] == BUY else tick.bid, self.symbol.digits)
                result = self.mt5.order_send(request)
                if result is None:
                    raise self._failure("MT5 javob bermadi")
                if result.retcode in OK:
                    if filling is not None:
                        self._filling[pending] = filling
                    return result
                if result.retcode not in MOVED or attempt == 2:
                    break
                self._sleep(0.3)
            if result.retcode != BAD_FILLING:
                break
        raise BrokerError(int(result.retcode), TEXTS.get(result.retcode, result.comment or "Broker rad etdi"))

    def _price(self, x: float | None) -> float:
        return 0.0 if x is None else round(float(x), self.symbol.digits)

    def market(self, side, lots, sl, tp, magic, comment):
        result = self._send({"action": DEAL, "symbol": self._name, "volume": lots, "type": BUY if side > 0 else SELL,
                             "sl": self._price(sl), "tp": self._price(tp), "deviation": round(0.5 / self._info.point),
                             "magic": magic, "comment": comment})
        ticket = int(result.order)
        for _ in range(10):  # haqiqiy kirish narxi pozitsiyaning o'zida
            found = self.mt5.positions_get(ticket=ticket)
            if found:
                return ticket, float(found[0].price_open)
            self._sleep(0.1)
        tick = self.tick()
        return ticket, float(result.price) or (tick.ask if side > 0 else tick.bid)

    def stop_order(self, side, lots, price, sl, tp, expires, magic, comment, oco=None):
        """Kutuvchi order. Muddati brokerda ham turadi: robot o'chib qolsa, order o'zi bekor bo'ladi."""
        request = {"action": PENDING, "symbol": self._name, "volume": lots, "type": BUY_STOP if side > 0 else SELL_STOP,
                   "price": self._price(price), "sl": self._price(sl), "tp": self._price(tp), "magic": magic,
                   "comment": comment}
        if self._info.expiration_mode & 4:
            request |= {"type_time": SPECIFIED, "expiration": int(expires) + self.offset}
        else:
            request |= {"type_time": TODAY if self._info.expiration_mode & 2 else GTC}
        return int(self._send(request).order)

    def modify(self, ticket, sl, tp):
        self._send({"action": SLTP, "symbol": self._name, "position": ticket, "sl": self._price(sl), "tp": self._price(tp)})

    def close(self, ticket):
        found = self._rows(self.mt5.positions_get(ticket=int(ticket)), "pozitsiya")
        if not found:
            raise BrokerError(10036, TEXTS[10036])
        p = found[0]
        self._send({"action": DEAL, "symbol": self._name, "position": ticket, "volume": p.volume,
                    "type": SELL if p.type == BUY else BUY, "deviation": round(0.5 / self._info.point),
                    "magic": p.magic, "comment": "OR yopish"})

    def cancel(self, ticket):
        self._send({"action": REMOVE, "order": ticket})
