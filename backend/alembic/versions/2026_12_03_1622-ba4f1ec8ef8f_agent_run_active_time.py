"""Agent run active time (execution wall time, excluding waits).

Revision ID: ba4f1ec8ef8f
Revises: 51d97edc28f4
Create Date: 2026-12-03 16:22:10.601591

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "ba4f1ec8ef8f"
down_revision: str | Sequence[str] | None = "51d97edc28f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agent_runs", sa.Column("active_ms", sa.Integer(), server_default="0", nullable=False)
    )


def downgrade() -> None:
    op.drop_column("agent_runs", "active_ms")
