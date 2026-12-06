import csv
import io
import json

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.metrics import period, playlist_metrics, statistics
from app.api.auth import profile
from app.api.insights import ResearchQuery
from app.connectors.base.policy import sources_for
from app.core.db import database
from app.core.http import data, fail, page
from app.core.security import current_user
from app.models import (
    Conversation,
    Favorite,
    Listen,
    Message,
    Playlist,
    Report,
    ResearchRun,
    Track,
    User,
)
from app.services.library import count_rows, owned_playlist, playlist_data, playlist_tracks, track_data

router = APIRouter()


@router.post("/research/query", status_code=201)
async def query(
    body: ResearchQuery, user: User = Depends(current_user), db: AsyncSession = Depends(database)
):
    dates = period(body.start, body.end)
    stats = await statistics(db, user.id, dates, body.source, body.granularity)
    comparison = None
    if body.compare_source or body.baseline_start or body.baseline_end:
        baseline = period(body.baseline_start, body.baseline_end)
        if baseline == (None, None):
            baseline = dates
        comparison = await statistics(
            db, user.id, baseline, body.compare_source or body.source, body.granularity
        )
    entities = []
    if body.entity_dimension or body.entity_left or body.entity_right:
        if not (body.entity_dimension and body.entity_left and body.entity_right):
            fail(422, "incomplete_entity_comparison", "比较实体时需要类型和两个名称")
        for label in (body.entity_left, body.entity_right):
            entity_stats = await statistics(
                db,
                user.id,
                dates,
                body.source,
                body.granularity,
                entity=(body.entity_dimension, label.strip()),
            )
            entities.append(
                {
                    "name": label.strip(),
                    "dimension": body.entity_dimension,
                    "metrics": {key: entity_stats[key] for key in body.metrics},
                }
            )
    playlists = []
    for identifier in dict.fromkeys(body.playlists):
        playlist = await owned_playlist(db, user.id, identifier)
        if playlist.source not in sources_for("analyze"):
            fail(403, "source_policy_denied", "歌单来源未开放通用分析")
        playlists.append(await playlist_metrics(db, playlist, sources_for("analyze")))
    result = {
        "metrics": {key: stats[key] for key in body.metrics},
        "comparison": None if comparison is None else {key: comparison[key] for key in body.metrics},
        "playlists": playlists,
        "entities": entities,
        "coverage": stats["coverage"],
        "sources": stats["sources"],
    }
    row = ResearchRun(user_id=user.id, parameters=body.model_dump(mode="json"), result=result)
    db.add(row)
    await db.commit()
    return data({"id": row.id, "parameters": row.parameters, "result": result})


@router.get("/research/history")
async def history(
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    base = select(ResearchRun).where(ResearchRun.user_id == user.id)
    rows = (
        await db.scalars(
            base.order_by(ResearchRun.created_at.desc(), ResearchRun.id).offset(offset).limit(limit)
        )
    ).all()
    return page(
        [
            {
                "id": row.id,
                "parameters": row.parameters,
                "result": row.result,
                "created_at": row.created_at,
            }
            for row in rows
        ],
        await count_rows(db, base),
        offset,
        limit,
    )


class Export(BaseModel):
    run_id: str = Field(max_length=36)


@router.post("/research/export")
async def export(body: Export, user: User = Depends(current_user), db: AsyncSession = Depends(database)):
    run = await db.scalar(
        select(ResearchRun).where(
            ResearchRun.id == body.run_id,
            ResearchRun.user_id == user.id,
        )
    )
    if run is None:
        fail(404, "research_not_found", "未找到分析方案")
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["section", "metric", "observation"])
    for section in ("metrics", "comparison"):
        for metric, payload in (run.result.get(section) or {}).items():
            for item in payload if isinstance(payload, list) else [payload]:
                writer.writerow([section, metric, json.dumps(item, ensure_ascii=False)])
    for item in run.result["playlists"]:
        writer.writerow(["playlists", "playlist", json.dumps(item, ensure_ascii=False)])
    for item in run.result.get("entities", []):
        writer.writerow(["entities", item["dimension"], json.dumps(item, ensure_ascii=False)])
    return Response(
        output.getvalue().encode("utf-8-sig"),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=music-research.csv"},
    )


@router.get("/users/me/export")
async def account_export(user: User = Depends(current_user), db: AsyncSession = Depends(database)):
    allowed = sources_for("export")
    rows = (
        await db.scalars(select(Track).where(Track.user_id == user.id, Track.source.in_(allowed)))
    ).all()
    ids = select(Track.id).where(Track.user_id == user.id, Track.source.in_(allowed))
    favorites = (
        await db.scalars(
            select(Favorite).where(
                Favorite.user_id == user.id,
                Favorite.track_id.in_(ids),
            )
        )
    ).all()
    listens = (
        await db.scalars(
            select(Listen).where(
                Listen.user_id == user.id,
                Listen.track_id.in_(ids),
            )
        )
    ).all()
    playlist_rows = (
        await db.scalars(
            select(Playlist).where(
                Playlist.user_id == user.id,
                Playlist.source.in_(allowed),
                Playlist.deleted_at.is_(None),
            )
        )
    ).all()
    playlists = []
    for playlist in playlist_rows:
        tracks = [t.id for t in await playlist_tracks(db, playlist) if t.source in allowed]
        playlists.append({**playlist_data(playlist, len(tracks)), "track_ids": tracks})
    conversations = (await db.scalars(select(Conversation).where(Conversation.user_id == user.id))).all()
    messages = (
        await db.scalars(select(Message).where(Message.user_id == user.id).order_by(Message.created_at))
    ).all()
    reports = (await db.scalars(select(Report).where(Report.user_id == user.id))).all()
    payload = {
        "profile": profile(user),
        "tracks": [track_data(track) for track in rows],
        "favorites": [{"track_id": f.track_id, "collected_at": f.created_at} for f in favorites],
        "listens": [{"track_id": item.track_id, "played_at": item.played_at} for item in listens],
        "playlists": playlists,
        "conversations": [{"id": item.id, "title": item.title} for item in conversations],
        "messages": [
            {
                "conversation_id": item.conversation_id,
                "role": item.role,
                "content": item.content,
                "evidence": item.evidence,
            }
            for item in messages
        ],
        "reports": [{"title": item.title, "markdown": item.markdown} for item in reports],
    }
    from fastapi.encoders import jsonable_encoder

    return Response(
        json.dumps(jsonable_encoder(payload), ensure_ascii=False),
        media_type="application/json",
        headers={"Content-Disposition": "attachment; filename=music-account.json"},
    )
