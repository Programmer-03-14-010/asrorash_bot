import io
import tempfile
import unittest

from PIL import Image

from backend.services.images import ImageRejected, store_scan_image


def jpeg_bytes(size=(800, 600), color=(200, 200, 200), exif_orientation=None):
    buf = io.BytesIO()
    im = Image.new("RGB", size, color)
    if exif_orientation:
        ex = Image.Exif(); ex[0x0112] = exif_orientation
        im.save(buf, "JPEG", exif=ex)
    else:
        im.save(buf, "JPEG")
    return buf.getvalue()


class ImageStoreTests(unittest.TestCase):
    def store(self, data, **kw):
        d = tempfile.mkdtemp()
        kw.setdefault("max_bytes", 5_000_000); kw.setdefault("max_side", 1000)
        return store_scan_image(data, d, **kw), d

    def test_valid_jpeg_and_png(self):
        s, d = self.store(jpeg_bytes())
        self.assertTrue(s.path.exists() and s.path.suffix == ".jpg")
        self.assertTrue(str(s.path).startswith(d))
        buf = io.BytesIO(); Image.new("RGB", (300, 300)).save(buf, "PNG")
        self.assertEqual(self.store(buf.getvalue())[0].width, 300)

    def test_downscaled(self):
        s, _ = self.store(jpeg_bytes((3000, 2000)), max_side=1000)
        self.assertEqual(max(s.width, s.height), 1000)

    def test_exif_orientation_applied(self):
        s, _ = self.store(jpeg_bytes((800, 600), exif_orientation=6))
        self.assertEqual((s.width, s.height), (600, 800))
        self.assertNotIn(b"Exif", s.path.read_bytes()[:64])

    def test_rejections(self):
        for data, code in [(b"", "empty_file"), (b"GIF89a....", "unsupported_format"),
                           (b"<script>alert(1)</script>", "unsupported_format"),
                           (b"\xff\xd8\xff" + b"garbage" * 10, "corrupt_image")]:
            with self.assertRaises(ImageRejected) as cm:
                self.store(data)
            self.assertEqual(cm.exception.code, code)
        with self.assertRaises(ImageRejected) as cm:
            self.store(jpeg_bytes(), max_bytes=100)
        self.assertEqual(cm.exception.code, "file_too_large")

    def test_html_disguised_as_jpeg_name_irrelevant(self):
        # fayl nomi/ content-type umuman ishlatilmaydi; faqat baytlar tekshiriladi
        with self.assertRaises(ImageRejected):
            self.store(b"<html>x</html>")


if __name__ == "__main__":
    unittest.main()
