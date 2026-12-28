# PROVIA V3 test hisoboti

## Avtomatik tekshiruvlar

| Tekshiruv | Natija |
| --- | --- |
| Django test suite | 20 test o‘tdi |
| Katalog preview renderi | 36 shablon × 3 til, jami 108 ta WebP tekshirildi |
| Django system check | Muammo aniqlanmadi |
| Migration drift | O‘zgarish topilmadi |
| JavaScript parser | `provia.js` sintaksisi to‘g‘ri |
| Docker Compose | Konfiguratsiya validatsiyasidan o‘tdi |
| SQLite migratsiya | 0007 va 0008 zaxira nusxasiga qo‘llandi |

Testlar beshta xizmat generatsiyasi, eksportlar, iqtibos tekshiruvi, fayl va loyiha ruxsatlari, Telegram hamda to‘lov cheki oqimlari, versiyani tiklash, shablonlar soni va turi, preview formatlari, HTTP keshi va kabinet ichidagi navigatsiyani qamrab oladi. AI va Telegram tashqi chaqiruvlari testda simulyatsiya qilinadi.

Zaxira nusxalarining SQLite integrity check’i o‘tdi. Migratsiyadan oldingi va keyingi foydalanuvchilar, hujjatlar, buyurtmalar, shablonlar va sevimlilar yozuvlari soni solishtirildi. Asl ish bazasiga migratsiya qo‘llanmadi.

## Vizual tekshiruv

Chrome Django test mijozidan olingan lokal HTML va haqiqiy WebP preview’larni ochdi. Sahifalar alohida sintetik QA bazasidan tayyorlandi. Skrinshotlarda shu bazadagi foydalanuvchilar, loyihalar va demo holatlar ko‘rinadi.
Jami 25 ta skrinshot saqlandi. Ayrim admin va jadval yozuvlari so‘nggi vizual auditdan keyin kodda tuzatildi.

- [Bosh sahifa desktop](qa/screenshots/home.png), [mobil](qa/screenshots/home-mobile.png)
- [Shablonlar](qa/screenshots/templates.png), [shablon tafsiloti](qa/screenshots/template-detail.png)
- [Kirish](qa/screenshots/login.png), [ro‘yxatdan o‘tish](qa/screenshots/registration.png)
- [Kabinet](qa/screenshots/dashboard.png), [loyihalar](qa/screenshots/projects.png), [yaratish](qa/screenshots/create.png), [generatsiya](qa/screenshots/generation.png)
- [Taqdimot](qa/screenshots/presentation-project.png), [slayd tahriri](qa/screenshots/presentation-editor.png), [referat tahriri](qa/screenshots/report-editor.png), [mustaqil ish](qa/screenshots/independent-project.png), [test](qa/screenshots/quiz-practice.png), [krossvord](qa/screenshots/crossword-project.png)
- [Tariflar](qa/screenshots/billing.png), [profil](qa/screenshots/settings.png)
- [Admin](qa/screenshots/admin.png), [foydalanuvchilar](qa/screenshots/admin-users.png), [shablonlar](qa/screenshots/admin-templates.png), [generatsiya](qa/screenshots/admin-jobs.png), [to‘lovlar](qa/screenshots/admin-payments.png)

Vizual auditda birinchi kadrning Chrome’da bo‘sh chiqishi, PPTX havolasidagi DOCX nomi va ishlanmalar jadvalidagi noo‘rin «Diplom mavzusi» sarlavhasi aniqlandi va tuzatildi. Render faqat PROVIA eksport fayllari ishlatadigan Office elementlarini qamrab oladi. Office ilovalaridagi shrift o‘lchami va sahifalash preview’dan farq qilishi mumkin.

## Ochiq tekshiruvlar

Lighthouse metrikalari, to‘liq accessibility auditi, PostgreSQL va Docker runtime, jonli AI va Telegram, merchant to‘lovlari hamda production browser end-to-end oqimlari bu tekshiruvga kirmadi. Hali mavjud bo‘lmagan admin CMS, provider va tizim holati sahifalari uchun skrinshot olinmadi.
