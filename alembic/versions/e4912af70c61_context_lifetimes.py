"""Keep the publication boundary when the first observation changes."""

import sqlalchemy as sa

from alembic import op

revision = "e4912af70c61"
down_revision = "ab821e3ad420"


def _rekey(by_device: bool) -> None:
    # The old schema could contain multiple snapshots for one device.
    # Keep the furthest publication boundary and let the worker verify origin.
    new = op.create_table(
        "states_by_device" if by_device else "states_by_metric",
        sa.Column("device", sa.String(), primary_key=by_device, nullable=False),
        sa.Column(
            "first_metric_id",
            sa.Integer(),
            sa.ForeignKey(
                "metrics.id", ondelete="SET NULL" if by_device else "CASCADE"
            ),
            primary_key=not by_device,
            nullable=by_device,
        ),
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
    old = sa.table("detection_states", *(sa.column(c.name, c.type) for c in new.c))
    key = old.c.device if by_device else old.c.first_metric_id
    ranked = (
        sa.select(
            old,
            sa.func.row_number()
            .over(
                partition_by=key,
                order_by=(
                    old.c.boundary.desc(),
                    old.c.first_metric_id.desc(),
                    old.c.device,
                ),
            )
            .label("rn"),
        )
        .where(key.is_not(None))
        .subquery()
    )
    # A schema change also changes the checkpoint format. Schedule an
    # isolated replay while retaining the old publication cutoff.
    rows = sa.select(
        *(sa.true() if c.name == "invalidated" else ranked.c[c.name] for c in new.c)
    ).where(ranked.c.rn == 1)
    op.execute(new.insert().from_select(list(new.c.keys()), rows))
    op.drop_table("detection_states")
    op.rename_table(new.name, "detection_states")
    if not by_device:
        op.create_index("ix_detection_states_device", "detection_states", ["device"])


def upgrade() -> None:
    op.add_column("devices", sa.Column("history_start", sa.DateTime(timezone=True)))
    _rekey(True)


def downgrade() -> None:
    _rekey(False)
    op.drop_column("devices", "history_start")
