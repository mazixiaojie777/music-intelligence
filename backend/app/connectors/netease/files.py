import csv
import io
import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal, Never, TypedDict

from pydantic import ValidationError

from app.core.config import settings
from app.core.http import fail
from app.services.metadata import TrackInput

ALIASES = {
    "title": ("title", "name", "歌曲", "歌曲名", "歌名"),
    "artist": ("artist", "artists", "ar", "歌手", "艺人"),
    "album": ("album", "al", "专辑"),
    "external_id": ("external_id", "id", "track_id", "歌曲id"),
    "declared_source": ("source",),
    "duration_ms": ("duration_ms", "dt", "duration"),
    "genres": ("genres", "genre", "流派"),
    "tags": ("tags", "标签"),
    "version": ("version", "版本"),
    "release_date": ("release_date", "发行日期"),
    "isrc": ("isrc",),
    "mbid": ("mbid",),
    "language": ("language", "语言"),
    "played_at": ("played_at",),
    "collected_at": ("collected_at",),
}


def label(value):
    if isinstance(value, dict):
        return value.get("name")
    return value


def input_row(row: dict) -> TrackInput:
    row = {
        str(k).strip().casefold(): value
        for k, value in row.items()
        if k is not None and value is not None and value != ""
    }
    item = {}
    for field, aliases in ALIASES.items():
        for alias in aliases:
            if alias in row:
                item[field] = row[alias]
                break
    item["album"] = label(item.get("album"))
    artist = item.get("artist")
    if isinstance(artist, list):
        item["artist"] = " / ".join(name for part in artist if isinstance(name := label(part), str))
    if isinstance(item.get("external_id"), int) and not isinstance(item["external_id"], bool):
        item["external_id"] = str(item["external_id"])
    for field in ("genres", "tags"):
        if isinstance(item.get(field), str):
            item[field] = [x.strip() for x in item[field].replace(";", "|").split("|") if x.strip()]
    return TrackInput.model_validate(item)


@dataclass(frozen=True)
class ImportHints:
    name: str = ""
    description: str = ""
    category: str = ""
    source_url: str = ""
    source: str = ""


Unit = Literal["line", "record"]


class Problem(TypedDict):
    field: str | None
    code: str
    message: str


class Issue(TypedDict):
    row: int
    unit: Unit
    message: str
    problems: list[Problem]


@dataclass(frozen=True)
class ParsedImport:
    rows: list[tuple[int, TrackInput]]
    issues: list[Issue]
    hints: ImportHints
    total: int
    row_unit: Unit


def issue(row: int, unit: Unit, problems: list[Problem]) -> Issue:
    message = "；".join(
        f"{problem['field']} {problem['message']}" if problem["field"] else problem["message"]
        for problem in problems
    )
    return {"row": row, "unit": unit, "message": message, "problems": problems}


def invalid_syntax(row: int, code: str, message: str) -> Never:
    fail(
        422,
        "invalid_import",
        "文件格式错误",
        issues=[
            issue(
                row,
                "line",
                [
                    {"field": None, "code": code, "message": message},
                ],
            )
        ],
    )


def json_records(text: str) -> tuple[ImportHints, list]:
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as error:
        invalid_syntax(error.lineno, "json_syntax", f"JSON 语法错误（第 {error.colno} 列）")
    except (RecursionError, ValueError):
        fail(422, "invalid_import", "JSON 内容无法解析")
    hints = ImportHints()
    if isinstance(raw, dict):
        wrapped = raw.get("playlist", raw)
        if not isinstance(wrapped, dict):
            fail(422, "invalid_import", "JSON 的 playlist 必须是对象")

        def text_field(field, limit):
            value = wrapped.get(field)
            return value.strip()[:limit] if isinstance(value, str) else ""

        hints = ImportHints(
            name=text_field("name", 180) or text_field("title", 180),
            description=text_field("description", 1000),
            category=text_field("category", 80),
            source_url=text_field("source_url", 1000),
            source=text_field("source", 32),
        )
        raw = wrapped.get("tracks", wrapped.get("songs"))
    if not isinstance(raw, list):
        fail(422, "invalid_import", "JSON 必须是曲目数组，或包含 tracks 或 songs 数组")
    return hints, raw


def csv_records(text: str) -> Iterator[tuple[int, object]]:
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    header: list[str] | None = None
    while True:
        line = reader.line_num + 1
        try:
            columns = next(reader)
        except StopIteration:
            return
        except csv.Error:
            invalid_syntax(line, "csv_syntax", "CSV 解析失败，请检查引号或字段长度")
        if not columns:
            continue
        if header is None:
            header = columns
        else:
            yield line, dict(zip(header, columns, strict=False)) if len(columns) <= len(header) else None


VALIDATION_MESSAGES = {
    "missing": "缺少必填值",
    "string_type": "必须是文本",
    "string_too_short": "不能为空",
    "string_too_long": "文本过长",
    "int_parsing": "必须是整数（毫秒）",
    "int_from_float": "必须是整数（毫秒）",
    "int_type": "必须是整数（毫秒）",
    "greater_than_equal": "必须大于或等于 1 毫秒",
    "less_than_equal": "不得超过 86400000 毫秒",
    "list_type": "必须是标签数组或分隔文本",
    "too_long": "最多支持 30 个标签",
    "uuid_parsing": "必须是有效的 UUID",
    "uuid_type": "必须是有效的 UUID",
}
FIELD_FORMATS = {
    "title": "必须是非空文本",
    "artist": "必须是非空文本",
    "isrc": "必须是有效的 ISRC",
    "release_date": "必须是有效的 YYYY、YYYY-MM 或 YYYY-MM-DD 日期",
    "played_at": "必须是带时区的日期时间",
    "collected_at": "必须是带时区的日期时间",
    "tags": "每个标签应为 1 至 80 个字符",
    "genres": "每个流派应为 1 至 80 个字符",
}


def validation_problem(error) -> Problem:
    code = error["type"]
    path = error["loc"]
    return {
        "code": code,
        "field": ".".join(map(str, path)),
        "message": VALIDATION_MESSAGES.get(code, FIELD_FORMATS.get(path[0], "格式无效")),
    }


def parse(content: bytes, filename: str = "") -> ParsedImport:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = content.decode("gb18030")
        except UnicodeDecodeError:
            fail(422, "invalid_encoding", "请提供 UTF-8 或 GB18030 文件")
    if text.lstrip().startswith(("{", "[")) or filename.lower().endswith(".json"):
        hints, raw = json_records(text)
        row_unit: Unit = "record"
        records: Iterator[tuple[int, object]] = enumerate(raw, start=1)
    else:
        hints = ImportHints()
        row_unit = "line"
        records = csv_records(text)
    valid: list[tuple[int, TrackInput]] = []
    issues: list[Issue] = []
    for count, (index, row) in enumerate(records, start=1):
        if count > settings.import_rows:
            fail(422, "invalid_row_count", f"文件需要包含 1 至 {settings.import_rows} 条记录")
        if not isinstance(row, dict):
            code, message = (
                ("extra_columns", "CSV 字段数超过标题列数")
                if row_unit == "line"
                else ("object_required", "JSON 曲目必须是对象")
            )
            issues.append(issue(index, row_unit, [{"field": None, "code": code, "message": message}]))
            continue
        try:
            valid.append((index, input_row(row)))
        except ValidationError as error:
            problems = [
                validation_problem(item)
                for item in error.errors(include_input=False, include_context=False, include_url=False)
            ]
            issues.append(issue(index, row_unit, problems))
    total = len(valid) + len(issues)
    if not total:
        fail(422, "invalid_row_count", f"文件需要包含 1 至 {settings.import_rows} 条记录")
    return ParsedImport(valid, issues, hints, total, row_unit)
