"""Shared track serialization: builds the client-facing DTO with signed URLs."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.db.enums import TrackStatus
from app.db.models import Track
from app.services import media


class TrackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    artist: str
    album: str | None
    duration_ms: int | None
    explicit: bool
    cover_url: str | None
    media_url: str | None
    published_at: datetime | None = None
    liked: bool = False


def is_visible_in_catalog(track: Track) -> bool:
    """Manual uploads become public only after an explicit publish action."""
    return track.source_provider != "upload" or (
        track.status is TrackStatus.READY and track.published_at is not None
    )


def to_dto(track: Track, *, liked: bool = False) -> TrackOut:
    """Track -> DTO. ``media_url``/``cover_url`` are signed and short-lived."""
    return TrackOut(
        id=track.id,
        title=track.title,
        artist=track.artist,
        album=track.album,
        duration_ms=track.duration_ms,
        explicit=track.explicit,
        cover_url=media.cover_url(track.id) if track.cover_path else None,
        media_url=media.media_url(track.id) if track.file_path else None,
        published_at=track.published_at,
        liked=liked,
    )
