from __future__ import annotations

from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from database import Base
from models.resume_extraction import validate_resume_date


class ProfileEducation(Base):
    __tablename__ = "profile_education"

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    profile_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_profiles.id", ondelete="CASCADE"),
        index=True,
    )
    institution: Mapped[Optional[str]] = mapped_column(Text)
    degree: Mapped[Optional[str]] = mapped_column(Text)
    field_of_study: Mapped[Optional[str]] = mapped_column(Text)
    start_date: Mapped[Optional[str]] = mapped_column(Text)
    end_date: Mapped[Optional[str]] = mapped_column(Text)

    profile: Mapped["UserProfile"] = relationship(back_populates="education")

    @validates("start_date", "end_date")
    def validate_date(self, field: str, value: Optional[str]) -> Optional[str]:
        return validate_resume_date(value, allow_present=field == "end_date")
