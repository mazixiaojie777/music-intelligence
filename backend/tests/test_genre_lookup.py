from itertools import count
from uuid import uuid4

import httpx
from test_workflows import register, upload

from app.connectors import musicbrainz

LOOKUP = "/api/v1/analytics/genres/lookup"
SUGGESTION = "/api/v1/analytics/genres/suggestion"


async def test_recording_labels_update_chart_and_artist_labels_require_approval(api, monkeypatch):
    await register(api)
    await upload(api, [
        {"title": "Found", "artist": "Mira", "album": "Tides"},
        {"title": "Possible", "artist": "Mira", "album": "Tides"},
        {"title": "Unknown", "artist": "Mira", "album": "Tides"},
        {"title": "Already tagged", "artist": "Mira", "genres": ["folk"]},
    ], "netease")
    artist, found, possible = (str(uuid4()) for _ in range(3))
    genres_requested = []

    def upstream(request):
        assert request.url.host == "musicbrainz.org"
        assert "cookie" not in request.headers and "authorization" not in request.headers
        if request.url.path.endswith("/recording"):
            query = request.url.params["query"]
            assert 'release:"Tides"' in query and 'artist:"Mira"' in query
            matches = [{"id": identity, "title": title, "artist-credit": [
                {"name": "Mira", "artist": {"id": artist}},
            ], "releases": [{"title": "Tides"}]} for title, identity in (("Found", found), ("Possible", possible))
                if f'recording:"{title}"' in query]
            return httpx.Response(200, json={"recordings": matches, "count": len(matches)})
        identity = request.url.path.rsplit("/", 1)[-1]
        genres_requested.append(identity)
        assert request.url.params["inc"] == "genres"
        labels = {found: [{"name": "ambient", "count": 3}], artist: [{"name": "electronic", "count": 2}]}
        return httpx.Response(200, json={"genres": labels.get(identity, [])})

    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(upstream), **kw))
    monkeypatch.setattr(musicbrainz, "monotonic", count(start=musicbrainz._next_request + 1, step=2).__next__)
    assert (await api.post(LOOKUP, json={"authorized": False})).status_code == 422
    assert (await api.get(LOOKUP)).json()["data"]["remaining"] == 3
    done = await api.post(LOOKUP, json={"authorized": True})
    assert done.status_code == 200, done.text
    assert done.json()["data"]["remaining"] == 0
    status = (await api.get(LOOKUP)).json()["data"]
    assert (status["filled"], status["unmatched"], status["suggestion_count"]) == (1, 1, 1)
    assert status["recent_filled"][0]["url"].endswith(found)
    suggestion = status["suggestions"][0]
    assert suggestion["status"] == "artist"
    overview = (await api.get("/api/v1/analytics/overview")).json()["data"]
    assert {genre["name"] for genre in overview["genres"]} == {"ambient", "folk"}
    assert (await api.post(SUGGESTION, json={"track_id": suggestion["id"], "accept": True})).status_code == 200
    overview = (await api.get("/api/v1/analytics/overview")).json()["data"]
    assert {genre["name"] for genre in overview["genres"]} == {"ambient", "folk", "electronic"}
    assert (await api.post(LOOKUP, json={"authorized": True})).status_code == 200
    assert sorted(genres_requested) == sorted([artist, found, possible])


async def test_outage_leaves_track_pending(api, monkeypatch):
    await register(api)
    await upload(api, [{"title": "Unknown", "artist": "Mira"}])

    async def unavailable(*_args, **_kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(musicbrainz, "lookup", unavailable)
    assert (await api.post(LOOKUP, json={"authorized": True})).status_code == 503
    assert (await api.get(LOOKUP)).json()["data"]["remaining"] == 1
