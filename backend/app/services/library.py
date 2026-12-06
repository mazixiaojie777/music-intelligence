from collections import Counter
from datetime import UTC

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.http import fail
from app.models import Change, Playlist, PlaylistTrack, Snapshot, Track, User

MAX_PLAYLIST_TRACKS = 2000


async def lock_owner(db: AsyncSession, owner: str):
    locked = await db.scalar(
        update(User).where(User.id == owner).values(name=User.name).returning(User.id)
    )
    if locked is None:
        fail(401, "invalid_session", "登录会话已失效")


def track_data(track: Track) -> dict:
    return {
        name: getattr(track, name)
        for name in (
            "id",
            "title",
            "artist",
            "album",
            "source",
            "version",
            "isrc",
            "mbid",
            "duration_ms",
            "release_date",
            "language",
            "tags",
            "genres",
            "official_url",
            "created_at",
        )
    }


def utc(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


async def owned_playlist(db: AsyncSession, owner: str, playlist_id: str) -> Playlist:
    result = await db.scalar(
        select(Playlist).where(
            Playlist.user_id == owner,
            Playlist.id == playlist_id,
            Playlist.deleted_at.is_(None),
        )
    )
    if result is None:
        fail(404, "playlist_not_found", "未找到歌单")
    return result


async def owned_tracks(db: AsyncSession, owner: str, ids: list[str]) -> list[Track]:
    if not ids:
        return []
    if len(ids) > MAX_PLAYLIST_TRACKS:
        fail(422, "playlist_too_large", f"歌单最多包含 {MAX_PLAYLIST_TRACKS} 首曲目")
    tracks = (
        await db.scalars(
            select(Track).where(
                Track.user_id == owner,
                Track.id.in_(set(ids)),
            )
        )
    ).all()
    indexed = {track.id: track for track in tracks}
    if len(indexed) != len(set(ids)):
        fail(404, "track_not_found", "未找到部分曲目")
    return [indexed[track_id] for track_id in ids]


async def playlist_tracks(db: AsyncSession, playlist: Playlist) -> list[Track]:
    query = (
        select(Track)
        .join(PlaylistTrack)
        .where(
            PlaylistTrack.playlist_id == playlist.id,
            PlaylistTrack.user_id == playlist.user_id,
            Track.user_id == playlist.user_id,
        )
        .order_by(PlaylistTrack.position)
    )
    return list((await db.scalars(query)).all())


def playlist_data(playlist: Playlist, count: int) -> dict:
    return {
        **{
            key: getattr(playlist, key)
            for key in (
                "id",
                "name",
                "category",
                "description",
                "source",
                "source_url",
                "created_at",
            )
        },
        "track_count": count,
    }


def occurrences(tracks: list[dict]) -> dict[tuple[str, int], dict]:
    numbers: Counter = Counter()
    result = {}
    for track in tracks:
        identifier = track["id"]
        numbers[identifier] += 1
        result[(identifier, numbers[identifier])] = track
    return result


def compare_snapshots(before: dict, after: dict) -> dict:
    old, new = occurrences(before["tracks"]), occurrences(after["tracks"])
    old_common = {item: i for i, item in enumerate(item for item in old if item in new)}
    new_common = {item: i for i, item in enumerate(item for item in new if item in old)}
    metadata = [
        field
        for field in ("name", "description", "category", "source_url")
        if before.get(field) != after.get(field)
    ]
    return {
        "added": [track for item, track in new.items() if item not in old],
        "removed": [track for item, track in old.items() if item not in new],
        "moved": [new[item] for item in new_common if old_common[item] != new_common[item]],
        "metadata": metadata,
    }


async def save_snapshot(db: AsyncSession, playlist: Playlist, tracks: list[Track]):
    latest = await db.scalar(
        select(Snapshot)
        .where(
            Snapshot.user_id == playlist.user_id,
            Snapshot.playlist_id == playlist.id,
        )
        .order_by(Snapshot.sequence.desc())
        .limit(1)
    )
    state = {key: getattr(playlist, key) for key in ("name", "category", "description", "source_url")}
    state["tracks"] = [
        {key: getattr(track, key) for key in ("id", "title", "artist")} for track in tracks
    ]
    if latest is not None and latest.state == state:
        return None
    snapshot = Snapshot(
        user_id=playlist.user_id,
        playlist_id=playlist.id,
        sequence=latest.sequence + 1 if latest else 1,
        state=state,
    )
    db.add(snapshot)
    await db.flush()
    if latest:
        diff = compare_snapshots(latest.state, state)
        if any(diff.values()):
            db.add(
                Change(
                    user_id=playlist.user_id,
                    playlist_id=playlist.id,
                    snapshot_id=snapshot.id,
                    detail=diff,
                )
            )
            return diff
    return None


async def set_playlist_tracks(db: AsyncSession, playlist: Playlist, tracks: list[Track]):
    await db.execute(
        delete(PlaylistTrack).where(
            PlaylistTrack.user_id == playlist.user_id,
            PlaylistTrack.playlist_id == playlist.id,
        )
    )
    db.add_all(
        [
            PlaylistTrack(
                user_id=playlist.user_id, playlist_id=playlist.id, track_id=track.id, position=index
            )
            for index, track in enumerate(tracks)
        ]
    )
    return await save_snapshot(db, playlist, tracks)


async def count_rows(db: AsyncSession, query) -> int:
    return int(await db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0)
