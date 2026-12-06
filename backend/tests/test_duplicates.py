from httpx import ASGITransport, AsyncClient
from test_workflows import register, song, upload

from app.main import app


async def test_cleanup_merges_imported_duplicate_and_preserves_history(api):
    await register(api)
    stamp = "2026-01-01T12:00:00+00:00"
    _, incomplete = await upload(
        api, [song("Rain", external_id="old", played_at=stamp, collected_at=stamp)]
    )
    await upload(
        api,
        [
            song("Rain", album="Tides", external_id="new", played_at=stamp),
            song("Rain (Live)", album="Tides"),
            song("Rain", album="Other release"),
        ],
    )
    await upload(api, [song("Rain", album="Tides")], "netease")
    tracks = (await api.get("/api/v1/tracks?source=local")).json()["data"]["items"]
    keep = next(row for row in tracks if row["title"] == "Rain" and row["album"] == "Tides")
    live = next(row for row in tracks if row["version"] == "Live")
    removed = next(row for row in tracks if row["album"] is None)
    path = f"/api/v1/tracks/{keep['id']}/duplicates"
    assert [row["id"] for row in (await api.get(path)).json()["data"]] == [removed["id"]]
    assert (
        await api.post(path, json={"remove_id": removed["id"], "confirmed": False})
    ).status_code == 422
    assert (await api.post(path, json={"remove_id": live["id"], "confirmed": True})).status_code == 409
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url=api.base_url, headers={"X-Music-Client": "1"}
    ) as other:
        await register(other)
        assert (await other.get(path)).status_code == 404
        assert (
            await other.post(path, json={"remove_id": removed["id"], "confirmed": True})
        ).status_code == 404

    playlist_path = f"/api/v1/playlists/{incomplete['playlist_id']}"
    snapshot = (await api.get(f"{playlist_path}/snapshots")).json()["data"]["items"][0]["id"]
    appended = await api.post(f"{playlist_path}/tracks", json={"track_id": keep["id"]})
    assert appended.json()["data"]["added"] is True
    body = {"remove_id": removed["id"], "confirmed": True}
    result = await api.post(path, json=body)
    assert result.status_code == 200, result.text
    assert (await api.post(path, json=body)).status_code == 404
    assert (await api.get(f"/api/v1/tracks/{removed['id']}")).status_code == 404
    updated = (await api.get(playlist_path)).json()["data"]
    assert [track["id"] for track in updated["tracks"]] == [keep["id"]]
    assert (await api.post(f"{playlist_path}/snapshots/{snapshot}/restore")).status_code == 200
    detail = (await api.get(f"/api/v1/tracks/{keep['id']}")).json()["data"]
    assert {identifier["value"] for identifier in detail["identifiers"]} == {"old", "new"}
    overview = (await api.get("/api/v1/analytics/overview")).json()["data"]
    assert overview["counts"]["plays"] == 1


async def test_bulk_cleanup_keeps_complete_records_and_rejects_stale_preview(api):
    await register(api)
    _, collection = await upload(
        api,
        [
            song("Rain", duration_ms=180000, played_at="2026-01-01T12:00:00+00:00"),
            song("Rain", duration_ms=181000, played_at="2026-01-01T12:00:00+00:00"),
            song("Rain", album="Tides"),
            song("Rain (Live)", album="Tides"),
            song("Snow", album="White"),
            song("Snow", album="Blue"),
            song("Snow"),
            song("Fog"),
            song("Fog", album="Sky"),
        ],
    )
    await upload(api, [song("Rain")], "netease")
    endpoint = "/api/v1/tracks/duplicates/bulk"
    preview = (await api.get(endpoint)).json()["data"]
    assert preview["count"] == 3 and preview["skipped"] == 1
    assert {group["keep"]["album"] for group in preview["groups"]} == {"Tides", "Sky"}
    assert (await api.get("/api/v1/tracks")).json()["data"]["total"] == 10
    request = {"token": preview["token"], "confirmed": True}
    assert (await api.post(endpoint, json={**request, "confirmed": False})).status_code == 422
    done = await api.post(endpoint, json=request)
    assert (done.status_code, done.json()) == (200, {"data": {"count": 3}})
    assert (await api.post(endpoint, json=request)).status_code == 409
    updated = (await api.get(f"/api/v1/playlists/{collection['playlist_id']}")).json()["data"]
    assert [(track["title"], track["album"]) for track in updated["tracks"]] == [
        ("Rain", "Tides"),
        ("Rain (Live)", "Tides"),
        ("Snow", "White"),
        ("Snow", "Blue"),
        ("Snow", None),
        ("Fog", "Sky"),
    ]
    assert (await api.get("/api/v1/analytics/overview")).json()["data"]["counts"]["plays"] == 1
