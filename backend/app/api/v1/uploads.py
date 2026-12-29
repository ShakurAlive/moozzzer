"""Shared catalog of published manual uploads."""

from fastapi import APIRouter

from app.core.deps import CurrentUser, SessionDep
from app.services import library
from app.services.tracks import TrackOut

router = APIRouter(prefix="/v1/uploads", tags=["uploads"])


@router.get("")
async def list_uploads(user: CurrentUser, session: SessionDep) -> list[TrackOut]:
    return await library.list_uploaded(session, user)
