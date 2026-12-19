"""Persist per-history Hybrid decisions."""

import sqlalchemy as sa

from alembic import op

revision = "ab821e3ad420"
down_revision = "c1e742b4db90"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "detection_states",
        sa.Column(
            "first_metric_id",
            sa.Integer(),
            sa.ForeignKey("metrics.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("device", sa.String(), nullable=False, index=True),
        sa.Column("boundary", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata_bytes", sa.LargeBinary(), nullable=False),
        sa.Column("base", sa.LargeBinary(), nullable=False),
        sa.Column("delta", sa.LargeBinary(), nullable=False),
        sa.Column("checksum", sa.LargeBinary(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column(
            "invalidated", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )


def downgrade() -> None:
    op.drop_table("detection_states")
