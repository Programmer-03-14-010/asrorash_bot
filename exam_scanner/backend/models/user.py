from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base, TimestampMixin


class User(TimestampMixin, Base):
    """Telegram foydalanuvchisi. Admin huquqi bu yerda SAQLANMAYDI (faqat server config)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(20), index=True)
    language: Mapped[Optional[str]] = mapped_column(String(8))


class Student(TimestampMixin, Base):
    """Tituldagi o'quvchi. Telegram ID dan alohida: telefonsiz o'quvchi ham bo'lishi mumkin.

    student_code: 4 xonali (1000–9999), ro'yxatdan o'tganda AVTOMATIK beriladi va keyin o'zgarmaydi.
    legacy_student_code: migratsiyagacha berilgan eski 6 xonali ID (faqat tarix uchun saqlanadi).
    """

    __tablename__ = "students"
    __table_args__ = (
        CheckConstraint("student_code ~ '^[1-9][0-9]{3}$'", name="student_code_format"),
        CheckConstraint("legacy_student_code IS NULL OR legacy_student_code ~ '^[0-9]{6}$'", name="legacy_code_format"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    student_code: Mapped[Optional[str]] = mapped_column(String(4), unique=True)
    legacy_student_code: Mapped[Optional[str]] = mapped_column(String(6), unique=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), unique=True
    )
    code_assigned_by: Mapped[Optional[int]] = mapped_column(BigInteger)  # admin telegram_id
    code_assigned_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
