from sqlalchemy import String, cast, func, or_, select

from app.connectors.base.policy import sources_for
from app.models import Favorite, Track
from app.services.metadata import key


def search(owner: str, term: str = "", source: str | None = None, allowed=None):
    query = select(Track).where(
        Track.user_id == owner,
        Track.source.in_(allowed if allowed is not None else sources_for("analyze")),
    )
    if term:
        fields = (
            Track.title,
            Track.artist,
            Track.album,
            cast(Track.tags, String),
            cast(Track.genres, String),
        )
        query = query.where(
            or_(*(func.lower(field).contains(term.casefold(), autoescape=True) for field in fields))
        )
    if source:
        query = query.where(Track.source == source)
    return query


def collections(owner: str, allowed):
    return (
        select(Track)
        .join(Favorite)
        .where(
            Favorite.user_id == owner,
            Track.user_id == owner,
            Track.source.in_(allowed),
        )
    )


async def favorite_artist_counts(db, owner, labels, allowed):
    query = (
        collections(owner, allowed)
        .with_only_columns(Track.artist_key, func.count())
        .where(Track.artist_key.in_([key(label) for label in labels]))
        .group_by(Track.artist_key)
    )
    counts = {artist_key: count for artist_key, count in (await db.execute(query)).all()}
    return {label: counts.get(key(label), 0) for label in labels}


async def recent_favorite_metadata(db, owner, allowed):
    rows = (
        await db.scalars(
            collections(owner, allowed).order_by(Favorite.created_at.desc(), Track.id).limit(10)
        )
    ).all()
    return [{"title": track.title, "artist": track.artist} for track in rows]


async def metadata_matches(db, owner, term, allowed):
    rows = (await db.scalars(search(owner, term, allowed=allowed).order_by(Track.id).limit(10))).all()
    return [{"title": track.title, "artist": track.artist, "album": track.album} for track in rows]
