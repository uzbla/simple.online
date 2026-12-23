# Oltin robot: dizayn

Sana: 2026-12-23

## Maqsad

Foydalanuvchi "Oltin (XAUUSD) savdo qo'llanmasi" (100 strategiya, 50 indikator,
risk menejment) asosida Exness MT5 demo hisobida o'zi savdo qiladigan tizim
so'radi. Boshqaruv to'liq web-hostingda bo'lsin, dastur Python va PHP'da yozilsin.
Keyingi so'rovlari: haqiqiy bozorda ham ishlasin, PHP da o'rnatiladigan holatga kelsin.

## Nima uchun aynan shunday

Foydalanuvchi boshida web terminal orqali kirishni so'ragan edi. Ikki sababga
ko'ra bu yo'l tanlanmadi:

- Exness yordam markaziga ko'ra, web terminalda avtosavdo yo'q, u faqat
  kompyuterdagi MT5'da ishlaydi.
- Exness mijoz shartnomasida platformadan dastur bilan avtomatik ma'lumot olish
  va himoyasini aylanib o'tish taqiqlangan.

## Yondashuvlar

| Yo'l | Afzalligi | Kamchiligi |
|---|---|---|
| **Tanlandi:** Python robot (Windows + MT5) va PHP panel (hosting) | Rasmiy kutubxona, port ochish shart emas, hosting oddiy bo'lsa ham yetadi | Windows kompyuter yoki VPS doim yoniq turishi kerak |
| MT5 ichidagi EA (MQL5) | MT5 testeri tayyor | Foydalanuvchi Python va PHP so'radi |
| Exness API | MT5'siz ishlaydi | Berilgan MT5 hisobi ulanmaydi, boshqa hisob va shaxsni tasdiqlash kerak |
| Bulut xizmati ([MetaApi](https://metaapi.cloud/docs/client/)) | Windows kerak emas, PHP dan ham chaqirsa bo'ladi | Pullik, MT5 parolini begona serverga berish kerak |

## Tuzilishi

```
 WEB-HOSTING (PHP + SQLite)                WINDOWS KOMPYUTER / VPS
 +--------------------------+   HTTPS     +---------------------------+
 | panel: brauzerdan kirish | <---------- | robot (Python)            |
 | holat, savdolar, jurnal  |  holat      |  strategiya, risk, limit  |
 | sozlama, buyruqlar       | ----------> |  MetaTrader5 kutubxonasi  |
 +--------------------------+  buyruq     |  MT5 terminal -> Exness   |
        ^                                 +---------------------------+
        | brauzer (telefon, kompyuter)
```

- So'rovni doim robot boshlaydi. Kompyuterda port ochilmaydi.
- Robot mustaqil: hosting uzilib qolsa ham oxirgi sozlama bilan ishlayveradi.
  SL har doim brokerning o'zida turadi.
- Strategiyalar ro'yxati va sozlama chegaralari faqat Python'da yozilgan. Robot
  ularni panelga yuboradi, PHP tomonda nusxasi yo'q.

## Talablar

**Savdo**
- Signal faqat yopilgan shamda. Backtest va jonli savdo bitta kodni ishlatadi.
- Kamida 40 ta strategiya, qo'llanmadagi raqami bilan. Boshida 1, 12, 23, 28, 31 yoqiq.
- Har strategiyaning faqat BUY tomoni yoziladi, SELL narxni ko'zguda aks ettirib
  olinadi (qo'llanma: "teskarisi - BUY shartlarining aynan aksi").

**Risk (3-qism)**
- Savdoga 0.5% (chegarasi 2%). Lot pastga yaxlitlanadi, yetmasa savdo yo'q.
- Kun 3%, hafta 6%, oy 10%. 3 ta ketma-ket zarar shu kunni tugatadi.
- Jami ochiq risk 2%, bir tomonga ko'pi bilan 2 savdo, hajm balansning 10 barobarigacha.
- Balans cho'qqidan 10% tushsa va 24-dekabr - 2-yanvarda risk ikki barobar kam.
- Spred SL ning 10% idan katta bo'lsa, muhim yangilik atrofida (30 daqiqa oldin
  va keyin), kunlik tanaffus atrofida va uzun yopilishdan (hafta oxiri, bayram) 4 soat
  oldin yangi savdo yo'q. M5-H1 savdolari yopilishga yarim soat qolganda yopiladi.
- Bayramlar CME jadvali bo'yicha hisoblanadi: 3 kun yopiq, 9 kun erta tugaydi. Erta
  tugash 13:00 (Nyu-York) deb olinadi, 2026-yil jadvalidagi eng ertasi shu.
- Martingale, setka, zarardagi pozitsiyaga qo'shish yo'q.

**Test (3-qism, 16-band)**
- Oxirgi 30% tarix alohida tekshiruvga qoldiriladi.
- "O'tdi" degani: 100+ savdo, kutilma musbat, PF 1.3 dan yuqori, pasayish 20% dan
  kam. Kutilma, PF va pasayish sharti ikkala bo'lakda ham bajarilishi kerak.

- 124 variantni birdan sinashda omad bilan o'tganlari ham chiqadi. Qonuniyatsiz 12 ta
  sun'iy bozorda o'rtacha 1 tasi, ko'pi bilan 4 tasi o'tdi. Shart qattiqlashtirilmadi
  (haqiqiy ustunlikni ham rad etardi), buning o'rniga panel avval demoda kuzatishni
  maslahat beradi. Bu bosqich majburiy emas, robot uni bloklamaydi.

**Haqiqiy hisobga o'tish**
- Panel yo'lni uch qadamda ko'rsatadi: haqiqiy tarixda sinash, demoda kuzatish (30 kun,
  30 savdo, natija sinovdagining yarmidan kam emas), haqiqiy hisobni ulash.
- Sinov natijasi hisobga va sozlamaga bog'langan: boshqa hisobda olingani hisobga
  olinmaydi, risk yoki limit o'zgarsa birga sinov eskiradi.
- Boshqa hisob ulansa savdo to'xtaydi, uni faqat odam qayta boshlaydi. Robot oxirgi ishlagan
  hisobini o'zi ham eslab qoladi: hosting javob bermay turganda ham eski ruxsat ishlamaydi.
- Sinalmagan strategiya haqiqiy hisobda taqiqlanmaydi, lekin boshlashdan oldin aytiladi.

**Panel**
- Holat, limitlar, ochiq savdolar, jurnal (CSV), strategiyalarni yoqish, sozlamalar,
  testni ishga tushirish, bitta savdoni yopish, hammasini yopib to'xtatish.
- Telefonda qulay, o'zbekcha, tashqi CDN'siz.

**O'rnatish**
- Panel bitta `install.php` bilan o'rnatiladi va yangilanadi. U hostingni tekshiradi, fayllarni yozadi, parol formasini
  307 javobi bilan panelning o'ziga uzatadi. Panel ochilgach, o'rnatgichni o'chiradi. PHP yoza olmaydigan hosting uchun
  ZIP qoladi.
- O'rnatgich kodi ochiq matn, panel fayllari uning oxirida JSON bo'lib turadi: kodlangan yoki siqilgan PHP ni hosting
  antiviruslari zararli deb o'ylashi mumkin. Fayl PHP 5 da ham ochilib, eski versiya haqida ayta oladi.
- Robot ZIP ini panel faqat kirgan odamga va maxfiy kaliti bilan beradi. Yangilash uchun kalitsizi beriladi: kompyuterdagi
  `sozlama.ini` almashsa, haqiqiy hisobga berilgan ruxsat yo'qolardi.
- `1-ornatish.bat` ishni oxirigacha olib boradi: dasturlar, tekshiruv (xato tuzatilguncha kutadi), sinov savdosi, kompyuter
  yoqilganda ochilish, robotning o'zi. Savdoni baribir odam panelda boshlaydi.

**Xavfsizlik**
- Haqiqiy hisobga ruxsat faqat robot turgan kompyuterdagi faylda beriladi, paneldan
  yoqib bo'lmaydi. Ruxsatsiz robot faqat demo hisobda ishlaydi.
- MT5 paroli hostingga va GitHub'ga chiqmaydi. Robot MT5'da ochiq hisobga ulanadi.
- Robot va hosting xabarlari HMAC-SHA256 bilan imzolanadi, takror so'rov rad etiladi.
- Paneldan kelgan sozlama Python'da qayta tekshiriladi.

## Chegaralar (qilinmaydi)

- DXY, kumush, real daromadlik, COT, footprint kabi tashqi ma'lumot talab qiladigan
  strategiyalar (79, 87, 93-96) va ko'z bilan aniqlanadigan shakllar (Elliott,
  garmonik, Wolfe va h.k.).
- Foyda kafolati. Test natijasi kelajakni bildirmaydi.
- Bulut muhitida Exness'ga jonli ulanishni sinab bo'lmaydi. Buning o'rniga robotda
  `tekshir` buyrug'i bor: u foydalanuvchi kompyuterida ulanishni qadam-baqadam tekshiradi.
