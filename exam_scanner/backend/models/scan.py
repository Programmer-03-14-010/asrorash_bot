from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    BigInteger, CheckConstraint, Computed, DateTime, Float, ForeignKey, Index, SmallInteger,
    String, Text, UniqueConstraint, Uuid, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base, JsonType, TimestampMixin
from backend.models.enums import AnswerStatus, ScanStatus, sql_in


class StudentScan(TimestampMixin, Base):
    """Har bir skan urinishi (attempt). Qayta skanlar tarixi shu yerda saqlanadi."""

    __tablename__ = "student_scans"
    __table_args__ = (
        UniqueConstraint("test_id", "idempotency_key", name="uq_scans_test_idem"),
        UniqueConstraint("test_id", "student_id", "attempt_no", name="uq_scans_attempt"),
        CheckConstraint(f"status IN ({sql_in(ScanStatus)})", name="status_valid"),
        CheckConstraint("source IN ('student','admin')", name="source_valid"),
        Index("ix_scans_test_status", "test_id", "status"),
        Index("ix_scans_student_test", "student_id", "test_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    test_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tests.id", ondelete="RESTRICT"), nullable=False)
    # Tituldagi ID o'qilmaguncha NULL bo'lishi mumkin
    student_id: Mapped[Optional[int]] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"))
    scanned_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    source: Mapped[str] = mapped_column(String(8), nullable=False)
    attempt_no: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=ScanStatus.QUEUED.value)
    image_path: Mapped[str] = mapped_column(String(512), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    template_version: Mapped[Optional[str]] = mapped_column(String(16))
    quality_metrics: Mapped[Optional[dict[str, Any]]] = mapped_column(JsonType)
    id_read: Mapped[Optional[str]] = mapped_column(String(16))  # 4 xonali ID (eski yozuvlarda 6 xonali), noaniq raqam "?" bilan
    id_confidence: Mapped[Optional[float]] = mapped_column(Float)
    ocr_name: Mapped[Optional[str]] = mapped_column(String(200))
    ocr_match_score: Mapped[Optional[float]] = mapped_column(Float)
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class ScanAnswer(Base):
    __tablename__ = "scan_answers"
    __table_args__ = (
        CheckConstraint(f"status IN ({sql_in(AnswerStatus)})", name="status_valid"),
        CheckConstraint("value IS NULL OR value IN ('A','B','C','D','E','F','T')", name="value_valid"),
        CheckConstraint("q_no BETWEEN 1 AND 55", name="q_no_range"),
    )

    scan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("student_scans.id", ondelete="CASCADE"), primary_key=True
    )
    q_no: Mapped[int] = mapped_column(SmallInteger, primary_key=True)  # maydon raqami 1..55 (36..55 = 36(a),36(b),...)
    question_no: Mapped[int] = mapped_column(SmallInteger, Computed(
        "CASE WHEN q_no <= 35 THEN q_no ELSE 36 + (q_no - 36) / 2 END", persisted=True))
    part: Mapped[str] = mapped_column(String(1), Computed(
        "CASE WHEN q_no <= 35 THEN '' WHEN (q_no - 36) % 2 = 0 THEN 'a' ELSE 'b' END", persisted=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[Optional[str]] = mapped_column(String(1))
    confidence: Mapped[Optional[float]] = mapped_column(Float)
    fill_ratios: Mapped[Optional[dict[str, Any]]] = mapped_column(JsonType)  # {"A":0.02,...}
    # Admin review: asl status saqlanadi, yakuniy qaror yuqoridagi status/value ga yoziladi
    original_status: Mapped[Optional[str]] = mapped_column(String(16))
    reviewed_by: Mapped[Optional[int]] = mapped_column(BigInteger)  # admin telegram_id


class ScanReviewQueue(Base):
    __tablename__ = "scan_review_queue"
    __table_args__ = (Index("ix_review_resolved_at", "resolved_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    scan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("student_scans.id", ondelete="CASCADE"), nullable=False)
    reason: Mapped[str] = mapped_column(String(64), nullable=False)
    details: Mapped[Optional[dict[str, Any]]] = mapped_column(JsonType)
    assigned_to: Mapped[Optional[int]] = mapped_column(BigInteger)
    resolved_by: Mapped[Optional[int]] = mapped_column(BigInteger)
    resolution: Mapped[Optional[str]] = mapped_column(String(32))
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
