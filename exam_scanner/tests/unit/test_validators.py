import unittest

from backend.core.validators import (
    generate_student_code, is_valid_student_code, normalize_full_name, normalize_phone,
)


class PhoneTests(unittest.TestCase):
    def test_valid_uzbek_variants(self):
        for raw in ["+998901234567", "998901234567", "901234567", "+998 90 123 45 67",
                    "90-123-45-67", "(90) 123 45 67", " +998(90)123-45-67 "]:
            self.assertEqual(normalize_phone(raw), "+998901234567", raw)

    def test_valid_foreign_with_plus(self):
        self.assertEqual(normalize_phone("+79161234567"), "+79161234567")

    def test_invalid(self):
        for raw in ["", "   ", "abc", "90123456", "9012345678", "+99890123456",
                    "+998001234567", "+998101234567", "+7", "79161234567",
                    "+0123456789", "+998901234567890", "९०१२३४५६७"]:
            with self.assertRaises(ValueError, msg=raw):
                normalize_phone(raw)


class NameTests(unittest.TestCase):
    def test_placeholder_name(self):
        self.assertEqual(normalize_full_name("Abdullaxo'ja Bahodirov"), "Abdullaxo'ja Bahodirov")

    def test_apostrophe_variants_and_case(self):
        self.assertEqual(normalize_full_name("  abdullaxoʻja   bahodirov "), "Abdullaxo'ja Bahodirov")
        self.assertEqual(normalize_full_name("G’ayrat O‘ktamov"), "G'ayrat O'ktamov")

    def test_cyrillic_and_hyphen(self):
        self.assertEqual(normalize_full_name("Иван Петров-Водкин"), "Иван Петров-Водкин")

    def test_invalid(self):
        for raw in ["", "Ali", "A B", "Ali123 Valiyev", "Ali Val<script>", "'Ali Valiyev",
                    "Ali Valiyev'", "Ali  _  Valiyev", "a b c d e f g", "x" * 120 + " y"]:
            with self.assertRaises(ValueError, msg=raw):
                normalize_full_name(raw)


class StudentCodeTests(unittest.TestCase):
    def test_validation(self):
        for ok in ("1000", "9999", "1234", "5000"):
            self.assertTrue(is_valid_student_code(ok), ok)
        for bad in ["0999", "0000", "999", "10000", "123456", "12a4", "", " 123", "1234 ", "١٢٣٤", None, 1234]:
            self.assertFalse(is_valid_student_code(bad), bad)

    def test_generated_codes_are_valid_four_digit_in_range(self):
        codes = {generate_student_code() for _ in range(20000)}
        self.assertTrue(all(is_valid_student_code(c) and 1000 <= int(c) <= 9999 and len(c) == 4 for c in codes))
        self.assertGreater(len(codes), 7000)
        self.assertIn("1000", {generate_student_code() for _ in range(200000)} | codes)   # chegara qiymatlar ham chiqadi


if __name__ == "__main__":
    unittest.main()
