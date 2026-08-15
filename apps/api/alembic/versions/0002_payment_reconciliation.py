"""payment reconciliation state

Revision ID: 0002_reconcile
Revises: 0001_initial
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002_reconcile"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("payments", sa.Column("last_reconciled_at", sa.DateTime(timezone=True)))
    op.add_column("payments", sa.Column("reconciliation_status", sa.String(length=40)))


def downgrade() -> None:
    op.drop_column("payments", "reconciliation_status")
    op.drop_column("payments", "last_reconciled_at")
