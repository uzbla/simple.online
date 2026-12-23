import numpy as np
import pytest

from oltin_robot.bars import resample
from oltin_robot.brokers.base import BrokerError, Symbol
from oltin_robot.brokers.sim import SimBroker
from oltin_robot.engine import Engine
from oltin_robot.store import Store
from yasash import Fixed, bars, journal, log_text, m5_bars, make_engine, one_signal, play, utc

CHORSHANBA = utc(2026, 1, 14, 10)


def qator(*parts):
    """(narx, soni) bo'laklaridan yopilishlar ro'yxati."""
    out = []
    for price, count in parts:
        out += [price] * count
    return out


def yuk(a, z, n):
    return list(np.linspace(a, z, n + 1)[1:])


# --- kirish va chiqish ------------------------------------------------------


def test_tp_2r_beradi():
    b = m5_bars(CHORSHANBA, qator((3600, 4)) + yuk(3600, 3630, 30))
    e = play(make_engine(b, one_signal(b, 2, sl=3590, tp_r=2))[0])
    (t,) = journal(e)
    assert t["state"] == "yopildi" and t["reason"] == "TP"
    assert t["entry"] == pytest.approx(3600.2) and t["sl0"] == 3590
    assert t["lots"] == pytest.approx(0.04)  # 50$ / (10.2 * 100) = 0.049
    assert t["risk_usd"] == pytest.approx(0.04 * 10.2 * 100)
    assert t["tp"] == pytest.approx(3600.2 + 20.4)
    assert t["result_r"] == pytest.approx(2, abs=0.01)
    assert e.broker.account().balance == pytest.approx(10_000 + t["result_usd"])
    assert "+2.0R" in log_text(e)


def test_sl_bir_r_yoqotadi_va_sell_ham_ishlaydi():
    b = m5_bars(CHORSHANBA, qator((3600, 4)) + yuk(3600, 3630, 30))
    e = play(make_engine(b, one_signal(b, 2, side=-1, sl=3610, tp_r=2))[0])
    (t,) = journal(e)
    assert t["reason"] == "SL" and t["result_r"] == pytest.approx(-1, abs=0.01)
    assert t["sl0"] == pytest.approx(3610.2)  # SELL da SL ga spred qo'shiladi


def test_signal_shami_yopilmaguncha_kirmaydi():
    b = m5_bars(CHORSHANBA, qator((3600, 10)))
    e, _ = make_engine(b, one_signal(b, 5, sl=3590, tp_r=2))
    play(e, 0, 5)
    assert journal(e) == []
    play(e, 5, 6)
    assert journal(e)[0]["opened"] == b.end[5]


def test_chiqish_qoidasi_va_vaqt():
    b = m5_bars(CHORSHANBA, qator((3600, 30)))
    e = play(make_engine(b, one_signal(b, 2, sl=3590, exit_at=[2, 9]))[0])
    assert journal(e)[0]["closed"] == b.end[9]  # signal shamining o'zidagi chiqish hisobga olinmaydi
    vaqt = np.full(len(b), b.end[12])
    e = play(make_engine(b, one_signal(b, 2, sl=3590, tp_r=5, close_at=vaqt))[0])
    assert journal(e)[0]["closed"] == b.end[12] and "vaqt" in journal(e)[0]["reason"].lower()


def test_ikki_bolak_birinchi_nishondan_keyin_sl_kirish_narxida():
    b = m5_bars(CHORSHANBA, qator((3600, 4)) + yuk(3600, 3613, 13) + yuk(3613, 3595, 20))
    e = play(make_engine(b, one_signal(b, 2, sl=3590, tp1_r=1, tp_r=3))[0])
    (t,) = journal(e)
    a, z = t["legs"]
    assert a["lots"] == z["lots"] == pytest.approx(0.02)
    assert a["reason"] == "TP" and z["reason"] == "SL"
    assert z["price"] == pytest.approx(t["entry"])  # qolgan yarmi zararsiz yopildi
    assert t["result_r"] == pytest.approx(0.5, abs=0.02)


def test_eng_kichik_lot_bolinmaydi_birinchi_nishonda_toliq_yopiladi():
    b = m5_bars(CHORSHANBA, qator((3600, 4)) + yuk(3600, 3640, 30))
    e = play(make_engine(b, one_signal(b, 2, sl=3590, tp1_r=1, tp_r=3), balance=2500)[0])
    (t,) = journal(e)
    assert t["lots"] == 0.01 and len(t["legs"]) == 1
    assert t["result_r"] == pytest.approx(1, abs=0.02)


def test_trailing_faqat_foyda_tomonga():
    narx = qator((3600, 4)) + yuk(3600, 3620, 10) + qator((3620, 5)) + yuk(3620, 3590, 20)
    b = m5_bars(CHORSHANBA, narx)
    trail = np.full(len(b), 3580.0)  # boshlang'ich SL dan past: tegilmaydi
    trail[10:14] = 3608
    trail[14:] = 3601  # orqaga qaytmaydi
    e = play(make_engine(b, one_signal(b, 2, sl=3590, trail=trail))[0])
    (t,) = journal(e)
    assert t["sl"] == 3608 and t["legs"][0]["price"] == pytest.approx(3608)
    assert t["result_r"] > 0.7
    assert "TP yo'q, risk" in log_text(e)


def test_trailing_narxdan_otib_ketsa_darhol_yopiladi():
    b = m5_bars(CHORSHANBA, qator((3600, 20)))
    trail = np.full(len(b), np.nan)
    trail[8] = 3605  # narx allaqachon bu darajadan past
    e = play(make_engine(b, one_signal(b, 2, sl=3590, trail=trail))[0])
    assert journal(e)[0]["closed"] == b.end[8]


# --- kutuvchi orderlar -------------------------------------------------------


def juft(b, i=2, soat=2):
    until = np.full(len(b), b.end[i] + soat * 3600)
    return (one_signal(b, i, key="29:M5", stop=3605, sl=3595, tp_r=1.5, until=until),
            one_signal(b, i, side=-1, key="29:M5", stop=3595, sl=3605, tp_r=1.5, until=until))


def test_oco_orderlardan_biri_ishlasa_ikkinchisi_ochiriladi():
    b = m5_bars(CHORSHANBA, qator((3600, 6)) + yuk(3600, 3625, 25))
    e = play(make_engine(b, *juft(b))[0])
    a, z = sorted(journal(e), key=lambda t: -t["side"])
    assert a["state"] == "yopildi" and a["reason"] == "TP" and a["entry"] == pytest.approx(3605.2)
    assert z["state"] == "bekor"
    assert not e.broker.orders()


def test_kutuvchi_order_muddati_tugasa_bekor():
    b = m5_bars(CHORSHANBA, qator((3600, 40)))
    e = play(make_engine(b, *juft(b))[0])
    assert {t["state"] for t in journal(e)} == {"bekor"}
    assert not e.broker.orders()


def test_toxtatilsa_kutuvchi_order_ochadi_ochiq_savdo_qoladi():
    b = m5_bars(CHORSHANBA, qator((3600, 30)) + yuk(3600, 3630, 30))
    ochiq = one_signal(b, 2, sl=3590, tp_r=2)
    e, sim = make_engine(b, ochiq, *juft(b, 3))
    play(e, 0, 6)
    assert len(sim.orders()) == 2 and len(sim.positions()) == 1
    e.running = False
    play(e, 6)
    assert {t["state"] for t in journal(e) if t["sid"] == 29} == {"bekor"}
    (t,) = [t for t in journal(e) if t["sid"] == 1]
    assert t["reason"] == "TP"  # to'xtatilgan robot ochiq savdoni oxirigacha kuzatadi


def test_yangi_signal_eski_orderni_almashtiradi():
    b = m5_bars(CHORSHANBA, qator((3600, 40)))
    until = b.end + 7200
    e, sim = make_engine(b, one_signal(b, [2, 14], key="14:H1", stop=3605, sl=3595, tp_r=2, until=until))
    play(e, 0, 16)
    assert len(sim.orders()) == 1
    assert [t["state"] for t in sorted(journal(e), key=lambda t: t["id"])] == ["bekor", "kutmoqda"]


# --- savdo ochilmaydigan holatlar --------------------------------------------


def urinish(vaqt=CHORSHANBA, spread=0.2, sl=3590.0, narx=3600.0, balance=10_000, news=None, **settings):
    b = m5_bars(vaqt, qator((narx, 12)), spread=spread)
    return play(make_engine(b, one_signal(b, 2, sl=sl, tp_r=2), balance=balance, news=news, **settings)[0])


def test_lot_yetmasa_savdo_yoq_va_kerakli_balans_aytiladi():
    e = urinish(balance=1000)
    assert journal(e) == []
    assert "2040$" in log_text(e)  # 10.2$ * 100 * 0.01 / 0.5%


def test_keng_spredda_kirmaydi():
    e = urinish(spread=1.5)
    assert journal(e) == [] and "spred" in log_text(e).lower()
    assert log_text(e).lower().count("spred") == 1  # bir signal uchun bitta xabar


def test_nishon_juda_yaqin_bolsa_kirmaydi():
    b = m5_bars(CHORSHANBA, qator((3600, 12)))
    e = play(make_engine(b, one_signal(b, 2, key="48:M5", sl=3590, tp=3604))[0])
    assert journal(e) == [] and "nishon" in log_text(e).lower()


@pytest.mark.parametrize("vaqt", [utc(2026, 1, 14, 21, 25), utc(2026, 1, 16, 18, 0), utc(2026, 12, 24, 14, 30),
                                  utc(2026, 12, 31, 18, 0), utc(2026, 12, 25, 12)])
def test_tanaffus_juma_kechqurun_va_bayram_oldidan_kirmaydi(vaqt):
    assert journal(urinish(vaqt=vaqt)) == []


def test_yangilik_paytida_kirmaydi():
    class Taqvim:
        def block(self, now, settings):
            return "CPI yangiligi"

    e = urinish(news=Taqvim())
    assert journal(e) == [] and "CPI" in log_text(e)


def test_tashqi_tosiq_bor_paytda_kirmaydi_lekin_signal_kuymaydi():
    """Masalan, AutoTrading o'chiq: yoqilsa, hali yangi bo'lgan signalga kiriladi."""
    b = m5_bars(CHORSHANBA, qator((3600, 40)))
    e, sim = make_engine(b, one_signal(resample(b, "H1"), 0, sl=3590, tp_r=2))
    e.obstacle = "AutoTrading o'chiq"
    play(e, 11, 12)
    assert journal(e) == [] and e.block == "AutoTrading o'chiq"
    e.obstacle = None
    play(e, 12, 13)
    assert len(journal(e)) == 1


@pytest.mark.parametrize("kech, kiradi", [(0, True), (1, True), (3, False)])
def test_eski_signalga_kech_kirmaydi(kech, kiradi):
    """H1 signali 6 daqiqagacha yaroqli. Robot 15 daqiqa kech yonsa, kirmaydi."""
    b = m5_bars(CHORSHANBA, qator((3600, 40)))
    e, _ = make_engine(b, one_signal(resample(b, "H1"), 0, sl=3590, tp_r=2))
    play(e, 11 + kech)
    assert len(journal(e)) == kiradi


def test_bir_tomonga_kopi_bilan_ikki_savdo():
    b = m5_bars(CHORSHANBA, qator((3600, 12)))
    s = [one_signal(b, 2, key=k, sl=3590, tp_r=2) for k in ("1:H1", "3:H1", "4:H1")]
    s.append(one_signal(b, 2, side=-1, key="44:H1", sl=3610, tp_r=2))
    e = play(make_engine(b, *s)[0])
    assert sorted(t["sid"] for t in journal(e)) == [1, 3, 44]
    assert "bir tomonga" in log_text(e).lower()


def test_jami_risk_chegarasi():
    b = m5_bars(CHORSHANBA, qator((3600, 12)))
    s = [one_signal(b, 2, key=k, sl=3590, tp_r=2) for k in ("1:H1", "3:H1", "4:H1", "5:H1")]
    e = play(make_engine(b, *s, risk_pct=1.0, total_risk_pct=2.0, same_side_max=5)[0])
    assert len(journal(e)) == 2
    assert sum(t["risk_usd"] for t in journal(e)) <= 200


def test_pozitsiya_qiymati_balansning_10_barobaridan_oshmaydi():
    e = urinish(sl=3598.0, spread=0.05, risk_pct=2.0)  # formula 0.97 lot beradi = 350 000$
    (t,) = journal(e)
    assert t["lots"] * 100 * t["entry"] <= 10 * 10_000
    assert t["lots"] == pytest.approx(0.27)


# --- limitlar -----------------------------------------------------------------


def test_kunlik_limit_hammasini_yopadi():
    b = m5_bars(CHORSHANBA, qator((3600, 4)) + yuk(3600, 3580, 40))
    s = [one_signal(b, 2, key=k, sl=3570, tp_r=2) for k in ("1:H1", "3:H1")]
    s.append(one_signal(b, 40, key="6:H1", sl=3570, tp_r=2))
    e = play(make_engine(b, *s, risk_pct=1.0, day_loss_pct=1.0)[0])
    t = journal(e)
    assert len(t) == 2 and all(x["state"] == "yopildi" and "limit" in x["reason"] for x in t)
    assert -1.3 < sum(x["result_usd"] for x in t) / 100 <= -1.0
    assert "limiti" in log_text(e)


def test_uch_ketma_ket_zarardan_keyin_yangi_savdo_yoq():
    narx = qator((3600, 3))
    for _ in range(5):
        narx += yuk(3600, 3588, 6) + yuk(3588, 3600, 3) + qator((3600, 3))
    b = m5_bars(CHORSHANBA, narx)
    e = play(make_engine(b, one_signal(b, [2, 14, 26, 38, 50], key="90:M5", sl=3590, tp_r=2))[0])
    assert [t["reason"] for t in journal(e)] == ["SL"] * 3
    assert "Ketma-ket 3" in log_text(e)


def test_kunlik_savdo_juma_yopiladi_h4_esa_qoladi():
    juma = utc(2026, 1, 16, 14)
    b = m5_bars(juma, qator((3600, 95)))
    s = [one_signal(b, 2, key="1:H1", sl=3590, tp_r=5), one_signal(b, 2, key="12:H4", sl=3590)]
    e = play(make_engine(b, *s)[0])
    holat = {t["sid"]: t for t in journal(e)}
    assert holat[1]["state"] == "yopildi" and "juma" in holat[1]["reason"].lower()
    assert holat[12]["state"] == "ochiq"


@pytest.mark.parametrize("bosh, yopilish", [
    (utc(2026, 12, 24, 10), utc(2026, 12, 24, 17, 30)),  # Rojdestvo oldidan bozor erta yopiladi
    (utc(2026, 12, 31, 14), utc(2026, 12, 31, 21, 30)),
    (utc(2026, 4, 2, 13), utc(2026, 4, 2, 20, 30))])  # ertasi Good Friday
def test_kunlik_savdo_bayramdan_oldin_yopiladi_h4_esa_qoladi(bosh, yopilish):
    """Aks holda savdo uch kun yopiq turadigan bozorda qoladi, narx SL dan sakrab ochilishi mumkin."""
    b = m5_bars(bosh, qator((3600, 95)))
    s = [one_signal(b, 2, key="1:H1", sl=3590, tp_r=5), one_signal(b, 2, key="12:H4", sl=3590)]
    holat = {t["sid"]: t for t in journal(play(make_engine(b, *s)[0]))}
    assert (holat[1]["state"], holat[1]["closed"]) == ("yopildi", yopilish) and "Bayram" in holat[1]["reason"]
    assert holat[12]["state"] == "ochiq"


# --- ishonchlilik --------------------------------------------------------------


def test_qayta_yonganda_savdoni_davom_ettiradi(tmp_path):
    b = m5_bars(CHORSHANBA, qator((3600, 4)) + yuk(3600, 3613, 13) + yuk(3613, 3595, 20))
    s = one_signal(b, 2, sl=3590, tp1_r=1, tp_r=3)
    e, sim = make_engine(b, s, store=Store(tmp_path / "r.db"))
    play(e, 0, 8)
    e.store.close()
    sim.advance(8)
    for i in range(9, 17):  # robot o'chiq, birinchi nishon shu paytda ishladi
        sim.advance(i)
    yangi = Engine(sim, Fixed(s), Store(tmp_path / "r.db"), e.settings, running=True)
    play(yangi, 17)
    (t,) = journal(yangi)
    assert len(t["legs"]) == 2 and t["legs"][1]["price"] == pytest.approx(t["entry"])


def test_qayta_yonganda_bir_signalga_ikki_marta_kirmaydi(tmp_path):
    b = m5_bars(CHORSHANBA, qator((3600, 12)))
    s = one_signal(b, 2, sl=3590, tp_r=2)
    e, sim = make_engine(b, s, store=Store(tmp_path / "r.db"))
    play(e, 0, 3)
    e.close_all("sinov")
    e.store.close()
    yangi = Engine(sim, Fixed(s), Store(tmp_path / "r.db"), e.settings, running=True)
    yangi.step()
    assert len(journal(yangi)) == 1


def test_order_yuborilib_yozib_ulgurmasa_ham_topiladi(tmp_path):
    """Robot order yuborish bilan yozib qo'yish orasida o'chib qolsa."""
    b = m5_bars(CHORSHANBA, qator((3600, 4)) + yuk(3600, 3630, 30))
    s = one_signal(b, 2, sl=3590, tp_r=2)
    e, sim = make_engine(b, s, store=Store(tmp_path / "r.db"))
    asl = sim.market

    def yiqiladi(*a, **k):
        asl(*a, **k)
        raise KeyboardInterrupt

    sim.market = yiqiladi
    with pytest.raises(KeyboardInterrupt):
        play(e, 0, 3)
    sim.market = asl
    e.store.close()
    yangi = play(Engine(sim, Fixed(s), Store(tmp_path / "r.db"), e.settings, running=True), 3)
    (t,) = journal(yangi)
    assert t["state"] == "yopildi" and t["result_r"] == pytest.approx(2, abs=0.02)


def test_broker_rad_etsa_robot_yiqilmaydi():
    b = m5_bars(CHORSHANBA, qator((3600, 12)))
    e, sim = make_engine(b, one_signal(b, 2, sl=3590, tp_r=2))

    def rad(*a, **k):
        raise BrokerError(10019, "Hisobda mablag' yetarli emas")

    sim.market = rad
    play(e)
    (t,) = journal(e)
    assert t["state"] == "bekor" and "mablag'" in t["note"]
    assert "mablag'" in log_text(e)


def test_yopish_xato_bersa_qayta_urinadi():
    b = m5_bars(CHORSHANBA, qator((3600, 14)))
    e, sim = make_engine(b, one_signal(b, 2, sl=3590, tp_r=2))
    play(e, 0, 5)
    asl, urinish = sim.close, []

    def ikki_marta_xato(ticket):
        urinish.append(ticket)
        if len(urinish) < 3:
            raise BrokerError(10004, "Narx o'zgardi")
        asl(ticket)

    sim.close = ikki_marta_xato
    e.close_all("Paneldan yopildi")
    play(e, 5)
    (t,) = journal(e)
    assert t["state"] == "yopildi" and t["reason"] == "Paneldan yopildi" and len(urinish) == 3


def test_qolda_yopilgan_savdo_jurnalga_tushadi():
    b = m5_bars(CHORSHANBA, qator((3600, 12)))
    e, sim = make_engine(b, one_signal(b, 2, sl=3590, tp_r=2))
    play(e, 0, 6)
    sim.close(sim.positions()[0].ticket, reason="qo'lda")
    play(e, 6)
    (t,) = journal(e)
    assert t["state"] == "yopildi" and "qo'lda" in t["reason"].lower()


def test_sl_siz_qolgan_savdoga_sl_qaytariladi():
    """SL ni telefonda adashib o'chirib yuborish mumkin. Haqiqiy pulda bu cheksiz zarar degani."""
    b = m5_bars(CHORSHANBA, qator((3600, 10)) + yuk(3600, 3580, 20))
    e, sim = make_engine(b, one_signal(b, 2, sl=3590, tp1_r=2, tp_r=5))
    play(e, 0, 5)
    a, z = sim.positions()
    z.sl = 0.0
    e.running = False  # to'xtatilgan robot ham ochiq savdoni himoya qiladi
    play(e, 5, 6)
    assert a.sl == z.sl == 3590 and log_text(e).count("SL yo'q edi") == 1
    play(e, 6)
    (t,) = journal(e)
    assert t["reason"] == "SL" and t["result_r"] == pytest.approx(-1, abs=0.05)
    assert log_text(e).count("SL yo'q edi") == 1


def test_sl_siz_qolganda_narx_undan_otib_ketgan_bolsa_darhol_yopiladi():
    b = m5_bars(CHORSHANBA, qator((3600, 10), (3585, 20)))
    e, sim = make_engine(b, one_signal(b, 2, sl=3590, tp_r=5))
    play(e, 0, 5)
    sim.positions()[0].sl = 0.0
    sim.advance(12)  # robot o'chiq turgan payt
    e.step()
    (t,) = journal(e)
    assert t["state"] == "yopildi" and t["closed"] == b.end[12] and t["reason"] == "SL" and not sim.positions()


def test_qolda_ochilgan_sl_siz_savdo_robotnikiga_xalaqit_bermaydi():
    b = m5_bars(CHORSHANBA, qator((3600, 10), (3620, 20)))
    e, sim = make_engine(b, one_signal(b, 2, sl=3590, trail=np.where(np.arange(len(b)) < 15, 3580.0, 3608.0)))
    play(e, 0, 5)
    meniki, _ = sim.market(1, 0.1, 0.0, None, 0, "qo'lda")
    play(e, 5, 20)
    sl = {x.ticket: x.sl for x in sim.positions()}
    assert sl.pop(meniki) == 0 and list(sl.values()) == [3608]  # begonasiga tegilmadi, o'zinikini kuzatishda davom etdi
    assert "SL yo'q edi" not in log_text(e)


def test_pul_hisob_valyutasida_yoziladi():
    b = m5_bars(CHORSHANBA, qator((3600, 4)) + yuk(3600, 3630, 30))
    som = lambda balans: SimBroker(b, balans, symbol=Symbol(value=1_200_000, unit=" UZS"))
    e = play(make_engine(b, one_signal(b, 2, sl=3590, tp_r=2), sim=som(120_000_000))[0])
    assert journal(e)[0]["lots"] == pytest.approx(0.04)  # 10 000$ dagidek
    assert "risk 489600.00 UZS" in log_text(e) and "+979200.00 UZS" in log_text(e) and "$" not in log_text(e)
    e = play(make_engine(b, one_signal(b, 2, sl=3590, tp_r=2), sim=som(1_200_000))[0])
    assert "kamida 24480000 UZS balans kerak" in log_text(e)


def test_ochirilgan_strategiyaning_ochiq_savdosi_kuzatiladi():
    b = m5_bars(CHORSHANBA, qator((3600, 20)))
    e, _ = make_engine(b, one_signal(b, 2, sl=3590, exit_at=[9]))
    play(e, 0, 5)
    e.settings = type(e.settings)(strategies=())
    play(e, 5)
    assert journal(e)[0]["closed"] == b.end[9]


def test_bitta_savdoni_yopish():
    b = m5_bars(CHORSHANBA, qator((3600, 12)))
    s = [one_signal(b, 2, key=k, sl=3590, tp_r=2) for k in ("1:H1", "3:H1")]
    e, _ = make_engine(b, *s)
    play(e, 0, 5)
    assert e.close_trade(1, "Paneldan yopildi") is True
    assert e.close_trade(99, "Paneldan yopildi") is False
    play(e, 5)
    assert {t["sid"]: t["state"] for t in journal(e)} == {1: "yopildi", 3: "ochiq"}


# --- MT5 ga xos holatlar -----------------------------------------------------------


def test_broker_oco_ni_bilmasa_ham_ikkinchi_order_ochiriladi():
    b = m5_bars(CHORSHANBA, qator((3600, 6)) + yuk(3600, 3625, 25))
    e, sim = make_engine(b, *juft(b))
    asl = sim.stop_order
    sim.stop_order = lambda *a, oco=None, **k: asl(*a, **k)
    play(e)
    a, z = sorted(journal(e), key=lambda t: -t["side"])
    assert (a["state"], z["state"]) == ("yopildi", "bekor")
    assert z["closed"] - a["opened"] <= 300  # muddati tugashini kutmasdan, darhol


def test_javob_kelmagan_order_brokerdan_topiladi():
    b = m5_bars(CHORSHANBA, qator((3600, 4)) + yuk(3600, 3630, 30))
    e, sim = make_engine(b, one_signal(b, 2, sl=3590, tp_r=2))
    asl = sim.market

    def javobsiz(*a, **k):
        asl(*a, **k)
        raise BrokerError(10012, "Javob vaqti tugadi")

    sim.market = javobsiz
    play(e)
    (t,) = journal(e)
    assert t["state"] == "yopildi" and t["result_r"] == pytest.approx(2, abs=0.02)


def test_javobsiz_order_haqiqatan_otmagan_bolsa_bekor_boladi():
    b = m5_bars(CHORSHANBA, qator((3600, 12)))
    e, sim = make_engine(b, one_signal(b, 2, sl=3590, tp_r=2))

    def javobsiz(*a, **k):
        raise BrokerError(10012, "Javob vaqti tugadi")

    sim.market = javobsiz
    play(e)
    assert journal(e)[0]["state"] == "bekor" and e.trades == []


def test_order_ikki_sorov_orasida_ishlab_ketsa_savdo_yoqolmaydi():
    """Orderlar va pozitsiyalar brokerdan alohida so'raladi. Order aynan shu ikki so'rov orasida ishlashi mumkin."""
    b = m5_bars(CHORSHANBA, qator((3600, 6)) + yuk(3600, 3625, 25))
    e, sim = make_engine(b, *juft(b))
    play(e, 0, 10)
    asl, sorovlar = {nom: getattr(sim, nom) for nom in ("positions", "orders")}, []

    def kuzat(nom):
        def sorov():
            javob = asl[nom]()
            sorovlar.append(nom)
            if len(sorovlar) == 1:
                sim.advance(10)
                assert len(asl["positions"]()) == 1  # birinchi javobdan keyin order ishladi
            return javob
        return sorov

    for nom in asl:
        setattr(sim, nom, kuzat(nom))
    e.step()
    assert not e.strangers() and "ochiq" in {t.state for t in e.trades}  # shu qadamdayoq kuzatuvga olindi
    play(e, 11)
    a, z = sorted(journal(e), key=lambda t: -t["side"])
    assert (a["state"], a["reason"], z["state"]) == ("yopildi", "TP", "bekor")


def test_order_ishlab_darhol_yopilsa_va_tarixi_kechiksa_ham_zarari_hisoblanadi():
    tinch, sakrash = (3600, 3600.2, 3599.8, 3600), (3603, 3606, 3594, 3600)  # bitta shamda ham kirdi, ham SL
    b = bars("M5", CHORSHANBA, [tinch] * 6 + [sakrash] + [tinch] * 8)
    e, sim = make_engine(b, *juft(b))
    asl, sorovlar = sim.closed, []
    sim.closed = lambda ticket: sorovlar.append(ticket) if len(sorovlar) < 4 else asl(ticket)
    play(e)
    a, z = sorted(journal(e), key=lambda t: -t["side"])
    assert (a["state"], a["reason"], z["state"]) == ("yopildi", "SL", "bekor")
    assert a["result_r"] == pytest.approx(-1, abs=0.01) and e.book.streak[1] == 1


def test_savdo_royxatda_gohida_korinmasa_yopilgan_deb_hisoblanmaydi():
    """Terminal broker bilan qayta ulanganda ro'yxatlar bir necha soniya bo'sh turishi mumkin."""
    b = m5_bars(CHORSHANBA, qator((3600, 90)))
    e, sim = make_engine(b, one_signal(b, 2, sl=3590, tp_r=2))
    play(e, 0, 5)
    asl = sim.positions
    sim.positions = lambda: asl() if sim.i % 2 else []
    play(e, 5)
    assert [t.state for t in e.trades] == ["ochiq"]


def test_order_taqdiri_nomalum_bolsa_kutadi_lekin_abadiy_emas():
    b = m5_bars(CHORSHANBA, qator((3600, 60)))
    e, sim = make_engine(b, *juft(b, soat=20))
    play(e, 0, 5)
    sim.orders, sim.gone = list, lambda ticket: False
    play(e, 5, 30)
    assert {t.state for t in e.trades} == {"kutmoqda"}
    play(e, 30)
    assert e.trades == [] and {t["state"] for t in journal(e)} == {"bekor"}


def test_ikkinchi_bolak_rad_etilsa_risk_qayta_hisoblanadi():
    b = m5_bars(CHORSHANBA, qator((3600, 4)) + yuk(3600, 3630, 30))
    e, sim = make_engine(b, one_signal(b, 2, sl=3590, tp1_r=1, tp_r=2))
    asl, soni = sim.market, []

    def ikkinchisi_xato(*a, **k):
        soni.append(1)
        if len(soni) == 2:
            raise BrokerError(10019, "Mablag' yetarli emas")
        return asl(*a, **k)

    sim.market = ikkinchisi_xato
    play(e)
    (t,) = journal(e)
    assert t["lots"] == pytest.approx(0.02)
    assert t["result_r"] == pytest.approx(1, abs=0.02)


def test_hammasini_yopish_begona_robot_pozitsiyasini_ham_yopadi():
    """Baza o'chib ketgan bo'lsa ham robot ochgan savdolar yopilishi kerak, foydalanuvchiniki esa qoladi."""
    b = m5_bars(CHORSHANBA, qator((3600, 12)))
    e, sim = make_engine(b, one_signal(b, 11, sl=3590, tp_r=2))
    play(e, 0, 3)
    sim.market(1, 0.01, 3590, 3650, 770_028, "OR7-1")
    sim.market(1, 0.01, 3590, 3650, 0, "o'zim ochdim")
    assert len(e.strangers()) == 1
    e.close_everything("Paneldan yopildi")
    assert [p.magic for p in sim.positions()] == [0]


def test_narx_sakrab_ochilsa_risk_haqiqiy_kirishdan_hisoblanadi():
    b = m5_bars(CHORSHANBA, qator((3600, 6), (3612, 3)) + yuk(3612, 3590, 12))
    b.o[6] = 3612  # 3605 dagi BUY stop ustidan sakrab ochildi
    b.l[6] = 3611.8
    until = np.full(len(b), b.end[-1])
    e = play(make_engine(b, one_signal(b, 2, key="29:M5", stop=3605, sl=3595, tp_r=3, until=until))[0])
    (t,) = journal(e)
    assert t["entry"] == pytest.approx(3612.2)
    assert t["risk_usd"] == pytest.approx(t["lots"] * 17.2 * 100)
    assert t["result_r"] == pytest.approx(-1, abs=0.01)


def test_juft_orderlarning_riski_bir_marta_hisoblanadi():
    b = m5_bars(CHORSHANBA, qator((3600, 8)))
    e, sim = make_engine(b, *juft(b), risk_pct=0.5, total_risk_pct=0.5)
    play(e)
    assert len(sim.orders()) == 2


def test_robot_ochiq_emasligida_chiqish_signali_otib_ketgan_bolsa_darhol_yopadi(tmp_path):
    b = m5_bars(CHORSHANBA, qator((3600, 20)))
    s = one_signal(b, 2, sl=3590, exit_at=[7])
    e, sim = make_engine(b, s, store=Store(tmp_path / "r.db"))
    play(e, 0, 5)
    e.store.close()
    yangi = play(Engine(sim, Fixed(s), Store(tmp_path / "r.db"), e.settings, running=True), 12)
    assert journal(yangi)[0]["closed"] == b.end[12]


def test_trailing_birinchi_nishondan_keyin_boshlanadi():
    b = m5_bars(CHORSHANBA, qator((3600, 4)) + yuk(3600, 3606, 10) + qator((3606, 5)))
    trail = np.full(len(b), 3604.0)
    s = one_signal(b, 2, sl=3590, tp1_r=1, trail=trail, trail_after_tp1=True)
    e = play(make_engine(b, s)[0])
    assert journal(e)[0]["sl"] == 3590 and journal(e)[0]["state"] == "ochiq"


def test_limitlar_qayta_yonganda_ham_amal_qiladi(tmp_path):
    narx = qator((3600, 3))
    for _ in range(4):
        narx += yuk(3600, 3588, 6) + yuk(3588, 3600, 3) + qator((3600, 3))
    b = m5_bars(CHORSHANBA, narx)
    s = one_signal(b, [2, 14, 26, 38], key="90:M5", sl=3590, tp_r=2)
    e, sim = make_engine(b, s, store=Store(tmp_path / "r.db"))
    play(e, 0, 36)
    e.store.close()
    yangi = play(Engine(sim, Fixed(s), Store(tmp_path / "r.db"), e.settings, running=True), 36)
    assert len(journal(yangi)) == 3
