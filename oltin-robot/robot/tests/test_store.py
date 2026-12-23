from oltin_robot.store import Store


def test_savdo_raqam_oladi_va_ozgarishlar_navbati_tartibli(tmp_path):
    s = Store(tmp_path / "r.db")
    a, b = {"state": "ochiq"}, {"state": "kutmoqda"}
    s.save_trade(a), s.save_trade(b)
    assert (a["id"], b["id"]) == (1, 2)
    assert [t["id"] for _, t in s.trades_after(0)] == [1, 2]
    rev = s.trades_after(0)[-1][0]
    a["state"] = "yopildi"
    s.save_trade(a)
    yangi = s.trades_after(rev)
    assert [t["id"] for _, t in yangi] == [1] and yangi[0][1]["state"] == "yopildi"


def test_qayta_ochilganda_hammasi_joyida(tmp_path):
    s = Store(tmp_path / "r.db")
    s.set("risk", {"total": -5})
    s.save_trade({"state": "ochiq", "sid": 1})
    s.save_trade({"state": "yopildi", "sid": 2})
    s.log("ogoh", "sinov")
    s.close()
    s = Store(tmp_path / "r.db")
    assert s.get("risk") == {"total": -5} and s.get("yoq", 7) == 7
    assert [t["sid"] for t in s.active_trades()] == [1]
    assert s.events_after(0)[0]["text"] == "sinov"


def test_hodisalar_cheksiz_kopaymaydi(tmp_path):
    s = Store(tmp_path / "r.db", keep_events=50)
    for i in range(500):
        s.log("xabar", str(i))
    qolgan = s.events_after(0, limit=1000)
    assert len(qolgan) <= 150 and qolgan[-1]["text"] == "499"
