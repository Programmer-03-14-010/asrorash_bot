"""Natijalarni Excel (.xlsx), CSV va PDF ga eksport qilish. Framework'siz."""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from rasch.levels import FEW_PERSONS, LEVELS, NO_LEVEL, level_for

ROOT = Path(__file__).resolve().parents[2]
FONT_REG = ROOT / "assets" / "fonts" / "DejaVuSans.ttf"
FONT_BOLD = ROOT / "assets" / "fonts" / "DejaVuSans-Bold.ttf"
LOGO = ROOT / "assets" / "logo_asrorxoja.png"

HEADERS = ["O'rin", "O'quvchi ID (4 xonali)", "Ism-familiya", "To'g'ri javoblar (jami /55)", "Noto'g'ri javoblar",
           "Bo'sh javoblar (noto'g'ri hisoblanadi)", "Noaniq javoblar", "Foiz", "Test ID", "Skan sanasi", "Ko'p belgilangan",
           "1–35 to'g'ri", "36–45 to'g'ri qismlar (a/b)", "Rasch theta (logit)", "Ball (0–75)", "Daraja"]


@dataclass(frozen=True)
class ResultRow:
    rank: int | None
    student_code: str
    full_name: str
    correct: int
    wrong: int
    blank: int
    uncertain: int
    multiple: int
    percent: float
    test_code: str
    scanned_at: datetime | None
    mcq_correct: int = 0
    open_correct: int = 0
    rasch_theta: float | None = None
    rasch_score: float | None = None
    score: float | None = None      # ko'rsatiladigan ball (0–75): Rasch yoki taxminiy
    approx: bool = False            # True = taxminiy (qatnashchilar kam)
    fields: tuple[str, ...] = ()   # 55 maydon: '1' to'g'ri, '0' ball yo'q (xato/bo'sh), '?' noaniq

    @property
    def level(self) -> str:
        return level_for(self.score)


def _cells(r: ResultRow) -> list:
    return [r.rank, r.student_code, r.full_name, r.correct, r.wrong, r.blank, r.uncertain, r.percent,
            r.test_code, r.scanned_at.strftime("%Y-%m-%d %H:%M") if r.scanned_at else "", r.multiple,
            r.mcq_correct, r.open_correct, None if r.rasch_theta is None else round(r.rasch_theta, 3),
            None if r.score is None else round(r.score, 1), r.level + ("*" if r.approx and r.level != "—" else "")]


def safe_filename(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("._") or "file"


def _formula_safe(v):
    """CSV/Excel formula injection (=,+,-,@) dan himoya: matnni apostrof bilan boshlamaymiz, bo'sh joy qo'shamiz."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
        return "'" + v
    return v


def to_csv(rows: list[ResultRow]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(HEADERS)
    for r in rows:
        w.writerow([_formula_safe(c) for c in _cells(r)])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")  # Excel uchun BOM


def to_xlsx(rows: list[ResultRow], summary: dict, test_title: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Natijalar"
    ws.append(HEADERS)
    head_fill = PatternFill("solid", fgColor="1593D9")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = head_fill
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for r in rows:
        ws.append([_formula_safe(c) for c in _cells(r)])
    widths = [8, 14, 34, 14, 12, 16, 12, 9, 10, 18, 12, 11, 16, 14, 11, 13]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(HEADERS))}{max(len(rows) + 1, 2)}"

    if any(r.fields for r in rows):
        from omr.layout import ALL_FIELDS, field_label  # noqa: PLC0415
        wf = wb.create_sheet("Maydonlar (45 savol-55 maydon)")
        wf.append(["O'quvchi ID", "Ism-familiya"] + [field_label(f) for f in ALL_FIELDS])
        for c in wf[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = head_fill
            c.alignment = Alignment(horizontal="center")
        for r in rows:
            wf.append([r.student_code, _formula_safe(r.full_name)] + [int(v) if v in ("0", "1") else (v or None) for v in r.fields])
        wf.freeze_panes = "C2"
        wf.column_dimensions["B"].width = 30

    st = wb.create_sheet("Statistika")
    st.append([test_title])
    st["A1"].font = Font(bold=True, size=14)
    for label, key in [("Qatnashchilar", "participants"), ("Eng yuqori natija", "max"),
                       ("O'rtacha natija", "avg"), ("Eng past natija", "min"), ("O'rtacha foiz", "avg_percent")]:
        st.append([label, summary.get(key)])
    st.column_dimensions["A"].width = 24
    if rows:   # bo'limlar bo'yicha o'rtacha: 1–35 va 36–45 (a/b)
        n = len(rows)
        st.append(["O'rtacha 1–35 to'g'ri (/35)", round(sum(r.mcq_correct for r in rows) / n, 2)])
        st.append(["O'rtacha 36–45 to'g'ri qismlar (/20)", round(sum(r.open_correct for r in rows) / n, 2)])
    if rows:   # darajalar bo'yicha taqsimot
        st.append([])
        st.append(["Daraja", "O'quvchilar soni"])
        st.cell(st.max_row, 1).font = st.cell(st.max_row, 2).font = Font(bold=True)
        for name in [n for _, n in LEVELS] + [NO_LEVEL]:
            st.append([name, sum(r.level == name for r in rows)])
        if len(rows) < FEW_PERSONS:
            st.append([f"* Qatnashchilar {FEW_PERSONS} tadan kam: ball to'g'ri javoblar ulushidan (0–75) hisoblangan, daraja taxminiy."])
    if summary.get("rasch_reliability") is not None:
        st.append(["Rasch ishonchliligi (person reliability)", summary["rasch_reliability"]])

    ri = summary.get("rasch_items")
    if ri:   # Rasch: har bir maydonning qiyinligi (36–45 ning (a) va (b) qismlari alohida satrlarda)
        wr = wb.create_sheet("Rasch (savol qiyinligi)")
        wr.append(["Maydon", "Qiyinlik b (logit)", "Xato (SE)", "To'g'ri ulushi", "Javoblar soni", "Infit", "Outfit", "Izoh"])
        for c in wr[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = head_fill
            c.alignment = Alignment(horizontal="center")
        r4 = lambda v: None if v is None else round(v, 3)  # noqa: E731
        for it in ri:
            wr.append([it["label"], r4(it["difficulty"]), r4(it["se"]), r4(it["p_value"]), it["n_valid"], r4(it["infit"]),
                       r4(it["outfit"]), "ekstremal: baholanmadi" if it.get("note") == "extreme" else None])
        wr.freeze_panes = "B2"
        for col, w in zip("ABCDEFGH", (10, 18, 11, 14, 14, 9, 9, 24)):
            wr.column_dimensions[col].width = w
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def to_pdf(rows: list[ResultRow], summary: dict, test_title: str, generated_at: datetime) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    if "DV" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("DV", str(FONT_REG)))
        pdfmetrics.registerFont(TTFont("DVB", str(FONT_BOLD)))
    blue = colors.HexColor("#1593D9")
    navy = colors.HexColor("#0B1220")

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("DV", 7.5)
        canvas.setFillColor(colors.grey)
        canvas.drawString(15 * mm, 8 * mm, f"Asrorxo'ja Education • EXAM SCANNER • {generated_at:%Y-%m-%d %H:%M}")
        canvas.drawRightString(landscape(A4)[0] - 15 * mm, 8 * mm, f"{doc.page}-bet")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=12 * mm, bottomMargin=14 * mm, title=test_title)
    title_style = ParagraphStyle("t", fontName="DVB", fontSize=16, textColor=navy, leading=20)
    small = ParagraphStyle("s", fontName="DV", fontSize=9, textColor=colors.HexColor("#444444"), leading=12)
    story = []
    head_cells = []
    if LOGO.exists():
        head_cells.append(Image(str(LOGO), width=52 * mm, height=17 * mm, kind="proportional"))
    else:
        head_cells.append("")
    head_cells.append([Paragraph(test_title, title_style),
                       Paragraph(f"Natijalar reytingi • {generated_at:%Y-%m-%d}", small)])
    ht = Table([head_cells], colWidths=[60 * mm, 200 * mm])
    ht.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story += [ht, Spacer(1, 4 * mm)]

    def fmt(v):
        return "—" if v is None else str(v)
    stat_tbl = Table([["Qatnashchilar", "Eng yuqori", "O'rtacha", "Eng past", "O'rtacha foiz"],
                      [fmt(summary.get("participants")), fmt(summary.get("max")), fmt(summary.get("avg")),
                       fmt(summary.get("min")), fmt(summary.get("avg_percent"))]], colWidths=[48 * mm] * 5)
    stat_tbl.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, 0), "DV"), ("FONTNAME", (0, 1), (-1, 1), "DVB"),
        ("FONTSIZE", (0, 0), (-1, 0), 8), ("FONTSIZE", (0, 1), (-1, 1), 13),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.grey), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("BOX", (0, 0), (-1, -1), 0.6, blue), ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.lightgrey),
    ]))
    story += [stat_tbl, Spacer(1, 5 * mm)]

    cols = ["O'rin", "ID", "Ism-familiya", "To'g'ri", "1–35", "36–45", "Noto'g'ri", "Bo'sh", "Noaniq", "Ko'p", "Foiz", "Ball", "Daraja"]
    data = [cols]
    name_style = ParagraphStyle("n", fontName="DV", fontSize=8.5, leading=10)
    for r in rows:
        data.append([r.rank, r.student_code, Paragraph(escape(r.full_name), name_style), r.correct, r.mcq_correct, r.open_correct, r.wrong, r.blank,
                     r.uncertain, r.multiple, f"{r.percent:.2f}%", "" if r.score is None else f"{r.score:.1f}", r.level + ("*" if r.approx and r.level != "—" else "")])
    tbl = Table(data, repeatRows=1,
                colWidths=[14 * mm, 20 * mm, 49 * mm, 18 * mm, 16 * mm, 16 * mm, 21 * mm, 16 * mm, 19 * mm, 14 * mm, 21 * mm, 18 * mm, 25 * mm])
    style = [
        ("FONTNAME", (0, 0), (-1, 0), "DVB"), ("FONTNAME", (0, 1), (-1, -1), "DV"), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("BACKGROUND", (0, 0), (-1, 0), blue), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (0, 0), (1, -1), "CENTER"), ("ALIGN", (3, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("GRID", (0, 0), (-1, -1), 0.25, colors.lightgrey),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F8FC")]),
    ]
    for i, r in enumerate(rows, start=1):
        if r.rank in (1, 2, 3):
            style.append(("FONTNAME", (0, i), (-1, i), "DVB"))
    tbl.setStyle(TableStyle(style))
    story.append(tbl)
    if 0 < len(rows) < FEW_PERSONS:
        story += [Spacer(1, 3 * mm), Paragraph(f"* Qatnashchilar {FEW_PERSONS} tadan kam: ball to'g'ri javoblar ulushidan (0–75) hisoblangan, daraja taxminiy.", small)]
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
