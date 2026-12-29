from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Connection, inspect, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.db import models  # noqa: F401
from app.db.base import Base
from tests.conftest import TEST_DATABASE_URL, run_alembic


def _tables(conn: Connection) -> set[str]:
    return set(inspect(conn).get_table_names()) - {"alembic_version"}


def _diff(conn: Connection) -> list[object]:
    ctx = MigrationContext.configure(conn, opts={"compare_type": True})
    return list(compare_metadata(ctx, Base.metadata))


async def test_downgrade_base_and_upgrade_head() -> None:
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    try:
        await run_alembic("downgrade", "base")
        async with engine.connect() as conn:
            assert await conn.run_sync(_tables) == set()

        await run_alembic("upgrade", "head")
        async with engine.connect() as conn:
            assert await conn.run_sync(_tables) == set(Base.metadata.tables)
    finally:
        await engine.dispose()


async def test_models_match_migrations() -> None:
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            assert await conn.run_sync(_diff) == []
    finally:
        await engine.dispose()


async def test_0002_backfills_existing_manual_uploads() -> None:
    await run_alembic("downgrade", "0001")
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO tracks "
                    "(title, artist, source_provider, source_id, status, file_path, "
                    "file_size, orphaned_at) "
                    "VALUES ('Legacy', 'Artist', 'upload', 'legacy-upload', 'ready', "
                    "'aa/legacy.mp3', 10, now() - interval '1 day')"
                )
            )

        await run_alembic("upgrade", "head")
        async with engine.connect() as conn:
            row = (
                await conn.execute(
                    text(
                        "SELECT published_at, orphaned_at FROM tracks "
                        "WHERE source_id = 'legacy-upload'"
                    )
                )
            ).one()
        assert row.published_at is not None
        assert row.orphaned_at is None
    finally:
        await engine.dispose()
