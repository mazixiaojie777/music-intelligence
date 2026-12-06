import asyncio
import json

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from test_workflows import register, song, upload

from app.api import imports
from app.models import Snapshot, Track

IMPORTS = "/api/v1/providers/imports"


async def preview(api, content, filename="tracks.json"):
    return await api.post(f"{IMPORTS}/preview", files={"file": (filename, content)})


def confirm(api, preview_id, **options):
    return api.post(f"{IMPORTS}/{preview_id}/confirm", json={"confirmed": True, **options})


async def imported_state(api, playlist_id):
    playlist = (await api.get(f"/api/v1/playlists/{playlist_id}")).json()["data"]
    snapshots = (await api.get(f"/api/v1/playlists/{playlist_id}/snapshots")).json()["data"]
    history = (await api.get("/api/v1/providers/sync-history")).json()["data"]
    return [track["title"] for track in playlist["tracks"]], snapshots["total"], history["total"]


async def test_csv_reports_file_lines_and_fields(api):
    await register(api)
    response = await preview(
        api,
        'title,artist,duration_ms\n"First\nTake",Mira,2000\n\nMissing,,oops\nExtra,Mira,1000,unexpected',
        "tracks.csv",
    )
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    assert (result["total"], result["valid"], result["rows"][0]["row"]) == (3, 1, 2)
    assert [(item["row"], item["unit"]) for item in result["issues"]] == [(5, "line"), (6, "line")]
    assert {item["field"]: item["code"] for item in result["issues"][0]["problems"]} == {
        "artist": "missing",
        "duration_ms": "int_parsing",
    }
    assert result["issues"][1]["problems"][0]["code"] == "extra_columns"


@pytest.mark.parametrize(
    ("filename", "content", "error_code", "location", "issue_codes"),
    [
        (
            "bad.json",
            '[{"title":"A","duration_ms":-1},17]',
            "empty_import",
            (1, "record"),
            ["missing", "greater_than_equal"],
        ),
        ("bad.json", '[\n{"title": }]\n', "invalid_import", (2, "line"), ["json_syntax"]),
        ("bad.csv", 'title,artist\n"unterminated,Mira', "invalid_import", (2, "line"), ["csv_syntax"]),
    ],
)
async def test_bad_files_keep_diagnostics(api, filename, content, error_code, location, issue_codes):
    await register(api)
    response = await preview(api, content, filename)
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == error_code
    first = error["issues"][0]
    assert (first["row"], first["unit"]) == location
    assert [item["code"] for item in first["problems"]] == issue_codes


@pytest.mark.parametrize("deduplicate", [True, False])
async def test_preview_uses_confirmed_identity_for_duplicate_rows(api, deduplicate):
    await register(api)
    rows = [
        song("A", external_id="1"),
        {"title": "Missing artist"},
        song("B", external_id="1"),
        song("B", external_id="2"),
        song("B", external_id="3"),
    ]
    response = await preview(api, json.dumps(rows))
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    assert [(row["duplicate_in_file"]) for row in result["rows"]] == [False, True, False, True]
    assert result["duplicate_count"] == 2
    assert [row["row"] for row in result["rows"]] == [1, 3, 4, 5]
    assert [(row["duplicate_of"], row["duplicate_reason"]) for row in result["rows"][1::2]] == [
        (1, "external_id"),
        (4, "fingerprint"),
    ]
    saved = await confirm(api, result["id"], deduplicate=deduplicate)
    assert saved.status_code == 200, saved.text
    receipt = saved.json()["data"]
    assert receipt["created_tracks"] == 2
    assert (receipt["count"], receipt["deduplicated_rows"]) == ((2, 2) if deduplicate else (4, 0))


async def test_concurrent_confirm_persists_one_receipt_and_snapshot(api):
    await register(api)
    response = await preview(api, json.dumps([song("One"), song("Two")]))
    preview_id = response.json()["data"]["id"]
    first, second = await asyncio.gather(confirm(api, preview_id), confirm(api, preview_id))
    assert first.status_code == second.status_code == 200, (first.text, second.text)
    assert first.json() == second.json()
    assert (await api.get("/api/v1/playlists")).json()["data"]["total"] == 1
    assert (await api.get("/api/v1/tracks")).json()["data"]["total"] == 2
    assert await imported_state(api, first.json()["data"]["playlist_id"]) == (["One", "Two"], 1, 1)


async def test_failed_write_rolls_back_and_same_preview_can_retry(api, monkeypatch):
    user = await register(api)
    _, initial = await upload(api, [song("Original")])
    playlist_id = initial["playlist_id"]
    response = await preview(api, json.dumps([song("Replacement", external_id="test-id")]))
    preview_id = response.json()["data"]["id"]
    save_tracks = imports.set_playlist_tracks

    async def fail_after_flush(db, playlist, tracks):
        await save_tracks(db, playlist, tracks)
        await db.flush()
        assert (
            await db.scalar(select(func.count()).select_from(Track).where(Track.user_id == user["id"]))
            == 2
        )
        assert (
            await db.scalar(
                select(func.count()).select_from(Snapshot).where(Snapshot.playlist_id == playlist_id)
            )
            == 2
        )
        raise SQLAlchemyError("test-only failure during import")

    with monkeypatch.context() as patch:
        patch.setattr(imports, "set_playlist_tracks", fail_after_flush)
        failed = await confirm(api, preview_id, playlist_id=playlist_id)
    assert failed.status_code == 503, failed.text
    assert failed.json()["error"]["code"] == "database_error"
    titles = (await api.get("/api/v1/tracks")).json()["data"]["items"]
    assert [track["title"] for track in titles] == ["Original"]
    assert await imported_state(api, playlist_id) == (["Original"], 1, 1)
    retry = await confirm(api, preview_id, playlist_id=playlist_id)
    assert retry.status_code == 200, retry.text
    assert retry.json()["data"]["change"]["removed"][0]["title"] == "Original"
    assert retry.json()["data"]["change"]["added"][0]["title"] == "Replacement"
    assert await imported_state(api, playlist_id) == (["Replacement"], 2, 2)
