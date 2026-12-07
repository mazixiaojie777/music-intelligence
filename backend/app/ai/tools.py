from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.analytics.metrics import playlist_metrics, statistics
from app.connectors.base.policy import sources_for
from app.recommendation.engine import recommend
from app.services.catalog import favorite_artist_counts, metadata_matches, recent_favorite_metadata
from app.services.library import owned_playlist

DESCRIPTIONS = {
    "get_music_profile": ("查询音乐画像", {}),
    "get_top_artists": ("查询收藏艺人榜", {}),
    "get_top_tracks": ("查询收藏曲目与播放排名", {}),
    "get_top_albums": ("查询收藏专辑榜", {}),
    "get_genre_distribution": ("查询收藏的流派分布", {}),
    "get_listening_timeline": ("查询明确提供的播放事件时间序列", {}),
    "analyze_playlist": ("分析已选择的歌单", {}),
    "compare_artists": ("按输入名称对比收藏艺人", {"left": "艺人一", "right": "艺人二"}),
    "compare_playlists": ("对比已选择的两首歌单", {}),
    "search_music_metadata": ("查询可获授权的音乐元数据", {"query": "搜索词"}),
    "generate_recommendations": ("查找另行授权给模型的候选曲目，按本地收藏相似度排序", {}),
    "generate_music_report": ("为音乐报告收集统计依据", {}),
}
SPEC = [
    {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {
                    arg: {"type": "string", "description": label} for arg, label in args.items()
                },
                "required": list(args),
                "additionalProperties": False,
            },
        },
    }
    for name, (description, args) in DESCRIPTIONS.items()
]


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ArtistArgs(NoArgs):
    left: str = Field(min_length=1, max_length=150)
    right: str = Field(min_length=1, max_length=150)


class SearchArgs(NoArgs):
    query: str = Field(min_length=1, max_length=150)


class ChatInput(BaseModel):
    question: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    conversation_id: str | None = Field(default=None, max_length=36)
    playlist_ids: list[str] = Field(default_factory=list, max_length=2)
    local_profile: bool = False


class ReportRequest(BaseModel):
    title: str = Field(default="我的音乐报告", min_length=1, max_length=160, pattern=r"\S")
    kind: Literal["profile", "monthly", "annual", "playlist", "artist", "genre", "discovery"] = "profile"
    ai: bool = False
    playlist_id: str | None = Field(default=None, max_length=36)


async def execute(name, args, db, owner, stats, playlist_ids):
    if name not in DESCRIPTIONS:
        return {"available": False, "reason": "工具未注册"}
    if name == "compare_artists":
        selected = ArtistArgs.model_validate(args)
        return await favorite_artist_counts(
            db, owner, (selected.left, selected.right), sources_for("ai")
        )
    if name == "search_music_metadata":
        selected_term = SearchArgs.model_validate(args)
        return {"items": await metadata_matches(db, owner, selected_term.query, sources_for("ai"))}
    NoArgs.model_validate(args)
    if name in {"analyze_playlist", "compare_playlists"}:
        required = 2 if name == "compare_playlists" else 1
        if len(playlist_ids) < required:
            return {"available": False, "reason": "需要在界面选择歌单"}
        values = []
        for playlist_id in playlist_ids[:required]:
            playlist = await owned_playlist(db, owner, playlist_id)
            if playlist.source not in sources_for("ai"):
                values.append({"available": False, "reason": "来源未开放模型处理"})
            else:
                result = await playlist_metrics(db, playlist, sources_for("ai"))
                if result["restricted_count"]:
                    result = {"available": False, "reason": "歌单包含模型处理受限的数据"}
                values.append(result)
        return {"playlists": values}
    if name == "generate_recommendations":
        recommendations = await recommend(
            db, owner, limit=6, allowed=sources_for("ai"), for_external_ai=True
        )
        return {
            "status": recommendations["status"],
            "source": "另行授权的候选文件",
            "items": [
                {
                    "title": item["track"]["title"],
                    "artist": item["track"]["artist"],
                    "album": item["track"]["album"],
                    "reasons": item["reasons"],
                    "similarity": item["confidence"],
                }
                for item in recommendations["items"]
            ],
        }
    fields = {
        "get_top_artists": ["artists"],
        "get_top_tracks": ["top_played_tracks"],
        "get_top_albums": ["albums"],
        "get_genre_distribution": ["genres"],
        "get_listening_timeline": ["timeline", "heatmap", "coverage"],
        "get_music_profile": ["counts", "artists", "genres", "decades", "languages", "coverage"],
        "generate_music_report": ["counts", "genres", "artists", "timeline", "coverage"],
    }
    if name == "get_top_tracks":
        return {
            "recent_collections": await recent_favorite_metadata(db, owner, sources_for("ai")),
            "top_played_tracks": stats["top_played_tracks"],
        }
    return {
        field: stats[field][:30] if isinstance(stats[field], list) else stats[field]
        for field in fields[name]
    }


async def permitted_statistics(db, owner, dates=(None, None)):
    return await statistics(db, owner, dates, allowed=sources_for("ai"))
