"""To'liq oqim (acceptance): PostgreSQL + FastAPI (ASGI) + haqiqiy OMR + eksport. Redis/arq o'rniga inline ishchi.

45 savol / 55 maydon, 4 xonali ID, Rasch, eksport.

Ishga tushirish (FAQAT bo'sh sinov bazasida: jadvallar o'chirib qayta yaratiladi!):
  docker compose up -d db
  TEST_DATABASE_URL=postgresql+asyncpg://exam:PAROL@localhost:5432/exam_test python -m unittest tests.integration.test_full_flow -v
(bazani oldindan yarating: createdb exam_test)
"""
import hashlib, hmac, json, os, tempfile, time, unittest, uuid
from urllib.parse import urlencode

from omr import layout
from rasch import level_for

TEST_DB = os.environ.get("TEST_DATABASE_URL")
BOT = "123456:INTEGRATION-TEST-TOKEN"
ADMIN_TG = 1000

if TEST_DB:
    os.environ.update(BOT_TOKEN=BOT, JWT_SECRET="j" * 40, DATABASE_URL=TEST_DB, ADMIN_TELEGRAM_IDS=str(ADMIN_TG),
                      STORAGE_DIR=tempfile.mkdtemp(), EXPORTS_DIR=tempfile.mkdtemp(), REDIS_URL="redis://localhost:6379/15")


def nm(i):
    """Haqiqiy ism-familiya ko'rinishidagi unikal nom (raqamsiz: tizim raqamli ismni rad etadi)."""
    import string
    return f"Talaba {string.ascii_uppercase[i % 26]}{string.ascii_lowercase[(i // 26) % 26]}{string.ascii_lowercase[(i // 676) % 26]}bek"


def init_data(tg_id, name="Test"):
    f = {"auth_date": str(int(time.time())), "query_id": uuid.uuid4().hex[:10], "user": json.dumps({"id": tg_id, "first_name": name})}
    chk = "\n".join(f"{k}={v}" for k, v in sorted(f.items()))
    sec = hmac.new(b"WebAppData", BOT.encode(), hashlib.sha256).digest()
    return urlencode({**f, "hash": hmac.new(sec, chk.encode(), hashlib.sha256).hexdigest()})


@unittest.skipUnless(TEST_DB, "TEST_DATABASE_URL berilmagan (PostgreSQL kerak)")
class FullFlow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import cv2, httpx
        from backend.api.main import app
        from backend.core.db import get_engine, get_sessionmaker
        from backend.models import Base
        from backend.services import scans as scan_svc
        from backend.services.students import create_students_bulk
        from tests.omr import synth

        self.cv2, self.synth = cv2, synth
        async with get_engine().begin() as c:
            await c.run_sync(Base.metadata.drop_all)
            await c.run_sync(Base.metadata.create_all)

        class FakeArq:
            async def enqueue_job(self_, name, scan_id):
                async with get_sessionmaker()() as s:
                    await scan_svc.process_scan(s, uuid.UUID(scan_id))
        app.state.arq = FakeArq()
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        self.create_bulk, self.sm = create_students_bulk, get_sessionmaker()
        self.admin = await self.login(ADMIN_TG)

    async def asyncTearDown(self):
        from backend.core.db import get_engine
        await self.client.aclose()
        await get_engine().dispose()      # har bir test o'z event loop'ida: pool qayta ishlatilmasin

    async def login(self, tg):
        r = await self.client.post("/api/auth/telegram", json={"init_data": init_data(tg)})
        self.assertEqual(r.status_code, 200, r.text)
        return {"Authorization": "Bearer " + r.json()["access_token"]}

    async def new_student(self, tg, name):
        """O'quvchini FAQAT admin yaratadi; ID avtomatik beriladi. (tg e'tiborsiz: o'quvchi Telegramga kirmaydi.)"""
        r = await self.client.post("/api/admin/students/bulk", json={"names": [name]}, headers=self.admin)
        self.assertEqual(r.status_code, 201, r.text)
        code = r.json()["created"][0]["student_code"]
        self.assertRegex(code, r"^[1-9][0-9]{3}$")
        return self.admin, code

    def forged_non_admin_headers(self, tg=999999):
        from backend.core.config import get_settings
        from backend.core.security import create_access_token
        return {"Authorization": "Bearer " + create_access_token(get_settings().jwt_secret, tg, 3600)}

    def sheet_jpg(self, answers, sid, **kw):
        img = self.synth.camera(self.synth.make_sheet(answers, student_id=sid), seed=1, angle=3)
        return self.cv2.imencode(".jpg", img)[1].tobytes()

    async def upload(self, headers, data, key=None, code="0042"):
        return await self.client.post("/api/scans", data={"test_code": code}, files={"image": ("x.jpg", data, "image/jpeg")},
                                      headers={**headers, "Idempotency-Key": key or uuid.uuid4().hex})

    async def mk_test(self, key, code="0042"):
        t = (await self.client.post("/api/admin/tests", json={"public_code": code, "name": "Matematika"}, headers=self.admin)).json()
        labels = {layout.field_label(q).replace("(", "").replace(")", ""): v for q, v in key.items() if v}
        r = await self.client.put(f"/api/admin/tests/{t['id']}/answers", json={"answers": labels, "replace": True}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        r = await self.client.post(f"/api/admin/tests/{t['id']}/activate", headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        return t

    async def test_acceptance_flow(self):
        key = self.synth.cycle_answers()
        key = self.synth.key_for(key)   # (a)/(b): 'T' = bo'yalishi kerak, 'N' = bo'sh qolishi kerak
        stud_h, code = await self.new_student(2001, "Ali Valiyev")
        self.assertEqual((await self.client.get("/api/admin/dashboard")).status_code, 401)

        # --- test: eski 90 talik format rad etiladi; to'liq bo'lmagan kalit bilan faollashmaydi
        bad90 = await self.client.post("/api/admin/tests", json={"public_code": "0099", "question_count": 90}, headers=self.admin)
        if bad90.status_code == 201:      # question_count e'tiborsiz qoldirilsa ham test FAQAT 45 savollik bo'ladi
            self.assertEqual(bad90.json()["question_count"], 45)
        else:
            self.assertIn(bad90.status_code, (409, 422))
        t = (await self.client.post("/api/admin/tests", json={"public_code": "0042", "name": "Matematika"}, headers=self.admin)).json()
        self.assertEqual((t["question_count"], t["field_count"]), (45, 55))
        dup = await self.client.post("/api/admin/tests", json={"public_code": "0042"}, headers=self.admin)
        self.assertEqual(dup.status_code, 409)
        part = {layout.field_label(q).replace("(", "").replace(")", ""): key[q] for q in range(1, 50)}
        await self.client.put(f"/api/admin/tests/{t['id']}/answers", json={"answers": part}, headers=self.admin)
        r = await self.client.post(f"/api/admin/tests/{t['id']}/activate", headers=self.admin)
        self.assertEqual((r.status_code, r.json()["detail"]["code"]), (409, "key_incomplete"))
        # noto'g'ri qiymatlar: 5-savolda E yo'q, 40a da faqat T, noto'g'ri yorliq
        for bad in ({"5": "E"}, {"40a": "A"}, {"46": "A"}, {"36": "A"}, {"36c": "T"}, {"34": "G"}):
            rr = await self.client.put(f"/api/admin/tests/{t['id']}/answers", json={"answers": bad}, headers=self.admin)
            self.assertEqual(rr.status_code, 422, bad)
        full = {layout.field_label(q).replace("(", "").replace(")", ""): key[q] for q in layout.ALL_FIELDS}
        r = await self.client.put(f"/api/admin/tests/{t['id']}/answers", json={"answers": full, "replace": True}, headers=self.admin)
        self.assertEqual(r.json()["filled"], 55)
        self.assertEqual((r.json()["answers"]["36a"], r.json()["answers"]["36b"]), ("T", "N"))
        self.assertEqual((await self.client.post(f"/api/admin/tests/{t['id']}/activate", headers=self.admin)).status_code, 200)
        self.assertEqual((await self.client.put(f"/api/admin/tests/{t['id']}/answers", json={"answers": {"1": "A"}}, headers=self.admin)).status_code, 409)

        # --- o'quvchi 1: 10 ta test savoli xato; 36..41 qismlarning hammasini bo'yagan, qolganlarini bo'sh qoldirgan
        sheet_a = {q: (key[q] if layout.is_mcq(q) else None) for q in layout.ALL_FIELDS}
        for q in layout.OPEN_FIELDS[:6]:
            sheet_a[q] = "T"
        for q in range(1, 11):
            sheet_a[q] = "A" if key[q] != "A" else "B"
        self.assertEqual((await self.client.post("/api/tests/lookup", json={"code": "0042"}, headers=stud_h)).status_code, 200)
        idem = uuid.uuid4().hex
        up = await self.upload(stud_h, self.sheet_jpg(sheet_a, code), key=idem)
        self.assertEqual(up.status_code, 202, up.text)
        scan = (await self.client.get(f"/api/scans/{up.json()['id']}", headers=stud_h)).json()
        self.assertEqual(scan["status"], "AUTO_OK", scan)
        r_ = scan["result"]
        # kalit: juft maydon 'T', toq maydon 'N'. 36,38,40 bo'yalgan=to'g'ri (3); 37,39,41 bo'yalgan lekin 'N' = xato (3);
        # 42..55: juftlari ('T') bo'sh = bo'sh/ball yo'q (7), toqlari ('N') bo'sh = TO'G'RI (7) -> qismlardan 10 ta to'g'ri
        self.assertEqual((r_["correct"], r_["wrong"], r_["blank"], r_["total"]), (35, 13, 7, 55))
        self.assertEqual((r_["mcq_correct"], r_["open_correct"], r_["open_total"]), (25, 10, 20))
        self.assertTrue(r_["key_revealed"])        # faqat admin ko'radi: kalit ochiq
        self.assertEqual((r_["level"], r_["rasch_score"]), ("—", None))     # bitta natija: daraja hali chiqmaydi
        again = await self.upload(stud_h, self.sheet_jpg(sheet_a, code), key=idem)
        self.assertTrue(again.json()["duplicate"])
        # shu o'quvchining ikkinchi titulini admin skanerlasa: jimgina ustiga yozilmaydi, tekshiruvga tushadi
        dup = await self.upload(self.admin, self.sheet_jpg(sheet_a, code))
        self.assertEqual(dup.status_code, 202, dup.text)
        dscan = (await self.client.get(f"/api/admin/scans/{dup.json()['id']}", headers=self.admin)).json()
        self.assertEqual(dscan["status"], "NEEDS_REVIEW")
        self.assertIn("duplicate_submission", json.dumps(dscan))
        rj = await self.client.post(f"/api/admin/scans/{dup.json()['id']}/reject", headers=self.admin)
        self.assertEqual(rj.status_code, 200, rj.text)

        # --- o'quvchi 2: ID ustuni bo'yalmagan -> review -> admin ID ni kiritadi (4 xonali), 36(a)/(b) ni tuzatadi
        stud2_h, code2 = await self.new_student(2002, "Vali Aliyev")
        full_sheet = {q: (key[q] if key[q] != "N" else None) for q in layout.ALL_FIELDS}
        bad = self.cv2.imencode(".jpg", self.synth.camera(self.synth.make_sheet(full_sheet, student_id=code2, student_cols_skip=(1,)), seed=2))[1].tobytes()
        up2 = await self.upload(self.admin, bad)
        s2 = (await self.client.get(f"/api/admin/scans/{up2.json()['id']}", headers=self.admin)).json()
        self.assertEqual(s2["status"], "NEEDS_REVIEW")
        r6 = await self.client.post(f"/api/admin/scans/{up2.json()['id']}/resolve", json={"student_code": "123456", "overrides": {}}, headers=self.admin)
        self.assertEqual(r6.status_code, 422)                       # 6 xonali ID endi qabul qilinmaydi
        res = await self.client.post(f"/api/admin/scans/{up2.json()['id']}/resolve", json={"student_code": code2, "overrides": {}}, headers=self.admin)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["correct"], 55)

        # --- uchinchi o'quvchi (boshqacha natija): Rasch uchun ma'lumot yetarli bo'ladi
        _h3, code3 = await self.new_student(2003, "Guli Karimova")
        sheet_c = {q: (key[q] if key[q] != "N" else None) for q in layout.ALL_FIELDS}
        for q in range(11, 31):
            sheet_c[q] = "A" if key[q] != "A" else "B"
        up3 = await self.upload(self.admin, self.sheet_jpg(sheet_c, code3))
        self.assertEqual(up3.status_code, 202, up3.text)

        # --- yakunlashdan OLDIN ham admin tekshirganda ball va daraja chiqadi
        live = (await self.client.get(f"/api/admin/scans/{up2.json()['id']}", headers=self.admin)).json()["result"]
        self.assertEqual(live["level"], level_for(live["score"]))
        self.assertNotEqual(live["level"], "—")
        self.assertTrue(live["few_persons"])

        # --- yakunlash (Rasch avtomatik), reyting, tuzatish, eksport
        fin = await self.client.post(f"/api/admin/tests/{t['id']}/finish", json={}, headers=self.admin)
        if fin.status_code == 409:
            fin = await self.client.post(f"/api/admin/tests/{t['id']}/finish", json={"force": True, "note": "sinov uchun"}, headers=self.admin)
        self.assertEqual(fin.status_code, 200, fin.text)
        self.assertIn("rasch", fin.json())
        results = (await self.client.get(f"/api/admin/tests/{t['id']}/results", headers=self.admin)).json()
        top = results["items"][0]
        self.assertEqual((top["rank"], top["correct"], top["mcq_correct"], top["open_correct"]), (1, 55, 35, 20))
        self.assertEqual(results["items"][1]["correct"], 35)
        for it in results["items"]:
            self.assertEqual(it["level"], level_for(it["score"]))
        self.assertEqual((results["items"][1]["mcq_correct"], results["items"][1]["open_correct"]), (25, 10))
        rr = await self.client.post(f"/api/admin/tests/{t['id']}/rasch", headers=self.admin)
        self.assertEqual(rr.status_code, 200, rr.text)
        rj = (await self.client.get(f"/api/admin/tests/{t['id']}/rasch", headers=self.admin)).json()
        self.assertEqual(len(rj["items"]), 55)
        self.assertEqual(len(rj["persons_list"]), 3)
        self.assertTrue(any(i["label"] == "36(a)" for i in rj["items"]) and any(i["label"] == "45(b)" for i in rj["items"]))
        files = (await self.client.post(f"/api/admin/tests/{t['id']}/exports", json={"kinds": ["xlsx", "pdf", "csv"]}, headers=self.admin)).json()["files"]
        self.assertEqual(len(files), 3)
        for f in files:
            dl = await self.client.get(f"/api/admin/exports/{f['id']}/download", headers=self.admin)
            self.assertEqual(dl.status_code, 200)
            self.assertGreater(len(dl.content), 200)
            if f["kind"] == "xlsx":
                import io
                from openpyxl import load_workbook
                wb = load_workbook(io.BytesIO(dl.content))
                self.assertIn("Maydonlar (45 savol-55 maydon)", wb.sheetnames)
                head = [c.value for c in wb["Natijalar"][1]]
                col = head.index("Daraja")
                self.assertEqual([row[col] for row in wb["Natijalar"].iter_rows(min_row=2, values_only=True)],
                                 [i["level"] for i in results["items"]])
                wf = wb["Maydonlar (45 savol-55 maydon)"]
                self.assertEqual(wf.max_column, 2 + 55)
                self.assertEqual([c.value for c in wf[1]][2:4], ["1", "2"])
                self.assertIn("36(a)", [c.value for c in wf[1]])
                self.assertIn("Rasch (savol qiyinligi)", wb.sheetnames)
                wr = wb["Rasch (savol qiyinligi)"]
                labels = [row[0].value for row in wr.iter_rows(min_row=2)]
                self.assertEqual(len(labels), 55)
                self.assertIn("36(a)", labels); self.assertIn("45(b)", labels)
        rid = top["result_id"]
        cr = await self.client.post(f"/api/admin/results/{rid}/correct", json={"overrides": {"1": "BLANK", "36a": "BLANK"}, "reason": "sinov tuzatish"}, headers=self.admin)
        self.assertEqual(cr.status_code, 200, cr.text)
        self.assertEqual(cr.json()["after"]["correct"], cr.json()["before"]["correct"] - 2)
        # tuzatishdan keyin daraja eskirib qolmaydi: qayta hisoblanadi
        after = (await self.client.get(f"/api/admin/tests/{t['id']}/results", headers=self.admin)).json()["items"]
        for it in after:
            self.assertIsNotNone(it["rasch_score"])
            self.assertEqual(it["level"], level_for(it["score"]))
        bad_over = await self.client.post(f"/api/admin/results/{rid}/correct", json={"overrides": {"36a": "A"}, "reason": "noto'g'ri qiymat"}, headers=self.admin)
        self.assertEqual(bad_over.status_code, 422)
        # oddiy foydalanuvchi (admin emas) hech narsani ko'ra olmaydi
        nh = self.forged_non_admin_headers()
        for path in (f"/api/scans/{up2.json()['id']}", "/api/admin/dashboard", "/api/me", "/api/admin/students"):
            self.assertEqual((await self.client.get(path, headers=nh)).status_code, 403, path)
        self.assertEqual((await self.upload(nh, self.sheet_jpg(sheet_a, code))).status_code, 403)

    # ------------------------------------------------------------------ 4 xonali ID
    async def test_non_admin_cannot_login_or_create_anything(self):
        from sqlalchemy import text
        for tg in (555001, 555002):
            r = await self.client.post("/api/auth/telegram", json={"init_data": init_data(tg)})
            self.assertEqual((r.status_code, r.json()["detail"]), (403, "admin_only"))
        async with self.sm() as s:
            users = (await s.execute(text("SELECT count(*) FROM users WHERE telegram_id IN (555001, 555002)"))).scalar_one()
            studs = (await s.execute(text("SELECT count(*) FROM students"))).scalar_one()
            admin_students = (await s.execute(text("SELECT count(*) FROM students st JOIN users u ON u.id = st.user_id WHERE u.telegram_id = :a"), {"a": ADMIN_TG})).scalar_one()
        self.assertEqual((users, studs, admin_students), (0, 0, 0))   # na foydalanuvchi, na o'quvchi, admin ham o'quvchi emas
        me = (await self.client.get("/api/me", headers=self.admin)).json()
        self.assertTrue(me["is_admin"] and me["student_code"] is None)

    async def test_admin_creates_students_with_unique_persistent_four_digit_ids(self):
        names = [nm(i) for i in range(40)]
        r = await self.client.post("/api/admin/students/bulk", json={"names": names + ["x", "  "]}, headers=self.admin)
        self.assertEqual(r.status_code, 201, r.text)
        created = r.json()["created"]
        self.assertEqual((len(created), r.json()["skipped"]), (40, 2))
        codes = [c["student_code"] for c in created]
        self.assertEqual(len(set(codes)), 40)
        self.assertTrue(all(len(c) == 4 and 1000 <= int(c) <= 9999 for c in codes))
        lst = (await self.client.get("/api/admin/students?limit=100", headers=self.admin)).json()
        shown = {i["full_name"]: i["student_code"] for i in lst["items"]}
        self.assertEqual(shown[nm(7)], codes[7])             # keyingi so'rovlarda o'zgarmaydi
        self.assertEqual(lst["total"], 40)
        # ID ni o'zgartirib bo'lmaydi; noto'g'ri formatlar rad etiladi
        sid = next(i["id"] for i in lst["items"] if i["full_name"] == nm(3))
        for body, want in (({"student_code": "123456"}, 422), ({"student_code": "0999"}, 422), ({"student_code": "5000"}, 409), ({}, 409)):
            rr = await self.client.post(f"/api/admin/students/{sid}/code", json=body, headers=self.admin)
            self.assertEqual(rr.status_code, want, (body, rr.text))
        # bitta qo'shish: avtomatik ID; qo'lda berilgan takroriy kod rad etiladi
        r1 = await self.client.post("/api/admin/students", json={"full_name": "Qo'lda Qo'shilgan"}, headers=self.admin)
        self.assertEqual(r1.status_code, 201, r1.text)
        self.assertRegex(r1.json()["student_code"], r"^[1-9][0-9]{3}$")
        r2 = await self.client.post("/api/admin/students", json={"full_name": "Takror ID", "student_code": r1.json()["student_code"]}, headers=self.admin)
        self.assertEqual(r2.status_code, 409)
        # ID ro'yxati (CSV): ism + ID
        csvr = await self.client.get("/api/admin/students/export.csv", headers=self.admin)
        self.assertEqual(csvr.status_code, 200)
        txt = csvr.content.decode("utf-8-sig")
        self.assertIn("ID,Ism-familiya", txt)
        self.assertIn(f"{codes[7]},{nm(7)}", txt)

    async def test_concurrent_creations_never_share_an_id(self):
        import asyncio
        async def add(i):
            async with self.sm() as s:
                st = await self.create_bulk(s, names=[nm(100 + i)], admin_telegram_id=ADMIN_TG)
                await s.commit()
                return st[0].student_code
        codes = await asyncio.gather(*[add(i) for i in range(30)])
        self.assertEqual(len(set(codes)), 30)

    async def test_id_space_exhaustion_and_last_free_id(self):
        from sqlalchemy import text
        async with self.sm() as s:   # bitta bo'sh ID qoldiramiz
            taken = {r[0] for r in (await s.execute(text("SELECT student_code FROM students WHERE student_code IS NOT NULL"))).all()}
            target = "9999" if "9999" not in taken else "1000"
            await s.execute(text("INSERT INTO students (full_name, student_code) SELECT 'Band ' || g, g::text FROM generate_series(1000, 9999) g "
                                 "WHERE g::text <> :t AND g::text NOT IN (SELECT student_code FROM students WHERE student_code IS NOT NULL)"), {"t": target})
            await s.commit()
        _, code = await self.new_student(0, "Oxirgi Bo'sh ID")
        self.assertEqual(code, target)
        async with self.sm() as s:
            before = (await s.execute(text("SELECT count(*) FROM students"))).scalar_one()
        r = await self.client.post("/api/admin/students/bulk", json={"names": ["ID Qolmadi Talaba"]}, headers=self.admin)
        self.assertEqual((r.status_code, r.json()["detail"]), (409, "id_space_exhausted"))
        async with self.sm() as s:   # muvaffaqiyatsiz urinish yarim yozuv qoldirmaydi
            after = (await s.execute(text("SELECT count(*) FROM students"))).scalar_one()
        self.assertEqual(before, after)

    async def test_wrong_or_unreadable_ids_never_credit_a_result(self):
        key = self.synth.key_for(self.synth.cycle_answers())
        await self.mk_test(key)
        h, code = await self.new_student(8001, "Haqiqiy O'quvchi")
        full_sheet = {q: (key[q] if key[q] != "N" else None) for q in layout.ALL_FIELDS}
        cases = {"unknown": "1000" if code != "1000" else "1001",       # bazada yo'q ID
                 "unreadable": "12?4"}
        for name, sid in cases.items():
            img = self.synth.camera(self.synth.make_sheet(full_sheet, student_id=sid.replace("?", "1"), student_cols_skip=(2,) if "?" in sid else ()), seed=4)
            up = await self.upload(self.admin, self.cv2.imencode(".jpg", img)[1].tobytes())
            sc = (await self.client.get(f"/api/admin/scans/{up.json()['id']}", headers=self.admin)).json()
            self.assertEqual(sc["status"], "NEEDS_REVIEW", (name, sc))
        # to'g'ri ID — avtomatik qabul
        up = await self.upload(h, self.cv2.imencode(".jpg", self.synth.camera(self.synth.make_sheet(full_sheet, student_id=code), seed=5))[1].tobytes())
        sc = (await self.client.get(f"/api/scans/{up.json()['id']}", headers=h)).json()
        self.assertEqual(sc["status"], "AUTO_OK", sc)

    # ------------------------------------------------------------------ admin qo'shish / o'chirish
    async def test_owner_adds_and_removes_admins(self):
        from unittest import mock
        from backend.api.routes import admins as admins_api
        from bot.handlers import admin as bot_admin
        new_id = 555001
        login = lambda: self.client.post("/api/auth/telegram", json={"init_data": init_data(new_id)})  # noqa: E731
        event = type("E", (), {"from_user": type("U", (), {"id": new_id})()})()
        self.assertEqual((await login()).status_code, 403)
        with mock.patch.object(admins_api, "_notify", mock.AsyncMock(return_value=True)):
            r = await self.client.post("/api/admin/admins", json={"telegram_id": str(new_id), "full_name": "Yordamchi"}, headers=self.admin)
            self.assertEqual(r.status_code, 201, r.text)
            for bad, code in ((str(new_id), 409), (str(ADMIN_TG), 409), ("abc", 422), ("0", 422)):
                r = await self.client.post("/api/admin/admins", json={"telegram_id": bad}, headers=self.admin)
                self.assertEqual(r.status_code, code, bad)
        helper = await self.login(new_id)
        self.assertEqual((await self.client.get("/api/admin/dashboard", headers=helper)).status_code, 200)
        self.assertFalse((await self.client.get("/api/me", headers=helper)).json()["is_owner"])
        self.assertTrue((await self.client.get("/api/me", headers=self.admin)).json()["is_owner"])
        async with self.sm() as db:
            self.assertTrue(await bot_admin._is_admin(event, db))
        # qo'shilgan admin boshqalarni boshqara olmaydi
        for call in (self.client.get("/api/admin/admins", headers=helper),
                     self.client.post("/api/admin/admins", json={"telegram_id": "777"}, headers=helper),
                     self.client.delete(f"/api/admin/admins/{ADMIN_TG}", headers=helper)):
            self.assertEqual((await call).status_code, 403)
        self.assertEqual((await self.client.delete(f"/api/admin/admins/{ADMIN_TG}", headers=self.admin)).status_code, 409)
        self.assertEqual((await self.client.delete(f"/api/admin/admins/{new_id}", headers=self.admin)).status_code, 200)
        # o'chirilgach eski token ham, bot ham darhol yopiladi
        self.assertEqual((await self.client.get("/api/admin/dashboard", headers=helper)).status_code, 403)
        self.assertEqual((await login()).status_code, 403)
        async with self.sm() as db:
            self.assertFalse(await bot_admin._is_admin(event, db))

    # ------------------------------------------------------------------ Telegram bot: faqat admin
    async def test_bot_is_admin_only_and_admin_adds_students(self):
        from unittest import mock
        from bot.handlers import admin as bot_admin, start as bot_start

        class Msg:
            def __init__(self, uid, text=""):
                self.from_user = type("U", (), {"id": uid})()
                self.text, self.sent = text, []

            async def answer(self, text, **kw):
                self.sent.append(text)

        class State:
            cleared = 0

            async def clear(self):
                State.cleared += 1

        # oddiy foydalanuvchi: faqat rad javobi, bazaga hech narsa yozilmaydi
        async with self.sm() as db:
            m = Msg(424242, "/start")
            await bot_start.cmd_start(m, State(), db)
            m2 = Msg(424242, "salom")
            await bot_start.deny_everyone_else(m2, db)
            for x in (m, m2):
                self.assertEqual(len(x.sent), 1)
                self.assertIn("faqat administratorlar", x.sent[0])
                self.assertIn("424242", x.sent[0])
        # admin /start: menyu; admin xabariga deny_everyone_else jim
        with mock.patch.object(bot_admin, "get_miniapp_url", mock.AsyncMock(return_value=None)):
            m = Msg(ADMIN_TG, "/start")
            async with self.sm() as db:
                await bot_start.cmd_start(m, State(), db)
            self.assertIn("Admin paneli", m.sent[0])
            quiet = Msg(ADMIN_TG, "salom")
            async with self.sm() as db:
                await bot_start.deny_everyone_else(quiet, db)
            self.assertEqual(quiet.sent, [])
            # admin o'quvchilarni botda qo'shadi: har qatorga bittadan
            add = Msg(ADMIN_TG, "Abdullaxo'ja Bahodirov\nMalika Karimova\nx")
            async with self.sm() as s:
                await bot_admin.msg_add_students(add, State(), s)
        out = add.sent[0]
        self.assertIn("2 ta o'quvchi qo'shildi", out)
        self.assertIn("o'tkazib yuborildi", out)
        import re
        codes = re.findall(r"<code>(\d{4})</code>", out)
        self.assertEqual(len(codes), 2)
        self.assertEqual(len(set(codes)), 2)
        r = await self.client.get("/api/admin/students", headers=self.admin)
        self.assertEqual({i["student_code"] for i in r.json()["items"]}, set(codes))


if __name__ == "__main__":
    unittest.main()
