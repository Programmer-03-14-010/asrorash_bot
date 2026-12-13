# EXAM SCANNER — Asrorxo'ja Education

Telegram bot + Mini App: o'quvchi Milliy sertifikat matematika javob varaqasini (45 savol = 55 javob maydoni) telefon kamerasi bilan skanerlaydi, tizim ID va javoblarni
**OpenCV (geometrik OMR)** bilan o'qiydi, admin kalitiga solishtiradi. Noaniq javob hech qachon taxmin qilinmaydi — admin review'ga tushadi.
Loyiha nomi `APP_NAME` (.env) da.

## Tayyorlik holati (halol hisobot)

| Qism | Holat |
|---|---|
| OMR (markerlar, perspektiva, 180°/landshaft, doira, ID, qarorlar) | ✅ **sintetik** suratlarda sinalgan (900 savol: 0 jim xato). ❌ **Haqiqiy telefon suratlarida hali o'lchanmagan** |
| Baholash, reyting (teng ball = teng o'rin), statistika | ✅ unit testlar |
| Excel / CSV / PDF eksport | ✅ yaratilib, qayta ochib tekshirilgan |
| Rasm yuklash xavfsizligi (magic bytes, hajm, EXIF, qayta kodlash) | ✅ unit testlar |
| initData HMAC, JWT, telefon/ism/ID validatsiya | ✅ unit testlar |
| FastAPI, aiogram, SQLAlchemy/Alembic, arq worker, Mini App | 🟡 **yozilgan**, statik tekshirilgan (kompilyatsiya, nomlar, JS sintaksis), lekin **PostgreSQL/Telegram bilan hali ishga tushirilmagan** |
| `tests/integration/test_full_flow.py` (butun acceptance oqimi) | 🟡 yozilgan, **bu muhitda ishlamagan** (PostgreSQL kerak) |
| 10 000 foydalanuvchi yuklama testi (Locust) | 🟡 vositalar tayyor, **ishlamagan** |
| Ism OCR | ✅ bosma uslubdagi matnda ishlaydi, bo'sh katak soxta matn bermaydi (test bor). ❌ **Qo'lyozma ism aniqligi o'lchanmagan** (tesseract qo'lyozmada kuchsiz; easyocr/paddle ixtiyoriy). Asosiy identifikator = ID, OCR faqat yordamchi |

**Jonli imtihondan oldin MAJBURIY:** (1) birinchi ishga tushirishni sinash, (2) integration testni o'tkazish, (3) haqiqiy suratlar bilan
OMR kalibrlash (`omr/calibration/README.md`), (4) yuklama testi.

## Qo'lda ishga tushirish (ixtiyoriy; odatda yuqoridagi `start.bat` yetarli)
`.env` ni `.env.example` dan tayyorlang → `docker compose up -d --build`. Baza `migrate` xizmati orqali avtomatik tayyorlanadi/yangilanadi
(`python -m database.init_db`). Tunnel URL ni bot o'zi aniqlaydi; aniqlanmasa `.env` ga `WEBAPP_URL=https://....trycloudflare.com` yozing va
`docker compose restart bot`.

> Cloudflare quick tunnel: URL har qayta ishga tushganda o'zgaradi, ish vaqti kafolatsiz (sinov uchun). Jonli katta imtihon uchun nomlangan tunnel + o'z domen.
> Yuklama oshsa: `docker compose up -d --scale worker=4`.

## Adminlar
`.env` dagi `ADMIN_TELEGRAM_IDS` — asosiy adminlar. Ular botda **👮 Adminlar** yoki ilovada **Panel → 👮 Adminlar** orqali boshqa admin
qo'shadi/o'chiradi. Qo'shilgan admin barcha ish funksiyalaridan foydalanadi, lekin adminlarni boshqara olmaydi.

## Foydalanish oqimi
- **Faqat admin** ishlaydi (bot ham, ilova ham). Admin o'quvchi qo'shadi (har biriga avtomatik unikal 4 xonali **ID**, 1000–9999, hech qachon o'zgarmaydi) → ID ni o'quvchiga beradi → o'quvchi titulda bo'yaydi → admin testni tanlab titullarni skanerlaydi; o'quvchi titul ID siga qarab aniqlanadi.
- Admin: Yangi test (4 xonali ID, takrorlanmaydi) → javoblar kaliti: 1–35 (A–D; 33–35 da A–F) va 36–45 ning (a)/(b) qismlari alohida (draft/saqlash/tozalash) → Faollashtirish → skanerlash (cheksiz) → Tekshirish (noaniqlar) → Testni yakunlash (tekshirilmagan skan bo'lsa ogohlantirish + majburiy qayd) → reyting → Rasch (avtomatik, qayta hisoblash mumkin) → Excel/PDF/CSV (Telegramga yuborish).
- Yakunlangan testda natija faqat «Tuzatish» (audit bilan) orqali o'zgaradi. 

## Tez ishga tushirish (3 qadam)
1. Docker Desktop o'rnating va oching. BotFather'dan bot tokenini oling; o'zingizning Telegram ID ingizni @userinfobot dan biling.
2. Loyiha papkasida **`start.bat`** ni ikki marta bosing (Linux/macOS: `./start.sh`). Birinchi marta faqat 2 narsa so'raladi: bot token va admin Telegram ID. `.env` va maxfiy kalitlar avtomatik yaratiladi; baza o'zi tayyorlanadi (eski bazani ham ma'lumotlarni saqlab yangilaydi).
3. Telegramda botni oching → `/start`. Pastdagi **Ilova** tugmasi avtomatik paydo bo'ladi.

**Tizim faqat adminlar uchun.** Oddiy foydalanuvchi botdan ham, ilovadan ham foydalana olmaydi (hech narsa yaratilmaydi).
Admin botda **➕ O'quvchi qo'shish** orqali ism-familiyalarni yuboradi (har qatorga bittadan) va har biriga avtomatik unikal 4 xonali ID oladi
(**📄 ID ro'yxati** CSV beradi). O'quvchi titulda «ID raqam» ni shu raqam bilan bo'yaydi. Admin ilovada testni tanlab titullarni skanerlaydi;
natija (ism + ID + ballar + Rasch) Excelga chiqadi. To'xtatish: `stop.bat`.

## Varaqa va OMR qoidalari (`omr/`)
Titul: `omr/templates/titul_v2.pdf` (+ `titul_v2.json` — marker va doira koordinatalari). Manba rasm: `assets/titul/titul_v2_source.png`;
qayta yaratish: `python tools/build_titul_v2.py`. 4×7 = 28 ta qora marker; to'rt burchak gomografiyani beradi, qolganlari soxta moslikdan himoya qiladi.
- **ID:** 4 ustun × 10 raqam (qatorlar yozuvi 1,2,…,9,0). Noaniq/bo'sh ustun → admin tekshiruvi.
- **1–35:** 1–32 da A–D, 33–35 da A–F. Bitta aniq bo'yalgan → javob; hech biri → BLANK (ball bermaydi, noto'g'ri hisoblanadi);
  ≥2 → MULTIPLE_MARK (admin); oraliq/yengil → UNCERTAIN (admin).
- **36–45:** har bir savolda (a) va (b) ALOHIDA maydon, har biri bitta doira; o'quvchi o'zi bo'yaydi. Kalitda har qism uchun to'g'ri holat:
  `T` = bo'yalishi kerak, `N` = bo'sh qolishi kerak. Holat kalitga mos bo'lsa to'g'ri (Rasch ham har qismni alohida savol sifatida hisoblaydi).
  Maydon raqamlari (DB/API ichida): 36→36(a), 37→36(b), …, 54→45(a), 55→45(b); API yorliqlari: `36a`, `36b`, …, `45b` (`omr/layout.py`).
- Natijani admin tasdiqlaydi/tuzatadi (Tekshirish → resolve; yakunlangandan keyin audit bilan «Tuzatish»).

## Ball va daraja (C … A+)
Rasmiy chegaralar (milliy sertifikat, 0–75 shkala): **A+ ≥ 70, A 65–69,9, B+ 60–64,9, B 55–59,9, C+ 50–54,9, C 46–49,9; 46 dan past — sertifikat yo'q**
(`rasch/levels.py`). Daraja ekranda ko'rinadigan (1 xonali kasr) ball bo'yicha aniqlanadi.
- **30+ qatnashchi:** ball Rasch (T-ball, 0–75 bilan chegaralangan) bo'yicha.
- **30 tadan kam:** Rasch guruhga nisbiy bo'lgani uchun ishonchsiz; ball = 75 × to'g'ri/55 va daraja **yulduzcha (*) bilan «taxminiy»** deb belgilanadi.
- Rasmiy imtihonning aniq o'tkazish formulasi ochiq e'lon qilinmagan: chegaralar bir xil, lekin ball qiymati agentlik natijasi bilan 100% mos kelishi kafolatlanmaydi.

## Rasch
`rasch/model.py` (numpy, framework'siz): dixotomik Rasch, JMLE; to'g'ri javoblar soni va savol qiyinligi hisobga olinadi, noaniq javoblar
ma'lumot yo'q deb olinadi, ekstremal ballar 0.3 qoidasi bilan. Saqlash: `rasch_runs/rasch_items/rasch_persons` + `test_results.rasch_*`.
API: `POST/GET /api/admin/tests/{id}/rasch`. Test yakunlanganda avtomatik hisoblanadi.

## Mavjud bazani yangilash (MUHIM)
Avval zaxira oling (`scripts/backup.sh`), so'ng: `python -m database.migrate_to_v2 --dry-run`, keyin `python -m database.migrate_to_v2`.
Eski 6 xonali ID lar `students.legacy_student_code` va `students_id_backup_v1` da saqlanadi; hech narsa o'chirilmaydi.
Eski 90 savollik yakunlangan testlar o'qish uchun qoladi, qoralama/faol eskilari arxivlanadi.

## Testlar
```bash
python -m unittest discover -s tests -t . -v          # unit + OMR regressiya (poppler/pdftoppm, openpyxl kerak)
python scripts/check_names.py                         # statik tekshiruv
TEST_DATABASE_URL=postgresql+asyncpg://... python -m unittest tests.integration.test_full_flow -v
python scripts/bench_omr.py 20                        # OMR tezligi (o'lchangan: ~0.8 s/skan/yadro, sintetik 1700x2200, OCRsiz)
```
Yuklama: `tests/load/locustfile.py` (ko'rsatma fayl boshida). Zaxira: `scripts/backup.sh`, tiklash: `scripts/restore.sh`.

## Xavfsizlik
initData serverda HMAC bilan; admin faqat `ADMIN_TELEGRAM_IDS`; barcha admin endpointlar serverda himoyalangan; rate limiting (Redis);
rasm hajmi/formati/baytlari tekshiriladi, fayl nomlari server yaratadi; Excel/CSV formula-injection himoyasi; Mini App CSP, DOM faqat textContent;
idempotency (`Idempotency-Key`); audit log (`admin_actions`, faqat INSERT); `.env` gitga tushmaydi.

## Ma'lum cheklovlar
- Mini App build talab qilmaydigan ES-modul SPA (Vite/React emas): bu muhitda npm yo'q edi. Xohlasangiz keyin React'ga ko'chiriladi.
- Brauzerdagi kamera yo'riqnomasi yengil evristika; yakuniy tekshiruv serverda. Telegram WebView'da `getUserMedia` ayrim qurilmalarda cheklanishi mumkin: zaxira — «Kamera (qo'lda)» va galereya.
- Ism mos kelmasa skan admin reviewga tushadi (o'quvchi tomonidan tasdiqlash oqimi yo'q).
- Telefon ID/ism tekshiruvi: bir xil ismli ikki o'quvchi ID bilan ajratiladi (nom bo'yicha emas).
