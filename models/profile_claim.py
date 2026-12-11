from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Text, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


class ProfileClaim(Base):
    __tablename__ = "profile_claims"
    __table_args__ = (
        CheckConstraint(
            "(experience_id IS NULL) <> (project_id IS NULL)",
            name="ck_profile_claims_exactly_one_parent",
        ),
        ForeignKeyConstraint(
            ["profile_id", "experience_id"],
            ["profile_experiences.profile_id", "profile_experiences.id"],
            name="fk_profile_claims_experience",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["profile_id", "project_id"],
            ["profile_projects.profile_id", "profile_projects.id"],
            name="fk_profile_claims_project",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    profile_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("user_profiles.id", ondelete="CASCADE"),
        index=True,
    )
    experience_id: Mapped[Optional[UUID]] = mapped_column(PostgreSQLUUID(as_uuid=True))
    project_id: Mapped[Optional[UUID]] = mapped_column(PostgreSQLUUID(as_uuid=True))
    claim_text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    sources: Mapped[list["ClaimSource"]] = relationship(
        back_populates="claim",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
