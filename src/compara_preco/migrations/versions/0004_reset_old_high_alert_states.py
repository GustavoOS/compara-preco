"""Clear alert state written under the previous high-price interpretation."""

from alembic import op
import sqlalchemy as sa

revision = "0004_reset_old_high_alert_states"
down_revision = "0003_product_tracking"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Previously, "high" meant >= 10% above target. It now means the alert
    # band above target and through +10%, so these cached states are stale.
    op.execute(sa.text("DELETE FROM alert_states WHERE state = 'high'"))


def downgrade() -> None:
    # The old alert states cannot be reconstructed from current snapshots.
    pass
