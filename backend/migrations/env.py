from alembic import context
from sqlalchemy import create_engine

from app.config import get_settings
from app.models import Base

target_metadata = Base.metadata


def include_object(obj, name, type_, reflected, compare_to):
    """What `alembic check` / autogenerate compares. Left out, because migrations own them and app.models doesn't
    describe them: Procrastinate's tables (made from its schema.sql, see 0017), the `job_queue` view (mapped by
    app.models.Job for reads, created in 0017) and the old `jobs` table name it replaced."""
    if type_ == "table":
        if name.startswith("procrastinate_"):
            return False
        if name == "job_queue" or (obj is not None and obj.info.get("is_view")):
            return False
    if type_ in ("index", "unique_constraint", "foreign_key_constraint") and getattr(obj, "table", None) is not None:
        if obj.table.name.startswith("procrastinate_"):
            return False
    return True


def run_migrations_online() -> None:
    # tests pass their own connection (config.attributes["connection"]); otherwise use the app's database
    connection = context.config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return
    engine = create_engine(get_settings().database_url)
    with engine.connect() as connection:
        _run(connection)
    engine.dispose()


def _run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_object=include_object,
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


run_migrations_online()
