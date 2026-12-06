import httpx
from test_workflows import register, song, upload

from app.connectors.netease.public import ORIGIN, read_public_track
from app.core.config import settings

LINK = "/api/v1/providers/netease/link"
PLAYLIST_URL = "https://music.163.com/playlist?id=123"


async def test_link_import_disabled_by_default(api, monkeypatch):
    await register(api)
    monkeypatch.setattr(settings, "netease_link_import_enabled", False)

    def unexpected(*args, **kwargs):
        raise AssertionError("A disabled connector must never request the upstream site")

    monkeypatch.setattr(httpx, "AsyncClient", unexpected)
    response = await api.post(LINK, data={"body": PLAYLIST_URL, "authorized": "true"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "netease_link_import_disabled"


async def test_public_link_preview_preserves_order_and_partial_result_cannot_replace(api, monkeypatch):
    await register(api)
    _, existing = await upload(api, [song("Original")], "netease", source_url=PLAYLIST_URL)
    monkeypatch.setattr(settings, "netease_link_import_enabled", True)
    requests = []

    def handler(request):
        requests.append(request)
        url = request.url
        assert url.host == "music.163.com"
        if url.path == "/playlist":
            html = f'''<meta property="og:url" content="{PLAYLIST_URL}">
            <meta property="og:title" content="Public Example">
            <span id="playlist-track-count">50</span>
            <a href="/song?id=99">Outside preview</a>
            <div id="song-list-pre-cache"><div class="u-load">Loading</div><ul class="f-hide">
              <li><a href="/song?id=22">Second &amp; first</a></li>
              <li><a href="/song?id=11">First</a></li>
            </ul></div>'''
        else:
            html = f'''<meta property="og:music:play" content="{url}">
            <meta property="og:music:artist" content="Mira">
            <meta property="og:music:album" content="Tides">'''
        return httpx.Response(200, html=html)

    original = httpx.AsyncClient
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original(transport=transport, **kwargs))
    response = await api.post(LINK, data={"body": PLAYLIST_URL + "&share=discard", "authorized": "true"})
    assert response.status_code == 200, response.text
    preview = response.json()["data"]
    assert preview["remote"] == {"advertised_count": 50, "partial": True}
    assert [(row["title"], row["artist"], row["album"]) for row in preview["rows"]] == [
        ("Second & first", "Mira", "Tides"),
        ("First", "Mira", "Tides"),
    ]
    assert {request.url.params.get("id") for request in requests} == {"123", "22", "11"}
    assert all(
        "share" not in request.url.params and "cookie" not in request.headers for request in requests
    )
    tracks = (await api.get("/api/v1/tracks")).json()["data"]
    assert tracks["total"] == 1

    confirm = f"/api/v1/providers/imports/{preview['id']}/confirm"
    rejected = await api.post(confirm, json={"confirmed": True, "playlist_id": existing["playlist_id"]})
    assert rejected.status_code == 422
    result = await api.post(confirm, json={"confirmed": True})
    assert result.status_code == 200, result.text
    playlist_id = result.json()["data"]["playlist_id"]
    assert playlist_id != existing["playlist_id"]
    playlist = (await api.get(f"/api/v1/playlists/{playlist_id}")).json()["data"]
    assert [row["title"] for row in playlist["tracks"]] == ["Second & first", "First"]
    untouched = (await api.get(f"/api/v1/playlists/{existing['playlist_id']}")).json()["data"]
    assert [row["title"] for row in untouched["tracks"]] == ["Original"]


async def test_public_link_does_not_follow_redirects(api, monkeypatch):
    await register(api)
    monkeypatch.setattr(settings, "netease_link_import_enabled", True)
    requested = []

    def handler(request):
        requested.append(request.url.host)
        return httpx.Response(302, headers={"Location": "https://outside.example/"})

    original = httpx.AsyncClient
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original(transport=transport, **kwargs))
    invalid = await api.post(
        LINK, data={"body": "https://outside.example/playlist?id=123", "authorized": "true"}
    )
    assert invalid.status_code == 422 and requested == []
    response = await api.post(LINK, data={"body": PLAYLIST_URL, "authorized": "true"})
    assert response.status_code == 422 and requested == ["music.163.com"]


async def test_song_page_retries_invalid_response_but_respects_denials():
    requests = []

    def handler(request):
        identifier = request.url.params["id"]
        requests.append(identifier)
        if identifier == "11" and requests.count(identifier) == 1:
            return httpx.Response(200, text="Unexpected temporary response")
        if identifier == "22":
            return httpx.Response(403)
        if identifier == "33":
            return httpx.Response(429)
        return httpx.Response(
            200,
            html=f'''<meta property="og:music:play" content="{request.url}">
            <meta property="og:music:artist" content="Mira">''',
        )

    async with httpx.AsyncClient(base_url=ORIGIN, transport=httpx.MockTransport(handler)) as client:
        result = await read_public_track(client, "11", "First")
        assert result and result.artist == "Mira"
        assert await read_public_track(client, "22", "Private") is None
        assert await read_public_track(client, "33", "Rate limited") is None
    assert requests == ["11", "11", "22", "33"]


async def test_browser_capture_previews_and_imports_all_fifty_tracks(api, monkeypatch):
    await register(api)
    monkeypatch.setattr(settings, "netease_link_import_enabled", True)

    def unexpected(*args, **kwargs):
        raise AssertionError("Browser capture does not fetch upstream URLs")

    monkeypatch.setattr(httpx, "AsyncClient", unexpected)
    tracks = [
        {
            "position": i,
            "external_id": str(100 + i),
            "title": f"Song {i}",
            "artist": "Mira",
            "album": "Album",
            "duration_ms": 120000,
        }
        for i in range(1, 51)
    ]
    payload = {
        "url": PLAYLIST_URL,
        "name": "Browser playlist",
        "advertised_count": 50,
        "tracks": tracks,
        "authorized": True,
    }
    endpoint = "/api/v1/providers/netease/browser-preview"
    bad = await api.post(endpoint, json={**payload, "tracks": [tracks[0], tracks[0]]})
    assert bad.status_code == 422
    partial = (await api.post(endpoint, json={**payload, "tracks": [tracks[0], tracks[2]]})).json()[
        "data"
    ]
    assert partial["remote"]["partial"] is True
    preview_response = await api.post(endpoint, json=payload)
    assert preview_response.status_code == 200, preview_response.text
    preview = preview_response.json()["data"]
    assert preview["valid"] == 50 and preview["remote"] == {
        "advertised_count": 50,
        "partial": False,
        "mode": "browser",
    }
    assert (await api.get("/api/v1/tracks")).json()["data"]["total"] == 0
    result = await api.post(
        f"/api/v1/providers/imports/{preview['id']}/confirm", json={"confirmed": True}
    )
    assert result.status_code == 200, result.text
    created = result.json()["data"]
    playlist = (await api.get(f"/api/v1/playlists/{created['playlist_id']}")).json()["data"]
    assert [(track["title"], track["duration_ms"]) for track in playlist["tracks"]] == [
        (f"Song {i}", 120000) for i in range(1, 51)
    ]
