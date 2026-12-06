from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base.policy import require
from app.connectors.netease.files import ImportHints, ParsedImport, parse
from app.connectors.netease.links import playlist_link
from app.connectors.netease.public import read_public_playlist
from app.core.config import settings
from app.core.db import database
from app.core.http import data, fail
from app.core.security import current_user
from app.models import (
    Favorite,
    ImportPreview,
    Listen,
    Playlist,
    SyncJob,
    Track,
    User,
    now,
)
from app.services.import_tracks import resolve_import_tracks
from app.services.library import (
    MAX_PLAYLIST_TRACKS,
    lock_owner,
    owned_playlist,
    set_playlist_tracks,
    utc,
)
from app.services.metadata import TrackInput

router = APIRouter()
Source = Literal["netease", "local", "candidate", "spotify_snapshot"]


async def prepare(file, name, source_url, source, user, db):
    raw = await file.read(settings.upload_limit + 1)
    if len(raw) > settings.upload_limit:
        fail(413, "file_too_large", "文件不得超过 2 MiB")
    return await prepare_parsed(parse(raw, file.filename or ""), name, source_url, source, user, db)


async def prepare_parsed(parsed: ParsedImport, name, source_url, source, user, db, *, remote=None):
    require(source, "store")
    rows = [row for _, row in parsed.rows]
    hints = parsed.hints
    if not rows:
        fail(422, "empty_import", "文件中没有有效的曲目", issues=parsed.issues)
    if (hints.source and hints.source != source) or any(
        row.declared_source and row.declared_source != source for row in rows
    ):
        fail(422, "import_source_mismatch", "文件标注的曲目来源与当前导入来源不一致")
    source_url = source_url or (hints.source_url if source == "netease" else "")
    if source_url and source != "netease":
        fail(422, "source_url_not_supported", "此来源暂不支持附加链接")
    url = playlist_link(source_url) if source_url else None
    selected_name = (
        "SGA Heat Check"
        if source == "spotify_snapshot"
        else ((name or hints.name or "导入歌单").strip()[:180] or "导入歌单")
    )
    if remote and remote["partial"]:
        selected_name = f"{selected_name[:174]}（部分曲目）"
    await lock_owner(db, user.id)
    resolution = await resolve_import_tracks(db, user.id, source, rows)
    first_rows: dict[str, int] = {}
    samples = []
    for (number, row), match in zip(parsed.rows, resolution.matches, strict=True):
        first = first_rows.setdefault(match.track.id, number)
        duplicate = first != number
        samples.append(
            {
                "row": number,
                "title": row.title,
                "artist": row.artist,
                "album": row.album,
                "duplicate_in_file": duplicate,
                "duplicate_of": first if duplicate else None,
                "duplicate_reason": match.reason if duplicate else None,
                "already_in_library": match.already_in_library,
            }
        )
    await db.execute(
        delete(ImportPreview).where(ImportPreview.user_id == user.id, ImportPreview.expires_at <= now())
    )
    saved = ImportPreview(
        user_id=user.id,
        source=source,
        expires_at=now() + timedelta(minutes=30),
        payload={
            "name": selected_name,
            "url": url,
            "category": hints.category,
            "description": hints.description,
            "rows": [row.model_dump(mode="json") for row in rows],
            "remote": remote,
        },
    )
    db.add(saved)
    await db.commit()
    return data(
        {
            "id": saved.id,
            "name": selected_name,
            "source": source,
            "source_url": url,
            "remote": remote,
            "total": parsed.total,
            "valid": len(rows),
            "issues": parsed.issues,
            "row_unit": parsed.row_unit,
            "duplicate_count": len(rows) - len(first_rows),
            "rows": samples,
            "expires_at": saved.expires_at,
        }
    )


@router.post("/providers/netease/link")
async def link(
    body: Annotated[str, Form(max_length=1000)],
    authorized: Annotated[bool, Form()],
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    if not settings.netease_link_import_enabled:
        fail(503, "netease_link_import_disabled", "网易云链接导入尚未取得平台许可")
    if not authorized:
        fail(422, "import_permission_required", "请确认你有权导入这些数据")
    require("netease", "store")
    public = await read_public_playlist(body)
    remote = {"advertised_count": public.advertised_count, "partial": public.partial}
    return await prepare_parsed(public.parsed, "", "", "netease", user, db, remote=remote)


class BrowserSong(BaseModel):
    position: int = Field(ge=1)
    external_id: str = Field(pattern=r"^[1-9][0-9]{0,19}$")
    title: str = Field(min_length=1, max_length=250, pattern=r"\S")
    artist: str = Field(min_length=1, max_length=250, pattern=r"\S")
    album: str | None = Field(default=None, max_length=250)
    duration_ms: int | None = Field(default=None, ge=1, le=86400000)


class BrowserPlaylist(BaseModel):
    url: str = Field(max_length=1000)
    name: str = Field(max_length=180)
    advertised_count: int | None = Field(default=None, ge=1, le=999999999)
    tracks: list[BrowserSong] = Field(min_length=1, max_length=MAX_PLAYLIST_TRACKS)
    authorized: Literal[True]


@router.post("/providers/netease/browser-preview")
async def browser_preview(
    body: BrowserPlaylist,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    if not settings.netease_link_import_enabled:
        fail(503, "netease_link_import_disabled", "网易云链接导入尚未启用")
    url = playlist_link(body.url)
    positions = [track.position for track in body.tracks]
    if positions != sorted(set(positions)) or (
        body.advertised_count and positions[-1] > body.advertised_count
    ):
        fail(422, "invalid_playlist_positions", "曲目序号不一致，请从网易云页面重新读取")
    rows = [
        (item.position, TrackInput.model_validate(item.model_dump(exclude={"position"})))
        for item in body.tracks
    ]
    partial = positions != list(range(1, len(rows) + 1)) or body.advertised_count != len(rows)
    parsed = ParsedImport(
        rows, [], ImportHints(name=body.name, source_url=url, source="netease"), len(rows), "record"
    )
    return await prepare_parsed(
        parsed,
        "",
        "",
        "netease",
        user,
        db,
        remote={
            "advertised_count": body.advertised_count,
            "partial": partial,
            "mode": "browser",
        },
    )


@router.post("/providers/imports/preview")
async def preview(
    file: Annotated[UploadFile, File()],
    source: Annotated[Source, Form()] = "local",
    name: Annotated[str, Form(max_length=180)] = "",
    source_url: Annotated[str, Form(max_length=1000)] = "",
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    return await prepare(file, name, source_url, source, user, db)


@router.post("/providers/netease/import")
async def netease_preview(
    file: Annotated[UploadFile, File()],
    name: Annotated[str, Form(max_length=180)] = "",
    source_url: Annotated[str, Form(max_length=1000)] = "",
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    return await prepare(file, name, source_url, "netease", user, db)


class Confirm(BaseModel):
    confirmed: Literal[True]
    playlist_id: str | None = Field(default=None, max_length=36)
    deduplicate: bool = True
    external_ai_permission: bool = False


@router.post("/providers/imports/{preview_id}/confirm")
async def confirm(
    preview_id: str,
    body: Confirm,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(database),
):
    await lock_owner(db, user.id)
    saved = await db.scalar(
        select(ImportPreview).where(
            ImportPreview.id == preview_id,
            ImportPreview.user_id == user.id,
            ImportPreview.expires_at > now(),
        )
    )
    if saved is None:
        fail(404, "preview_expired", "导入预览不存在或已过期")
    if saved.result is not None:
        return data(saved.result)
    source = saved.source
    require(source, "store")
    if body.external_ai_permission and source != "candidate":
        fail(403, "ai_source_denied", "仅可为有权外传的授权候选文件开启候选推荐")
    payload = saved.payload
    remote = payload.get("remote")
    partial = bool(remote and remote["partial"])
    playlist = None
    if body.playlist_id:
        if partial:
            fail(422, "partial_playlist_target", "部分曲目请保存为新歌单")
        if source == "candidate":
            fail(422, "candidate_playlist", "候选库不会加入歌单")
        playlist = await owned_playlist(db, user.id, body.playlist_id)
        if playlist.source != source or (
            playlist.source_url and payload["url"] and playlist.source_url != payload["url"]
        ):
            fail(422, "playlist_source_mismatch", "目标歌单与文件来源不一致")
    elif source in {"netease", "spotify_snapshot"} and not partial:
        query = select(Playlist).where(
            Playlist.user_id == user.id,
            Playlist.source == source,
            Playlist.deleted_at.is_(None),
        )
        if payload["url"]:
            query = query.where(Playlist.source_url == payload["url"])
        elif source == "spotify_snapshot":
            query = query.where(Playlist.name == payload["name"])
        else:
            query = query.where(Playlist.id.is_(None))
        playlist = await db.scalar(query.order_by(Playlist.created_at).limit(1))
    if playlist is None and source != "candidate":
        playlist = Playlist(
            user_id=user.id,
            name=payload["name"],
            source=source,
            source_url=payload["url"],
            category=payload.get("category", ""),
            description=payload.get("description", ""),
        )
        db.add(playlist)
        await db.flush()
    elif playlist and payload["url"]:
        playlist.source_url = payload["url"]

    rows = [TrackInput.model_validate(raw) for raw in payload["rows"]]
    resolution = await resolve_import_tracks(db, user.id, source, rows)
    selected: list[Track] = []
    favorites: dict[str, datetime] = {}
    listens: dict[tuple[str, datetime], Listen] = {}
    for row, match in zip(rows, resolution.matches, strict=True):
        track = match.track
        if source == "candidate":
            track.external_ai_permission = body.external_ai_permission
        selected.append(track)
        if source in {"netease", "local"}:
            collected = utc(row.collected_at) if row.collected_at else now()
            favorites[track.id] = min(favorites.get(track.id, collected), collected)
            if row.played_at is not None:
                timestamp = utc(row.played_at)
                listens[(track.id, timestamp)] = Listen(
                    user_id=user.id, track_id=track.id, played_at=timestamp
                )
    db.add_all(resolution.new_tracks)
    await db.flush()
    db.add_all(resolution.new_identifiers)
    if favorites:
        current = (
            await db.scalars(
                select(Favorite).where(
                    Favorite.user_id == user.id,
                    Favorite.track_id.in_(favorites),
                )
            )
        ).all()
        for favorite in current:
            collected = favorites.pop(favorite.track_id)
            if collected < utc(favorite.created_at):
                favorite.created_at = collected
        db.add_all(
            [
                Favorite(user_id=user.id, track_id=track_id, created_at=stamp)
                for track_id, stamp in favorites.items()
            ]
        )
    if listens:
        current_listens = (
            await db.execute(
                select(Listen.track_id, Listen.played_at).where(
                    Listen.user_id == user.id,
                    Listen.track_id.in_({item[0] for item in listens}),
                    Listen.played_at.between(
                        min(item[1] for item in listens), max(item[1] for item in listens)
                    ),
                )
            )
        ).all()
        for track_id, stamp in current_listens:
            listens.pop((track_id, utc(stamp)), None)
        db.add_all(listens.values())
    if body.deduplicate:
        selected = list({track.id: track for track in selected}.values())
    change = await set_playlist_tracks(db, playlist, selected) if playlist else None
    result = {
        "source": source,
        "playlist_id": playlist.id if playlist else None,
        "count": len(selected),
        "created_tracks": len(resolution.new_tracks),
        "deduplicated_rows": len(rows) - len(selected),
        "change": change,
    }
    saved.result = result
    saved.payload = {}
    db.add(
        SyncJob(
            user_id=user.id,
            source=source,
            action="link_import" if remote else "file_import",
            status="completed",
            detail=result,
        )
    )
    await db.commit()
    return data(result)
