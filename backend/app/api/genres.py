import asyncio
import logging
from typing import Literal

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import String, cast, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors import musicbrainz
from app.connectors.base.policy import sources_for
from app.core.db import database
from app.core.http import data, fail
from app.core.security import current_user
from app.models import Favorite, Track, User
from app.services.library import lock_owner

router = APIRouter()
logger = logging.getLogger(__name__)
batch_lock = asyncio.Lock()
status_field = Track.genre_lookup["status"].as_string()


def eligible(owner: str):
    return (
        Track.user_id == owner,
        Track.source.in_(sources_for("genre_lookup")),
        Track.id.in_(select(Favorite.track_id).where(Favorite.user_id == owner)),
    )


def pending(owner: str):
    return (*eligible(owner), cast(Track.genres, String) == "[]", Track.genre_lookup.is_(None))


@router.get("/analytics/genres/lookup")
async def lookup_status(user: User = Depends(current_user), db: AsyncSession = Depends(database)):
    missing = cast(Track.genres, String) == "[]"
    suggestions = (*eligible(user.id), missing, status_field.in_(("album", "artist")))
    counts = await db.execute(select(status_field, func.count()).where(*eligible(user.id)).group_by(status_field))
    statuses = dict(counts.tuples().all())
    remaining = await db.scalar(select(func.count()).select_from(Track).where(*pending(user.id)))
    rows = (await db.scalars(select(Track).where(*suggestions).order_by(Track.id).limit(10))).all()
    filled = (await db.scalars(select(Track).where(
        *eligible(user.id), status_field.in_(("recording", "accepted"))
    ).order_by(Track.updated_at.desc(), Track.id).limit(10))).all()
    return data({
        "remaining": remaining,
        "filled": statuses.get("recording", 0) + statuses.get("accepted", 0),
        "unmatched": statuses.get("unmatched", 0),
        "suggestion_count": statuses.get("album", 0) + statuses.get("artist", 0),
        "suggestions": [{"id": row.id, "title": row.title, "artist": row.artist, **(row.genre_lookup or {})}
                        for row in rows],
        "recent_filled": [{"id": row.id, "title": row.title, "artist": row.artist, **(row.genre_lookup or {})}
                          for row in filled],
    })


class LookupConsent(BaseModel):
    authorized: Literal[True]


@router.post("/analytics/genres/lookup")
async def fill_genres(
    _body: LookupConsent, user: User = Depends(current_user), db: AsyncSession = Depends(database)
):
    if batch_lock.locked():
        fail(409, "genre_lookup_busy", "已有流派查询正在运行，请稍后继续")
    async with batch_lock:
        owner = user.id
        rows = (await db.execute(select(
            Track.id, Track.title, Track.artist, Track.album, Track.version, Track.duration_ms, Track.isrc
        ).where(*pending(owner)).order_by(Track.id).limit(4))).all()
        await db.rollback()  # Release the connection while waiting on external requests.
        try:
            async with httpx.AsyncClient(
                headers={"User-Agent": "MusicIntelligence/0.1 (local music library genre lookup)"},
                follow_redirects=False, timeout=5,
            ) as client:
                for track_id, *fields in rows:
                    async with asyncio.timeout(12):
                        info = await musicbrainz.lookup(client, musicbrainz.RecordingQuery(*fields))
                    fields_to_save = {"genre_lookup": info}
                    if info["status"] == "recording":
                        fields_to_save["genres"] = info["genres"]
                    await db.execute(update(Track).where(Track.id == track_id, *pending(owner)).values(**fields_to_save))
                    await db.commit()
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError, AttributeError) as error:
            logger.warning("musicbrainz_lookup_failed error=%s", type(error).__name__)
            fail(503, "genre_lookup_unavailable", "MusicBrainz 暂时无法查询。已完成的结果已保留，请稍后继续。")

        remaining = await db.scalar(select(func.count()).select_from(Track).where(*pending(owner)))
        return data({"remaining": remaining})


class SuggestionDecision(BaseModel):
    track_id: str = Field(max_length=36)
    accept: bool


@router.post("/analytics/genres/suggestion")
async def decide_suggestion(
    body: SuggestionDecision, user: User = Depends(current_user), db: AsyncSession = Depends(database)
):
    await lock_owner(db, user.id)
    track = await db.scalar(select(Track).where(Track.id == body.track_id, *eligible(user.id)))
    if not track or track.genres or not track.genre_lookup or track.genre_lookup["status"] not in {"album", "artist"}:
        fail(404, "genre_suggestion_unavailable", "此曲目的流派建议已不可用")
    info = track.genre_lookup
    if body.accept:
        track.genres = info["genres"]
    track.genre_lookup = {**info, "basis": info["status"], "status": "accepted" if body.accept else "dismissed"}
    await db.commit()
    return data({"accepted": body.accept})
