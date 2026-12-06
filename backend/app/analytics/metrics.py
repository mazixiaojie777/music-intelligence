from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base.policy import sources_for
from app.core.http import fail
from app.models import Favorite, Listen, Track
from app.services.library import utc
from app.services.metadata import key


def period(start: date | None = None, end: date | None = None) -> tuple:
    if (start and end and start > end) or end == date.max:
        fail(422, "invalid_period", "日期范围无效")
    lower = datetime.combine(start, time.min, UTC) if start else None
    upper = datetime.combine(end + timedelta(days=1), time.min, UTC) if end else None
    return lower, upper


def conditions(owner, field, dates, allowed, source):
    lower, upper = dates
    result = [Track.user_id == owner, Track.source.in_(allowed)]
    if lower:
        result.append(field >= lower)
    if upper:
        result.append(field < upper)
    if source:
        result.append(Track.source == source)
    return result


def ranking(values: Counter, limit: int = 20):
    total = sum(values.values())
    return [
        {"name": name, "count": count, "share": round(count / total, 4)}
        for name, count in values.most_common(limit)
    ]


def bucket(value: datetime, granularity: str) -> str:
    day = utc(value).date()
    if granularity == "day":
        return day.isoformat()
    if granularity == "week":
        return (day - timedelta(days=day.weekday())).isoformat()
    if granularity == "year":
        return str(day.year)
    return day.strftime("%Y-%m")


def accumulates(rows, field):
    labels: dict[str, str] = {}
    count: Counter = Counter()
    for track, _ in rows:
        values = field(track)
        for label in values:
            if label:
                name = labels.setdefault(key(label) or label.casefold(), label)
                count[name] += 1
    return count


async def statistics(
    db: AsyncSession,
    owner: str,
    dates=(None, None),
    source: str | None = None,
    granularity: str = "month",
    allowed: tuple[str, ...] | None = None,
    entity: tuple[str, str] | None = None,
):
    allowed = allowed if allowed is not None else sources_for("analyze")
    favorites = (
        await db.execute(
            select(Track, Favorite.created_at)
            .join(
                Favorite,
                Track.id == Favorite.track_id,
            )
            .where(
                Favorite.user_id == owner,
                *conditions(owner, Favorite.created_at, dates, allowed, source),
            )
            .order_by(Favorite.created_at, Track.id)
        )
    ).all()
    plays = (
        await db.execute(
            select(Track, Listen.played_at)
            .join(
                Listen,
                Track.id == Listen.track_id,
            )
            .where(Listen.user_id == owner, *conditions(owner, Listen.played_at, dates, allowed, source))
            .order_by(Listen.played_at, Track.id)
        )
    ).all()

    if entity:
        dimension, label = entity
        match = key(label)

        def includes(track):
            if dimension == "artist":
                return track.artist_key == match
            if dimension == "album":
                return key(track.album or "") == match
            return any(key(genre) == match for genre in track.genres)

        favorites = [row for row in favorites if includes(row[0])]
        plays = [row for row in plays if includes(row[0])]

    artists = accumulates(favorites, lambda t: [t.artist])
    albums = accumulates(favorites, lambda t: [f"{t.album} · {t.artist}"] if t.album else [])
    genres = accumulates(favorites, lambda t: t.genres)
    languages = accumulates(favorites, lambda t: [t.language])
    decades = accumulates(
        favorites, lambda t: [f"{int(t.release_date[:4]) // 10 * 10}s"] if t.release_date else []
    )
    sources = Counter(track.source for track, _ in favorites)
    played_sources = Counter(track.source for track, _ in plays)
    favorites_timeline = Counter(bucket(stamp, granularity) for _, stamp in favorites)
    plays_timeline = Counter(bucket(stamp, granularity) for _, stamp in plays)
    played_track_counts = Counter(track.id for track, _ in plays)
    heatmap = Counter((utc(stamp).weekday(), utc(stamp).hour) for _, stamp in plays)
    artist_change: defaultdict[str, Counter] = defaultdict(Counter)
    genre_change: defaultdict[str, Counter] = defaultdict(Counter)
    cooccurrence: Counter = Counter()
    first_artists: dict[str, str] = {}
    artists_with_genres: defaultdict[str, set] = defaultdict(set)
    for track, stamp in favorites:
        window = bucket(stamp, granularity)
        artist_change[window][track.artist] += 1
        genre_change[window].update(track.genres)
        first_artists.setdefault(track.artist, utc(stamp).isoformat())
        artists_with_genres[track.artist].update(track.genres)
        values = sorted(set(track.genres))
        for index, genre in enumerate(values):
            for other in values[index + 1 :]:
                cooccurrence[(genre, other)] += 1
    return {
        "counts": {
            "tracks": len(favorites),
            "artists": len(artists),
            "albums": len(albums),
            "genres": len(genres),
            "plays": len(plays) if plays else None,
            "repeat_plays": sum(count - 1 for count in played_track_counts.values()) if plays else None,
        },
        "artists": ranking(artists),
        "albums": ranking(albums),
        "genres": ranking(genres),
        "languages": ranking(languages),
        "decades": ranking(decades),
        "sources": dict(sources),
        "play_sources": dict(played_sources),
        "top_played_tracks": ranking(accumulates(plays, lambda t: [f"{t.title} · {t.artist}"])),
        "top_played_artists": ranking(accumulates(plays, lambda t: [t.artist])),
        "top_played_albums": ranking(
            accumulates(plays, lambda t: [f"{t.album} · {t.artist}"] if t.album else [])
        ),
        "timeline": [
            {
                "date": window,
                "collections": favorites_timeline[window],
                "plays": plays_timeline[window] if plays else None,
            }
            for window in sorted(favorites_timeline.keys() | plays_timeline.keys())
        ],
        "heatmap": [
            {"day": day, "hour": hour, "count": count} for (day, hour), count in sorted(heatmap.items())
        ],
        "artist_trends": [
            {"date": window, "values": ranking(counter, 8)}
            for window, counter in sorted(artist_change.items())
        ],
        "genre_trends": [
            {"date": window, "values": ranking(counter, 8)}
            for window, counter in sorted(genre_change.items())
        ],
        "genre_links": [
            {"from": a, "to": b, "count": count} for (a, b), count in cooccurrence.most_common(30)
        ],
        "latest_discoveries": [
            {"artist": name, "first_collection_in_range": stamp}
            for name, stamp in sorted(first_artists.items(), key=lambda x: x[1], reverse=True)[:15]
        ],
        "artist_genres": {
            name: sorted(artists_with_genres[name]) for name, _ in artists.most_common(20)
        },
        "coverage": {
            "collection_basis": "用户导入的收藏曲目",
            "play_basis": "具有时区的用户提供播放事件",
            "play_history_available": bool(plays),
            "timezone": "UTC",
            "granularity": granularity,
            "album_completeness_available": False,
        },
    }


async def playlist_metrics(db, playlist, allowed):
    from app.services.library import playlist_tracks

    tracks = await playlist_tracks(db, playlist)
    visible = [(track, None) for track in tracks if track.source in allowed]
    return {
        "name": playlist.name if len(visible) == len(tracks) else None,
        "track_count": len(visible),
        "restricted_count": len(tracks) - len(visible),
        "artists": ranking(accumulates(visible, lambda t: [t.artist])),
        "genres": ranking(accumulates(visible, lambda t: t.genres)),
        "albums": ranking(accumulates(visible, lambda t: [t.album])),
    }
