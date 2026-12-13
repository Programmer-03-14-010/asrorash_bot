from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    CheckConstraint, Computed, DateTime, ForeignKey, Index, SmallInteger, String, Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base, TimestampMixin
from backend.models.enums import ExamStatus, sql_in


class Exam(TimestampMixin, Base):
    """Test. public_code (0000-9999) HECH QACHON qayta ishlatilmaydi:
    arxivlangan/yakunlangan testlar ham qatorda qoladi, shuning uchun UNIQUE butun jadval bo'yicha."""

    __tablename__ = "tests"
    __table_args__ = (
        CheckConstraint("public_code ~ '^[0-9]{4}$'", name="public_code_format"),
        CheckConstraint(f"status IN ({sql_in(ExamStatus)})", name="status_valid"),
        # Yagona format: 45 ta raqamlangan savol (= 55 javob maydoni). Faqat migratsiyadan oldingi TARIXIY (yakunlangan/arxivlangan)
        # testlar eski question_count bilan qolishi mumkin; yangi test faqat 45 bo'ladi (services.exams.create_exam ham tekshiradi).
        CheckConstraint("question_count = 45 OR status IN ('finished', 'archived')", name="question_count_45"),
        Index("ix_tests_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    public_code: Mapped[str] = mapped_column(String(4), unique=True, nullable=False)
    name: Mapped[Optional[str]] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=ExamStatus.DRAFT.value)
    question_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=45)  # raqamlangan savollar (maydonlar: 55)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    activated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class ExamAnswerKey(Base):
    """Javoblar kaliti: 55 ta maydon. q_no = maydon raqami (1..55):
    1..35 test savollari (A–D; 33–35 da A–F), 36..55 = 36(a),36(b),...,45(a),45(b) ('T' = bo'yalishi kerak, 'N' = bo'sh qolishi kerak).
    question_no/part — bazada o'qish qulay bo'lishi uchun avtomatik hisoblanadigan ustunlar."""

    __tablename__ = "test_answer_keys"
    __table_args__ = (
        CheckConstraint("correct IN ('A','B','C','D','E','F','T','N')", name="correct_valid"),
        CheckConstraint(
            "(q_no <= 32 AND correct IN ('A','B','C','D')) OR (q_no BETWEEN 33 AND 35 AND correct IN ('A','B','C','D','E','F'))"
            " OR (q_no BETWEEN 36 AND 55 AND correct IN ('T','N'))", name="correct_matches_field"),
        CheckConstraint("q_no BETWEEN 1 AND 55", name="q_no_range"),
    )

    test_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tests.id", ondelete="RESTRICT"), primary_key=True
    )
    q_no: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    correct: Mapped[str] = mapped_column(String(1), nullable=False)
    reference: Mapped[Optional[str]] = mapped_column(String(120))  # ixtiyoriy: namunaviy javob matni (asosan 36–45 uchun)
    question_no: Mapped[int] = mapped_column(SmallInteger, Computed(
        "CASE WHEN q_no <= 35 THEN q_no ELSE 36 + (q_no - 36) / 2 END", persisted=True))
    part: Mapped[str] = mapped_column(String(1), Computed(
        "CASE WHEN q_no <= 35 THEN '' WHEN (q_no - 36) % 2 = 0 THEN 'a' ELSE 'b' END", persisted=True))
