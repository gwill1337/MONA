"""Update anomaly notification payload

Revision ID: 3c7769166a43
Revises: 14be367eaf90
Create Date: 2026-12-21 00:04:43.129325

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3c7769166a43'
down_revision: Union[str, Sequence[str], None] = '14be367eaf90'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION mona_notify_anomaly() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM pg_notify('mona_anomaly', CAST(NEW.id AS text));
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER anomaly_created AFTER INSERT ON anomalies
        FOR EACH ROW EXECUTE FUNCTION mona_notify_anomaly()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER anomaly_created ON anomalies")
    op.execute("DROP FUNCTION mona_notify_anomaly()")
