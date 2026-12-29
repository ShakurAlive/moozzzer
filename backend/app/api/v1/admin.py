"""Admin manual-upload endpoints: batch drafts, editing, publication and deletion."""

import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile, status

from app.core.deps import AdminUser, SessionDep
from app.services import upload
from app.services.tracks import TrackOut

router = APIRouter(prefix="/v1/admin", tags=["admin"])


@router.get("/uploads")
async def list_uploads(admin: AdminUser, session: SessionDep) -> list[TrackOut]:
    return await upload.list_admin_uploads(session, admin)


@router.post("/uploads", status_code=status.HTTP_201_CREATED)
async def upload_tracks(
    _admin: AdminUser,
    session: SessionDep,
    files: Annotated[list[UploadFile], File()],
) -> upload.UploadBatchOut:
    return await upload.upload_many(session, files)


@router.patch("/uploads/{track_id}")
async def update_upload(
    admin: AdminUser,
    session: SessionDep,
    track_id: uuid.UUID,
    title: Annotated[str | None, Form()] = None,
    artist: Annotated[str | None, Form()] = None,
    cover: Annotated[UploadFile | None, File()] = None,
    remove_cover: Annotated[bool, Form()] = False,
) -> TrackOut:
    return await upload.update_upload(
        session,
        admin,
        track_id,
        title=title,
        artist=artist,
        cover=cover,
        remove_cover=remove_cover,
    )


@router.post("/uploads/{track_id}/publish")
async def publish_upload(admin: AdminUser, session: SessionDep, track_id: uuid.UUID) -> TrackOut:
    return await upload.publish_upload(session, admin, track_id)


@router.delete("/uploads/{track_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_upload(_admin: AdminUser, session: SessionDep, track_id: uuid.UUID) -> None:
    await upload.delete_upload(session, track_id)
