"""Index both time windows used by the Prometheus collector."""

from alembic import op

revision = "14be367eaf90"
down_revision = "e4912af70c61"


def upgrade() -> None:
    op.create_index("idx_anomalies_detected_at", "anomalies", ["detected_at"])
    op.create_index("idx_anomalies_last_hit_at", "anomalies", ["last_hit_at"])


def downgrade() -> None:
    op.drop_index("idx_anomalies_last_hit_at", table_name="anomalies")
    op.drop_index("idx_anomalies_detected_at", table_name="anomalies")
