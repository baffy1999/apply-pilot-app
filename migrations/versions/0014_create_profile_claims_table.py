"""Create profile_claims table."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_profile_experiences_profile_id_id", "profile_experiences", ["profile_id", "id"]
    )
    op.create_unique_constraint(
        "uq_profile_projects_profile_id_id", "profile_projects", ["profile_id", "id"]
    )
    op.create_table(
        "profile_claims",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "profile_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("user_profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("experience_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("claim_text", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(experience_id IS NULL) <> (project_id IS NULL)",
            name="ck_profile_claims_exactly_one_parent",
        ),
        sa.ForeignKeyConstraint(
            ["profile_id", "experience_id"],
            ["profile_experiences.profile_id", "profile_experiences.id"],
            name="fk_profile_claims_experience",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["profile_id", "project_id"],
            ["profile_projects.profile_id", "profile_projects.id"],
            name="fk_profile_claims_project",
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_profile_claims_profile_id", "profile_claims", ["profile_id"])


def downgrade() -> None:
    op.drop_table("profile_claims")
    op.drop_constraint(
        "uq_profile_projects_profile_id_id", "profile_projects", type_="unique"
    )
    op.drop_constraint(
        "uq_profile_experiences_profile_id_id", "profile_experiences", type_="unique"
    )
