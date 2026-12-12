import runpy
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect


def test_v2_migration_preserves_model_bytes_and_isolates_versions():
    migration = runpy.run_path(
        str(
            Path(__file__).resolve().parents[1]
            / "alembic/versions/c1e742b4db90_device_profiles.py"
        )
    )
    with create_engine("sqlite://").begin() as conn:
        execute = conn.exec_driver_sql
        execute("PRAGMA foreign_keys=ON")
        execute("CREATE TABLE anomalies (id INTEGER PRIMARY KEY)")
        execute("CREATE TABLE metrics (id INTEGER PRIMARY KEY)")
        execute(
            "CREATE TABLE trained_models (id INTEGER PRIMARY KEY, trained_by TEXT, is_active BOOLEAN, model_data BLOB)"
        )
        execute("INSERT INTO trained_models VALUES (1, 'user', true, X'ff')")
        with Operations.context(MigrationContext.configure(conn)):
            migration["upgrade"]()
            assert execute(
                "SELECT trained_by, is_active, model_data FROM trained_models"
            ).one() == ("archived_v1", False, b"\xff")
            execute("INSERT INTO metrics VALUES (1)")
            execute("INSERT INTO device_profiles VALUES (1, 7, NULL)")
            execute("DELETE FROM metrics")
            assert execute("SELECT COUNT(*) FROM device_profiles").scalar() == 0
            execute("INSERT INTO trained_models VALUES (2, 'user', true, X'aa')")
            migration["downgrade"]()
            assert not inspect(conn).has_table("device_profiles")
            assert execute(
                "SELECT trained_by, is_active, model_data FROM trained_models ORDER BY id"
            ).all() == [("user", False, b"\xff"), ("archived_v2", False, b"\xaa")]
