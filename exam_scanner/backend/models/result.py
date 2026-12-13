from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, Numeric, SmallInteger,
    String, UniqueConstraint, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base, TimestampMixin


class TestResult(TimestampMixin, Base):
    """Bir testda bir o'quvchi uchun YAKUNIY natija (UNIQUE)."""

    __test__ = False  # unittest/pytest bu klassni test deb yig'masin
    __tablename__ = "test_results"
    __table_args__ = (
        UniqueConstraint("test_id", "student_id", name="uq_results_test_student"),
        CheckConstraint(
            "correct + wrong + blank + multiple + uncertain = total_questions", name="counts_consistent"
        ),
        CheckConstraint("status IN ('provisional','final')", name="status_valid"),
        Index("ix_results_test_correct", "test_id", "correct"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    test_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tests.id", ondelete="RESTRICT"), nullable=False)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), nullable=False)
    scan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("student_scans.id", ondelete="RESTRICT"), nullable=False)
    total_questions: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    correct: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    wrong: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    blank: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    multiple: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    uncertain: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    percent: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)
    rank: Mapped[Optional[int]] = mapped_column(Integer)  # teng ballga teng o'rin (competition ranking)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="provisional")
    finalized_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    # Rasch natijasi (oxirgi hisob-kitobdan); hisoblanmagan bo'lsa NULL
    rasch_theta: Mapped[Optional[float]] = mapped_column(Float)
    rasch_se: Mapped[Optional[float]] = mapped_column(Float)
    rasch_score: Mapped[Optional[float]] = mapped_column(Float)


class TestResultFile(Base):
    __test__ = False
    __tablename__ = "test_result_files"
    __table_args__ = (CheckConstraint("kind IN ('xlsx','csv','pdf')", name="kind_valid"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    test_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tests.id", ondelete="RESTRICT"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    path: Mapped[str] = mapped_column(String(512), nullable=False)
    size_bytes: Mapped[Optional[int]] = mapped_column(Integer)
    created_by: Mapped[Optional[int]] = mapped_column(BigInteger)  # admin telegram_id
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
