"""Yuklangan rasmni tekshirish va xavfsiz saqlash (magic bytes, hajm, piksel limiti, EXIF yo'nalishi, qayta kodlash)."""
from __future__ import annotations

import io
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageOps

MAX_PIXELS = 60_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class ImageRejected(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class StoredImage:
    path: Path
    width: int
    height: int


def _sniff(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def store_scan_image(data: bytes, storage_dir: Path | str, *, max_bytes: int, max_side: int) -> StoredImage:
    if not data:
        raise ImageRejected("empty_file")
    if len(data) > max_bytes:
        raise ImageRejected("file_too_large")
    if _sniff(data) is None:
        raise ImageRejected("unsupported_format")  # content-type ga ishonilmaydi, faqat haqiqiy bayt imzosi
    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img)  # telefon EXIF burilishini qo'llaydi
            img = img.convert("RGB")
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ImageRejected("image_too_large") from None
    except Exception:  # noqa: BLE001
        raise ImageRejected("corrupt_image") from None
    w, h = img.size
    if w * h > MAX_PIXELS:
        raise ImageRejected("image_too_large")
    if max(w, h) > max_side:
        k = max_side / max(w, h)
        img = img.resize((max(1, int(w * k)), max(1, int(h * k))), Image.LANCZOS)
        w, h = img.size
    now = datetime.now(timezone.utc)
    folder = Path(storage_dir) / "scans" / f"{now:%Y%m}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}.jpg"  # foydalanuvchi fayl nomi HECH QACHON ishlatilmaydi
    img.save(path, "JPEG", quality=88, optimize=True)  # EXIF/metadata saqlanmaydi
    return StoredImage(path, w, h)
