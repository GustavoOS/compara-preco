"""Add persisted product tracking status."""

from alembic import op
import sqlalchemy as sa

revision = "0003_product_tracking"
down_revision = "0002_discord_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("products")}
    if "tracking_enabled" not in columns:
        op.add_column(
            "products",
            sa.Column("tracking_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        )


def downgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("products")}
    if "tracking_enabled" in columns:
        op.drop_column("products", "tracking_enabled")
