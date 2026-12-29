"""manual upload workflow: publication marker for shared catalog

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-29

Existing manual uploads were published immediately, so they become visible in the
new shared catalog. Their library rows are kept; future uploads start as drafts.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tracks", sa.Column("published_at", sa.DateTime(timezone=True), nullable=True))

    # Before this migration every admin upload was immediately available to its uploader.
    op.execute(
        sa.text(
            "UPDATE tracks SET published_at = COALESCE(updated_at, created_at) "
            "WHERE source_provider = 'upload' AND status = 'ready'"
        )
    )
    # Manual uploads are a shared catalog now, not GC-managed by library references.
    op.execute(sa.text("UPDATE tracks SET orphaned_at = NULL WHERE source_provider = 'upload'"))

    op.create_check_constraint(
        op.f("ck_tracks_published_upload_ready"),
        "tracks",
        "published_at IS NULL OR (source_provider = 'upload' AND status = 'ready' "
        "AND file_path IS NOT NULL AND file_size IS NOT NULL)",
    )
    op.create_index(
        "ix_tracks_upload_published_at",
        "tracks",
        ["published_at"],
        unique=False,
        postgresql_where=sa.text("source_provider = 'upload' AND published_at IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_tracks_upload_published_at", table_name="tracks")
    op.drop_constraint(op.f("ck_tracks_published_upload_ready"), "tracks", type_="check")
    op.drop_column("tracks", "published_at")
