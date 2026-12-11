from __future__ import annotations

from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


class ClaimSource(Base):
    __tablename__ = "claim_sources"

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    claim_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("profile_claims.id", ondelete="CASCADE"),
        index=True,
    )
    resume_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("resumes.id", ondelete="CASCADE"),
        index=True,
    )
    original_text: Mapped[str] = mapped_column(Text)

    claim: Mapped["ProfileClaim"] = relationship(back_populates="sources")
