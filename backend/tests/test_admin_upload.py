"""Tests for the admin manual-upload service: private drafts, edits and publication."""

import asyncio
import uuid
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.db.models import Track, User, UserLibrary
from app.services import audio_tags, media, upload
from app.services.audio_tags import AudioTags


def make_settings(root: Path) -> Settings:
    return Settings(media_signing_secret="s" * 32, media_root=str(root))


def _install(monkeypatch: pytest.MonkeyPatch, root: Path) -> Settings:
    settings = make_settings(root)
    monkeypatch.setattr(upload, "get_settings", lambda: settings)
    monkeypatch.setattr(media, "get_settings", lambda: settings)
    return settings


def _tags(**overrides: object) -> AudioTags:
    defaults: dict[str, object] = {
        "title": "Song",
        "artist": "Artist",
        "album": "Album",
        "duration_ms": 200_000,
        "bitrate_kbps": 256,
        "codec": "mp3",
        "cover_bytes": None,
        "cover_mime": None,
    }
    return AudioTags(**(defaults | overrides))


async def test_upload_track_creates_private_draft(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install(monkeypatch, tmp_path)
    monkeypatch.setattr(audio_tags, "extract", lambda path: _tags())

    file = UploadFile(BytesIO(b"fake-mp3-data"), filename="song.mp3")
    result = await upload.upload_track(db_session, file)

    assert result.title == "Song"
    assert result.artist == "Artist"
    assert result.duration_ms == 200_000
    assert result.media_url is not None
    assert result.published_at is None
    assert result.liked is False

    stored = await db_session.get(Track, result.id)
    assert stored is not None and stored.published_at is None
    assert await db_session.scalar(select(func.count()).select_from(UserLibrary)) == 0

    audio_path = tmp_path / result.id.hex[:2] / f"{result.id}.mp3"
    assert audio_path.read_bytes() == b"fake-mp3-data"


async def test_upload_writes_embedded_cover(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install(monkeypatch, tmp_path)
    tags = _tags(cover_bytes=b"\xff\xd8\xffcover", cover_mime="image/jpeg")
    monkeypatch.setattr(audio_tags, "extract", lambda path: tags)

    file = UploadFile(BytesIO(b"data"), filename="song.mp3")
    result = await upload.upload_track(db_session, file)

    assert result.cover_url is not None
    cover_path = tmp_path / result.id.hex[:2] / f"{result.id}.cover.jpg"
    assert cover_path.read_bytes() == b"\xff\xd8\xffcover"


async def test_upload_rejects_non_audio(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install(monkeypatch, tmp_path)

    def fail(path: Path) -> AudioTags:
        raise ValueError("unrecognized audio format")

    monkeypatch.setattr(audio_tags, "extract", fail)
    file = UploadFile(BytesIO(b"not audio"), filename="x.txt")

    with pytest.raises(AppError) as exc:
        await upload.upload_track(db_session, file)

    assert exc.value.code == "unsupported_media_type"
    assert await asyncio.to_thread(lambda: list(tmp_path.iterdir())) == []


async def test_update_metadata_replaces_and_removes_cover(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install(monkeypatch, tmp_path)
    tags = _tags(cover_bytes=b"\xff\xd8\xffold-cover", cover_mime="image/jpeg")
    monkeypatch.setattr(audio_tags, "extract", lambda path: tags)
    user = User(email=f"u{uuid.uuid4().hex[:8]}@example.com", username="admin", password_hash="x")
    db_session.add(user)
    await db_session.flush()

    uploaded = await upload.upload_track(
        db_session, UploadFile(BytesIO(b"fake-mp3-data"), filename="song.mp3")
    )
    track = await db_session.get(Track, uploaded.id)
    assert track is not None and track.cover_path is not None
    old_cover = tmp_path / track.cover_path
    assert old_cover.exists()

    png = b"\x89PNG\r\n\x1a\nnew-cover"
    updated = await upload.update_upload(
        db_session,
        user,
        uploaded.id,
        title="  New title  ",
        artist="  New artist  ",
        cover=UploadFile(BytesIO(png), filename="cover.png"),
    )

    assert updated.title == "New title"
    assert updated.artist == "New artist"
    assert updated.published_at is None
    assert not old_cover.exists()
    await db_session.refresh(track)
    assert track.cover_path is not None and track.cover_path.endswith(".png")
    new_cover = tmp_path / track.cover_path
    assert new_cover.read_bytes() == png

    without_cover = await upload.update_upload(db_session, user, uploaded.id, remove_cover=True)
    assert without_cover.cover_url is None
    assert not new_cover.exists()

    with pytest.raises(AppError) as exc:
        await upload.update_upload(db_session, user, uploaded.id, title="   ")
    assert exc.value.code == "title_required"


async def test_update_rejects_invalid_cover(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install(monkeypatch, tmp_path)
    monkeypatch.setattr(audio_tags, "extract", lambda path: _tags())
    user = User(email="u@example.com", username="admin", password_hash="x")
    db_session.add(user)
    await db_session.flush()
    uploaded = await upload.upload_track(
        db_session, UploadFile(BytesIO(b"data"), filename="song.mp3")
    )

    with pytest.raises(AppError) as exc:
        await upload.update_upload(
            db_session,
            user,
            uploaded.id,
            cover=UploadFile(BytesIO(b"not an image"), filename="cover.png"),
        )

    assert exc.value.code == "unsupported_cover_type"
