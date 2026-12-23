"""Track MCP key expiration, revocation and last use."""

import sqlalchemy as sa

from alembic import op

revision = "efa34a1dec27"
down_revision = "b821ea136d34"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("expires_at", "revoked_at", "last_used_at"):
        op.add_column("api_keys", sa.Column(name, sa.DateTime(timezone=True)))


def downgrade() -> None:
    for name in ("last_used_at", "revoked_at", "expires_at"):
        op.drop_column("api_keys", name)
