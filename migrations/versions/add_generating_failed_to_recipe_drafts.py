"""Add generating/failed statuses and progress columns to recipe_drafts

Revision ID: add_generating_failed_drafts
Revises: add_meals_table
Create Date: 2026-12-05 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "add_generating_failed_drafts"
down_revision: str | None = "add_meals_table"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TYPE recipedraftstatus ADD VALUE IF NOT EXISTS 'generating'")
        op.execute("ALTER TYPE recipedraftstatus ADD VALUE IF NOT EXISTS 'failed'")

    op.add_column("recipe_drafts", sa.Column("error_message", sa.String(), nullable=True))
    op.add_column("recipe_drafts", sa.Column("last_step", sa.String(), nullable=True))
    op.add_column(
        "recipe_drafts",
        sa.Column("include_meal_context", sa.Boolean(), nullable=False, server_default="true"),
    )


def downgrade() -> None:
    op.drop_column("recipe_drafts", "include_meal_context")
    op.drop_column("recipe_drafts", "last_step")
    op.drop_column("recipe_drafts", "error_message")
