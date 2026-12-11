"""Create profile_skills table."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "profile_skills",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "profile_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("user_profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("skill_name", sa.Text(), nullable=False),
        sa.Column(
            "category",
            sa.Enum(
                "language", "framework", "database", "cloud", "tool", "other",
                name="profile_skill_category",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("length(trim(skill_name)) > 0", name="ck_profile_skills_name"),
    )
    op.create_index(
        "uq_profile_skills_profile_name",
        "profile_skills",
        ["profile_id", sa.text("lower(trim(skill_name))")],
        unique=True,
    )


def downgrade() -> None:
    op.drop_table("profile_skills")
