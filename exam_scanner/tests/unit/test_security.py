import base64
import hashlib
import hmac
import json
import unittest
from urllib.parse import urlencode

from backend.core.security import (
    InitDataError, TokenError, create_access_token, decode_access_token, verify_init_data,
)

BOT = "123456:TEST-TOKEN"
NOW = 1_800_000_000


def sign(fields: dict, token: str = BOT) -> str:
    """Telegram hujjatidagi usulning mustaqil (test ichidagi) realizatsiyasi."""
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    h = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode({**fields, "hash": h})


def make_init(user_id=42, auth_date=NOW - 10, extra=None):
    fields = {
        "auth_date": str(auth_date),
        "query_id": "AAH",
        "user": json.dumps({"id": user_id, "first_name": "Ali", "last_name": "Valiyev", "username": "ali"}),
    }
    fields.update(extra or {})
    return sign(fields), fields


class InitDataTests(unittest.TestCase):
    def test_valid(self):
        init, _ = make_init()
        user = verify_init_data(init, BOT, 3600, now=NOW)
        self.assertEqual(user.id, 42)
        self.assertEqual(user.display_name, "Ali Valiyev")

    def test_wrong_token_rejected(self):
        init, _ = make_init()
        with self.assertRaises(InitDataError):
            verify_init_data(init, "999:OTHER", 3600, now=NOW)

    def test_tampered_user_id_rejected(self):
        # Frontend yuborgan user ID ga ishonilmaydi: o'zgartirilsa imzo buziladi.
        init, fields = make_init(user_id=42)
        fields["user"] = json.dumps({"id": 1, "first_name": "Admin"})
        tampered = urlencode({**fields, "hash": dict(x.split("=") for x in init.split("&"))["hash"]})
        with self.assertRaises(InitDataError):
            verify_init_data(tampered, BOT, 3600, now=NOW)

    def test_missing_hash(self):
        init, fields = make_init()
        with self.assertRaises(InitDataError):
            verify_init_data(urlencode(fields), BOT, 3600, now=NOW)

    def test_expired(self):
        init, _ = make_init(auth_date=NOW - 7200)
        with self.assertRaises(InitDataError):
            verify_init_data(init, BOT, 3600, now=NOW)

    def test_future_date_rejected(self):
        init, _ = make_init(auth_date=NOW + 4000)
        with self.assertRaises(InitDataError):
            verify_init_data(init, BOT, 3600, now=NOW)

    def test_empty_and_huge(self):
        for bad in ("", "x" * 5000, "hash=abc"):
            with self.assertRaises(InitDataError):
                verify_init_data(bad, BOT, 3600, now=NOW)

    def test_duplicate_keys_rejected(self):
        init, _ = make_init()
        with self.assertRaises(InitDataError):
            verify_init_data(init + "&auth_date=1", BOT, 3600, now=NOW)

    def test_extra_signed_field_is_covered(self):
        # 'signature' kabi qo'shimcha maydonlar ham imzolangan satrga kiradi.
        init, _ = make_init(extra={"signature": "abc"})
        self.assertEqual(verify_init_data(init, BOT, 3600, now=NOW).id, 42)


class JwtTests(unittest.TestCase):
    SECRET = "s" * 40

    def test_roundtrip(self):
        t = create_access_token(self.SECRET, 777, 60, now=NOW)
        self.assertEqual(decode_access_token(self.SECRET, t, now=NOW + 30), 777)

    def test_expired(self):
        t = create_access_token(self.SECRET, 777, 60, now=NOW)
        with self.assertRaises(TokenError):
            decode_access_token(self.SECRET, t, now=NOW + 61)

    def test_wrong_secret(self):
        t = create_access_token(self.SECRET, 777, 60, now=NOW)
        with self.assertRaises(TokenError):
            decode_access_token("x" * 40, t, now=NOW)

    def test_tampered_payload(self):
        t = create_access_token(self.SECRET, 777, 60, now=NOW)
        h, p, s = t.split(".")
        forged = base64.urlsafe_b64encode(json.dumps({"sub": "1", "exp": NOW + 999}).encode()).rstrip(b"=").decode()
        with self.assertRaises(TokenError):
            decode_access_token(self.SECRET, f"{h}.{forged}.{s}", now=NOW)

    def test_alg_none_rejected(self):
        h = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
        p = base64.urlsafe_b64encode(json.dumps({"sub": "1", "exp": NOW + 999}).encode()).rstrip(b"=").decode()
        with self.assertRaises(TokenError):
            decode_access_token(self.SECRET, f"{h}.{p}.", now=NOW)

    def test_garbage(self):
        for bad in ("", "a.b", "a.b.c", "....", "x" * 50):
            with self.assertRaises(TokenError):
                decode_access_token(self.SECRET, bad, now=NOW)


if __name__ == "__main__":
    unittest.main()
