from collections import defaultdict
from hashlib import sha256

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    ExternalIdentifier,
    Favorite,
    Feedback,
    Listen,
    Playlist,
    PlaylistTrack,
    Snapshot,
    Track,
)
from app.services.library import playlist_tracks, set_playlist_tracks, track_data, utc
from app.services.metadata import key

CLEANUP_SOURCES = {"local", "netease"}


def duplicate_candidates(track: Track):
    return select(Track).where(
        Track.user_id == track.user_id,
        Track.source == track.source,
        Track.id != track.id,
        Track.title_key == track.title_key,
        Track.artist_key == track.artist_key,
    )


def duplicate_pair(keep: Track, remove: Track) -> bool:
    if (
        keep.id == remove.id
        or keep.user_id != remove.user_id
        or keep.source != remove.source
        or keep.source not in CLEANUP_SOURCES
        or recording_group(keep) != recording_group(remove)
    ):
        return False
    return compatible([keep, remove])


def recording_group(track: Track) -> tuple[str, str, str, str]:
    return track.source, track.title_key, track.artist_key, key(track.version)


def compatible(tracks: list[Track]) -> bool:
    albums = {key(track.album) for track in tracks if track.album} - {""}
    isrcs = {track.isrc for track in tracks if track.isrc}
    mbids = {track.mbid for track in tracks if track.mbid}
    durations = [track.duration_ms for track in tracks if track.duration_ms is not None]
    return max(len(albums), len(isrcs), len(mbids)) <= 1 and (
        not durations or max(durations) - min(durations) <= 2000
    )


async def cleanup_plan(db: AsyncSession, owner: str) -> tuple[dict, dict[str, Track]]:
    tracks = await db.scalars(
        select(Track)
        .where(Track.user_id == owner, Track.source.in_(CLEANUP_SOURCES))
        .order_by(Track.created_at, Track.id)
    )
    groups: dict[tuple[str, str, str, str], list[Track]] = defaultdict(list)
    for track in tracks:
        groups[recording_group(track)].append(track)
    replacements = {}
    preview = []
    skipped = 0
    for group in groups.values():
        if len(group) < 2:
            continue
        # A blank album or identifier must not connect two conflicting recordings.
        if not compatible(group):
            skipped += 1
            continue
        keep = max(
            group,
            key=lambda track: (
                bool(track.album),
                sum(
                    bool(value)
                    for value in (
                        track.isrc,
                        track.mbid,
                        track.duration_ms,
                        track.release_date,
                        track.language,
                        track.genres,
                        track.tags,
                    )
                ),
            ),
        )
        removed = [track for track in group if track.id != keep.id]
        replacements.update({track.id: keep for track in removed})
        preview.append({"keep": track_data(keep), "remove": [track_data(track) for track in removed]})
    digest = sha256()
    for remove_id, keep in sorted(replacements.items()):
        digest.update(f"{remove_id}:{keep.id}\n".encode())
    return {
        "token": digest.hexdigest(),
        "groups": preview,
        "count": len(replacements),
        "skipped": skipped,
    }, replacements


async def merge_duplicates(db: AsyncSession, owner: str, replacements: dict[str, Track]) -> None:
    if not replacements:
        return
    removed_ids = set(replacements)
    keep_ids = {track.id for track in replacements.values()}
    involved = removed_ids | keep_ids
    affected = (
        await db.scalars(
            select(Playlist)
            .join(PlaylistTrack)
            .where(
                Playlist.user_id == owner,
                PlaylistTrack.user_id == owner,
                PlaylistTrack.track_id.in_(removed_ids),
            )
            .distinct()
        )
    ).all()
    for playlist in affected:
        tracks = await playlist_tracks(db, playlist)
        merged = []
        selected_ids: set[str] = set()
        affected_keepers = {replacements[track.id].id for track in tracks if track.id in replacements}
        for track in tracks:
            selected = replacements.get(track.id, track)
            if selected.id not in affected_keepers or selected.id not in selected_ids:
                merged.append(selected)
                selected_ids.add(selected.id)
        await set_playlist_tracks(db, playlist, merged)

    # Old snapshots retain their captured titles and positions while remaining restorable.
    for snapshot in await db.scalars(select(Snapshot).where(Snapshot.user_id == owner)):
        tracks = snapshot.state["tracks"]
        if any(track["id"] in replacements for track in tracks):
            snapshot.state = {
                **snapshot.state,
                "tracks": [
                    {**track, "id": replacements[track["id"]].id}
                    if track["id"] in replacements
                    else track
                    for track in tracks
                ],
            }

    identifiers = await db.scalars(
        select(ExternalIdentifier).where(
            ExternalIdentifier.user_id == owner,
            ExternalIdentifier.track_id.in_(removed_ids),
        )
    )
    for identifier in identifiers:
        identifier.track_id = replacements[identifier.track_id].id
    favorites = await db.scalars(
        select(Favorite).where(Favorite.user_id == owner, Favorite.track_id.in_(involved))
    )
    feedback = await db.scalars(
        select(Feedback)
        .where(Feedback.user_id == owner, Feedback.track_id.in_(involved))
        .order_by(Feedback.created_at, Feedback.id)
    )
    for rows in (favorites, feedback):
        entries = {row.track_id: row for row in rows}
        for extra in list(entries.values()):
            keep = replacements.get(extra.track_id)
            if keep is None:
                continue
            existing = entries.get(keep.id)
            if existing is None:
                extra.track_id = keep.id
                entries[keep.id] = extra
            else:
                if isinstance(existing, Favorite):
                    existing.created_at = min(utc(existing.created_at), utc(extra.created_at))
                await db.delete(extra)

    listens = (
        await db.scalars(select(Listen).where(Listen.user_id == owner, Listen.track_id.in_(involved)))
    ).all()
    known = {(row.track_id, utc(row.played_at)) for row in listens if row.track_id in keep_ids}
    for row in listens:
        keep = replacements.get(row.track_id)
        if keep is not None:
            event = (keep.id, utc(row.played_at))
            if event in known:
                await db.delete(row)
            else:
                row.track_id = keep.id
                known.add(event)
    await db.flush()
    await db.execute(delete(Track).where(Track.user_id == owner, Track.id.in_(removed_ids)))
