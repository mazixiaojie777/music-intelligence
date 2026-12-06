from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base.policy import sources_for
from app.core.db import database
from app.core.http import data, fail, page
from app.core.security import current_user
from app.models import ExternalIdentifier, Track, User
from app.services.catalog import search
from app.services.duplicates import (
    CLEANUP_SOURCES,
    cleanup_plan,
    duplicate_candidates,
    duplicate_pair,
    merge_duplicates,
)
from app.services.library import count_rows, lock_owner, owned_tracks, track_data

router = APIRouter()


@router.get("/tracks")
async def tracks(
    q: str = Query("", max_length=200),
    source: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(30, ge=1, le=100),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    query = search(user.id, q, source, (*sources_for("analyze"), "candidate"))
    items = (
        await db.scalars(query.order_by(Track.created_at.desc(), Track.id).offset(offset).limit(limit))
    ).all()
    return page([track_data(track) for track in items], await count_rows(db, query), offset, limit)


@router.get("/tracks/{track_id}")
async def track_detail(
    track_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(database)
):
    track = (await owned_tracks(db, user.id, [track_id]))[0]
    identifiers = (
        await db.execute(
            select(ExternalIdentifier.namespace, ExternalIdentifier.value).where(
                ExternalIdentifier.user_id == user.id,
                ExternalIdentifier.track_id == track_id,
            )
        )
    ).all()
    return data(
        {**track_data(track), "identifiers": [{"namespace": n, "value": v} for n, v in identifiers]}
    )


@router.get("/tracks/{track_id}/duplicates")
async def preview_duplicates(
    track_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(database)
):
    track = (await owned_tracks(db, user.id, [track_id]))[0]
    if track.source not in CLEANUP_SOURCES:
        fail(422, "duplicate_source", "此来源暂不支持清理重复曲目")
    candidates = await db.scalars(duplicate_candidates(track).order_by(Track.created_at, Track.id))
    return data([track_data(candidate) for candidate in candidates if duplicate_pair(track, candidate)])


class DuplicateCleanup(BaseModel):
    remove_id: str = Field(min_length=1, max_length=36)
    confirmed: Literal[True]


@router.post("/tracks/{track_id}/duplicates")
async def cleanup_duplicate(
    track_id: str,
    body: DuplicateCleanup,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    await lock_owner(db, user.id)
    keep, remove = await owned_tracks(db, user.id, [track_id, body.remove_id])
    if not duplicate_pair(keep, remove):
        fail(409, "not_duplicate", "这两条记录的来源或录音信息不一致，请重新检查")
    await merge_duplicates(db, user.id, {remove.id: keep})
    await db.commit()
    return data({"kept_id": keep.id, "removed_id": remove.id})


class BulkCleanup(BaseModel):
    token: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirmed: Literal[True]


@router.get("/tracks/duplicates/bulk")
async def preview_bulk_cleanup(user: User = Depends(current_user), db: AsyncSession = Depends(database)):
    plan, _ = await cleanup_plan(db, user.id)
    return data(plan)


@router.post("/tracks/duplicates/bulk")
async def cleanup_all_duplicates(
    body: BulkCleanup, user: User = Depends(current_user), db: AsyncSession = Depends(database)
):
    await lock_owner(db, user.id)
    plan, replacements = await cleanup_plan(db, user.id)
    if plan["token"] != body.token:
        fail(409, "duplicate_plan_changed", "曲库已更新，请重新预览再确认")
    await merge_duplicates(db, user.id, replacements)
    await db.commit()
    return data({"count": len(replacements)})


async def grouped(db, owner, kind, q, offset, limit):
    grouped_by = Track.artist_key if kind == "artists" else func.lower(Track.album)
    filters = [Track.user_id == owner, Track.source.in_(sources_for("analyze"))]
    columns = (
        (func.min(Track.artist), func.count())
        if kind == "artists"
        else (
            func.min(Track.album),
            func.count(),
        )
    )
    grouping = [grouped_by] if kind == "artists" else [grouped_by, Track.artist_key]
    if kind == "albums":
        filters.append(Track.album.is_not(None))
    if q:
        filters.append(grouped_by.contains(q.casefold(), autoescape=True))
    query = (
        select(func.min(Track.id), *columns, func.min(Track.artist)).where(*filters).group_by(*grouping)
    )
    rows = (
        await db.execute(
            query.order_by(func.count().desc(), func.min(Track.id)).offset(offset).limit(limit)
        )
    ).all()
    return page(
        [
            {"id": id_, "name": name, "count": count, "artist": artist}
            for id_, name, count, artist in rows
        ],
        await count_rows(db, query),
        offset,
        limit,
    )


@router.get("/artists")
async def artists(
    q: str = Query("", max_length=200),
    offset: int = Query(0, ge=0),
    limit: int = Query(30, ge=1, le=100),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    return await grouped(db, user.id, "artists", q, offset, limit)


@router.get("/albums")
async def albums(
    q: str = Query("", max_length=200),
    offset: int = Query(0, ge=0),
    limit: int = Query(30, ge=1, le=100),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    return await grouped(db, user.id, "albums", q, offset, limit)


async def grouped_detail(db, owner, track_id, album, offset, limit):
    anchor = (await owned_tracks(db, owner, [track_id]))[0]
    query = search(owner).where(Track.artist_key == anchor.artist_key)
    if album:
        query = query.where(func.lower(Track.album) == (anchor.album or "").lower())
    rows = (await db.scalars(query.order_by(Track.title, Track.id).offset(offset).limit(limit))).all()
    return page([track_data(track) for track in rows], await count_rows(db, query), offset, limit)


@router.get("/artists/{track_id}")
async def artist_detail(
    track_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(30, ge=1, le=100),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    return await grouped_detail(db, user.id, track_id, False, offset, limit)


@router.get("/albums/{track_id}")
async def album_detail(
    track_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(30, ge=1, le=100),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    return await grouped_detail(db, user.id, track_id, True, offset, limit)
