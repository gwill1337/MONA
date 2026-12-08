from alembic import op
import sqlalchemy as sa

revision = "938db92a1874"
down_revision = "8506d64a62f3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "trained_models",
        sa.Column("trained_devices", sa.JSON(), nullable=False, server_default="[]"),
    )
    op.execute("""
        UPDATE trained_models AS model
        SET trained_devices = COALESCE((
            SELECT json_agg(DISTINCT metrics.device)
            FROM metrics
            WHERE metrics.timestamp BETWEEN model.period_from AND model.period_to
              AND metrics.device IS NOT NULL
        ), '[]'::json)
    """)


def downgrade():
    op.drop_column("trained_models", "trained_devices")
