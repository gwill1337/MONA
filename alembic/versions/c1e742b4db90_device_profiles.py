"""Store device-specific auto profiles and retire v1 manual models."""

from alembic import op
import sqlalchemy as sa

revision = "c1e742b4db90"
down_revision = "938db92a1874"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "anomalies", sa.Column("last_hit_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_table(
        "device_profiles",
        sa.Column(
            "first_metric_id",
            sa.Integer(),
            sa.ForeignKey("metrics.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("training_day", sa.Integer(), nullable=False),
        sa.Column("profile", sa.LargeBinary(), nullable=True),
    )
    op.execute(
        "UPDATE trained_models SET trained_by='archived_v1', is_active=false WHERE trained_by='user'"
    )


def downgrade() -> None:
    op.drop_table("device_profiles")
    op.drop_column("anomalies", "last_hit_at")
    op.execute(
        "UPDATE trained_models SET trained_by='archived_v2', is_active=false WHERE trained_by='user'"
    )
    op.execute(
        "UPDATE trained_models SET trained_by='user' WHERE trained_by='archived_v1'"
    )
