"""Generate import fixtures or verify the HTTP workflow against a running dev instance."""

import argparse
import csv
import io
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

API = "/api/v1"
IMPORTS = f"{API}/providers/imports"
PLAYLIST_NAME = "Synthetic import verification"
LARGE_COUNTS = (1950, 30, 20)


def sample(unique: int, duplicate: int, invalid: int) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["title", "artist", "external_id", "duration_ms"])
    tracks = [
        (f"Synthetic track {i + 1:04}", f"Synthetic artist {i % 25 + 1:02}", f"{i + 1}", 180000)
        for i in range(unique)
    ]
    writer.writerows(tracks)
    writer.writerows(tracks[:duplicate])
    writer.writerows((f"Incomplete track {i + 1}", "", "", "invalid-ms") for i in range(invalid))
    return stream.getvalue().encode("utf-8")


def expect_equal(label: str, actual, expected) -> None:
    if actual != expected:
        raise SystemExit(f"{label}: expected {expected!r}, received {actual!r}")


def verify(base_url: str) -> dict:
    import httpx

    unique, duplicate, invalid = LARGE_COUNTS
    content = sample(*LARGE_COUNTS)
    with httpx.Client(base_url=base_url, timeout=30, headers={"X-Music-Client": "1"}) as client:

        def request(method, path, **kwargs):
            response = client.request(method, path, **kwargs)
            response.raise_for_status()
            return response.json()["data"]

        health = request("GET", f"{API}/health")
        registered = request(
            "POST",
            f"{API}/auth/register",
            json={
                "email": f"import-verification-{uuid4().hex}@example.com",
                "name": "Synthetic import verification",
                "password": uuid4().hex,
            },
        )
        client.headers["Authorization"] = f"Bearer {registered['access_token']}"
        start = perf_counter()
        preview = request(
            "POST",
            f"{API}/providers/netease/import",
            files={
                "file": ("synthetic-tracks.csv", content, "text/csv"),
            },
            data={"name": PLAYLIST_NAME},
        )
        preview_ms = (perf_counter() - start) * 1000
        confirm_path = f"{IMPORTS}/{preview['id']}/confirm"
        options = {"confirmed": True, "deduplicate": True}
        start = perf_counter()
        result = request("POST", confirm_path, json=options)
        confirm_ms = (perf_counter() - start) * 1000
        start = perf_counter()
        replay = request("POST", confirm_path, json=options)
        replay_ms = (perf_counter() - start) * 1000
        expect_equal("input rows", preview["total"], unique + duplicate + invalid)
        expect_equal("valid rows", preview["valid"], unique + duplicate)
        expect_equal("invalid rows", len(preview["issues"]), invalid)
        expect_equal("preview duplicates", preview["duplicate_count"], duplicate)
        expect_equal("deduplicated rows", result["deduplicated_rows"], duplicate)
        expect_equal("imported entries", result["count"], unique)
        expect_equal("new tracks", result["created_tracks"], unique)
        expect_equal("replay receipt", replay, result)
        tracks = request("GET", f"{API}/tracks", params={"limit": 1})
        playlist_path = f"{API}/playlists/{result['playlist_id']}"
        playlist = request("GET", playlist_path)
        snapshots = request("GET", f"{playlist_path}/snapshots", params={"limit": 1})
        expect_equal("persisted track count", tracks["total"], unique)
        expect_equal("persisted playlist entries", playlist["track_count"], unique)
        expect_equal("playlist versions after retry", snapshots["total"], 1)
    return {
        "database": health["database"],
        "input_rows": preview["total"],
        "file_bytes": len(content),
        "valid_rows": preview["valid"],
        "success_rows": result["count"],
        "invalid_rows": len(preview["issues"]),
        "deduplicated_rows": result["deduplicated_rows"],
        "persisted_tracks": tracks["total"],
        "snapshots_after_retry": snapshots["total"],
        "preview_ms": round(preview_ms, 1),
        "confirm_ms": round(confirm_ms, 1),
        "preview_and_confirm_ms": round(preview_ms + confirm_ms, 1),
        "retry_ms": round(replay_ms, 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write-sample", type=Path, help="write a small CSV for browser import")
    mode.add_argument("--base-url", help="local dev or test instance; creates a synthetic user")
    args = parser.parse_args()
    if args.write_sample:
        args.write_sample.parent.mkdir(parents=True, exist_ok=True)
        with args.write_sample.open("xb") as destination:
            destination.write(sample(2, 1, 1))
        print(args.write_sample.resolve())
    else:
        print(json.dumps(verify(args.base_url), indent=2))


if __name__ == "__main__":
    main()
