from __future__ import annotations

from datetime import datetime
from typing import get_args
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Index, Text, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base
from models.user_profile import SkillCategory


class ProfileSkill(Base):
    __tablename__ = "profile_skills"

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    profile_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_profiles.id", ondelete="CASCADE"),
    )
    skill_name: Mapped[str] = mapped_column(Text)
    category: Mapped[SkillCategory] = mapped_column(
        Enum(
            *get_args(SkillCategory),
            name="profile_skill_category",
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
        )
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("length(trim(skill_name)) > 0", name="ck_profile_skills_name"),
        Index(
            "uq_profile_skills_profile_name",
            profile_id,
            func.lower(func.trim(skill_name)),
            unique=True,
        ),
    )

    profile: Mapped["UserProfile"] = relationship(back_populates="skills")
