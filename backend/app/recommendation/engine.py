from collections import Counter

from sklearn.feature_extraction import DictVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.connectors.base.policy import sources_for
from app.models import Favorite, Feedback, Track
from app.services.library import track_data
from app.services.metadata import compare, key


def features(track):
    result = {f"artist:{track.artist_key}": 2.4}
    result.update({f"genre:{key(genre)}": 1.7 for genre in track.genres})
    result.update({f"tag:{key(tag)}": 1.35 for tag in track.tags})
    if track.release_date:
        result[f"decade:{track.release_date[:3]}"] = 0.5
    return result


def rank(liked, candidates, limit: int):
    if not liked or not candidates:
        return []
    candidate_features = [features(track) for track in candidates]
    profile: Counter = Counter()
    for track in liked:
        profile.update(features(track))
    weights = DictVectorizer().fit_transform([dict(profile), *candidate_features])
    scores = cosine_similarity(weights[1:], weights[:1]).ravel()
    result: list[dict] = []
    liked_artist = {track.artist_key for track in liked}
    for track, score, vector in zip(candidates, scores, candidate_features, strict=True):
        if score <= 0:
            continue
        common = [
            name.split(":", 1)[1]
            for name in vector
            if name in profile and name.startswith(("genre:", "tag:"))
        ]
        artist = track.artist_key in liked_artist
        reasons = (["同一收藏艺术家"] if artist else []) + (
            [f"共享流派或标签 · {'、'.join(common)}"] if common else []
        )
        result.append(
            {
                "track": track_data(track),
                "confidence": round(float(score), 4),
                "reasons": reasons or ["与你的收藏发行年代相近"],
                "related_tags": common,
                "related_artist": track.artist if artist else None,
            }
        )
    return sorted(result, key=lambda entry: -entry["confidence"])[:limit]


async def recommend(
    db, owner, limit=20, allowed=None, term="", genre="", decade="", for_external_ai=False
):
    allowed = allowed if allowed is not None else sources_for("analyze")
    favorites = list(
        (
            await db.scalars(
                select(Track)
                .join(Favorite)
                .where(
                    Favorite.user_id == owner,
                    Track.user_id == owner,
                    Track.source.in_(allowed),
                )
                .order_by(Favorite.created_at.desc(), Track.id)
                .limit(2000)
            )
        ).all()
    )
    feedback = {
        item.track_id: item.action
        for item in (
            await db.scalars(
                select(Feedback).where(
                    Feedback.user_id == owner,
                )
            )
        ).all()
    }
    candidate_query = select(Track).where(Track.user_id == owner, Track.source == "candidate")
    if for_external_ai:
        candidate_query = candidate_query.where(Track.external_ai_permission.is_(True))
    candidates = (
        await db.scalars(candidate_query.order_by(Track.created_at.desc(), Track.id).limit(5000))
    ).all()
    artists: dict[str, list] = {}
    identities = {("isrc", track.isrc) for track in favorites if track.isrc} | {
        ("mbid", track.mbid) for track in favorites if track.mbid
    }
    for favorite in favorites:
        artists.setdefault(favorite.artist_key, []).append(favorite)
    available = [
        track
        for track in candidates
        if feedback.get(track.id) not in {"saved", "heard", "dislike", "dismiss"}
        and (
            not term
            or term.casefold()
            in " ".join(
                [track.title, track.artist, track.album or "", *track.tags, *track.genres]
            ).casefold()
        )
        and (not genre or key(genre) in {key(g) for g in track.genres})
        and (not decade or track.release_date and track.release_date[:3] == decade[:3])
        and ("isrc", track.isrc) not in identities
        and ("mbid", track.mbid) not in identities
        and not any(compare(track, item)[0] >= 0.88 for item in artists.get(track.artist_key, []))
    ]
    liked = [*favorites, *(track for track in candidates if feedback.get(track.id) == "like")]
    status = (
        "ready" if liked and candidates else ("needs_candidates" if not candidates else "needs_profile")
    )
    return {
        "status": status,
        "candidate_count": len(candidates),
        "items": await run_in_threadpool(rank, liked, available, limit),
        "sources": [*allowed, "candidate"],
    }
