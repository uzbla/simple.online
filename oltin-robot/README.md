# Oltin robot

Oltin (XAUUSD) bo'yicha avtomatik savdo. "100 strategiya, 50 indikator" qo'llanmasidagi 69 ta strategiya va
risk qoidalari asosida Exness'dagi MT5 hisobida savdo qiladi: avval demoda, keyin xohlasangiz haqiqiy hisobda. Narxlar
ikkalasida ham haqiqiy bozorniki. Boshqaruv o'z saytingizda: telefondan ham ko'rasiz, yoqasiz, to'xtatasiz va sozlaysiz.

**Foyda kafolati yo'q.** Robot qoidani aniq bajaradi, lekin qoidaning o'zi foyda beradimi, buni faqat test va demo
hisobdagi natija ko'rsatadi. Haqiqiy pulga [shu tartibda](#haqiqiy-hisobga-otish) o'ting.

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
- **MT5** dasturi va Exness MT5 hisobi (hedging turi). Demo hisobdan boshlang.

## O'rnatish

### 1. Panelni hostingga o'rnatish

1. [install.php](install.php) faylini yuklab oling.
2. cPanel > File Manager > `public_html` ga yuklang (Upload).
3. Darhol `https://saytingiz.uz/install.php` manzilini oching, panelga parol qo'ying va **O'rnatish** ni bosing. Parolni
   birinchi ochgan odam qo'yadi, shuning uchun kechiktirmang.

Hosting mos kelmasa, sahifa nima qilish kerakligini aytadi. Panel `https://saytingiz.uz/oltin/` manzilida turadi, uning
fayllari bitta `oltin` papkasida, saytingizning boshqa fayllari o'zgarmaydi. `install.php` panel ochilgach o'zi o'chadi.

PHP papkaga yoza olmasa yoki hosting antivirusi `install.php` ni o'chirib yuborsa, [oltin-panel.zip](oltin-panel.zip) ni
o'sha joyga yuklab, ustiga o'ng tugmani bosing, Extract ni tanlang va `https://saytingiz.uz/oltin/` ni oching.

### 2. Robotni ulash

MT5 turgan kompyuterda panelni oching. U qadamlarni o'zi ko'rsatadi:

1. MT5 ni ochib, demo hisobga kiring. Yuqoridagi **Algo Trading** tugmasi yoqilgan bo'lsin.
2. Paneldan robot dasturini yuklab oling va papkaga oching (Extract All). Ichida maxfiy kalit bor, uni hech kimga bermang.
3. Papkadagi `1-ornatish.bat` ni ishga tushiring. U hammasini ketma-ket qiladi:
   - kerakli dasturlarni o'rnatadi, Python bo'lmasa uni python.org dan yuklab oladi;
   - panel, MT5 va hisobni tekshiradi. Xato bo'lsa, nima qilishni aytadi va tuzatishingizni kutadi;
   - demo hisobda sinov savdosini taklif qiladi, u darhol yopiladi;
   - kompyuter yoqilganda robot o'zi ochiladigan qilib qo'yishni taklif qiladi;
   - robotni ochadi. Uning oynasini yopmang.
4. Panelda **Ishga tushirish** ni bosing. Shundan keyingina robot savdo qila boshlaydi.

Windows "Windows protected your PC" desa: More info > Run anyway. Keyingi safar robotni `3-ishga-tushirish.bat` bilan
ochasiz, MT5 yopiq bo'lsa uni robotning o'zi ochadi. Kompyuter uyquga ketmasligi kerak.

### Windows kompyuter bo'lmasa

Windows VPS ijaraga oling: bu masofadagi, doim yoniq turadigan kompyuter. Unga telefondan ham kirsa bo'ladi, Microsoft'ning
[Windows App](https://www.neowin.net/amp/windows-app-is-now-available-on-android-replaces-remote-desktop/) ilovasi (avvalgi
nomi Remote Desktop) bilan. Yuqoridagi qadamlarni VPS ichida bajaring. Chiqishda Sign out qilmang, ilovani shunchaki yoping:
robot ishlab turaveradi.

## Panel bo'limlari

| Bo'lim | Nima bor |
|---|---|
| Holat | robot hozir nima qilyapti, ochiq savdolar, haqiqiy hisobga o'tish yo'li, zarar limitlari, muhim yangiliklar |
| Savdolar | natija grafigi, yopilgan savdolar jurnali, Excel uchun CSV |
| Strategiyalar | har birining qoidasi, yoqish va o'chirish, tarixda sinash, o'tganlarini bir bosishda yoqish |
| Xabarlar | robot nima qilgani va nega savdo ochmagani |
| Sozlama | risk, limitlar, filtrlar, robot kaliti, panel paroli |

**To'xtatish** yangi savdolarni to'xtatadi, ochiqlarini robot kuzatib turaveradi. **Hammasini yopish** robotning hamma
savdosini yopadi va to'xtatadi. Qo'lda ochgan savdolaringizga robot hech qachon tegmaydi.

## Strategiyalar

Boshida beshtasi yoqilgan: 1 (H1), 12 (H4), 23 (H1), 28 (M15), 31 (H1). Raqamlar qo'llanmadagidek. Ularning foydaliligi
tekshirilmagan, shuning uchun birinchi ish: **Strategiyalar** bo'limida **Hammasini sinash** ni bosing. Robot 69
strategiyaning 124 ta variantini (har xil taymfreymda) MT5 ingizdagi haqiqiy oltin tarixida, hisobingizning spredi va
komissiyasi bilan sinaydi. Keyin **Faqat o'tganlarini yoqish** ni bosing.

Test qo'llanmadagi shartlarga qaraydi: kamida 100 savdo, profit factor 1.3 dan yuqori, pasayish 20% dan kam, va bu
tarixning oxirgi 30% ida ham saqlanib qolishi kerak.

**O'tdi degani foyda beradi degani emas.** 124 ta variant sinalsa, bir nechtasi omad bilan ham o'tadi. Buni o'lchadik:
hech qanday qonuniyati yo'q 12 ta sun'iy bozorda o'rtacha 1 tasi, ko'pi bilan 4 tasi o'tgan. Haqiqiy tarixda ham 4 tagacha
o'tsa, bu hali hech narsani isbotlamaydi. Asosiy sinov demoda, yangi narxlarda.

31 ta strategiya kiritilmagan. Ular yo ko'z bilan chizib topiladi (Elliott, garmonik shakllar, trend chizig'i), yo MT5 da
yo'q ma'lumotni talab qiladi (DXY, COT, footprint):
17, 24, 25, 27, 40, 57, 59-61, 63-67, 69, 73, 74, 76-79, 84, 85, 87, 89, 92-96, 98.

## Haqiqiy hisobga o'tish

Yo'l qo'llanmaning 16-bo'limidagidek uch qadam. **Holat** bo'limi hozir qaysi qadamda ekaningizni ko'rsatib turadi.

1. **Haqiqiy narxda sinash.** Hamma strategiyani sinang, o'tganlarini yoqing, keyin ularni birga sinang. Risk yoki
   limitlarni o'zgartirsangiz, birga sinov eskiradi va panel qaytadan sinashni so'raydi.
2. **Demo hisobda kuzatish.** Kamida 30 kun va 30 ta savdo. O'rtacha natija musbat va sinovdagining yarmidan kam bo'lmasin.
3. **Haqiqiy hisobni ulash:**
   - Exness'da hedging turidagi haqiqiy MT5 hisob oching va robot turgan kompyuterdagi MT5 da shu hisobga kiring. Cent
     hisob odatda MT4 da bo'ladi, robot esa faqat MT5 bilan ishlaydi.
   - Robot papkasidagi `sozlama.ini` ni Notepad'da oching, `haqiqiy_hisob = ha` deb yozib saqlang. Bu ruxsat ataylab faqat
     kompyuterda beriladi: panel parolini bilgan odam ham robotni haqiqiy pulga o'tkaza olmaydi.
   - Robot oynasini yopib, `3-ishga-tushirish.bat` ni qayta oching. Panel "Haqiqiy pulli hisob" deb yozib turadi.
   - Strategiyalarni shu hisobda qaytadan sinang: spredi va komissiyasi demodagidan boshqacha bo'lishi mumkin.
   - **Ishga tushirish** ni bosing. Hisob almashganda robot doim to'xtagan holda ulanadi, o'zidan-o'zi savdo boshlamaydi.

**Qancha pul kerak.** Eng kichik lot, 0.01, bir unsiya oltin degani. 0.5% riskda kerakli balans SL masofasidan 200 barobar
katta: SL 10 $ uzoqda bo'lsa, 2 000 $ kerak. Balans kam bo'lsa, robot riskni oshirmaydi, signalni o'tkazib yuboradi.
Yoqilgan strategiyalaringizga qancha kerakligini panel hisoblab beradi.

Yevropa nazorat organi ESMA 2018-yilda chakana CFD hisoblarining 74-89% i pul yo'qotishini e'lon qilgan. Faqat yo'qotsangiz
ham hayotingizga ta'sir qilmaydigan puldan boshlang, riskni natija sinovdagiga yaqin bo'lsagina asta oshiring.

Haqiqiy hisobda kompyuterning o'chib qolishi qimmatga tushadi, shuning uchun VPS ma'qul. Exness mijozlariga bepul VPS ham
beradi. [Boshqa saytlarda](https://tradingbeasts.com/exness-vps/) sharti depozit 500 $ dan deyilgan, aniqini shaxsiy
kabinetingizda ko'ring. Robotga Windows Server 2019 yoki yangisi kerak.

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
| Hafta oxiri va bayram | bozor yopilishiga 4 soat qolganda yangi savdo to'xtaydi (bu qoida o'zgarmaydi) |
| Spred | SL ning 10% idan katta bo'lsa, savdo ochilmaydi |

SL har doim brokerning o'zida turadi: kompyuter o'chib qolsa ham savdo himoyasiz qolmaydi. Lekin robot yoqilmaguncha SL
ko'chirilmaydi va savdo vaqti bilan yopilmaydi. Robot savdosining SL i MT5 da adashib o'chirilsa, robot uni qayta qo'yadi,
narx undan o'tib ketgan bo'lsa savdoni yopadi.

## Yangilash

Ochiq savdo bo'lsa ham yangilash mumkin: SL brokerda turadi, robot qayta ochilgach savdoni kuzatishda davom etadi.

1. **Panel.** Yangi `install.php` ni o'sha `public_html` ga yuklab, brauzerda oching va **Yangilash** ni bosing. Parol,
   sozlamalar va savdolar joyida qoladi. Panel papkasining nomi `oltin` bo'lmasa, `install.php` ni o'sha papkaning ichiga
   yuklang.
2. **Robot.** Panelni oching: robot eski bo'lsa, **Holat** da "Robotni yangilang" yozuvi va havola chiqadi. ZIP ni yuklab
   oling, robot oynasini yoping va ZIP ni eski robot papkasining ustiga oching ("Replace the files in the destination").
   `sozlama.ini` va savdolar tarixi joyida qoladi, `1-ornatish.bat` ni qayta ishga tushirish shart emas.
3. `3-ishga-tushirish.bat` ni oching. "Robotni yangilang" yozuvi yo'qolsa, hammasi joyida.

## Muammo bo'lsa

| Nima ko'rinyapti | Nima qilish kerak |
|---|---|
| `install.php` ochilmayapti yoki hostingdan yo'qolib qoldi | Hosting antivirusi ushlagan bo'lishi mumkin. `oltin-panel.zip` bilan o'rnating yoki hosting yordam xizmatidan so'rang |
| Panel: "Robot javob bermayapti" | Kompyuter yoniqmi, internet bormi, robot oynasi ochiqmi, qarang |
| "MT5 dasturi robotga javob bermadi" (IPC timeout) | MT5 da hisobga qo'lda kiring. Tools > Options > Expert Advisors bo'limida "Disable algorithmic trading via external Python API" belgisini olib tashlang. MT5 va robotni oddiy usulda oching, birini "Run as administrator" bilan ochmang |
| "MT5 dasturiga ulanib bo'lmadi" | Kompyuterda bir nechta MT5 bo'lsa, `sozlama.ini` dagi `yol` qatoriga keraklisining `terminal64.exe` yo'lini yozing |
| "Kalit mos emas" | Panelning **Sozlama** bo'limidan `sozlama.ini` ni yuklab, robot papkasidagi eskisining o'rniga qo'ying. Nomi aynan `sozlama.ini` bo'lsin |
| Robot ulanmayapti, sababi noma'lum | `2-tekshirish.bat` ni ishga tushiring, `[XATO]` qatorida nima qilish kerakligi yoziladi |
| Kompyuter yoqilganda robot o'zi ochilmasin | `Win + R` ni bosing, `shell:startup` deb yozing va `oltin-robot.bat` ni o'chiring |
| "Kompyuter soati ... daqiqa oldinda" | Windows sozlamalarida vaqtni avtomatik qiling |
| O'rnatishda "Application Control policy" | Windows 11 dagi Smart App Control kutubxonani to'syapti. Uni o'chirish himoyani pasaytiradi, istamasangiz VPS ishlating |
| "Haqiqiy pulli hisob ochiq, robotga esa ... ruxsat berilmagan" | Demo hisobga o'ting yoki [haqiqiy hisobni ulang](#haqiqiy-hisobga-otish) |
| Panel: "Boshqa hisob ... ulandi, savdo to'xtatildi" | Hisob to'g'ri bo'lsa, **Ishga tushirish** ni bosing |
| Strategiya yoqilgan, savdo yo'q | **Xabarlar** bo'limida sababi yozilgan. Ko'pincha balans kichik, spred katta yoki bozor holati mos emas |
| Panel paroli esdan chiqdi | Hostingda `oltin/data/parolni-tiklash.txt` nomli bo'sh fayl yarating, panelni oching va yangi parol qo'ying |

Robotning ichki xatolari `robot.log` faylida turadi.

## Bilib qo'ying

- 10 000 $ balans va 0.5% riskda H4 va D1 dagi ko'p signallar o'tkazib yuboriladi: SL uzoq bo'lgani uchun 0.01 lot ham riskdan
  oshib ketadi. Balans yetmasa, test natijasida kamida qancha kerakligi yoziladi.
- M5, M15, M30 va H1 dagi savdolar hafta oxiri va bayramdan oldin yopiladi. H4 va D1 dagilar ochiq qolishi mumkin.
- Rojdestvo, Yangi yil va Good Friday'da oltin bozori yopiq, AQSH bayramlarida erta yopiladi. Robot bu kunlarni biladi va
  shubhali soatlarda savdo qilmaydi. Aniq vaqtlar [Exness jadvalida](https://get.exness.help/hc/en-us/articles/17923046759836-Holiday-trading-hours).
- Exness'da haftasiga 7 kun yuradigan [XAUUSD247](https://www.exness.com/commodities/xauusd247/) ham bor. Bu boshqa mahsulot,
  robot faqat oddiy XAUUSD ni tanlaydi.
- Uzoqroq tarixda sinash uchun MT5 da Tools > Options > Charts > Max bars in chart ni Unlimited qiling.
- Yangiliklar taqvimi norasmiy bepul manbadan olinadi. U ishlamasa, robot yangilik odatda chiqadigan soatlarda savdo
  ochmaydi. Tarixdagi testda yangilik filtri yo'q.
- Panel yopiq turgan bo'lsa, birinchi bosilgan tugma robotga 10 soniyagacha kechikib boradi, keyingilari 2 soniyada.
- Bitta robot papkasi bitta hisobda ishlaydi. Boshqa hisobga o'tsangiz, eskisining savdolari o'chmaydi: unga qaytganingizda
  yana ko'rinadi.

## Dasturchi uchun

```
hosting/        panel: PHP + SQLite, tashqi kutubxonasiz
robot/          robot: Python 3.10-3.14, numpy va MetaTrader5
ornatgich.php   install.php ning kodi
yigish.py       install.php va oltin-panel.zip ni qayta yasaydi, kod o'zgarganda ishga tushiring
```

```bash
cd robot
pip install -r requirements.txt pytest ruff
python3 -m pytest      # PHP kerak, brauzer testlari uchun Node va Playwright ham
ruff check .
```

Windows'da robot papkasidan `.venv\Scripts\python -m oltin_robot test 28:M15 1:H1` strategiyani konsolda sinaydi,
`yukla` esa MT5 dagi tarixni yangidan oladi.

Testlarda MT5 o'rniga uning soxta nusxasi (`tests/soxta_mt5.py`) ishlatiladi. O'rnatgich, panel va robot orasidagi aloqa,
brauzerdagi sahifa va ZIP ichidagi fayllar haqiqiy holida sinaladi. Uch narsa hali tekshirilmagan: haqiqiy MT5 ga ulanish
(buni `1-ornatish.bat` foydalanuvchi kompyuterida qiladi), `.bat` fayllarning Windows'da ishlashi va haqiqiy cPanel hosting.
Testlardagi narxlar sun'iy, ulardan foyda haqida xulosa chiqarib bo'lmaydi.

Dizayn hujjati: [docs/superpowers/specs](../docs/superpowers/specs/2026-12-23-oltin-robot-design.md)
