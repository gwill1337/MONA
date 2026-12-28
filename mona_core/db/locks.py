from collections.abc import Collection

from sqlalchemy import String, column, func, select, values
from sqlalchemy.orm import Session


def lock_histories(db: Session, devices: Collection[str]) -> None:
    """Order locks consistently, including devices without a checkpoint yet."""
    if not devices or db.get_bind().dialect.name != "postgresql":
        return
    requested = (
        values(column("device", String))
        .data([(d,) for d in sorted(set(devices))])
        .cte("locks")
    )
    db.execute(
        select(
            func.pg_advisory_xact_lock(418, func.hashtext(requested.c.device))
        ).order_by(requested.c.device)
    ).all()
