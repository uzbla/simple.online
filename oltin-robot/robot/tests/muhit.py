"""Testlar uchun to'liq muhit: haqiqiy PHP panel, haqiqiy robot va soxta MT5."""
from panel_server import Brauzer, PanelServer
from soxta_mt5 import SoxtaMT5

from oltin_robot.bars import Market, resample
from oltin_robot.brokers.mt5 import MT5Broker
from oltin_robot.link import Link
from oltin_robot.panel import PanelSync
from oltin_robot.runner import Runner
from oltin_robot.store import Store
from oltin_robot.tester import Tester as Sinovchi
from yasash import Fixed, m5_bars, one_signal, utc

T = utc(2026, 1, 14, 10)


class Muhit:
    signallar = None

    def __init__(self, tmp_path, bozor=None):
        self.server = PanelServer(tmp_path)
        self.egasi = Brauzer(self.server)
        self.egasi.install()
        self.kalit = self.egasi.get("api.php?q=sozlama_ini").text.split("kalit = ")[1][:64]
        self.db = tmp_path / "robot.db"
        if bozor:
            self.mt5 = SoxtaMT5(bozor)
            self.yoq()
            return
        narx = [3600.0] * 8 + [3600 + k for k in range(1, 13)] + [3612.0] * 200
        b = m5_bars(T, narx, spread=0.2)
        self.mt5 = SoxtaMT5(Market(b, resample(b, "H1")))
        self.signallar = Fixed(one_signal(b, [2, 30], key="1:H1", sl=3590, tp_r=5),
                               one_signal(b, [2], key="28:M15", sl=3590, tp1_r=1, tp_r=5))
        self.yoq()

    def yoq(self):
        """Robotni (qayta) ishga tushirish."""
        broker = MT5Broker(self.mt5, clock=self.mt5.sim.now, sleep=lambda s: None)
        broker.connect()
        store = Store(self.db)
        self.sync = PanelSync(Link(f"{self.server.url}/robot.php", self.kalit), Store(self.db))
        self.tester = Sinovchi(self.db.parent / "tarix" / "xauusd.npz", self.sync.add_report)
        self.robot = Runner(broker, store, self.sync, self.tester, signals=self.signallar, clock=self.mt5.sim.now)
        self.sync.exchange_once()
        self.robot.cycle()

    def qadam(self, i):
        self.mt5.sim.advance(i)
        self.robot.cycle()
        self.sync.exchange_once()
        self.robot.cycle()
        self.sync.exchange_once()
        return self.egasi.holat()

    def buyruq(self):
        return self.egasi.holat()["commands"][0]
