"""Create products, links, price history, alerts, and settings."""

from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())
    if "products" not in existing:
        op.create_table(
            "products",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(), nullable=False, unique=True),
            sa.Column("target_cents", sa.Integer(), nullable=False),
            sa.CheckConstraint("target_cents > 0", name="ck_products_target_positive"),
        )
    if "links" not in existing:
        op.create_table(
            "links",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
            sa.Column("retailer", sa.String(), nullable=False),
            sa.Column("url", sa.String(), nullable=False, unique=True),
        )
    if "prices" not in existing:
        op.create_table(
            "prices",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("link_id", sa.Integer(), sa.ForeignKey("links.id", ondelete="CASCADE"), nullable=False),
            sa.Column("price_cents", sa.Integer(), nullable=False),
            sa.Column("extracted_at", sa.DateTime(timezone=True), nullable=False,
                      server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.CheckConstraint("price_cents > 0", name="ck_prices_price_positive"),
        )
    if "alert_states" not in existing:
        op.create_table(
            "alert_states",
            sa.Column("link_id", sa.Integer(), sa.ForeignKey("links.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("state", sa.String(), nullable=False),
            sa.CheckConstraint("state IN ('low', 'high')", name="ck_alert_states_state"),
        )
    if "app_settings" not in existing:
        op.create_table(
            "app_settings",
            sa.Column("key", sa.String(), primary_key=True),
            sa.Column("value", sa.String(), nullable=False),
        )
    tables = set(sa.inspect(bind).get_table_names())
    if "prices" in tables:
        indexes = {index["name"] for index in sa.inspect(bind).get_indexes("prices")}
        if "prices_link_time" not in indexes:
            op.create_index("prices_link_time", "prices", ["link_id", "extracted_at"])


def downgrade() -> None:
    raise RuntimeError(
        "The initial downgrade would delete tracked products and price history; "
        "back up the database before performing a manual reset."
    )
