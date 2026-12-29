"""API tests for manual upload drafts, publication, shared catalog and likes."""

import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, text

from app.core.config import Settings
from app.core.security import create_access_token
from app.db.enums import UserRole
from app.db.models import PlaylistTrack, Track, User, UserLibrary
from app.db.session import SessionLocal, engine
from app.services import audio_tags, media, upload
from app.services import auth as auth_service
from app.services.audio_tags import AudioTags
from app.services.auth import NewUser

PASSWORD = "correct horse battery"


def unique() -> str:
    return uuid.uuid4().hex[:10]


@pytest.fixture(autouse=True)
async def truncate() -> AsyncIterator[None]:
    yield
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE listen_events, playlist_tracks, playlists, user_library, "
                "tracks, refresh_tokens, invites, users CASCADE"
            )
        )


async def create_user(role: UserRole = UserRole.ADMIN) -> User:
    async with SessionLocal() as session:
        user = await auth_service.create_user(
            session,
            NewUser(email=f"{unique()}@example.com", username=f"u{unique()}", password=PASSWORD),
            role=role,
        )
        await session.commit()
    return user


def bearer(user_id: uuid.UUID) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


def _install_storage(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    settings = Settings(media_signing_secret="s" * 32, media_root=str(root))
    monkeypatch.setattr(upload, "get_settings", lambda: settings)
    monkeypatch.setattr(media, "get_settings", lambda: settings)


def _tags(**overrides: object) -> AudioTags:
    defaults: dict[str, object] = {
        "title": "Tagged song",
        "artist": "Tagged artist",
        "album": "Tagged album",
        "duration_ms": 180_000,
        "bitrate_kbps": 256,
        "codec": "mp3",
        "cover_bytes": None,
        "cover_mime": None,
    }
    return AudioTags(**(defaults | overrides))


def _fake_extract(path: Path) -> AudioTags:
    if path.suffix.lower() != ".mp3":
        raise ValueError("unrecognized audio format")
    return _tags()


async def test_batch_drafts_are_private_then_published_liked_and_in_wave(
    client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_storage(monkeypatch, tmp_path)
    monkeypatch.setattr(audio_tags, "extract", _fake_extract)
    admin, member = await create_user(UserRole.ADMIN), await create_user(UserRole.MEMBER)
    admin_headers, member_headers = bearer(admin.id), bearer(member.id)

    uploaded = await client.post(
        "/api/v1/admin/uploads",
        headers=admin_headers,
        files=[
            ("files", ("first.mp3", b"first-audio", "audio/mpeg")),
            ("files", ("second.mp3", b"second-audio", "audio/mpeg")),
        ],
    )
    assert uploaded.status_code == 201
    payload = uploaded.json()
    assert payload["errors"] == []
    assert [item["published_at"] for item in payload["uploaded"]] == [None, None]
    assert [item["liked"] for item in payload["uploaded"]] == [False, False]
    first_id, second_id = (item["id"] for item in payload["uploaded"])

    # Drafts are visible to admins, but not to regular users in any public feed.
    admin_list = await client.get("/api/v1/admin/uploads", headers=admin_headers)
    assert admin_list.status_code == 200
    assert {item["id"] for item in admin_list.json()} == {first_id, second_id}
    assert (await client.get("/api/v1/uploads", headers=member_headers)).json() == []
    assert (await client.get("/api/v1/wave/new-releases", headers=member_headers)).json() == []
    draft_like = await client.put(f"/api/v1/library/{first_id}", headers=member_headers)
    assert draft_like.status_code == 404
    assert draft_like.json() == {"detail": "track_not_found"}

    first_publish = await client.post(
        f"/api/v1/admin/uploads/{first_id}/publish", headers=admin_headers
    )
    assert first_publish.status_code == 200
    assert first_publish.json()["published_at"] is not None

    shared = (await client.get("/api/v1/uploads", headers=member_headers)).json()
    wave = (await client.get("/api/v1/wave/new-releases", headers=member_headers)).json()
    assert [item["id"] for item in shared] == [first_id]
    assert [item["id"] for item in wave] == [first_id]
    assert shared[0]["liked"] is False
    assert wave[0]["liked"] is False

    like = await client.put(f"/api/v1/library/{first_id}", headers=member_headers)
    assert like.status_code == 204
    shared = (await client.get("/api/v1/uploads", headers=member_headers)).json()
    wave = (await client.get("/api/v1/wave/new-releases", headers=member_headers)).json()
    assert shared[0]["liked"] is True
    assert wave[0]["liked"] is True
    personal = (await client.get("/api/v1/library", headers=member_headers)).json()
    assert [item["id"] for item in personal] == [first_id]
    assert personal[0]["liked"] is True

    # Removing the personal like does not remove a published upload from the shared catalog.
    unlike = await client.delete(f"/api/v1/library/{first_id}", headers=member_headers)
    assert unlike.status_code == 204
    shared = (await client.get("/api/v1/uploads", headers=member_headers)).json()
    assert [item["id"] for item in shared] == [first_id]
    assert shared[0]["liked"] is False
    assert (await client.get("/api/v1/library", headers=member_headers)).json() == []

    second_publish = await client.post(
        f"/api/v1/admin/uploads/{second_id}/publish", headers=admin_headers
    )
    assert second_publish.status_code == 200
    shared = (await client.get("/api/v1/uploads", headers=member_headers)).json()
    wave = (await client.get("/api/v1/wave/new-releases", headers=member_headers)).json()
    assert [item["id"] for item in shared] == [second_id, first_id]
    assert [item["id"] for item in wave] == [second_id, first_id]


async def test_batch_returns_per_file_errors_and_admin_routes_are_protected(
    client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_storage(monkeypatch, tmp_path)
    monkeypatch.setattr(audio_tags, "extract", _fake_extract)
    admin, member = await create_user(UserRole.ADMIN), await create_user(UserRole.MEMBER)
    admin_headers, member_headers = bearer(admin.id), bearer(member.id)

    batch = await client.post(
        "/api/v1/admin/uploads",
        headers=admin_headers,
        files=[
            ("files", ("good.mp3", b"good", "audio/mpeg")),
            ("files", ("bad.txt", b"bad", "text/plain")),
        ],
    )
    assert batch.status_code == 201
    payload = batch.json()
    assert len(payload["uploaded"]) == 1
    assert payload["errors"] == [{"filename": "bad.txt", "code": "unsupported_media_type"}]
    track_id = payload["uploaded"][0]["id"]

    too_many = await client.post(
        "/api/v1/admin/uploads",
        headers=admin_headers,
        files=[("files", (f"x{i}.mp3", b"x", "audio/mpeg")) for i in range(21)],
    )
    assert too_many.status_code == 400
    assert too_many.json() == {"detail": "too_many_files"}

    assert (await client.get("/api/v1/uploads")).status_code == 401
    assert (await client.get("/api/v1/wave/new-releases")).status_code == 401
    assert (await client.get("/api/v1/admin/uploads", headers=member_headers)).status_code == 403
    assert (
        await client.post(
            "/api/v1/admin/uploads",
            headers=member_headers,
            files=[("files", ("x.mp3", b"x", "audio/mpeg"))],
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/admin/uploads/{track_id}", headers=member_headers, data={"title": "x"}
        )
    ).status_code == 403
    assert (
        await client.post(f"/api/v1/admin/uploads/{track_id}/publish", headers=member_headers)
    ).status_code == 403
    assert (
        await client.delete(f"/api/v1/admin/uploads/{track_id}", headers=member_headers)
    ).status_code == 403


async def test_admin_edits_published_upload_and_delete_cleans_references_and_files(
    client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_storage(monkeypatch, tmp_path)
    monkeypatch.setattr(
        audio_tags,
        "extract",
        lambda path: _tags(cover_bytes=b"\xff\xd8\xffold-jpeg", cover_mime="image/jpeg"),
    )
    admin, member = await create_user(UserRole.ADMIN), await create_user(UserRole.MEMBER)
    admin_headers, member_headers = bearer(admin.id), bearer(member.id)

    batch = await client.post(
        "/api/v1/admin/uploads",
        headers=admin_headers,
        files=[("files", ("song.mp3", b"fake-mp3-data", "audio/mpeg"))],
    )
    assert batch.status_code == 201
    track_id = batch.json()["uploaded"][0]["id"]
    async with SessionLocal() as session:
        row = await session.get(Track, uuid.UUID(track_id))
        assert row is not None and row.cover_path is not None and row.file_path is not None
        audio_path, old_cover_path = tmp_path / row.file_path, tmp_path / row.cover_path
    assert audio_path.exists() and old_cover_path.exists()

    png = b"\x89PNG\r\n\x1a\nnew-png-cover"
    edited = await client.patch(
        f"/api/v1/admin/uploads/{track_id}",
        headers=admin_headers,
        data={"title": "  Edited title  ", "artist": "  Edited artist  "},
        files={"cover": ("new-cover.png", png, "image/png")},
    )
    assert edited.status_code == 200
    edited_json = edited.json()
    assert edited_json["title"] == "Edited title"
    assert edited_json["artist"] == "Edited artist"
    assert edited_json["cover_url"] is not None
    assert not old_cover_path.exists()
    async with SessionLocal() as session:
        row = await session.get(Track, uuid.UUID(track_id))
        assert row is not None and row.cover_path is not None
        new_cover_path = tmp_path / row.cover_path
    assert new_cover_path.suffix == ".png" and new_cover_path.read_bytes() == png

    invalid = await client.patch(
        f"/api/v1/admin/uploads/{track_id}", headers=admin_headers, data={"title": "   "}
    )
    assert invalid.status_code == 422
    assert invalid.json() == {"detail": "title_required"}

    published = await client.post(
        f"/api/v1/admin/uploads/{track_id}/publish", headers=admin_headers
    )
    assert published.status_code == 200
    assert published.json()["published_at"] is not None

    # Editing after publication is reflected immediately in the public catalog.
    renamed = await client.patch(
        f"/api/v1/admin/uploads/{track_id}",
        headers=admin_headers,
        data={"title": "Final title"},
    )
    assert renamed.status_code == 200
    public = (await client.get("/api/v1/uploads", headers=member_headers)).json()
    assert public[0]["title"] == "Final title"

    removed_cover = await client.patch(
        f"/api/v1/admin/uploads/{track_id}",
        headers=admin_headers,
        data={"remove_cover": "true"},
    )
    assert removed_cover.status_code == 200
    assert removed_cover.json()["cover_url"] is None
    assert not new_cover_path.exists()

    assert (
        await client.put(f"/api/v1/library/{track_id}", headers=member_headers)
    ).status_code == 204
    playlist = await client.post("/api/v1/playlists", headers=member_headers, json={"name": "Mix"})
    playlist_id = playlist.json()["id"]
    assert (
        await client.put(
            f"/api/v1/playlists/{playlist_id}/tracks/{track_id}", headers=member_headers
        )
    ).status_code == 204

    deleted = await client.delete(f"/api/v1/admin/uploads/{track_id}", headers=admin_headers)
    assert deleted.status_code == 204
    assert (await client.get("/api/v1/uploads", headers=member_headers)).json() == []
    assert (await client.get("/api/v1/library", headers=member_headers)).json() == []
    playlist_detail = await client.get(f"/api/v1/playlists/{playlist_id}", headers=member_headers)
    assert playlist_detail.status_code == 200
    assert playlist_detail.json()["tracks"] == []
    assert not audio_path.exists()
    async with SessionLocal() as session:
        assert await session.get(Track, uuid.UUID(track_id)) is None
        assert await session.scalar(select(func.count()).select_from(UserLibrary)) == 0
        assert await session.scalar(select(func.count()).select_from(PlaylistTrack)) == 0
