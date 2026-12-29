"""Manual uploads: drafts, metadata/cover editing, publication and deletion.

An uploaded file is stored immediately as a ready track, but remains private until an admin
publishes it. ``published_at`` is the publication marker; unpublished manual uploads are
drafts visible only through the admin API. Published uploads form the shared "Загруженные"
catalog and feed "Моя волна" as new releases.
"""

import asyncio
import logging
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from fastapi import UploadFile
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.enums import TrackStatus
from app.db.models import PlaylistTrack, Track, User, UserLibrary
from app.services import audio_tags, library, media, tracks
from app.services.tracks import TrackOut

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 200 * 1024 * 1024  # 200 MB sanity cap for a family server
MAX_COVER_BYTES = 5 * 1024 * 1024
MAX_BATCH_FILES = 20
ALLOWED_EXTENSIONS = {"mp3", "m4a", "mp4", "flac", "opus", "ogg", "wav"}
_COVER_EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


class UploadFailure(BaseModel):
    filename: str
    code: str


class UploadBatchOut(BaseModel):
    uploaded: list[TrackOut]
    errors: list[UploadFailure]


def _cover_ext(mime: str | None) -> str:
    return _COVER_EXT.get(mime or "", "jpg")


def _cover_extension(data: bytes) -> str | None:
    """Recognize the image types we allow without adding an image-processing dependency."""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _clean_metadata(value: str, field: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise AppError(422, f"{field}_required")
    if len(cleaned) > 512:
        raise AppError(422, f"{field}_too_long")
    return cleaned


async def _unlink_media(relpaths: Iterable[str | None]) -> None:
    root = Path(get_settings().media_root)
    for relpath in relpaths:
        if relpath:
            try:
                await asyncio.to_thread((root / relpath).unlink, missing_ok=True)
            except OSError:
                logger.warning("Could not delete media file %s", relpath, exc_info=True)


async def _get_upload(session: AsyncSession, track_id: uuid.UUID) -> Track:
    track = await session.scalar(select(Track).where(Track.id == track_id).with_for_update())
    if track is None or track.source_provider != "upload":
        raise AppError(404, "upload_not_found")
    if track.status is not TrackStatus.READY:
        raise AppError(409, "upload_not_ready")
    return track


async def upload_track(session: AsyncSession, file: UploadFile) -> TrackOut:
    """Store one new manual upload as a private draft.

    Reads tags/cover with mutagen, writes the audio under ``MEDIA_ROOT/{aa}/{uuid}.{ext}``,
    and creates an unpublished ready ``Track``. Publication and library membership are
    separate explicit actions.
    """
    data = await file.read()
    if not data:
        raise AppError(400, "empty_file")
    if len(data) > MAX_UPLOAD_BYTES:
        raise AppError(413, "file_too_large")

    track_id = uuid.uuid4()
    written: list[str] = []
    try:
        # mutagen needs a real path — write to a temporary file first.
        root = Path(get_settings().media_root)
        await asyncio.to_thread(root.mkdir, parents=True, exist_ok=True)
        tmp = root / f".tmp-{track_id.hex}{Path(file.filename or 'audio').suffix}"
        await asyncio.to_thread(tmp.write_bytes, data)
        try:
            try:
                tags = await asyncio.to_thread(audio_tags.extract, tmp)
            except ValueError as exc:
                raise AppError(415, "unsupported_media_type") from exc
            ext = _extension(tags, tmp.suffix, file.filename)
        finally:
            await asyncio.to_thread(tmp.unlink, missing_ok=True)

        if ext is None or ext not in ALLOWED_EXTENSIONS:
            raise AppError(415, "unsupported_media_type")

        audio_rel = media.audio_relpath(track_id, ext)
        await asyncio.to_thread(media.write_atomic, audio_rel, data)
        written.append(audio_rel)

        cover_rel: str | None = None
        if tags.cover_bytes is not None:
            cover_rel = media.cover_relpath(track_id, _cover_ext(tags.cover_mime))
            await asyncio.to_thread(media.write_atomic, cover_rel, tags.cover_bytes)
            written.append(cover_rel)

        track = Track(
            id=track_id,
            title=tags.title or "Unknown",
            artist=tags.artist or "Unknown",
            album=tags.album,
            duration_ms=tags.duration_ms,
            explicit=False,
            source_provider="upload",
            source_id=uuid.uuid4().hex,
            file_path=audio_rel,
            file_size=len(data),
            codec=tags.codec,
            bitrate_kbps=tags.bitrate_kbps,
            cover_path=cover_rel,
            status=TrackStatus.READY,
            published_at=None,
        )
        session.add(track)
        await session.commit()
    except BaseException:
        await session.rollback()
        root = Path(get_settings().media_root)
        for relpath in written:
            await asyncio.to_thread((root / relpath).unlink, missing_ok=True)
        raise

    return tracks.to_dto(track)


async def upload_many(session: AsyncSession, files: list[UploadFile]) -> UploadBatchOut:
    """Upload drafts independently: a bad file does not roll back successful siblings."""
    if not files:
        raise AppError(422, "no_files")
    if len(files) > MAX_BATCH_FILES:
        raise AppError(400, "too_many_files")

    uploaded: list[TrackOut] = []
    errors: list[UploadFailure] = []
    for file in files:
        try:
            uploaded.append(await upload_track(session, file))
        except AppError as exc:
            errors.append(UploadFailure(filename=file.filename or "audio", code=exc.code))
    return UploadBatchOut(uploaded=uploaded, errors=errors)


async def update_upload(
    session: AsyncSession,
    user: User,
    track_id: uuid.UUID,
    *,
    title: str | None = None,
    artist: str | None = None,
    cover: UploadFile | None = None,
    remove_cover: bool = False,
) -> TrackOut:
    """Edit a draft or an already published manual upload."""
    if cover is not None and remove_cover:
        raise AppError(400, "cover_action_conflict")

    cleaned_title = _clean_metadata(title, "title") if title is not None else None
    cleaned_artist = _clean_metadata(artist, "artist") if artist is not None else None

    track = await _get_upload(session, track_id)
    old_cover_path = track.cover_path
    new_cover_rel: str | None = None
    try:
        if cleaned_title is not None:
            track.title = cleaned_title
        if cleaned_artist is not None:
            track.artist = cleaned_artist

        if cover is not None:
            data = await cover.read(MAX_COVER_BYTES + 1)
            if len(data) > MAX_COVER_BYTES:
                raise AppError(413, "cover_too_large")
            ext = _cover_extension(data)
            if ext is None:
                raise AppError(415, "unsupported_cover_type")
            new_cover_rel = media.versioned_cover_relpath(track.id, ext)
            await asyncio.to_thread(media.write_atomic, new_cover_rel, data)
            track.cover_path = new_cover_rel
        elif remove_cover:
            track.cover_path = None

        await session.commit()
    except BaseException:
        await session.rollback()
        await _unlink_media([new_cover_rel])
        raise

    if old_cover_path and old_cover_path != track.cover_path:
        await _unlink_media([old_cover_path])

    liked = await library.liked_ids(session, user.id, [track.id])
    return tracks.to_dto(track, liked=track.id in liked)


async def publish_upload(session: AsyncSession, user: User, track_id: uuid.UUID) -> TrackOut:
    track = await _get_upload(session, track_id)
    if track.published_at is None:
        track.published_at = datetime.now(UTC)
        await session.commit()
    liked = await library.liked_ids(session, user.id, [track.id])
    return tracks.to_dto(track, liked=track.id in liked)


async def list_admin_uploads(session: AsyncSession, user: User) -> list[TrackOut]:
    rows = list(
        (
            await session.scalars(
                select(Track)
                .where(
                    Track.source_provider == "upload",
                    Track.status == TrackStatus.READY,
                )
                .order_by(Track.created_at.desc(), Track.id.desc())
            )
        ).all()
    )
    liked = await library.liked_ids(session, user.id, [track.id for track in rows])
    return [tracks.to_dto(track, liked=track.id in liked) for track in rows]


async def delete_upload(session: AsyncSession, track_id: uuid.UUID) -> None:
    """Admin hard-delete: remove references and files for a manual upload."""
    track = await _get_upload(session, track_id)
    paths = [track.file_path, track.cover_path]
    try:
        await session.execute(delete(UserLibrary).where(UserLibrary.track_id == track_id))
        await session.execute(delete(PlaylistTrack).where(PlaylistTrack.track_id == track_id))
        await session.delete(track)
        await session.commit()
    except BaseException:
        await session.rollback()
        raise

    await _unlink_media(paths)


def _extension(tags: audio_tags.AudioTags, tmp_suffix: str, filename: str | None) -> str | None:
    """Prefer the mutagen-detected format, then fall back to the file extension."""
    if tags.codec in {"mp3", "flac", "opus", "aac", "vorbis", "pcm"}:
        return {  # codec -> file extension
            "mp3": "mp3",
            "aac": "m4a",
            "flac": "flac",
            "opus": "opus",
            "vorbis": "ogg",
            "pcm": "wav",
        }[tags.codec]
    for source in (tmp_suffix, filename or ""):
        ext = Path(source).suffix.lstrip(".").lower()
        if ext in ALLOWED_EXTENSIONS:
            return ext
    return None
