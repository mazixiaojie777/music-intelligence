from uuid import uuid4

from locust import HttpUser, between, task
from locust.exception import StopUser


class WorkspaceReader(HttpUser):
    wait_time = between(0.75, 1.6)

    def on_start(self):
        result = self.client.post(
            "/api/v1/auth/register",
            json={
                "name": "Performance test",
                "email": f"perf-{uuid4().hex}@example.com",
                "password": "isolated performance instance only",
            },
        )
        if result.status_code != 201:
            raise StopUser
        access = result.json()["data"]["access_token"]
        self.client.headers.update({"Authorization": f"Bearer {access}"})
        tracks = ["title,artist,album,genres"]
        tracks.extend(
            f"Track {index},Artist {index % 24},Album {index % 10},Ambient" for index in range(120)
        )
        preview = self.client.post(
            "/api/v1/providers/netease/import",
            files={"file": ("performance.csv", "\n".join(tracks), "text/csv")},
        )
        if preview.status_code != 200:
            raise StopUser
        identifier = preview.json()["data"]["id"]
        imported = self.client.post(
            f"/api/v1/providers/imports/{identifier}/confirm",
            json={"confirmed": True},
            name="/api/v1/providers/imports/[id]/confirm",
        )
        if imported.status_code != 200:
            raise StopUser

    @task(4)
    def library(self):
        self.client.get("/api/v1/tracks?limit=30")

    @task(2)
    def overview(self):
        self.client.get("/api/v1/analytics/overview")

    @task
    def playlists(self):
        self.client.get("/api/v1/playlists")
