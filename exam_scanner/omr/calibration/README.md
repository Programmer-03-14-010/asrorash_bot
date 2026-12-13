# OMR kalibrlash (haqiqiy suratlar bilan) — MAJBURIY qadam

`omr/config.py` dagi `t_blank`, `t_mark`, `ink_threshold`, `min_sharpness` boshlang'ich qiymatlar:
sintetik suratlar bilan tanlangan. **Haqiqiy foydalanishdan oldin haqiqiy suratlar bilan o'lchang.**

## 1. Dataset yig'ish
- Titulni (`omr/templates/titul_v2.pdf`) haqiqiy printerda 100% masshtabda chop eting.
- Kamida **100 ta** titulni turli odamlar to'ldirsin: ruchka/qalam, yengil va qisman bo'yash, o'chirish, ikki doira, bo'sh savollar.
- Har birini **turli telefonlarda** (iPhone/Android, arzon va qimmat), turli yorug'likda suratga oling.
- Har titul uchun `ground_truth.json` yarating: `{"file":"a.jpg","student_id":"123456","test_id":"0042","answers":{"1":"A","2":null,"3":"MULTI"}}`
  (`null` = bo'sh, `"MULTI"` = ikki doira).

## 2. O'lchash
```bash
python scripts/calibrate.py omr/calibration/dataset/ground_truth.json
```
Skript har bir doira bo'yicha `fill` qiymatlarini yig'adi va `t_blank`/`t_mark` ni qidiradi, so'ngra chiqaradi:
aniqlik, **false positive** (noto'g'ri javob "aniq" deb qabul qilindi), **false negative** (to'g'ri belgi o'tkazib yuborildi),
review ulushi. Maqsad: false positive ≈ 0, review ulushi maqbul (<10–15% titul).

## 3. Qabul mezoni
Faqat haqiqiy suratlarda false positive darajasi chegaradan past bo'lsa tizimni jonli imtihonga chiqaring.
Sintetik testlar (`tests/omr`) faqat regressiya uchun, tayyorlik dalili emas.
