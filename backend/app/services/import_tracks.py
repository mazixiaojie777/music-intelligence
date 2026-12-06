from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ExternalIdentifier, Track, new_id
from app.services.metadata import TrackInput, normalized

MatchReason = Literal["external_id", "fingerprint"]


@dataclass(frozen=True)
class TrackMatch:
    track: Track
    already_in_library: bool
    reason: MatchReason | None


@dataclass(frozen=True)
class ImportResolution:
    matches: list[TrackMatch]
    new_tracks: list[Track]
    new_identifiers: list[ExternalIdentifier]


async def resolve_import_tracks(
    db: AsyncSession, user_id: str, source: str, rows: list[TrackInput]
) -> ImportResolution:
    """Resolve import identity in file order without staging any database writes."""
    records = [normalized(row, source) for row in rows]
    existing = (
        await db.scalars(
            select(Track).where(
                Track.user_id == user_id,
                Track.source == source,
                Track.fingerprint.in_({record["fingerprint"] for record in records}),
            )
        )
    ).all()
    fingerprints = {track.fingerprint: track for track in existing}
    wanted_identifiers = {
        value
        for row in rows
        for value in (row.external_id, row.isrc, str(row.mbid) if row.mbid else None)
        if value
    }
    external = {
        (namespace, identifier): track
        for namespace, identifier, track in (
            await db.execute(
                select(ExternalIdentifier.namespace, ExternalIdentifier.value, Track)
                .join(Track, Track.id == ExternalIdentifier.track_id)
                .where(
                    ExternalIdentifier.user_id == user_id,
                    ExternalIdentifier.source == source,
                    Track.user_id == user_id,
                    Track.source == source,
                    ExternalIdentifier.value.in_(wanted_identifiers),
                )
            )
        ).all()
    }
    matches: list[TrackMatch] = []
    new_tracks: list[Track] = []
    new_ids: set[str] = set()
    new_identifiers: list[ExternalIdentifier] = []
    for row, record in zip(rows, records, strict=True):
        identifier = row.external_id
        reason: MatchReason | None = None
        track = external.get((source, identifier)) if identifier else None
        if track is not None:
            reason = "external_id"
        elif (track := fingerprints.get(record["fingerprint"])) is not None:
            reason = "fingerprint"
        else:
            track = Track(id=new_id(), user_id=user_id, source=source, **record)
            new_tracks.append(track)
            new_ids.add(track.id)
            # An external-ID match must not claim a different metadata fingerprint.
            fingerprints[track.fingerprint] = track
        for namespace, value in ((source, identifier), ("isrc", track.isrc), ("mbid", track.mbid)):
            if value and (namespace, value) not in external:
                new_identifiers.append(
                    ExternalIdentifier(
                        user_id=user_id,
                        source=source,
                        namespace=namespace,
                        value=value,
                        track_id=track.id,
                    )
                )
                external[namespace, value] = track
        matches.append(TrackMatch(track, track.id not in new_ids, reason))
    return ImportResolution(matches, new_tracks, new_identifiers)
