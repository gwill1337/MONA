"""Store final reports for anomaly episodes."""

import sqlalchemy as sa

from alembic import op

revision = "b821ea136d34"
down_revision = "a91b2d733cf4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_analyses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "anomaly_id",
            sa.Integer(),
            sa.ForeignKey("anomalies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("agent_name", sa.String(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("model", sa.String()),
        sa.Column("response", sa.String(), nullable=False),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("anomaly_id", "agent_id", name="uq_agent_analysis_episode"),
    )


def downgrade() -> None:
    op.drop_table("agent_analyses")
