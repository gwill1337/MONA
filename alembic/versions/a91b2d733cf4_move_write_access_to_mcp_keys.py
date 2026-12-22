"""Control MCP write access per API key."""

import sqlalchemy as sa

from alembic import op

revision = "a91b2d733cf4"
down_revision = "fde8c7344f93"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "api_keys",
        sa.Column(
            "write_access", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.drop_column("agents", "permissions")


def downgrade() -> None:
    op.add_column(
        "agents",
        sa.Column(
            "permissions", sa.String(), nullable=False, server_default="read-only"
        ),
    )
    op.alter_column("agents", "permissions", server_default=None)
    op.drop_column("api_keys", "write_access")
