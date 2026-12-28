"""Add BRIN and optional metric rollups."""

import sqlalchemy as sa
from alembic import op

revision = "7d132cf4b680"
down_revision = "efa34a1dec27"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_detection_states_first_metric_id", "detection_states", ["first_metric_id"]
    )
    op.create_index(
        "idx_metrics_timestamp_brin", "metrics", ["timestamp"], postgresql_using="brin"
    )
    op.add_column(
        "metrics",
        sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "metrics_aggregated",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("device", sa.String(), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("interval_seconds", sa.Integer(), nullable=False),
        *(
            sa.Column(field + "_" + stat, sa.Float(), nullable=False)
            for field in ("cpu", "ram")
            for stat in ("avg", "min", "max")
        ),
        sa.Column("sample_count", sa.BigInteger(), nullable=False),
        sa.UniqueConstraint(
            "timestamp", "device", "interval_seconds", name="uq_metrics_interval"
        ),
    )
    op.create_index(
        "idx_aggregated_device_timestamp", "metrics_aggregated", ["device", "timestamp"]
    )


def downgrade() -> None:
    if not op.get_context().as_sql and op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT FROM metrics_aggregated) OR EXISTS (SELECT FROM metrics WHERE archived)"
        )
    ):
        raise RuntimeError(
            "Restore a pre-rotation backup before dropping archived history"
        )
    op.drop_table("metrics_aggregated")
    op.drop_index("ix_detection_states_first_metric_id", table_name="detection_states")
    op.drop_column("metrics", "archived")
    op.drop_index("idx_metrics_timestamp_brin", table_name="metrics")
