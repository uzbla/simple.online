# Oltin robot: ish rejasi

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** XAUUSD uchun Python savdo roboti va uni web-hostingdan boshqaradigan PHP panel.

**Architecture:** Robot MT5'dan M5 va H1 shamlarni oladi, qolgan taymfreymlarni o'zi yig'adi, strategiyalarni yopilgan shamda hisoblaydi va risk qoidalaridan o'tganini brokerga yuboradi. Xuddi shu dvigatel simulyator broker bilan backtest qiladi. Robot hostingdagi `robot.php` ga HMAC bilan imzolangan so'rov yuborib, holatni beradi va buyruqlarni oladi.

**Tech Stack:** Python 3.11+, numpy, MetaTrader5 (Windows), SQLite; PHP 8.0+ (PDO SQLite), oddiy JS/CSS.

**Spec:** `docs/superpowers/specs/2026-12-23-oltin-robot-design.md`

## Global Constraints

- Robot bog'liqliklari: faqat `numpy`, `MetaTrader5` (Windows), `tzdata` (Windows).
- PHP tomonda composer va tashqi CDN yo'q.
- Barcha vaqtlar ichkarida UTC soniya. "Kun" - UTC sana, yakshanba shamlari dushanbaga qo'shiladi.
- Foydalanuvchiga ko'rinadigan matn va izohlar o'zbekcha (lotin).
- Hisob raqami, parol va kalit repozitoriyga yozilmaydi.
- Sozlama chegaralari: risk 0.1-2.0%, jami risk 0.5-3.0%, kunlik limit 1-5%.

## Review Focus

- Dushanba kuni "kechagi High/Low" yakshanbadagi 1-2 soatlik sham emas, juma bo'lishi kerak.
- 0.01 lot ikkiga bo'linmaydi: qisman yopadigan strategiya birinchi nishonda to'liq yopilsin.
- Robot o'chib yonsa, ochiq savdolarni yo'qotmasin va eski signalga kech kirmasin.
- "Hammasini yopish" buyrug'i soatlab keyin bajarilib qolmasin (muddati 10 daqiqa).
- Bepul hosting JSON o'rniga HTML qaytarsa, sababi o'zbekcha tushuntirilsin.

## Fayllar

```
oltin-robot/
  README.md  yigish.py  oltin-panel.zip (hostingga yuklanadigan tayyor fayl)
  robot/
    oltin_robot/
      bars.py  indicators.py  sessions.py  setups.py  catalog.py
      strategies/{trend,pullback,breakout,ranges,patterns,smart,momentum}.py
      settings.py  risk.py  store.py  engine.py  signals.py  backtest.py  history.py
      brokers/{base,sim,mt5}.py
      news.py  link.py  panel.py  tester.py  runner.py  selfcheck.py  config.py  cli.py
    tests/
    requirements.txt  *.bat
  hosting/
    index.php  api.php  robot.php  lib/*.php  assets/{app.js,ui.js,app.css,icon.svg}  data/
```

## Vazifalar

### Task 1: Shamlar, indikatorlar, sessiyalar
**Produces:** `Bars(tf,t,end,o,h,l,c,v,spread)`, `.mirror()`, `.head(n)`; `resample(b, tf)`; `Market(m5,h1).get(tf)`; `indicators.*(np.ndarray)->np.ndarray`; `sessions.market_open(ts)`, `entry_block(ts)`, `london_open(day)`, `comex_open(day)`.
- [x] Testlar: qo'llanmadagi Toshkent vaqtlari (qish va yoz), mustaqil hisoblangan indikator qiymatlari, yakshanba qo'shilishi, `align` kelajakni ko'rmasligi
- [x] Kod, testlar yashil, commit

### Task 2: Strategiyalar
**Produces:** `catalog.STRATEGIES: dict[int, Spec]`, `Spec.build(market, tf) -> Setup` (faqat BUY), `signals.build(spec, market, tf) -> SideSignals` ikkala tomon uchun.
- [x] Umumiy testlar hamma strategiyaga: qisqartirilgan tarixda ham bir xil signal, SL to'g'ri tomonda, kamida bitta signal
- [x] 1, 12, 23, 28, 31 uchun qo'lda tuzilgan narx ssenariylari
- [x] Kod, testlar yashil, commit

### Task 3: Risk va saqlash
**Produces:** `risk.lot_size(...)`, `risk.RiskBook`, `store.Store`.
- [x] Testlar: qo'llanmadagi tayyor lotlar jadvali, 3 ta ketma-ket zarar, kun/hafta/oy limitlari, 10% pasayish
- [x] Kod, testlar yashil, commit

### Task 4: Dvigatel va simulyator
**Produces:** `brokers.base.Broker`, `brokers.sim.SimBroker`, `engine.Engine.step()`.
- [x] Testlar: SL/TP va gep, OCO, ikki bo'lak, trailing, limit yetganda yopish, qayta ishga tushish
- [x] Kod, testlar yashil, commit

### Task 5: Backtest
**Produces:** `backtest.run(spec, tf, market, settings) -> Report`, `Report.verdict in {"otdi","otmadi","kam"}`.
- [x] Testlar: mezon chegaralari, 70/30 bo'linish, dvigatel bilan bir xil natija
- [x] Kod, testlar yashil, commit

### Task 6: MT5 ulagichi va `tekshir`
**Produces:** `brokers.mt5.Mt5Broker`, `selfcheck.run()`.
- [x] Testlar: soxta MetaTrader5 moduli (to'ldirish turi, real hisob rad etilishi, server vaqti farqi)
- [x] Kod, testlar yashil, commit

### Task 7: PHP API
**Produces:** `robot.php` (imzo), `api.php` (seans + CSRF).
- [x] Testlar `php -S` ustida: noto'g'ri imzo, takror so'rov, parol urinishlari, chegaradan tashqari sozlama
- [x] Kod, testlar yashil, commit

### Task 8: Aloqa, asosiy sikl, CLI
**Produces:** `python -m oltin_robot {ishga,tekshir,test,yukla}`.
- [x] Testlar: robot va haqiqiy PHP server birga, buyruq ikki marta bajarilmasligi
- [x] Kod, testlar yashil, commit

### Task 9: Panel
- [x] Interfeys, Playwright bilan to'liq yo'l (o'rnatish, kirish, yoqish, yopish), telefon va kompyuter skrinshoti

### Task 10: Yo'riqnoma, `.bat`, ZIP, yakuniy tekshiruv, PR
