"""Document Discord configuration keys stored in app_settings."""

from alembic import op
import sqlalchemy as sa

revision = "0002_discord_settings"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Discord settings use the existing key/value table; no schema alteration
    # is needed, and users configure credentials explicitly in the TUI.
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "app_settings" not in tables:
        op.create_table(
            "app_settings",
            sa.Column("key", sa.String(), primary_key=True),
            sa.Column("value", sa.String(), nullable=False),
        )


def downgrade() -> None:
    # Keep settings on downgrade to avoid silently deleting the saved cron or
    # Discord webhook credentials. Removing the keys requires explicit action.
    pass
