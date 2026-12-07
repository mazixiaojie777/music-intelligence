import json
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.ai import provider
from app.connectors.base.policy import require
from app.connectors.netease.links import playlist_link
from app.main import app


async def register(api, label="Collector"):
    created = await api.post(
        "/api/v1/auth/register",
        json={
            "name": label,
            "email": f"{uuid4().hex}@example.com",
            "password": "test phrase 129!",
        },
    )
    assert created.status_code == 201, created.text
    api.headers["Authorization"] = "Bearer " + created.json()["data"]["access_token"]
    return created.json()["data"]["user"]


async def upload(api, rows, source="local", *, playlist_id=None, source_url=None, ai_allowed=False):
    form = {"source": source}
    if source_url:
        form["source_url"] = source_url
    preview = await api.post(
        "/api/v1/providers/imports/preview",
        data=form,
        files={
            "file": (
                "tracks.json",
                json.dumps({"name": "Archive", "tracks": rows}).encode(),
                "application/json",
            ),
        },
    )
    assert preview.status_code == 200, preview.text
    parsed = preview.json()["data"]
    confirmed = await api.post(
        f"/api/v1/providers/imports/{parsed['id']}/confirm",
        json={
            "confirmed": True,
            "playlist_id": playlist_id,
            "external_ai_permission": ai_allowed,
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    return parsed, confirmed.json()["data"]


def song(title, artist="Yuzu", **fields):
    return {"title": title, "artist": artist, "genres": "Ambient|Electronic", **fields}


async def test_local_music_profile_works_without_model_or_external_consent(api, monkeypatch):
    await register(api)
    await upload(api, [song("Rain", "Local Artist")])
    await upload(api, [song("Tides", "NetEase Artist")], source="netease")

    async def no_external_call(*_args, **_kwargs):
        pytest.fail("A local profile must not call the model")

    monkeypatch.setattr(provider, "completion", no_external_call)
    monkeypatch.setattr(provider, "configured", lambda: False)
    response = await api.post("/api/v1/ai/chat", json={"question": "我的音乐品味怎么样？"})
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    assert result["usage"] is None and "你收藏了 2 首歌" in result["content"]
    assert "Local Artist" in result["content"] and "NetEase Artist" in result["content"]
    assert set(result["evidence"][0]["sources"]) == {"local", "netease"}


@pytest.mark.asyncio
async def test_refresh_rotation_and_logout(api):
    await register(api)
    original = api.cookies.get("mi_refresh")
    addressed = await api.get("/api/v1/users/me")
    assert addressed.status_code == 200
    rotated = await api.post("/api/v1/auth/refresh")
    assert rotated.status_code == 200
    new_token = api.cookies.get("mi_refresh")
    assert original and new_token and original != new_token
    unsafe = await api.post("/api/v1/auth/refresh", headers={"Origin": "https://outside.example"})
    assert unsafe.status_code == 403
    no_header = await api.post("/api/v1/auth/refresh", headers={"X-Music-Client": "0"})
    assert no_header.status_code == 403
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as anonymous:
        replay = await anonymous.post(
            "/api/v1/auth/refresh", headers={"X-Music-Client": "1", "Cookie": f"mi_refresh={original}"}
        )
        assert replay.status_code == 401
    assert (await api.post("/api/v1/auth/logout")).status_code == 200
    assert (await api.get("/api/v1/users/me")).status_code == 401


@pytest.mark.asyncio
async def test_csv_preview_snapshot_and_collections(api):
    await register(api)
    content = "title,artist,album,played_at,genres\nFirst,Yuzu,Day,2025-01-02T01:00:00+08:00,Ambient\nSecond,Yuzu,Day,,Electronic"
    preview = await api.post(
        "/api/v1/providers/netease/import", files={"file": ("real.csv", content, "text/csv")}
    )
    assert preview.status_code == 200, preview.text
    preview_id = preview.json()["data"]["id"]
    assert (await api.get("/api/v1/tracks")).json()["data"]["total"] == 0
    denied = await api.post(f"/api/v1/providers/imports/{preview_id}/confirm", json={"confirmed": False})
    assert denied.status_code == 422
    first = await api.post(f"/api/v1/providers/imports/{preview_id}/confirm", json={"confirmed": True})
    assert first.status_code == 200, first.text
    playlist_id = first.json()["data"]["playlist_id"]
    again = await api.post(f"/api/v1/providers/imports/{preview_id}/confirm", json={"confirmed": True})
    assert again.json() == first.json()
    detail = (await api.get(f"/api/v1/playlists/{playlist_id}")).json()["data"]
    assert detail["track_count"] == 2
    analytics = (await api.get("/api/v1/analytics/overview")).json()["data"]
    assert analytics["counts"]["tracks"] == 2
    assert analytics["counts"]["plays"] == 1
    assert analytics["heatmap"] == [{"day": 2, "hour": 17, "count": 1}]
    updated = await upload(api, [song("Third")], "netease", playlist_id=playlist_id)
    assert updated[1]["change"]["added"][0]["title"] == "Third"
    assert len(updated[1]["change"]["removed"]) == 2
    await upload(api, [song("Third")], "netease", playlist_id=playlist_id)
    snapshots = (await api.get(f"/api/v1/playlists/{playlist_id}/snapshots")).json()["data"]["items"]
    assert len(snapshots) == 2
    restored = await api.post(f"/api/v1/playlists/{playlist_id}/snapshots/{snapshots[-1]['id']}/restore")
    assert restored.status_code == 200, restored.text
    assert restored.json()["data"]["track_count"] == 2
    exported = await api.get(f"/api/v1/playlists/{playlist_id}/export")
    assert exported.json()["tracks"][0]["title"] == "First"
    assert (await api.get("/api/v1/notifications")).json()["data"]["total"] == 2


@pytest.mark.asyncio
async def test_recommendation_reports_and_isolation(api):
    await register(api)
    _, first = await upload(api, [song("Rain", isrc="USABC2500001", release_date="2025")])
    await upload(api, [song("Rain", isrc="USABC2500001"), song("Rain (Live)")], "netease")
    await upload(
        api, [song("Dawn", release_date="2025"), song("Rain", isrc="USABC2500001")], "candidate"
    )
    library = (await api.get("/api/v1/tracks?source=local")).json()["data"]["items"]
    suggestions = (await api.get("/api/v1/recommendations")).json()["data"]["items"]
    assert [item["track"]["title"] for item in suggestions] == ["Dawn"]
    assert suggestions[0]["confidence"] > 0
    item = suggestions[0]["track"]["id"]
    add = await api.post(f"/api/v1/playlists/{first['playlist_id']}/tracks", json={"track_id": item})
    assert add.status_code == 200, add.text
    assert (
        await api.post("/api/v1/recommendations/feedback", json={"track_id": item, "action": "dismiss"})
    ).status_code == 200
    assert not (await api.get("/api/v1/recommendations")).json()["data"]["items"]
    output = await api.post("/api/v1/ai/reports", json={"title": "Evidence"})
    assert output.status_code == 201, output.text
    report_id = output.json()["data"]["id"]
    report = await api.get(f"/api/v1/ai/reports/{report_id}/download")
    assert "实际数据" in report.text and "null" in report.text
    research = await api.post(
        "/api/v1/research/query",
        json={"metrics": ["genres", "counts"], "source": "netease", "compare_source": "local"},
    )
    assert research.status_code == 201, research.text
    exported = await api.post("/api/v1/research/export", json={"run_id": research.json()["data"]["id"]})
    assert exported.status_code == 200
    assert "comparison" in exported.text
    other = await register(api, "Other owner")
    assert other["name"] == "Other owner"
    assert (await api.get(f"/api/v1/playlists/{first['playlist_id']}")).status_code == 404
    assert (await api.get(f"/api/v1/tracks/{library[0]['id']}")).status_code == 404
    assert (await api.get(f"/api/v1/ai/reports/{report_id}/download")).status_code == 404
    assert (await api.get("/api/v1/analytics/overview")).json()["data"]["counts"]["tracks"] == 0


@pytest.mark.asyncio
async def test_removed_feature_endpoints(api):
    await register(api)
    assert "apple" not in (await api.get("/api/v1/providers")).json()["data"]
    assert "apple" not in (await api.get("/api/v1/providers/status")).json()["data"]
    for method, path in [
        ("GET", "providers/apple/developer-token"),
        ("POST", "providers/apple/connect"),
        ("DELETE", "providers/apple/disconnect"),
        ("GET", "matches"),
        ("POST", "matches"),
    ]:
        assert (await api.request(method, f"/api/v1/{path}")).status_code == 404


@pytest.mark.asyncio
async def test_ai_evidence_excludes_restricted_sources(api, monkeypatch):
    await register(api)
    await upload(api, [song("Hidden Title", "Hidden Artist")], "netease")
    await upload(api, [song("Allowed Title", "Allowed Artist")])
    blocked = await api.post("/api/v1/ai/chat", json={"question": "Who appears in my library?"})
    assert blocked.status_code == 403
    await api.patch("/api/v1/users/me", json={"ai_consent": True})
    calls = []

    async def completion(messages, tools=None):
        calls.append(json.dumps(messages, ensure_ascii=False))
        if tools:
            return {
                "tool_calls": [
                    {
                        "id": "fixture",
                        "type": "function",
                        "function": {"name": "get_top_artists", "arguments": "{}"},
                    }
                ]
            }, 10
        return {"content": "Fixture response based on the tool."}, 20

    monkeypatch.setattr(provider, "configured", lambda: True)
    monkeypatch.setattr(provider, "completion", completion)
    response = await api.post("/api/v1/ai/chat", json={"question": "Who appears in my library?"})
    assert response.status_code == 200, response.text
    evidence = response.json()["data"]["evidence"]
    assert evidence[0]["sources"] == ["local"]
    assert "Allowed Artist" in calls[-1] and "Hidden Artist" not in calls[-1]
    assert response.json()["data"]["usage"] == 30


@pytest.mark.asyncio
async def test_ai_recommendations_require_explicit_candidate_permission(api, monkeypatch):
    await register(api)
    await api.patch("/api/v1/users/me", json={"ai_consent": True})
    await upload(api, [song("Seed")])
    await upload(api, [song("Private Candidate")], "candidate")
    await upload(api, [song("Eligible Candidate")], "candidate", ai_allowed=True)
    calls = []

    async def completion(messages, tools=None):
        calls.append(json.dumps(messages, ensure_ascii=False))
        if tools:
            return {
                "tool_calls": [
                    {
                        "id": "fixture",
                        "type": "function",
                        "function": {
                            "name": "generate_recommendations",
                            "arguments": "{}",
                        },
                    }
                ]
            }, None
        return {"content": "Fixture answer based on an authorized candidate."}, None

    monkeypatch.setattr(provider, "configured", lambda: True)
    monkeypatch.setattr(provider, "completion", completion)
    response = await api.post("/api/v1/ai/chat", json={"question": "What would you recommend?"})
    assert response.status_code == 200, response.text
    assert "Eligible Candidate" in calls[-1] and "Private Candidate" not in calls[-1]
    conversation = response.json()["data"]["conversation_id"]
    await upload(api, [song("Eligible Candidate")], "candidate")
    response = await api.post(
        "/api/v1/ai/chat",
        json={
            "question": "Any recommendation now?",
            "conversation_id": conversation,
        },
    )
    assert response.status_code == 200, response.text
    assert "Eligible Candidate" not in calls[-1]


def test_unknown_source_and_link_policy():
    from fastapi import HTTPException

    assert (
        playlist_link("https://music.163.com/#/playlist?id=42") == "https://music.163.com/playlist?id=42"
    )
    with pytest.raises(HTTPException):
        playlist_link("https://music.163.com@outside.example/playlist?id=42")
    with pytest.raises(HTTPException):
        require("apple", "ai")
    with pytest.raises(HTTPException):
        require("unknown", "store")


@pytest.mark.asyncio
async def test_snapshot_source_and_provenance(api):
    await register(api)
    first = await upload(api, [song("First"), song("Second")], "spotify_snapshot")
    identifier = first[1]["playlist_id"]
    same = await upload(api, [song("First"), song("Second")], "spotify_snapshot")
    assert same[1]["playlist_id"] == identifier
    assert same[1]["change"] is None
    changed = await upload(api, [song("Second"), song("Third")], "spotify_snapshot")
    assert changed[1]["change"]["added"][0]["title"] == "Third"
    assert changed[1]["change"]["removed"][0]["title"] == "First"
    assert (await api.get("/api/v1/notifications")).json()["data"]["total"] == 1
    assert (await api.get(f"/api/v1/playlists/{identifier}/export")).status_code == 403
    assert (await api.get("/api/v1/analytics/overview")).json()["data"]["counts"]["tracks"] == 0
    prohibited = await api.post(
        "/api/v1/providers/imports/preview",
        data={"source": "local"},
        files={"file": ("backup.json", json.dumps([song("Imported", source="netease")]))},
    )
    assert prohibited.status_code == 422
    assert prohibited.json()["error"]["code"] == "import_source_mismatch"


@pytest.mark.asyncio
async def test_account_deletion_and_research_comparison(api):
    await register(api)
    await upload(api, [song("A", "Artist A"), song("B", "Artist B"), song("C", "Artist A")])
    run = await api.post(
        "/api/v1/research/query",
        json={
            "metrics": ["counts"],
            "entity_dimension": "artist",
            "entity_left": "Artist A",
            "entity_right": "Artist B",
        },
    )
    assert run.status_code == 201, run.text
    assert [
        item["metrics"]["counts"]["tracks"] for item in run.json()["data"]["result"]["entities"]
    ] == [2, 1]
    rejected = await api.request("DELETE", "/api/v1/users/me", json={"password": "wrong phrase"})
    assert rejected.status_code == 403
    removed = await api.request("DELETE", "/api/v1/users/me", json={"password": "test phrase 129!"})
    assert removed.status_code == 200
    assert (await api.get("/api/v1/tracks")).status_code == 401


@pytest.mark.asyncio
async def test_maximum_import_and_external_ids(api):
    await register(api)
    rows = [song(f"Song {i}", external_id=f"{i + 1}", isrc=f"USABC25{i:05d}") for i in range(2000)]
    _, imported = await upload(api, rows, "netease")
    assert imported["created_tracks"] == 2000
    tracks = (await api.get("/api/v1/tracks?q=Song%201999")).json()["data"]["items"]
    assert len(tracks) == 1
    details = (await api.get("/api/v1/tracks/" + tracks[0]["id"])).json()["data"]
    assert {entry["namespace"]: entry["value"] for entry in details["identifiers"]} == {
        "netease": "2000",
        "isrc": "USABC2501999",
    }
