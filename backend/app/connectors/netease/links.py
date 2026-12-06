import re
from urllib.parse import parse_qs, urlsplit

from app.core.http import fail


def playlist_link(raw: str) -> str:
    try:
        parsed = urlsplit(raw.strip())
        if parsed.scheme != "https" or parsed.netloc.lower() not in {"music.163.com", "y.music.163.com"}:
            raise ValueError
        route = urlsplit(parsed.fragment) if parsed.fragment.startswith("/") else parsed
        if route.path.rstrip("/") not in {"/playlist", "/m/playlist"}:
            raise ValueError
        values = parse_qs(route.query).get("id", [])
        if len(values) != 1 or not re.fullmatch(r"[1-9][0-9]{0,19}", values[0]):
            raise ValueError
    except ValueError:
        fail(422, "invalid_playlist_link", "请输入包含歌单 ID 的网易云官方 HTTPS 链接")
    return f"https://music.163.com/playlist?id={values[0]}"
