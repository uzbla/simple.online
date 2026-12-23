"""O'z-o'zini tekshirish: kompyuterda hammasi joyidami, bo'lmasa nima qilish kerak."""
from __future__ import annotations

import time

from .brokers import mt5 as api
from .brokers.base import MAGIC, BrokerError
from .brokers.mt5 import MARKET_CLOSED, MT5Broker, SetupError
from .config import Config
from .sessions import market_open

CONSTANTS = {"TRADE_ACTION_DEAL": api.DEAL, "TRADE_ACTION_PENDING": api.PENDING, "TRADE_ACTION_SLTP": api.SLTP,
             "TRADE_ACTION_REMOVE": api.REMOVE, "TIMEFRAME_M5": 5, "TIMEFRAME_H1": 16385, "ORDER_TYPE_BUY_STOP": 4,
             "ORDER_TYPE_SELL_STOP": 5, "ORDER_FILLING_FOK": 0, "ORDER_FILLING_IOC": 1, "ORDER_FILLING_RETURN": 2,
             "ORDER_TIME_SPECIFIED": 2, "ACCOUNT_TRADE_MODE_REAL": 2, "ACCOUNT_MARGIN_MODE_RETAIL_HEDGING": 2,
             "SYMBOL_TRADE_MODE_FULL": 4, "DEAL_REASON_SL": 4, "DEAL_REASON_TP": 5}


class Checklist:
    def __init__(self, out=print):
        self.out, self.failed, self.warned = out, 0, 0

    def ok(self, text: str) -> None:
        self.out(f"[OK]      {text}")

    def warn(self, text: str) -> None:
        self.warned += 1
        self.out(f"[DIQQAT]  {text}")

    def fail(self, text: str) -> None:
        self.failed += 1
        self.out(f"[XATO]    {text}")


def check_mt5(mt5, config: Config, log: Checklist, *, clock=time.time, sleep=time.sleep) -> MT5Broker | None:
    wrong = [name for name, value in CONSTANTS.items() if getattr(mt5, name, value) != value]
    if wrong:
        log.fail(f"MetaTrader5 kutubxonasi kutilgandan boshqacha: {', '.join(wrong)}. Robotni ishga tushirmang.")
        return None
    broker = MT5Broker(mt5, config.symbol, config.allow_real, clock=clock, sleep=sleep)
    try:
        broker.connect(config.mt5_path)
        account, symbol, tick = broker.account(), broker.symbol, broker.tick()
        log.ok(f"MT5 hisobi: {'demo' if account.demo else 'HAQIQIY PUL'}, {account.server}, "
               f"balans {account.balance:.2f} {account.currency}")
        for problem in broker.problems():
            log.fail(problem)
        log.ok(f"Oltin belgisi: {symbol.name}, narx {tick.bid:.2f}, spred {tick.spread:.2f}$, "
               f"eng kichik lot {symbol.vol_min:g}")
        _check_clock(broker, account.server, log)
        _check_bars(mt5, broker, log)
        need = broker.margin(symbol.vol_min)
        if need > account.equity:
            log.fail(f"Eng kichik lot uchun {need:.0f} {account.currency} marja kerak, hisobda yetarli emas")
        else:
            log.ok(f"Eng kichik lot uchun marja: {need:.2f} {account.currency}")
    except (SetupError, BrokerError) as e:
        log.fail(str(e))
        return None
    return broker


def _check_clock(broker: MT5Broker, server: str, log: Checklist) -> None:
    hours = broker.offset / 3600
    if not broker.synced:
        log.warn("Yangi narx kelmadi, bozor yopiq bo'lishi mumkin. Bozor ochilganda yana tekshiring")
    elif hours and "exness" in server.lower():
        log.warn(f"Kompyuter soati va Exness serveri orasida {hours:+g} soat farq bor, 0 bo'lishi kerak. "
                 "Windows soati va vaqt mintaqasini to'g'rilang")
    else:
        log.ok(f"Server soati UTC dan {hours:+g} soat farq qiladi")
    if abs(broker._skew) > 60:
        log.warn(f"Kompyuter soati {abs(broker._skew):.0f} soniya adashgan. Windows'da soatni internet bilan moslang")


def _check_bars(mt5, broker: MT5Broker, log: Checklist) -> None:
    for tf, least in (("M5", 5000), ("H1", 6500)):
        n = len(broker.bars(tf, 12_000))
        (log.ok if n >= least else log.warn)(f"{tf} shamlari: {n} ta" + ("" if n >= least else
                                             f", kamida {least} ta kerak. XAUUSD {tf} grafigini oching va biroz kuting"))
    limit = int(mt5.terminal_info().maxbars or 0)
    if limit < 500_000:
        log.warn(f"MT5 da grafik uchun {limit} ta sham chegarasi bor. Uzoqroq tarixda sinash uchun Tools > Options > "
                 "Charts > Max bars in chart ni Unlimited qiling va MT5 ni qayta oching")


def trading_now(broker: MT5Broker) -> bool:
    """Jadval bo'yicha bozor ochiq va narx haqiqatan yuryapti."""
    return broker.synced and market_open(broker.now())


def trial_trade(broker: MT5Broker, log: Checklist, sleep=time.sleep) -> None:
    """Demo hisobda eng kichik lot bilan hamma amalni bir marta bajarib ko'radi va izini tozalaydi."""
    if not broker.account().demo:
        log.fail("Sinov savdosi faqat demo hisobda qilinadi")
        return
    closed = "Bozor yopiq, sinov savdosini bozor ochilganda qiling"
    if not trading_now(broker):
        log.warn(closed)
        return
    lot, tick = broker.symbol.vol_min, broker.tick()
    far = max(20.0, 50 * tick.spread, 3 * broker.symbol.stops)
    ticket = order = None
    try:
        ticket, price = broker.market(1, lot, tick.bid - far, tick.ask + far, MAGIC, "OR sinov")
        log.ok(f"Savdo ochildi: {lot:g} lot, {price:.2f}")
        broker.modify(ticket, tick.bid - far - 1, tick.ask + far)
        log.ok("SL ko'chirildi")
        order = broker.stop_order(1, lot, tick.ask + far, tick.ask, tick.ask + 2 * far, broker.now() + 3600, MAGIC,
                                  "OR sinov")
        log.ok("Kutuvchi order qo'yildi")
        broker.cancel(order)
        order = None
        log.ok("Kutuvchi order bekor qilindi")
    except BrokerError as e:
        if e.code == MARKET_CLOSED:
            log.warn(closed)
        else:
            log.fail(f"Sinov savdosi: {e}")
    finally:
        for undo, target in ((broker.cancel, order), (broker.close, ticket)):
            if target is None:
                continue
            try:
                undo(target)
            except BrokerError as e:
                log.fail(f"#{target} yopilmadi, MT5 da qo'lda yoping. {e}")
    if ticket is None:
        return
    for _ in range(20):
        done = broker.closed(ticket)
        if done:
            log.ok(f"Savdo yopildi, natija {done.profit:+.2f}{broker.symbol.unit} (bu spred va siljish narxi)")
            return
        sleep(0.5)
    log.warn("Savdo yopildi, lekin natijasi MT5 tarixida hali ko'rinmadi")
