from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, SmallInteger, String, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base, JsonType


class RaschRun(Base):
    """Bitta test uchun bitta Rasch hisob-kitobi (tarix saqlanadi; eng oxirgisi amal qiladi)."""

    __tablename__ = "rasch_runs"
    __table_args__ = (Index("ix_rasch_runs_test", "test_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    test_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tests.id", ondelete="RESTRICT"), nullable=False)
    created_by: Mapped[Optional[int]] = mapped_column(BigInteger)  # admin telegram_id
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    n_persons: Mapped[int] = mapped_column(Integer, nullable=False)
    n_items: Mapped[int] = mapped_column(Integer, nullable=False)
    n_persons_used: Mapped[int] = mapped_column(Integer, nullable=False)   # ekstremal ballsizlar
    n_items_used: Mapped[int] = mapped_column(Integer, nullable=False)
    converged: Mapped[bool] = mapped_column(Boolean, nullable=False)
    iterations: Mapped[int] = mapped_column(Integer, nullable=False)
    reliability: Mapped[Optional[float]] = mapped_column(Float)
    warnings: Mapped[Optional[dict[str, Any]]] = mapped_column(JsonType)


class RaschItem(Base):
    __tablename__ = "rasch_items"
    __table_args__ = (CheckConstraint("q_no BETWEEN 1 AND 55", name="q_no_range"),)

    run_id: Mapped[int] = mapped_column(ForeignKey("rasch_runs.id", ondelete="CASCADE"), primary_key=True)
    q_no: Mapped[int] = mapped_column(SmallInteger, primary_key=True)   # maydon raqami 1..55
    difficulty: Mapped[Optional[float]] = mapped_column(Float)          # logit; NULL = baholab bo'lmadi (hamma to'g'ri/xato)
    se: Mapped[Optional[float]] = mapped_column(Float)
    n_valid: Mapped[int] = mapped_column(Integer, nullable=False)
    p_value: Mapped[Optional[float]] = mapped_column(Float)             # to'g'ri javob ulushi
    infit: Mapped[Optional[float]] = mapped_column(Float)
    outfit: Mapped[Optional[float]] = mapped_column(Float)
    note: Mapped[Optional[str]] = mapped_column(String(32))


class RaschPerson(Base):
    __tablename__ = "rasch_persons"

    run_id: Mapped[int] = mapped_column(ForeignKey("rasch_runs.id", ondelete="CASCADE"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), primary_key=True)
    raw_score: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    n_answered: Mapped[int] = mapped_column(SmallInteger, nullable=False)  # noaniq (UNCERTAIN) hisobga olinmaydi
    theta: Mapped[Optional[float]] = mapped_column(Float)
    se: Mapped[Optional[float]] = mapped_column(Float)
    scaled: Mapped[Optional[float]] = mapped_column(Float)
    infit: Mapped[Optional[float]] = mapped_column(Float)
    outfit: Mapped[Optional[float]] = mapped_column(Float)
