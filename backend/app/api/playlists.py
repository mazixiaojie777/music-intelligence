from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base.policy import require
from app.core.db import database
from app.core.http import data, fail, page
from app.core.security import current_user
from app.models import Change, ExternalIdentifier, Playlist, PlaylistTrack, Snapshot, User, now
from app.services.library import (
    MAX_PLAYLIST_TRACKS,
    count_rows,
    lock_owner,
    owned_playlist,
    owned_tracks,
    playlist_data,
    playlist_tracks,
    set_playlist_tracks,
    track_data,
)

router = APIRouter()


class PlaylistFields(BaseModel):
    name: str = Field(max_length=180, min_length=1, pattern=r"\S")
    category: str = Field(default="", max_length=80)
    description: str = Field(default="", max_length=1000)
    track_ids: list[str] = Field(default_factory=list, max_length=MAX_PLAYLIST_TRACKS)


class PlaylistPatch(BaseModel):
    name: str | None = Field(default=None, max_length=180, min_length=1, pattern=r"\S")
    category: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=1000)
    track_ids: list[str] | None = Field(default=None, max_length=MAX_PLAYLIST_TRACKS)


class PlaylistAppend(BaseModel):
    track_id: str = Field(max_length=36)


@router.get("/playlists")
async def list_playlists(
    q: str = Query("", max_length=180),
    source: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(30, ge=1, le=100),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    base = select(Playlist).where(Playlist.user_id == user.id, Playlist.deleted_at.is_(None))
    if q:
        base = base.where(
            func.lower(Playlist.name).contains(q.lower(), autoescape=True)
            | func.lower(Playlist.category).contains(q.lower(), autoescape=True)
        )
    if source:
        base = base.where(Playlist.source == source)
    total = await count_rows(db, base)
    count = (
        select(func.count())
        .where(PlaylistTrack.playlist_id == Playlist.id, PlaylistTrack.user_id == user.id)
        .scalar_subquery()
    )
    rows = (
        await db.execute(
            base.add_columns(count)
            .order_by(
                Playlist.created_at.desc(),
                Playlist.id,
            )
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return page([playlist_data(playlist, size) for playlist, size in rows], total, offset, limit)


def validate_playlist_sources(playlist: Playlist, tracks):
    for track in tracks:
        if (
            track.source == "spotify_snapshot"
            and playlist.source != track.source
            or track.source == "candidate"
            and playlist.source != "local"
            or playlist.source == "spotify_snapshot"
            and track.source != playlist.source
        ):
            fail(403, "playlist_source_denied", "该来源曲目无法加入此歌单")


@router.post("/playlists", status_code=201)
async def create_playlist(
    body: PlaylistFields, user: User = Depends(current_user), db: AsyncSession = Depends(database)
):
    await lock_owner(db, user.id)
    tracks = await owned_tracks(db, user.id, body.track_ids)
    playlist = Playlist(
        user_id=user.id,
        name=body.name.strip(),
        source="local",
        description=body.description.strip(),
        category=body.category.strip(),
    )
    validate_playlist_sources(playlist, tracks)
    db.add(playlist)
    await db.flush()
    await set_playlist_tracks(db, playlist, tracks)
    await db.commit()
    return data(playlist_data(playlist, len(tracks)))


@router.get("/playlists/{playlist_id}")
async def detail(
    playlist_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(database)
):
    playlist = await owned_playlist(db, user.id, playlist_id)
    tracks = await playlist_tracks(db, playlist)
    return data({**playlist_data(playlist, len(tracks)), "tracks": [track_data(t) for t in tracks]})


@router.patch("/playlists/{playlist_id}")
async def edit(
    playlist_id: str,
    body: PlaylistPatch,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    await lock_owner(db, user.id)
    playlist = await owned_playlist(db, user.id, playlist_id)
    for name in ("name", "category", "description"):
        if (value := getattr(body, name)) is not None:
            setattr(playlist, name, value.strip())
    tracks = await (
        playlist_tracks(db, playlist)
        if body.track_ids is None
        else owned_tracks(db, user.id, body.track_ids)
    )
    validate_playlist_sources(playlist, tracks)
    change = await set_playlist_tracks(db, playlist, tracks)
    await db.commit()
    return data({**playlist_data(playlist, len(tracks)), "change": change})


@router.delete("/playlists/{playlist_id}")
async def remove(
    playlist_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(database)
):
    await lock_owner(db, user.id)
    playlist = await owned_playlist(db, user.id, playlist_id)
    playlist.deleted_at = now()
    await db.commit()
    return data({"deleted": True})


@router.post("/playlists/{playlist_id}/tracks")
async def append_track(
    playlist_id: str,
    body: PlaylistAppend,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    await lock_owner(db, user.id)
    playlist = await owned_playlist(db, user.id, playlist_id)
    track = (await owned_tracks(db, user.id, [body.track_id]))[0]
    validate_playlist_sources(playlist, [track])
    tracks = await playlist_tracks(db, playlist)
    if any(item.id == track.id for item in tracks):
        return data({"added": False})
    if len(tracks) == MAX_PLAYLIST_TRACKS:
        fail(422, "playlist_too_large", "歌单已达到 2000 首曲目的上限")
    await set_playlist_tracks(db, playlist, [*tracks, track])
    await db.commit()
    return data({"added": True})


@router.get("/playlists/{playlist_id}/snapshots")
async def snapshots(
    playlist_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    await owned_playlist(db, user.id, playlist_id)
    base = select(Snapshot).where(Snapshot.user_id == user.id, Snapshot.playlist_id == playlist_id)
    rows = (await db.scalars(base.order_by(Snapshot.sequence.desc()).offset(offset).limit(limit))).all()
    items = [
        {
            "id": row.id,
            "sequence": row.sequence,
            "created_at": row.created_at,
            "track_count": len(row.state["tracks"]),
        }
        for row in rows
    ]
    return page(items, await count_rows(db, base), offset, limit)


@router.get("/playlists/{playlist_id}/snapshots/{snapshot_id}")
async def snapshot_detail(
    playlist_id: str,
    snapshot_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    await owned_playlist(db, user.id, playlist_id)
    row = await owned_snapshot(db, user.id, playlist_id, snapshot_id)
    return data({"id": row.id, "sequence": row.sequence, "state": row.state})


async def owned_snapshot(db, owner, playlist_id, snapshot_id):
    row = await db.scalar(
        select(Snapshot).where(
            Snapshot.id == snapshot_id,
            Snapshot.playlist_id == playlist_id,
            Snapshot.user_id == owner,
        )
    )
    if row is None:
        fail(404, "snapshot_not_found", "未找到歌单版本")
    return row


@router.post("/playlists/{playlist_id}/snapshots/{snapshot_id}/restore")
async def restore(
    playlist_id: str,
    snapshot_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    await lock_owner(db, user.id)
    playlist = await owned_playlist(db, user.id, playlist_id)
    row = await owned_snapshot(db, user.id, playlist_id, snapshot_id)
    for field in ("name", "category", "description", "source_url"):
        setattr(playlist, field, row.state[field])
    tracks = await owned_tracks(db, user.id, [track["id"] for track in row.state["tracks"]])
    change = await set_playlist_tracks(db, playlist, tracks)
    await db.commit()
    return data({**playlist_data(playlist, len(tracks)), "change": change})


async def recent_changes(db: AsyncSession, owner: str, playlist_id: str | None, offset: int, limit: int):
    base = (
        select(Change, Playlist.name)
        .join(Playlist)
        .where(
            Change.user_id == owner,
            Playlist.user_id == owner,
            Playlist.deleted_at.is_(None),
        )
    )
    if playlist_id:
        base = base.where(Change.playlist_id == playlist_id)
    rows = (
        await db.execute(base.order_by(Change.created_at.desc(), Change.id).offset(offset).limit(limit))
    ).all()
    return (
        [
            {
                "id": row.id,
                "playlist_id": row.playlist_id,
                "playlist": name,
                "created_at": row.created_at,
                **row.detail,
            }
            for row, name in rows
        ],
        await count_rows(db, base),
    )


@router.get("/playlists/{playlist_id}/changes")
@router.get("/notifications")
async def changes(
    playlist_id: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    if playlist_id:
        await owned_playlist(db, user.id, playlist_id)
    items, total = await recent_changes(db, user.id, playlist_id, offset, limit)
    return page(items, total, offset, limit)


@router.get("/playlists/{playlist_id}/export")
async def export(
    playlist_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(database)
):
    playlist = await owned_playlist(db, user.id, playlist_id)
    require(playlist.source, "export")
    tracks = await playlist_tracks(db, playlist)
    for track in tracks:
        require(track.source, "export")
    ids = (
        await db.execute(
            select(ExternalIdentifier.track_id, ExternalIdentifier.value)
            .where(
                ExternalIdentifier.user_id == user.id,
                ExternalIdentifier.track_id.in_({t.id for t in tracks}),
                ExternalIdentifier.namespace == ExternalIdentifier.source,
            )
            .order_by(ExternalIdentifier.created_at.desc())
        )
    ).all()
    mapping = {identifier: value for identifier, value in ids}
    fields = (
        "title",
        "artist",
        "album",
        "version",
        "isrc",
        "mbid",
        "duration_ms",
        "release_date",
        "language",
        "tags",
        "genres",
        "source",
    )
    return JSONResponse(
        {
            "name": playlist.name,
            "source": playlist.source,
            "source_url": playlist.source_url,
            "category": playlist.category,
            "description": playlist.description,
            "tracks": [
                {
                    **{field: getattr(track, field) for field in fields},
                    "external_id": mapping.get(track.id),
                }
                for track in tracks
            ],
        },
        headers={"Content-Disposition": "attachment; filename=playlist.json"},
    )
