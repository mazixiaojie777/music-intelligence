import hashlib
import json
import re
import unicodedata
from datetime import date, datetime
from difflib import SequenceMatcher
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

FORMS = {
    "remix": r"remix|混音",
    "live": r"live|现场",
    "acoustic": r"acoustic|不插电",
    "remaster": r"remaster(?:ed)?|重制",
    "explicit": r"explicit",
    "clean": r"clean|censored",
    "cover": r"cover|翻唱",
    "instrumental": r"instrumental|伴奏",
    "demo": r"demo|小样",
}
SUFFIX = re.compile(r"\s*(?:[\[(]([^\])]+)[\])]|\s[-–—]\s(.+))$")


def clean(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split())


def key(value: str) -> str:
    return " ".join(
        "".join(
            char if char.isalnum() or unicodedata.category(char).startswith("M") else " "
            for char in clean(value).casefold()
        ).split()
    )


def variants(value: str) -> set[str]:
    normalized = value.casefold()
    return {
        name
        for name, pattern in FORMS.items()
        if re.search(rf"(?<![a-z])(?:{pattern})(?![a-z])", normalized)
    }


class TrackInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=250)
    artist: str = Field(min_length=1, max_length=250)
    album: str | None = Field(default=None, max_length=250)
    version: str = Field(default="", max_length=120)
    external_id: str | None = Field(default=None, max_length=160)
    declared_source: str | None = Field(default=None, max_length=32)
    isrc: str | None = None
    mbid: UUID | None = None
    duration_ms: int | None = Field(default=None, ge=1, le=86400000)
    release_date: str | None = Field(default=None, max_length=10)
    language: str | None = Field(default=None, max_length=50)
    tags: list[str] = Field(default_factory=list, max_length=30)
    genres: list[str] = Field(default_factory=list, max_length=30)
    played_at: datetime | None = None
    collected_at: datetime | None = None

    @field_validator("title", "artist", "album", "version", "language")
    @classmethod
    def normalize_text(cls, value: str | None):
        return clean(value) if value is not None else None

    @field_validator("title", "artist")
    @classmethod
    def require_name(cls, value: str):
        if not value:
            raise ValueError("name required")
        return value

    @field_validator("genres", "tags")
    @classmethod
    def normalize_tags(cls, values: list[str]):
        labels: dict[str, str] = {}
        for value in values:
            label = clean(value)
            if not label or len(label) > 80:
                raise ValueError("invalid label")
            labels.setdefault(key(label) or label.casefold(), label)
        return list(labels.values())

    @field_validator("isrc")
    @classmethod
    def normalize_isrc(cls, value: str | None):
        if value is None:
            return None
        result = value.replace("-", "").upper()
        if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", result):
            raise ValueError("invalid ISRC")
        return result

    @field_validator("release_date")
    @classmethod
    def validate_release(cls, value: str | None):
        if value:
            if not re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", value):
                raise ValueError("invalid release date")
            date.fromisoformat(value + {4: "-01-01", 7: "-01", 10: ""}[len(value)])
        return value

    @field_validator("played_at", "collected_at")
    @classmethod
    def require_timezone(cls, value: datetime | None):
        if value is not None and value.utcoffset() is None:
            raise ValueError("timestamp requires time zone")
        return value


def normalized(track: TrackInput, source: str) -> dict:
    title = track.title
    suffixes: list[str] = []
    while match := SUFFIX.search(title):
        label = match.group(1) or match.group(2)
        if not variants(label) or not title[: match.start()].strip():
            break
        suffixes.insert(0, clean(label))
        title = title[: match.start()].strip()
    labels = [label for label in [track.version, *suffixes] if label]
    version = " / ".join(dict.fromkeys(labels))[:120]
    title_key = key(title) or title.casefold()
    artist_key = key(track.artist) or track.artist.casefold()
    mbid = str(track.mbid) if track.mbid else None
    identity = (
        ("isrc", track.isrc, key(version))
        if track.isrc
        else ("mbid", mbid, key(version))
        if mbid
        else ("metadata", title_key, artist_key, key(track.album or ""), key(version), track.duration_ms)
    )
    identifier = track.external_id or ""
    url = (
        f"https://music.163.com/song?id={identifier}"
        if source == "netease" and re.fullmatch(r"[1-9][0-9]{0,19}", identifier)
        else None
    )
    return {
        "title": track.title,
        "title_key": title_key,
        "artist": track.artist,
        "artist_key": artist_key,
        "album": track.album,
        "version": version,
        "isrc": track.isrc,
        "mbid": mbid,
        "duration_ms": track.duration_ms,
        "release_date": track.release_date,
        "language": track.language,
        "tags": track.tags,
        "genres": track.genres,
        "official_url": url,
        "fingerprint": hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest(),
    }


def compare(left, right) -> tuple[float, str]:
    if key(left.version) != key(right.version) and left.version and right.version:
        return 0.0, "版本有差异"
    if bool(left.version) != bool(right.version):
        return 0.0, "版本信息不一致"
    if left.isrc and right.isrc:
        if left.isrc != right.isrc:
            return 0.0, "ISRC 不一致"
        return 1.0, "ISRC 一致"
    if left.mbid and right.mbid:
        if left.mbid != right.mbid:
            return 0.0, "MusicBrainz 录音标识不一致"
        return 0.99, "MusicBrainz 录音标识一致"
    if left.artist_key != right.artist_key:
        return 0.0, "艺术家不一致"
    if left.duration_ms and right.duration_ms and abs(left.duration_ms - right.duration_ms) > 7000:
        return 0.0, "录音时长有差异"
    album = bool(left.album and right.album and key(left.album) == key(right.album))
    if left.title_key == right.title_key:
        return (0.96 if album else 0.88), ("歌名、艺人、专辑一致" if album else "歌名、艺人一致")
    ratio = SequenceMatcher(None, left.title_key, right.title_key, autojunk=False).ratio()
    if ratio >= 0.8:
        return round(0.63 + 0.18 * ratio + 0.04 * album, 3), "歌名近似，艺人一致"
    return 0.0, "录音信息不足"
