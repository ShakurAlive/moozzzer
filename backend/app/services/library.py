"""User library and the shared catalog of published manual uploads.

A track is "liked" exactly when it has a row in ``user_library``. Adding and
removing references goes through ``track_lifecycle`` so orphaned bookkeeping
stays correct (and, in the remove path, re-checks references under a row lock).

Publishing a manual upload puts it in ``list_uploaded`` for every user. Likes only
control membership in the personal library; they do not control catalog visibility.
"""

import uuid
from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.enums import TrackStatus
from app.db.models import Track, User, UserLibrary
from app.services import track_lifecycle, tracks
from app.services.tracks import TrackOut


async def liked_ids(
    session: AsyncSession, user_id: uuid.UUID, track_ids: Collection[uuid.UUID]
) -> set[uuid.UUID]:
    if not track_ids:
        return set()
    rows = await session.scalars(
        select(UserLibrary.track_id).where(
            UserLibrary.user_id == user_id, UserLibrary.track_id.in_(track_ids)
        )
    )
    return set(rows)


async def list_library(session: AsyncSession, user: User) -> list[TrackOut]:
    rows = await session.scalars(
        select(Track)
        .join(UserLibrary, UserLibrary.track_id == Track.id)
        .where(UserLibrary.user_id == user.id)
        .order_by(UserLibrary.added_at.desc())
    )
    return [tracks.to_dto(track, liked=True) for track in rows.all()]


async def list_uploaded(
    session: AsyncSession, user: User, *, limit: int | None = None
) -> list[TrackOut]:
    """Published manual uploads, newest first, with the current user's like state."""
    query = (
        select(Track)
        .where(
            Track.source_provider == "upload",
            Track.status == TrackStatus.READY,
            Track.published_at.is_not(None),
        )
        .order_by(Track.published_at.desc(), Track.created_at.desc(), Track.id.desc())
    )
    if limit is not None:
        query = query.limit(limit)
    rows = list((await session.scalars(query)).all())
    liked = await liked_ids(session, user.id, [track.id for track in rows])
    return [tracks.to_dto(track, liked=track.id in liked) for track in rows]


async def list_new_releases(
    session: AsyncSession, user: User, *, limit: int = 50
) -> list[TrackOut]:
    """The "Новинки" feed of "Моя волна": every published upload, newest first."""
    return await list_uploaded(session, user, limit=limit)


async def add_to_library(session: AsyncSession, user: User, track_id: uuid.UUID) -> None:
    # Lock the track row first so a concurrent "remove last reference" cannot
    # interleave between our insert and the orphaned_at update.
    track = await session.scalar(select(Track).where(Track.id == track_id).with_for_update())
    if track is None or not tracks.is_visible_in_catalog(track):
        raise AppError(404, "track_not_found")

    existing = await session.get(UserLibrary, (user.id, track_id))
    if existing is None:
        session.add(UserLibrary(user_id=user.id, track_id=track_id))
    await track_lifecycle.on_track_referenced(session, track_id)
    await session.commit()


async def remove_from_library(session: AsyncSession, user: User, track_id: uuid.UUID) -> None:
    row = await session.get(UserLibrary, (user.id, track_id))
    if row is not None:
        await session.delete(row)
    await track_lifecycle.on_references_removed(session, [track_id])
    await session.commit()
