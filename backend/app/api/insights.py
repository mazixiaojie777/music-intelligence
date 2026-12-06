from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.metrics import period, statistics
from app.api.playlists import recent_changes
from app.connectors.base.policy import sources_for
from app.core.db import database
from app.core.http import data, fail
from app.core.security import current_user
from app.models import Feedback, User
from app.recommendation.engine import recommend
from app.services.library import lock_owner, owned_tracks

router = APIRouter()
Granularity = Literal["day", "week", "month", "year"]


@router.get("/analytics/overview")
@router.get("/analytics/profile")
@router.get("/analytics/artists")
@router.get("/analytics/albums")
@router.get("/analytics/genres")
@router.get("/analytics/timeline")
async def analytics(
    dates: tuple = Depends(period),
    source: str | None = None,
    granularity: Granularity = "month",
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    if source and source not in sources_for("analyze"):
        fail(422, "invalid_analytics_source", "请选择支持分析的数据来源")
    result = await statistics(db, user.id, dates, source, granularity)
    result["recent_changes"] = (await recent_changes(db, user.id, None, 0, 5))[0]
    return data(result)


@router.get("/recommendations")
async def recommendations(
    q: str = Query("", max_length=200),
    genre: str = Query("", max_length=80),
    decade: str = Query("", pattern=r"^(?:[0-9]{3}0s)?$"),
    limit: int = Query(20, ge=1, le=100),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    return data(await recommend(db, user.id, limit, term=q, genre=genre, decade=decade))


class FeedbackBody(BaseModel):
    track_id: str = Field(max_length=36)
    action: Literal["like", "dislike", "saved", "heard", "dismiss"]


@router.post("/recommendations/feedback")
async def feedback(
    body: FeedbackBody, user: User = Depends(current_user), db: AsyncSession = Depends(database)
):
    await lock_owner(db, user.id)
    track = (await owned_tracks(db, user.id, [body.track_id]))[0]
    if track.source != "candidate":
        fail(422, "invalid_candidate", "反馈仅可用于授权候选库曲目")
    row = await db.scalar(
        select(Feedback).where(Feedback.user_id == user.id, Feedback.track_id == track.id)
    )
    if row is None:
        row = Feedback(user_id=user.id, track_id=track.id)
        db.add(row)
    row.action = body.action
    await db.commit()
    return data({"track_id": track.id, "action": body.action})


Metric = Literal["artists", "albums", "genres", "languages", "decades", "timeline", "counts", "sources"]


class ResearchQuery(BaseModel):
    start: date | None = None
    end: date | None = None
    baseline_start: date | None = None
    baseline_end: date | None = None
    source: Literal["local", "netease"] | None = None
    compare_source: Literal["local", "netease"] | None = None
    entity_dimension: Literal["artist", "album", "genre"] | None = None
    entity_left: str | None = Field(default=None, max_length=250, pattern=r"\S")
    entity_right: str | None = Field(default=None, max_length=250, pattern=r"\S")
    granularity: Granularity = "month"
    metrics: list[Metric] = Field(default=["artists", "genres", "timeline"], min_length=1, max_length=8)
    playlists: list[str] = Field(default_factory=list, max_length=4)
