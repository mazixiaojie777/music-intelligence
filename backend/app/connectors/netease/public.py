import asyncio
import re
from dataclasses import dataclass
from html.parser import HTMLParser

import httpx

from app.connectors.netease.files import ImportHints, Issue, ParsedImport, issue
from app.connectors.netease.links import playlist_link
from app.core.http import fail
from app.services.metadata import TrackInput

ORIGIN = "https://music.163.com"
MAX_PUBLIC_TRACKS = 20
MAX_PAGE_BYTES = 1024 * 1024
SONG_LINK = re.compile(r"/song\?id=([1-9][0-9]{0,19})")
RETRYABLE_STATUS = {408, 500, 502, 503, 504}


class UnexpectedPageType(ValueError):
    pass


class PublicPage(HTMLParser):
    def __init__(self, body: str):
        super().__init__()
        self.meta: dict[str, str] = {}
        self.tracks: list[tuple[str, str]] = []
        self.count_text = ""
        self.in_count = False
        self.waiting_for_list = False
        self.playlist_div_depth = 0
        self.list_depth = 0
        self.song_id: str | None = None
        self.song_title: list[str] = []
        self.feed(body)
        self.close()

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        identifier = fields.get("id")
        if tag == "meta" and (name := fields.get("property")) and name.startswith("og:"):
            self.meta.setdefault(name, (fields.get("content") or "").strip())
        if tag == "span" and identifier == "playlist-track-count":
            self.in_count = True
        if tag == "div":
            if self.playlist_div_depth:
                self.playlist_div_depth += 1
            elif identifier == "song-list-pre-cache":
                self.playlist_div_depth = 1
                self.waiting_for_list = True
        if tag == "ul" and (self.waiting_for_list or self.list_depth):
            self.list_depth += 1
            self.waiting_for_list = False
        if tag == "a" and self.list_depth and (match := SONG_LINK.fullmatch(fields.get("href") or "")):
            self.song_id = match[1]
            self.song_title = []

    def handle_data(self, text):
        if self.in_count:
            self.count_text += text
        if self.song_id is not None:
            self.song_title.append(text)

    def handle_endtag(self, tag):
        if tag == "span":
            self.in_count = False
        if tag == "div" and self.playlist_div_depth:
            self.playlist_div_depth -= 1
            if not self.playlist_div_depth:
                self.waiting_for_list = False
                self.list_depth = 0
        if tag == "ul" and self.list_depth:
            self.list_depth -= 1
        if tag == "a" and self.song_id is not None:
            self.tracks.append((self.song_id, "".join(self.song_title).strip()))
            self.song_id = None

    @property
    def count(self) -> int | None:
        value = self.count_text.strip()
        return int(value) if re.fullmatch(r"[0-9]{1,9}", value) else None


@dataclass(frozen=True)
class PublicPlaylist:
    parsed: ParsedImport
    advertised_count: int | None
    partial: bool


async def public_page(client: httpx.AsyncClient, path: str, identifier: str) -> PublicPage:
    async with client.stream("GET", path, params={"id": identifier}) as response:
        response.raise_for_status()
        if "text/html" not in response.headers.get("content-type", "").lower():
            raise UnexpectedPageType("expected a public web page")
        content = bytearray()
        async for chunk in response.aiter_bytes():
            if len(content) + len(chunk) > MAX_PAGE_BYTES:
                raise ValueError("public page is too large")
            content.extend(chunk)
    return PublicPage(content.decode("utf-8-sig", errors="replace"))


async def read_public_track(client: httpx.AsyncClient, song_id: str, title: str) -> TrackInput | None:
    for attempt in range(2):
        try:
            async with asyncio.timeout(6):
                song = await public_page(client, "/song", song_id)
            if song.meta.get("og:music:play") != f"{ORIGIN}/song?id={song_id}":
                return None
            return TrackInput(
                title=title,
                artist=song.meta.get("og:music:artist", ""),
                album=song.meta.get("og:music:album") or None,
                external_id=song_id,
            )
        except httpx.HTTPStatusError as error:
            if error.response.status_code not in RETRYABLE_STATUS:
                return None
        except (UnexpectedPageType, httpx.TransportError, TimeoutError):
            pass
        except (httpx.HTTPError, ValueError):
            return None
        if attempt == 0:
            await asyncio.sleep(0.25)
    return None


async def read_public_playlist(raw_url: str) -> PublicPlaylist:
    url = playlist_link(raw_url)
    identifier = url.split("=", 1)[1]
    async with httpx.AsyncClient(
        base_url=ORIGIN,
        follow_redirects=False,
        timeout=5,
        headers={"Accept": "text/html", "Accept-Encoding": "identity"},
    ) as client:
        try:
            async with asyncio.timeout(8):
                playlist = await public_page(client, "/playlist", identifier)
        except (httpx.HTTPError, ValueError, TimeoutError):
            fail(422, "netease_public_unavailable", "暂时无法读取这个网易云歌单的公开页面")
        if playlist.meta.get("og:url") != url or not playlist.tracks:
            fail(422, "netease_no_public_tracks", "这个歌单的公开页面没有提供可导入的曲目")

        slots = asyncio.Semaphore(4)

        async def read_track(song_id: str, title: str) -> TrackInput | None:
            async with slots:
                return await read_public_track(client, song_id, title)

        pending = [
            asyncio.create_task(read_track(*entry)) for entry in playlist.tracks[:MAX_PUBLIC_TRACKS]
        ]
        try:
            async with asyncio.timeout(15):
                await asyncio.gather(*pending)
        except TimeoutError:
            pass
        rows: list[tuple[int, TrackInput]] = []
        issues: list[Issue] = []
        for number, task in enumerate(pending, 1):
            track = None if task.cancelled() else task.result()
            if track is not None:
                rows.append((number, track))
            else:
                issues.append(
                    issue(
                        number,
                        "record",
                        [
                            {
                                "field": None,
                                "code": "public_metadata_unavailable",
                                "message": "公开曲目页未提供可导入的信息",
                            }
                        ],
                    )
                )

    if not rows:
        fail(422, "netease_no_readable_tracks", "没有读取到可导入的公开曲目", issues=issues)
    name = (playlist.meta.get("og:title") or f"网易云歌单 {identifier}")[:180]
    parsed = ParsedImport(
        rows, issues, ImportHints(name=name, source_url=url, source="netease"), len(pending), "record"
    )
    return PublicPlaylist(
        parsed, playlist.count, playlist.count != len(rows) or len(playlist.tracks) != len(rows)
    )
