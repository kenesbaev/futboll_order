"""unique owner payout periods

Revision ID: 0003_payout_unique
Revises: 0002_reconcile
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003_payout_unique"
down_revision: str | None = "0002_reconcile"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_owner_payout_period", "payouts", ["owner_id", "period_start", "period_end"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_owner_payout_period", "payouts", type_="unique")
