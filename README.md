# PROVIA V3

PROVIA — Django asosidagi o‘quv studiyasi. Unda taqdimot (PPTX), referat, test, krossvord va mustaqil ish (DOCX) yaratiladi. Test va krossvord uchun alohida javob fayli bor. O‘zbek, rus va ingliz tillari, foydalanuvchi kabineti, maxsus admin panel va Telegram obuna to‘lovi mavjud.

Bosh sahifada **Diplom ishi tez orada qo‘shiladi** deb ko‘rsatiladi. Yangilashda tayyor diplom ishlari kabinet va eksportda qoladi. Navbatdagi eski diplom generatsiyalari to‘xtatiladi.

## V4 yangiliklari va yangilash

**Yangilashdan oldin bazani zaxiralang.** `0010` migratsiyasi shablonlar va saralanganlar jadvallarini butunlay o‘chiradi. Tayyor ishlar saqlanadi.

```bash
cp provia.sqlite3 provia.sqlite3.bak
python manage.py migrate
```

- Ro‘yxatdan o‘tishda talaba yoki o‘qituvchi tanlanadi. O‘qituvchi panelida diplom ishi ko‘rinmaydi. Eski foydalanuvchilar talaba hisoblanadi va ma’lumotini profilda to‘ldiradi.
- Taqdimot uchun PPTX, referat va mustaqil ish uchun DOCX namuna yuklash mumkin (15 MB gacha). Yangi matn o‘sha fayl ichiga yoziladi (`provia/replica.py`). Rasm, jadval va diagramma ichidagi ma’lumot qayta yozilmaydi.
- Namunalar `private_media/` papkasida saqlanadi. Uni zaxira nusxaga qo‘shing, veb-serverdan ochiq bermang. Docker’da bu papka uchun doimiy volume kerak va web hamda worker uni birga ko‘rishi shart.
- Admin: **Foydalanuvchilar → Ochish** orqali foydalanuvchining barcha ishlari ichidan ko‘riladi va yuklab olinadi.

Quyidagi bo‘limlarda shablonlar haqidagi eski matn qolgan bo‘lsa, u endi amal qilmaydi.

## Ubuntu’da ishga tushirish

Python 3.11 yoki yangirog‘i kerak. PROVIA papkasida quyidagi buyruqlarni bajaring.

```bash
sudo apt install python3-venv fonts-dejavu-core
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())'
```

Chiqqan tasodifiy qiymatni `.env` faylidagi `SECRET_KEY`ga kiriting. Kalitlarni ZIP yoki Git’ga qo‘shmang.

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py provia_dev
```

| Sahifa | Manzil |
|---|---|
| Bosh sahifa | http://127.0.0.1:8000/ |
| Kabinet | http://127.0.0.1:8000/app/dashboard/ |
| Admin paneli | http://127.0.0.1:8000/admin/dashboard/ |
| Login | http://127.0.0.1:8000/login/ |

Bu buyruq `DEBUG=1` bilan web server va generatsiya workerini birga ishga tushiradi. Telegram bot sozlangan bo‘lsa, ularni `python manage.py provia_dev --telegram` bilan ishga tushiring. Telegram uchun bir vaqtning o‘zida bitta poller ishlating.


## Ikki xil sinov

1. **Kalitsiz.** `DEBUG=1` holatida ro‘yxatdan o‘tish sahifasidan **Mahalliy demo**ni bosing. Kabinetdan ish turini tanlang, mavzu va hajm kiriting. Worker suv aylanishi mavzusidagi namunadan DOCX yoki PPTX tayyorlaydi. Pullik tarif sinovida **Sinov chekini yuborish**ni bosing. Admin panelidan tasdiqlang va foydalanuvchi kabinetida tarifni ko‘ring. Admin va demo foydalanuvchisini alohida brauzer profillari yoki oddiy va inkognito oynalarda oching.
2. **Gemini va haqiqiy bot.** `.env`da `AI_PROVIDER=gemini`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME` va `TELEGRAM_ADMIN_ID`ni kiriting. Admin botga shaxsiy chatdan `/start` yuboradi. **Admin paneli → Sozlamalar**da karta raqami, egasi va obuna savdosi holatini kiriting.

## Mavjud PROVIA ustiga yangilash

Avval ishlab turgan jarayonlarni to‘xtating va bazani zaxiralang. Yangi ZIP ichidagi kodni mavjud loyiha papkasiga o‘tkazing. O‘zingizdagi `.env`, mavjud baza va virtual muhitdan foydalaning.

```bash
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py check
```

Web server, worker va botni qayta yoqing. Oddiy foydalanuvchi Telegram orqali raqamni tasdiqlagach profilida username va parol o‘rnatadi. Eski Telegram hisobiga hali parol berilmagan bo‘lsa, login sahifasidagi **Eski hisobni faollashtirish** havolasidan foydalaniladi. Keyingi kirishlar username va parol orqali. `createsuperuser` bilan yaratilgan hisob xuddi shu login orqali `/control/` boshqaruviga o‘tadi.

Telegram admini botdagi shaxsiy chatdan `/id` yuborib o‘z raqamli ID sini olishi mumkin. Uni `TELEGRAM_ADMIN_ID` sifatida yozing va botni qayta yoqing. Eski sozlamadagi musbat `TELEGRAM_ADMIN_CHAT_ID` ham shaxsiy admin ID sifatida ishlaydi. Manfiy guruh ID faqat chek bildirishnomalari uchun ishlatiladi, Telegram orqali qaror qabul qilishga shaxsiy admin ID kerak.

## Tariflar

| Tarif | Boshlang‘ich narx | Ish yaratish limiti |
|---|---|---|
| Free | 0 so‘m | 1 ta bir martalik |
| Pro | 59 000 so‘m / 30 kun | 5 ta |
| VIP | 119 000 so‘m / 30 kun | 15 ta |

- Loyihani navbatga qo‘yish limitdan joy band qiladi. Generatsiya xato bilan tugasa, limit qaytadi. Arxivlangan tayyor hujjat limitda hisoblanadi.
- Karta o‘tkazmasi uchun buyurtma tanlangan tarif, summa, limit, muddat va karta rekvizitlarining o‘sha paytdagi nusxasini saqlaydi.
- **Sotib olish** tugmasi buyurtmaga bog‘langan Telegram havolasini ochadi. Zarur bo‘lsa foydalanuvchi **Start**ni bosadi. Bot saytga ulangan Telegram akkauntini tekshiradi, rekvizitlarni chiqaradi va 10 MB gacha rasm yoki PDF chekni qabul qiladi.
- Tarifni sayt orqali yoki tasdiqlangan Telegram hisobidan `/plans` orqali tanlash mumkin. `/payment` joriy buyurtmani ochadi. Chek admin paneliga tushadi va bot sozlangan shaxsiy admin chatiga yuboradi. Admin karta tushumini ko‘rib, web paneldan yoki Telegram’dagi **Tasdiqlash** yoki **Rad etish** tugmalaridan foydalanadi. Bitta chek bir marta ishlatiladi. 24 soatdan oshgan tekshiruvlar panelda belgilanadi.
- Faol pullik obunasi bo‘lmagan foydalanuvchida tasdiqdan keyin obuna darhol boshlanadi. Faol obunasi bo‘lsa, yangi davr oxirgi sotib olingan davrdan keyin boshlanadi.
- Admin yangi tarif qo‘shishi, pullik tarifni tahrirlashi, o‘chirishi yoki vaqtincha yashirishi mumkin. Free — tizimdagi asosiy tarif, uni tahrirlash yoki o‘chirmay vaqtincha yashirish mumkin.

## Telegram tasdiqlashi

Brauzer ism, familiya va +998 telefon raqamini oladi. Bot havolasi 10 daqiqa amal qiladi. Bot tugmasi orqali yuborilgan kontaktning Telegram egasi va telefon raqami mos kelgach, avvalgi brauzer sessiyasi kirishni yakunlaydi. Boshqa qurilmada kabinetga username va parol bilan kiriladi.

## Admin boshqaruvi

- **Foydalanuvchilar** — qidiruv, profil va akkauntni bloklash/ochish.
- **Ishlar** — tur, holat, generatsiya jarayoni, xato kodi, DOCX yoki PPTX yuklash va arxiv.
- **Tariflar** — CRUD, narx, davomiylik, limit va shablon darajasi.
- **Buyurtmalar** — chek, qaror, qaror tarixi va izoh. **Obunalar** — boshlanish va tugash sanalari.
- **Yordam** — murojaatlarni ko‘rish va javob berish.
- **Sozlamalar** — karta egasi va raqami, AI provayderi yoki model o‘zgartirish, registratsiya, sotuv va generatsiyani yoqish/o‘chirish.
- **Statistika** — joriy foydalanuvchilar, ishlar, shablonlar, navbatdagi cheklar va oxirgi 14 kunlik generatsiya faolligi.

## AI integratsiyasi

`AI_GUIDE.md` AI’ga aynan qanday topshiriq berilishi, u qanday JSON qaytarishi, bo‘limlar qanday tekshirilishi va tayyor hujjat qanday yig‘ilishini tushuntiradi. Amaldagi formatlar va tekshiruvlar `provia/academic.py`da, API adapterlar `provia/ai.py`da.

| Provayder | `AI_PROVIDER` | Kalit va model |
|---|---|---|
| Gemini | `gemini` | `GEMINI_API_KEY`, `GEMINI_MODEL` |
| OpenAI GPT | `openai` | `OPENAI_API_KEY`, `OPENAI_MODEL` |
| Anthropic Claude | `anthropic` | `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` |

Admin panelida saqlangan provayder/model standart `.env` sozlamasini bosib ketadi. Provayderni almashtirganda **Model (ixtiyoriy)** maydonidagi avvalgi modelni tozalang yoki yangisiga mos qiymat kiriting. Kalitlar serverda qoladi. AI’ga mavzu, talablar va qidiruvdan olingan manba parchalari yuboriladi. Telefon, Telegram identifikatori va to‘lov rekvizitlari promptga qo‘shilmaydi.

## PostgreSQL va server

Mahalliy ishlab chiqishda `PGDATABASE` bo‘sh qolsa, `provia.sqlite3` ishlatiladi. PostgreSQL uchun bazani va unga yozish huquqi berilgan akkauntni yarating, so‘ng `.env`da `PGDATABASE`, `PGUSER`, `PGPASSWORD`, `PGHOST`, `PGPORT`ni kiriting va `python manage.py migrate` buyrug‘ini bajaring.

Mavjud SQLite ma’lumotlarini ko‘chirishda web, worker va botni vaqtincha to‘xtating, zaxira nusxa oling, SQLite sozlamalari faol holda quyidagi eksportni bajaring.

```bash
python manage.py dumpdata --all --natural-foreign \
  --exclude contenttypes --exclude auth.permission --exclude sessions \
  --output provia-data.json
```

So‘ng bo‘sh PostgreSQL bazasida migratsiyani bajaring. Dastlabki migratsiyalar qo‘shgan shablonlar, tariflar va sozlamalarni eksport bilan almashtirish uchun quyidagi buyruqni **faqat shu yangi, bo‘sh maqsad bazasida** ishlating.

```bash
python manage.py shell -c 'from provia.models import Plan, Layout, SiteConfig; Plan.objects.all().delete(); Layout.objects.all().delete(); SiteConfig.objects.all().delete()'
python manage.py loaddata provia-data.json
```

Serverda HTTPS, `DEBUG=0`, haqiqiy `APP_URL`, tegishli `ALLOWED_HOSTS` va zarur bo‘lsa `CSRF_TRUSTED_ORIGINS`ni belgilang. Reverse proxy mijoz yuborgan `X-Forwarded-Proto`ni o‘z qiymati bilan almashtirishi kerak. Web uchun `gunicorn provia.wsgi:application`, statik fayllar uchun `python manage.py collectstatic`, bot va worker uchun doimiy alohida jarayon ishlating.

## Tekshiruv

```bash
python manage.py check
python manage.py test
```

Testlar Telegram ulanishi, to‘lov cheki va qarorlar uchun simulyatsiya ishlatadi. AI adapterlarining so‘rov/javob shakli ham simulyatsiyada sinovdan o‘tadi. Telegram va AI’ning jonli sinovi o‘z API kalitlaringiz bilan bajariladi.

## Qo‘shimcha hujjatlar

- [Arxitektura](ARCHITECTURE.md)
- [Serverga o‘rnatish va xavfsiz yangilash](DEPLOYMENT.md)
- [HTTP interfeyslari](API.md)
- [O‘zgarishlar](CHANGELOG.md)
- [Loyiha holati](PROJECT_STATUS.md)

- [V3 test hisoboti](TEST_REPORT.md)
- [V3 skrinshotlari](qa/screenshots/)
