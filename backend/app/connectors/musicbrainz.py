import asyncio
import re
from dataclasses import dataclass
from time import monotonic
from uuid import UUID

import httpx

from app.services.metadata import clean, key, variants

ORIGIN = "https://musicbrainz.org"
_next_request = 0.0


@dataclass(frozen=True)
class RecordingQuery:
    title: str
    artist: str
    album: str | None
    version: str
    duration_ms: int | None
    isrc: str | None


def quoted(value: str) -> str:
    return '"' + re.sub(r'([\\"])', r'\\\1', value) + '"'


def mbid(value) -> str | None:
    try:
        return str(UUID(str(value)))
    except ValueError:
        return None


def genres(entity: dict) -> list[str]:
    labels = [clean(entry["name"]) for entry in entity.get("genres", [])
              if entry.get("count", 0) > 0 and isinstance(entry.get("name"), str)]
    return list(dict.fromkeys(label for label in labels if 0 < len(label) <= 80))[:30]


async def request(client: httpx.AsyncClient, path: str, **params) -> dict:
    global _next_request
    for attempt in range(2):
        await asyncio.sleep(max(0, _next_request - monotonic()))
        _next_request = monotonic() + 1.05
        response = await client.get(f"{ORIGIN}/ws/2/{path}", params={"fmt": "json", **params})
        if response.status_code not in {429, 503} or attempt:
            break
        retry_after = response.headers.get("Retry-After", "2")
        if not retry_after.isdecimal() or len(retry_after) > 1 or int(retry_after) > 3:
            break
        _next_request = max(_next_request, monotonic() + max(2, int(retry_after)))
    response.raise_for_status()
    result = response.json()
    if not isinstance(result, dict):
        raise ValueError("Unexpected MusicBrainz response")
    return result


def matches(song: RecordingQuery, recording: dict) -> bool:
    if key(recording.get("title", "")) != key(song.title):
        return False
    credits = recording.get("artist-credit", [])
    names = [credit.get("name", "") for credit in credits]
    credited = "".join(name + credit.get("joinphrase", "") for name, credit in zip(names, credits, strict=True))
    if key(song.artist) not in {key(credited), key(" ".join(names))}:
        return False
    expected = variants(f"{song.title} {song.version}")
    actual = variants(f"{recording['title']} {recording.get('disambiguation', '')}")
    if expected != actual:
        return False
    length = recording.get("length")
    if song.duration_ms and isinstance(length, int) and abs(song.duration_ms - length) > 3000:
        return False
    if song.isrc:
        return True  # The search itself is constrained to this ISRC.
    return not song.album or any(key(release.get("title", "")) == key(song.album)
                                 for release in recording.get("releases", []))


async def lookup(client: httpx.AsyncClient, song: RecordingQuery) -> dict:
    query = f"recording:{quoted(song.title)} AND artist:{quoted(song.artist)}"
    if song.isrc:
        query = f"isrc:{quoted(song.isrc)}"
    elif song.album:
        query += f" AND release:{quoted(song.album)}"
    result = await request(client, "recording", query=query, limit=25)
    recordings = result["recordings"]
    candidates = {recording["id"]: recording for recording in recordings
                  if mbid(recording.get("id")) and matches(song, recording)}
    if len(candidates) != 1 or result["count"] > len(recordings):
        return {"status": "unmatched"}

    recording = next(iter(candidates.values()))
    reference = f"recording/{recording['id']}"
    detail = await request(client, reference, inc="genres")
    labels = genres(detail)
    if labels:
        return {"status": "recording", "genres": labels, "url": f"{ORIGIN}/{reference}"}

    albums = {mbid(release.get("release-group", {}).get("id")) for release in recording.get("releases", [])
              if song.album and key(release.get("title", "")) == key(song.album)} - {None}
    credits = recording.get("artist-credit", [])
    artist = mbid(credits[0].get("artist", {}).get("id")) if len(credits) == 1 else None
    references = [("album", f"release-group/{next(iter(albums))}")] if len(albums) == 1 else []
    if artist:
        references.append(("artist", f"artist/{artist}"))
    for kind, reference in references:
        labels = genres(await request(client, reference, inc="genres"))
        if labels:
            return {"status": kind, "genres": labels, "url": f"{ORIGIN}/{reference}"}
    return {"status": "unmatched"}
