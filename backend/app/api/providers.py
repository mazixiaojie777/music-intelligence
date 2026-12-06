from dataclasses import asdict

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base.policy import POLICY
from app.core.config import settings
from app.core.db import database
from app.core.http import data, page
from app.core.security import current_user
from app.models import SyncJob, Track, User
from app.services.library import count_rows

router = APIRouter()


@router.get("/providers")
async def providers(_user: User = Depends(current_user)):
    return data({key: asdict(value) for key, value in POLICY.items()})


@router.get("/providers/status")
async def status(user: User = Depends(current_user), db: AsyncSession = Depends(database)):
    rows = (
        await db.execute(
            select(Track.source, func.count())
            .where(
                Track.user_id == user.id,
            )
            .group_by(Track.source)
        )
    ).all()
    groups = {source: count for source, count in rows}
    return data(
        {
            "netease": {
                "mode": "file",
                "tracks": groups.get("netease", 0),
                "link_import_enabled": settings.netease_link_import_enabled,
            },
            "local": {"mode": "file", "tracks": groups.get("local", 0)},
            "candidate": {"mode": "file", "tracks": groups.get("candidate", 0)},
            "spotify_snapshot": {"mode": "manual", "tracks": groups.get("spotify_snapshot", 0)},
        }
    )


@router.get("/providers/sync-history")
async def history(
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    query = select(SyncJob).where(
        SyncJob.user_id == user.id, SyncJob.action.in_(("file_import", "link_import"))
    )
    rows = (
        await db.scalars(
            query.order_by(SyncJob.created_at.desc(), SyncJob.id).offset(offset).limit(limit)
        )
    ).all()
    return page(
        [
            {
                key: getattr(row, key)
                for key in ("id", "source", "action", "status", "detail", "created_at")
            }
            for row in rows
        ],
        await count_rows(db, query),
        offset,
        limit,
    )
