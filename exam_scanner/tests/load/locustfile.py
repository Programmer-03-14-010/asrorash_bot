"""Locust yuklama testi (10 000 foydalanuvchi uchun). SINOV serverida ishlating!

Tayyorgarlik:
  1) docker compose run --rm api python scripts/seed_load_data.py --users 9000 --test 9999
  2) pip install locust
  3) BOT_TOKEN=<sinov bot tokeni> ADMIN_TG=<admin telegram id> \
     locust -f tests/load/locustfile.py --host https://<tunnel-url> --users 9000 --spawn-rate 50

Ikki turdagi foydalanuvchi:
  Student  (ko'pchilik): har kim o'z hisobi bilan kiradi (haqiqiy HMAC imzolangan initData), test ID ni tekshiradi,
                         natijalarini ko'radi. Cheklovlar (urinish limiti, rate limit) real ishlaydi.
  Scanner  (kam):         admin sifatida titul rasmini yuklaydi va natijani kutadi: navbat va OMR ishchilarini yuklaydi.
Muvaffaqiyat mezonlari: 5xx = 0, p95(upload) < 3 s, skan tugash vaqti p95 < 60 s (ishchilar soniga bog'liq).
"""
import glob, hashlib, hmac, json, os, random, time, uuid
from urllib.parse import urlencode

from locust import HttpUser, between, task

BOT = os.environ["BOT_TOKEN"]
ADMIN_TG = int(os.environ["ADMIN_TG"])
TEST = os.environ.get("TEST_CODE", "9999")
SAMPLES = [open(p, "rb").read() for p in sorted(glob.glob(os.path.join(os.path.dirname(__file__), "samples", "*.jpg")))]


def init_data(tg_id: int, name: str) -> str:
    fields = {"auth_date": str(int(time.time())), "query_id": uuid.uuid4().hex[:12],
              "user": json.dumps({"id": tg_id, "first_name": name})}
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", BOT.encode(), hashlib.sha256).digest()
    return urlencode({**fields, "hash": hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()})


class Base(HttpUser):
    abstract = True
    wait_time = between(1, 4)
    tg_id = 0

    def on_start(self):
        with self.client.post("/api/auth/telegram", json={"init_data": init_data(self.tg_id, "Load")}, catch_response=True, name="auth") as r:
            if r.status_code != 200:
                r.failure(r.text); self.stop(); return
            self.h = {"Authorization": "Bearer " + r.json()["access_token"]}


class Student(Base):
    weight = 20

    def on_start(self):
        self.tg_id = 9_000_000_000 + random.randrange(10_000)
        super().on_start()

    @task(5)
    def lookup(self):
        self.client.post("/api/tests/lookup", json={"code": TEST}, headers=self.h, name="lookup")

    @task(3)
    def mine(self):
        self.client.get("/api/results/mine", headers=self.h, name="results/mine")

    @task(1)
    def me(self):
        self.client.get("/api/me", headers=self.h, name="me")


class Scanner(Base):
    weight = 1
    wait_time = between(2, 6)

    def on_start(self):
        self.tg_id = ADMIN_TG
        super().on_start()

    @task
    def scan(self):
        t0 = time.time()
        with self.client.post("/api/scans", data={"test_code": TEST}, files={"image": ("s.jpg", random.choice(SAMPLES), "image/jpeg")},
                              headers={**self.h, "Idempotency-Key": uuid.uuid4().hex}, catch_response=True, name="scan upload") as r:
            if r.status_code != 202:
                r.failure(f"{r.status_code} {r.text[:120]}"); return
            sid = r.json()["id"]
        for _ in range(120):
            s = self.client.get(f"/api/scans/{sid}", headers=self.h, name="scan poll").json()
            if s["status"] not in ("QUEUED", "PROCESSING"):
                self.environment.events.request.fire(request_type="E2E", name="scan end-to-end", response_time=(time.time() - t0) * 1000,
                                                     response_length=0, exception=None, context={})
                return
            time.sleep(1.5)
        self.environment.events.request.fire(request_type="E2E", name="scan end-to-end", response_time=(time.time() - t0) * 1000,
                                             response_length=0, exception=TimeoutError("scan timeout"), context={})
