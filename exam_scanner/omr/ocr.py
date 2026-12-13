"""Ism-familiya OCR (faqat yordamchi tekshiruv). Asosiy identifikator = tituldagi ID.

Dvigatellar tartibi: easyocr -> paddleocr -> tesseract (CLI) -> yo'q. Hech biri bo'lmasa None qaytadi
(skan bloklanmaydi, faqat 'ocr_unavailable' belgisi qo'yiladi).
"""
from __future__ import annotations

import difflib
import functools
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

from omr.template import Template

_APOS = str.maketrans({"ʻ": "", "ʼ": "", "’": "", "‘": "", "`": "", "´": "", "'": ""})
_CYR = str.maketrans({"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j", "з": "z",
                      "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
                      "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x", "ц": "ts", "ч": "ch", "ш": "sh",
                      "щ": "sh", "ы": "i", "э": "e", "ю": "yu", "я": "ya", "қ": "q", "ғ": "g", "ў": "o", "ҳ": "h"})


def _norm(text: str) -> list[str]:
    t = text.lower().translate(_APOS).translate(_CYR)
    t = re.sub(r"[^a-z\s]", " ", t)
    return sorted(t.split())


def name_match_score(a: str, b: str) -> float:
    """Tartibga bog'liq bo'lmagan (token-sort) o'xshashlik 0..1. Apostrof va kirill/lotin farqlari hisobga olinadi."""
    ta, tb = " ".join(_norm(a)), " ".join(_norm(b))
    if not ta or not tb:
        return 0.0
    return difflib.SequenceMatcher(None, ta, tb).ratio()


def crop_name(warped_gray: np.ndarray, template: Template) -> np.ndarray:
    if template.name_box is None:   # yangi titulda ism qutisi yo'q
        return None
    x, y, w, h = template.name_box
    pad = 3
    return warped_gray[y + pad: y + h - pad, x + pad: x + w - pad]


def name_box_is_blank(norm_crop: np.ndarray) -> bool:
    """Normallashtirilgan (qog'oz~1.0) katakda siyoh ulushi: bo'sh ~0.000, yozilgan >= ~0.02."""
    return float((norm_crop < 0.6).mean()) < 0.006


@functools.lru_cache(maxsize=1)
def _easyocr_reader():
    import easyocr  # noqa: PLC0415
    return easyocr.Reader(["en"], gpu=False, verbose=False)


def _read_easyocr(img: np.ndarray) -> str | None:
    try:
        res = _easyocr_reader().readtext(img, detail=0, paragraph=True)
        return " ".join(res).strip()
    except Exception:  # noqa: BLE001
        return None


def _read_paddle(img: np.ndarray) -> str | None:
    try:
        from paddleocr import PaddleOCR  # noqa: PLC0415
        res = PaddleOCR(lang="en", show_log=False).ocr(img, cls=False)
        return " ".join(line[1][0] for page in res or [] for line in page or []).strip()
    except Exception:  # noqa: BLE001
        return None


def _read_tesseract(img: np.ndarray) -> str | None:
    if not shutil.which("tesseract"):
        return None
    try:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "n.png"
            cv2.imwrite(str(p), img)
            out = subprocess.run(["tesseract", str(p), "stdout", "--psm", "7", "-l", "eng"],
                                 capture_output=True, text=True, timeout=15, check=False)
        return out.stdout.strip() if out.returncode == 0 else None
    except Exception:  # noqa: BLE001
        return None


def read_name(warped_gray: np.ndarray, template: Template) -> tuple[str | None, str]:
    """(matn yoki None, holat): holat in {'ok','blank','unreadable','unavailable'}."""
    from omr.bubble_detection import normalize  # noqa: PLC0415

    x, y, w, h = template.name_box
    pad = 3
    norm = normalize(warped_gray)[y + pad: y + h - pad, x + pad: x + w - pad]
    if norm.size == 0 or name_box_is_blank(norm):
        return None, "blank"
    clean = np.clip(norm * 255.0, 0, 255).astype(np.uint8)  # yorug'lik tekislangan, OCR uchun toza
    big = cv2.resize(clean, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
    for reader in (_read_easyocr, _read_paddle, _read_tesseract):
        text = reader(big)
        if text is not None:
            text = re.sub(r"^[^A-Za-z\u0400-\u04FF]+|[^A-Za-z\u0400-\u04FF'\u02bb\u2019.]+$", "", text).strip()
            if len(re.findall(r"[A-Za-z\u0400-\u04FF]", text)) < 3:
                return None, "unreadable"   # shovqin: ishonchsiz matn bilan ismni solishtirmaymiz
            return text, "ok"
    return None, "unavailable"
