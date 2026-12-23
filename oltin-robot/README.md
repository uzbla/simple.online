# Oltin robot

Oltin (XAUUSD) bo'yicha avtomatik savdo. "100 strategiya, 50 indikator" qo'llanmasidagi 69 ta strategiya va
risk qoidalari asosida Exness'dagi MT5 **demo** hisobida savdo qiladi. Boshqaruv o'z saytingizda: telefondan ham
ko'rasiz, yoqasiz, to'xtatasiz va sozlaysiz.

**Foyda kafolati yo'q.** Robot qoidani aniq bajaradi, lekin qoidaning o'zi foyda beradimi, buni faqat test va demo
hisobdagi natija ko'rsatadi. Haqiqiy pulga shoshilmang.

## Qanday ishlaydi

| Qism | Qayerda turadi | Nima qiladi |
|---|---|---|
| Panel (PHP) | hostingingizda | holatni ko'rsatadi, buyruq va sozlamalarni robotga beradi |
| Robot (Python) | MT5 ochiq turgan Windows kompyuter yoki VPS'da | signal qidiradi, savdoni ochadi va kuzatadi |

MT5 ning rasmiy Python kutubxonasi faqat Windows'da, ochiq MT5 yonida ishlaydi. Shuning uchun robotning o'zi oddiy
hostingda tura olmaydi, unga doim yoniq turadigan Windows kerak. Robot panelga o'zi ulanadi: kompyuterda port ochilmaydi,
MT5 paroli hostingga yuborilmaydi.

## Nima kerak

- **Hosting:** PHP 8.0 yoki yangirog'i, `pdo_sqlite` va https. Ba'zi bepul hostinglar robotni "brauzer tekshiruvi" bilan
  to'sib qo'yadi, ularda ishlamaydi.
- **Kompyuter:** doim yoniq turadigan Windows 10, 11 yoki Windows Server 2019 va undan yangisi. VPS ham bo'ladi.
- **MT5** dasturi va Exness demo hisobi (hedging turi).

## O'rnatish

### 1. Panelni hostingga qo'yish

1. [oltin-panel.zip](oltin-panel.zip) faylini yuklab oling.
2. cPanel > File Manager > `public_html` ga yuklang (Upload), keyin ustiga o'ng tugmani bosib Extract ni tanlang.
   `oltin` degan bitta papka paydo bo'ladi, saytingizning boshqa fayllari o'zgarmaydi.
3. Darhol `https://saytingiz.uz/oltin/` manzilini oching va parol qo'ying. Parolni birinchi ochgan odam qo'yadi, shuning
   uchun kechiktirmang.

### 2. Robotni ulash

MT5 turgan kompyuterda panelni oching. U qadamlarni o'zi ko'rsatadi:

1. MT5 ni ochib, demo hisobga kiring. Yuqoridagi **Algo Trading** tugmasi yoqilgan bo'lsin.
2. Paneldan robot dasturini yuklab oling va papkaga oching (Extract All). Ichidagi `1-ornatish.bat` ni ishga tushiring.
   Kompyuterda Python bo'lmasa, uni python.org dan o'zi yuklab o'rnatadi.
3. Paneldan `sozlama.ini` ni yuklab, robot papkasiga qo'ying. Ichida maxfiy kalit bor, uni hech kimga bermang.
4. `2-tekshirish.bat` ni ishga tushiring. Hammasi `[OK]` bo'lsa, demo hisobda sinov savdosini ham taklif qiladi.
5. `3-ishga-tushirish.bat` ni oching va oynasini yopmang.
6. Panelda **Ishga tushirish** ni bosing. Shundan keyingina robot savdo qila boshlaydi.

Windows "Windows protected your PC" desa: More info > Run anyway.

### 3. Kompyuter qayta yonganda robot o'zi ochilsin

`Win + R` ni bosing, `shell:startup` deb yozing. Ochilgan papkaga `3-ishga-tushirish.bat` ning yorlig'ini (shortcut)
qo'ying. MT5 yopiq bo'lsa, robot uni o'zi ochadi. Kompyuter uyquga ketmasligi kerak.

## Panel bo'limlari

| Bo'lim | Nima bor |
|---|---|
| Holat | robot hozir nima qilyapti, ochiq savdolar, zarar limitlari, muhim yangiliklar |
| Savdolar | natija grafigi, yopilgan savdolar jurnali, Excel uchun CSV |
| Strategiyalar | har birining qoidasi, yoqish va o'chirish, tarixda sinash |
| Xabarlar | robot nima qilgani va nega savdo ochmagani |
| Sozlama | risk, limitlar, filtrlar, robot kaliti, panel paroli |

**To'xtatish** yangi savdolarni to'xtatadi, ochiqlarini robot kuzatib turaveradi. **Hammasini yopish** robotning hamma
savdosini yopadi va to'xtatadi. Qo'lda ochgan savdolaringizga robot hech qachon tegmaydi.

## Strategiyalar

Boshida beshtasi yoqilgan: 1 (H1), 12 (H4), 23 (H1), 28 (M15), 31 (H1). Raqamlar qo'llanmadagidek. Qolganini
**Strategiyalar** bo'limida tarixda sinab, keyin yoqing. Test qo'llanmadagi shartlarga qaraydi: kamida 100 savdo, profit
factor 1.3 dan yuqori, pasayish 20% dan kam, va bu tarixning oxirgi 30% ida ham saqlanib qolishi kerak.

31 ta strategiya kiritilmagan. Ular yo ko'z bilan chizib topiladi (Elliott, garmonik shakllar, trend chizig'i), yo MT5 da
yo'q ma'lumotni talab qiladi (DXY, COT, footprint):
17, 24, 25, 27, 40, 57, 59-61, 63-67, 69, 73, 74, 76-79, 84, 85, 87, 89, 92-96, 98.

## Himoya qoidalari

Hammasi **Sozlama** bo'limida o'zgaradi, lekin qo'llanmadagi chegaradan oshmaydi.

| Qoida | Boshlang'ich qiymat |
|---|---|
| Bir savdodagi risk | 0.5% |
| Hamma ochiq savdoning jami riski | 2% |
| Bir tomonga ochiq savdolar | ko'pi bilan 2 ta |
| Zarar limiti | kuniga 3%, haftasiga 6%, oyiga 10% |
| Ketma-ket zarar | 3 tadan keyin shu kuni yangi savdo yo'q |
| Muhim dollar yangiligi | 30 daqiqa oldin va keyin yangi savdo yo'q |
| Spred | SL ning 10% idan katta bo'lsa, savdo ochilmaydi |

SL har doim brokerning o'zida turadi: kompyuter o'chib qolsa ham savdo himoyasiz qolmaydi. Lekin robot yoqilmaguncha SL
ko'chirilmaydi va savdo vaqti bilan yopilmaydi.

## Muammo bo'lsa

| Nima ko'rinyapti | Nima qilish kerak |
|---|---|
| Panel: "Robot javob bermayapti" | Kompyuter yoniqmi, internet bormi, robot oynasi ochiqmi, qarang |
| "MT5 dasturi robotga javob bermadi" (IPC timeout) | MT5 da hisobga qo'lda kiring. Tools > Options > Expert Advisors bo'limida "Disable algorithmic trading via external Python API" belgisini olib tashlang. MT5 va robotni oddiy usulda oching, birini "Run as administrator" bilan ochmang |
| "MT5 dasturiga ulanib bo'lmadi" | Kompyuterda bir nechta MT5 bo'lsa, `sozlama.ini` dagi `yol` qatoriga keraklisining `terminal64.exe` yo'lini yozing |
| "Kalit mos emas" | Paneldan `sozlama.ini` ni qayta yuklab, eskisining o'rniga qo'ying. Nomi aynan `sozlama.ini` bo'lsin |
| "Kompyuter soati ... daqiqa oldinda" | Windows sozlamalarida vaqtni avtomatik qiling |
| O'rnatishda "Application Control policy" | Windows 11 dagi Smart App Control kutubxonani to'syapti. Uni o'chirish himoyani pasaytiradi, istamasangiz VPS ishlating |
| Strategiya yoqilgan, savdo yo'q | **Xabarlar** bo'limida sababi yozilgan. Ko'pincha balans kichik, spred katta yoki bozor holati mos emas |
| Panel paroli esdan chiqdi | Hostingda `oltin/data/parolni-tiklash.txt` nomli bo'sh fayl yarating, panelni oching va yangi parol qo'ying |

Robotning ichki xatolari `robot.log` faylida turadi.

## Bilib qo'ying

- 10 000 $ balans va 0.5% riskda H4 va D1 dagi ko'p signallar o'tkazib yuboriladi: SL uzoq bo'lgani uchun 0.01 lot ham riskdan
  oshib ketadi. Balans yetmasa, test natijasida kamida qancha kerakligi yoziladi.
- M5, M15, M30 va H1 dagi savdolar juma kuni yopiladi. H4 va D1 dagilar hafta oxirida ham ochiq qolishi mumkin.
- Uzoqroq tarixda sinash uchun MT5 da Tools > Options > Charts > Max bars in chart ni Unlimited qiling.
- Yangiliklar taqvimi norasmiy bepul manbadan olinadi. U ishlamasa, robot yangilik odatda chiqadigan soatlarda savdo
  ochmaydi. Tarixdagi testda yangilik filtri yo'q.
- Panel yopiq turgan bo'lsa, birinchi bosilgan tugma robotga 10 soniyagacha kechikib boradi, keyingilari 2 soniyada.
- Robot haqiqiy pulli hisobda ishlamaydi. Ruxsat faqat kompyuterdagi `sozlama.ini` da beriladi, paneldan berib bo'lmaydi.

## Dasturchi uchun

```
hosting/   panel: PHP + SQLite, tashqi kutubxonasiz
robot/     robot: Python 3.10-3.14, numpy va MetaTrader5
yigish.py  oltin-panel.zip ni qayta yasaydi, kod o'zgarganda ishga tushiring
```

```bash
cd robot
pip install -r requirements.txt pytest ruff
python3 -m pytest      # PHP kerak, brauzer testlari uchun Node va Playwright ham
ruff check .
```

Windows'da robot papkasidan `.venv\Scripts\python -m oltin_robot test 28:M15 1:H1` strategiyani konsolda sinaydi,
`yukla` esa MT5 dagi tarixni yangidan oladi.

Testlarda MT5 o'rniga uning soxta nusxasi (`tests/soxta_mt5.py`) ishlatiladi. Panel va robot orasidagi aloqa, brauzerdagi
sahifa va ZIP ichidagi fayllar haqiqiy holida sinaladi. Haqiqiy MT5 ga ulanish va `.bat` fayllar Windows'da tekshirilmagan:
buni `2-tekshirish.bat` qiladi.

Dizayn hujjati: [docs/superpowers/specs](../docs/superpowers/specs/2026-12-23-oltin-robot-design.md)
