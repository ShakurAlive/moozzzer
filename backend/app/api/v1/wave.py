"""The first "Моя волна" feed: new releases published by administrators."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.core.deps import CurrentUser, SessionDep
from app.services import library
from app.services.tracks import TrackOut

router = APIRouter(prefix="/v1/wave", tags=["wave"])


@router.get("/new-releases")
async def new_releases(
    user: CurrentUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[TrackOut]:
    return await library.list_new_releases(session, user, limit=limit)
