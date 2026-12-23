import time

import numpy as np
import pytest

from oltin_robot import backtest as bt
from oltin_robot import history
from oltin_robot.bars import Market, resample
from oltin_robot.brokers.base import Symbol
from oltin_robot.catalog import ALL_KEYS
from oltin_robot.settings import Settings


def savdolar(natijalar, boshi=0, qadam=1000):
    return [{"result_r": r, "result_usd": r * 50, "opened": boshi + i * qadam, "closed": boshi + i * qadam + 500,
             "sl0": 90.0, "entry": 100.0, "value": 100.0, "state": "yopildi"} for i, r in enumerate(natijalar)]


# --- hisob ------------------------------------------------------------------------


def test_korsatkichlar():
    p = bt.summarize(savdolar([2, -1, -1, 2, 0.5]), 4.0)
    assert p.trades == 5
    assert p.winrate == pytest.approx(60)
    assert p.avg_r == pytest.approx(0.5)
    assert p.profit_factor == pytest.approx(4.5 / 2)
    assert p.total_r == pytest.approx(2.5)
    assert p.drawdown_pct == 4.0


def test_zararsiz_va_bosh_royxat():
    assert bt.summarize(savdolar([1, 2]), 0).profit_factor == 99
    bosh = bt.summarize([], 0)
    assert (bosh.trades, bosh.avg_r, bosh.profit_factor) == (0, 0, 0)


def test_pasayish_choqqidan_hisoblanadi():
    assert bt.max_drawdown(np.array([100, 110, 99, 120, 114.0])) == pytest.approx(10)
    assert bt.max_drawdown(np.array([])) == 0


YAXSHI = [2, -1, 2, -1]  # PF 2, kutilma +0.5
YOMON = [1, -1, 1, -1]  # PF 1


@pytest.mark.parametrize("birinchi, oxirgi, pasayish, hukm", [
    (YAXSHI * 20, YAXSHI * 8, 5, "otdi"),
    (YAXSHI * 10, YAXSHI * 5, 5, "kam"),  # 60 ta savdo
    (YAXSHI * 25, YAXSHI * 3, 5, "kam"),  # oxirgi bo'lakda 12 ta
    (YOMON * 20, YAXSHI * 8, 5, "otmadi"),
    (YAXSHI * 20, YOMON * 8, 5, "otmadi"),  # sozlashda ko'rilmagan tarixda ishlamadi
    (YAXSHI * 20, YAXSHI * 8, 21, "otmadi"),
])
def test_qollanma_mezoni(birinchi, oxirgi, pasayish, hukm):
    a, z = bt.summarize(savdolar(birinchi), pasayish), bt.summarize(savdolar(oxirgi), 3)
    verdict, why = bt.judge(a, z)
    assert verdict == hukm
    assert (why == "") == (hukm == "otdi")
    assert "tekshiruv davrda" not in why


# --- yugurtirish -------------------------------------------------------------------


@pytest.fixture(scope="module")
def qisqa(market):
    return Market(market.m5[-30000:], market.h1)


@pytest.mark.parametrize("key", ["12:H4", "28:M15", "29:M5", "43:M15", "88:M5", "36:D1"])
def test_sakrab_yugurish_har_shamni_koradigan_bilan_bir_xil(qisqa, key):
    """Bo'sh shamlarni tashlab ketish natijani o'zgartirmasligi kerak."""
    tez = bt.run(qisqa, [key], Settings())
    sekin = bt.run(qisqa, [key], Settings(), skip_idle=False)
    qism = lambda r: [(t["side"], t["opened"], t["closed"], t["entry"], t["result_usd"], t["reason"]) for t in r.trades]
    assert qism(tez) == qism(sekin)
    assert len(tez.trades) > 0


def test_hisobot_ikki_bolakka_ajraladi(qisqa):
    r = bt.report(qisqa, "88:M5", Settings())
    chegara = qisqa.m5.t[0] + 0.7 * (qisqa.m5.end[-1] - qisqa.m5.t[0])
    assert r["first"]["trades"] + r["last"]["trades"] == r["all"]["trades"] > 50
    assert r["split"] == pytest.approx(chegara, abs=300)
    assert r["verdict"] in ("otdi", "otmadi", "kam")
    assert r["min_balance"] > 100
    assert len(r["curve"]) <= 200 and r["curve"][-1][1] == pytest.approx(r["all"]["total_r"], abs=0.01)


def test_lot_cheklovi_kichik_balansda_savdoni_kamaytiradi(qisqa):
    erkin = bt.run(qisqa, ["28:M15"], Settings(), balance=300)
    haqiqiy = bt.run(qisqa, ["28:M15"], Settings(), balance=300, real_lots=True)
    assert len(erkin.trades) > 10 > len(haqiqiy.trades)


def test_har_xarajat_aniq_miqdorda_hisobga_olinadi(qisqa):
    yur = lambda **c: bt.run(qisqa, ["28:M15"], Settings(), costs=bt.Costs(**{"slippage": 0, **c})).trades
    asl, komissiya = yur(), yur(commission=20)
    assert len(asl) == len(komissiya) > 20
    for a, z in zip(asl, komissiya):  # 1 lotga 20$, SL masofasining 1 lotdagi puliga nisbatan
        assert a["result_r"] - z["result_r"] == pytest.approx(20 / (abs(a["entry"] - a["sl0"]) * 100), abs=0.002)
    spred = lambda trades: {round(t["spread"], 6) for t in trades}
    assert min(spred(asl)) == 0.24 and min(spred(yur(min_spread=0.5))) == 0.5
    siljish = {t["signal_at"]: t for t in yur(slippage=0.3)}
    farq = [t["side"] * (siljish[t["signal_at"]]["entry"] - t["entry"]) for t in asl if t["signal_at"] in siljish]
    assert len(farq) > 20 and np.median(farq) == pytest.approx(0.3)


def test_tarix_fayli_va_parallel_hisob(qisqa, tmp_path):
    f = tmp_path / "tarix.npz"
    history.save(f, qisqa, {"symbol": "XAUUSDm", "costs": {"commission": 7, "min_spread": 0.4},
                            "lot": {"value": 90.0, "vol_min": 0.02, "vol_step": 0.02, "vol_max": 50.0}})
    m, meta = history.load(f)
    assert meta["symbol"] == "XAUUSDm"
    np.testing.assert_array_equal(m.m5.c, qisqa.m5.c)
    np.testing.assert_array_equal(m.h1.end, qisqa.h1.end)
    kalit = ["28:M15", "12:H4", "JAMI"]
    natija = dict(bt.run_many(f, kalit, Settings(), workers=2))
    assert set(natija) == set(kalit)
    shart = {"costs": bt.Costs(commission=7, min_spread=0.4),
             "symbol": Symbol(value=90, vol_min=0.02, vol_step=0.02, vol_max=50)}
    assert natija["28:M15"] == bt.report(m, "28:M15", Settings(), **shart)
    assert natija["JAMI"] == bt.report(m, "JAMI", Settings(), **shart)
    ish = bt.run_many(f, [*ALL_KEYS], Settings(), workers=1)
    boshi = time.monotonic()
    next(ish)
    ish.close()  # to'xtatilganda qolgan yuzdan ortiq test bajarilmaydi
    assert time.monotonic() - boshi < 8


def test_kuchli_kompyuterda_ham_jarayonlar_soni_cheklangan(monkeypatch):
    """Har jarayon tarixni o'z xotirasiga oladi. Windows'da 61 tadan ko'p jarayon ochib ham bo'lmaydi."""
    soni = []

    def hovuz(workers, *_):
        soni.append(workers)
        raise StopAsyncIteration

    monkeypatch.setattr(bt.os, "cpu_count", lambda: 96)
    monkeypatch.setattr(bt, "ProcessPoolExecutor", hovuz)
    with pytest.raises(StopAsyncIteration):
        next(bt.run_many("yoq.npz", [*ALL_KEYS], Settings()))
    assert soni == [8]


@pytest.mark.parametrize("soat", [0.1, 1, 2, 9, 20, 60])
def test_tarix_juda_qisqa_bolsa_xato_emas_kam_deydi(qisqa, soat):
    """MT5 yangi o'rnatilgan bo'lsa, tarix bir necha soatlik bo'lishi mumkin."""
    oxiri = int(np.searchsorted(qisqa.m5.end, qisqa.m5.t[-1] // 86400 * 86400 + 12 * 3600))  # kun o'rtasi
    m5 = qisqa.m5[oxiri - round(soat * 12): oxiri]
    m = Market(m5, resample(m5, "H1"))
    assert {bt.report(m, k, Settings())["verdict"] for k in [*ALL_KEYS, bt.COMBINED]} == {"kam"}


def test_h4_strategiyasi_m5_dan_oldingi_davrda_ham_sinaladi(qisqa):
    """M5 tarixi qisqa, H1 uzun bo'lsa ham H4 savdolari butun davrdan yig'iladi."""
    m5_boshi = qisqa.m5.t[0]
    h4 = bt.run(qisqa, ["12:H4"], Settings())
    assert h4.start == qisqa.h1.t[0] < m5_boshi
    assert sum(t["opened"] < m5_boshi for t in h4.trades) > 20 and any(t["opened"] > m5_boshi for t in h4.trades)
    h1 = bt.run(qisqa, ["1:H1"], Settings())  # H1 da juma yopilishi 30 daqiqalik aniqlikni talab qiladi
    assert h1.start == m5_boshi


def test_jamlangan_sinov_haqiqiy_limitlar_bilan(qisqa):
    s = Settings(strategies=("28:M15", "88:M5"), day_loss_pct=1.0)
    r = bt.report(qisqa, bt.COMBINED, s, balance=5000)
    alohida = [bt.report(qisqa, k, s, balance=5000)["all"]["trades"] for k in s.strategies]
    assert r["key"] == "JAMI" and 0 < r["all"]["trades"] < sum(alohida)
    assert r["settings"]["strategies"] == ["28:M15", "88:M5"] and r["settings"]["day_loss_pct"] == 1.0
    assert r["risk_pct"] == 0.5 and "news_before" not in r["settings"]  # sinovda yangilik filtri yo'q
    assert bt.report(qisqa, bt.COMBINED, s, balance=50)["all"]["trades"] == 0  # 50$ ga 0.01 lot ham ko'p


@pytest.mark.parametrize("key", ["88:M5", bt.COMBINED])
def test_hisob_boshqa_valyutada_bolsa_ham_natija_bir_xil(qisqa, key):
    """So'm hisobida 1 lotning narxi, svop, komissiya va balans birga 12 000 barobar katta."""
    kurs, s = 12_000, Settings(strategies=("28:M15", "88:M5"))
    a = bt.report(qisqa, key, s, costs=bt.Costs(commission=7, swap_long=-30), balance=5000)
    z = bt.report(qisqa, key, s, costs=bt.Costs(commission=7 * kurs, swap_long=-30 * kurs), balance=5000 * kurs,
                  symbol=Symbol(value=100 * kurs))
    assert a["all"]["trades"] > 20 and z["verdict"] == a["verdict"]
    assert z["all"] == pytest.approx(a["all"], abs=0.02)  # puldagi tiyinlar har xil yaxlitlanadi
    assert z["min_balance"] == pytest.approx(a["min_balance"] * kurs, rel=0.01)


def test_yakka_sinovda_umumiy_limitlar_xalaqit_bermaydi(qisqa):
    qattiq = bt.report(qisqa, "88:M5", Settings(day_loss_pct=1, week_loss_pct=2, month_loss_pct=3, loss_streak=2))
    yumshoq = bt.report(qisqa, "88:M5", Settings(day_loss_pct=5, week_loss_pct=10, month_loss_pct=15, loss_streak=6))
    assert qattiq["all"] == yumshoq["all"]


def test_tarix_oxirida_ochiq_qolgan_savdo_yopiladi(qisqa):
    uzun = max(bt.run(qisqa, ["12:H4"], Settings()).trades, key=lambda t: t["closed"] - t["opened"])
    n = int(np.searchsorted(qisqa.m5.end, (uzun["opened"] + uzun["closed"]) // 2))
    n = n if n > 1000 else 5000
    r = bt.run(Market(qisqa.m5[:n], qisqa.h1), ["12:H4", "88:M5"], Settings(same_side_max=5))
    assert r.trades[-1]["reason"] == "Tarix tugadi" and r.trades[-1]["closed"] == qisqa.m5.end[n - 1]
    assert r.equity[-1] == pytest.approx(10_000 + sum(t["result_usd"] for t in r.trades), abs=0.5)


def test_hisobot_json_ga_aylanadi(qisqa):
    import json

    r = bt.report(qisqa, "28:M15", Settings())
    assert json.loads(json.dumps(r)) == r
