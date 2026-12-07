from dataclasses import dataclass

from app.core.http import fail


@dataclass(frozen=True)
class Permission:
    label: str
    read: bool = False
    store: bool = False
    analyze: bool = False
    ai: bool = False
    export: bool = False
    transfer: bool = False
    genre_lookup: bool = False
    retention: str = "none"


POLICY = {
    "netease": Permission(
        "网易云用户文件", read=True, store=True, analyze=True, export=True,
        genre_lookup=True, retention="until_removed"
    ),
    "local": Permission(
        "本地音乐文件",
        read=True,
        store=True,
        analyze=True,
        ai=True,
        export=True,
        genre_lookup=True,
        retention="until_removed",
    ),
    "candidate": Permission("授权候选库", read=True, store=True, export=True, retention="until_removed"),
    "spotify_snapshot": Permission("Spotify 用户快照", read=True, store=True, retention="until_removed"),
}


def require(source: str, capability: str) -> None:
    if not getattr(POLICY.get(source), capability, False):
        fail(403, "source_policy_denied", "该来源未开放此用途")


def sources_for(capability: str) -> tuple[str, ...]:
    return tuple(source for source, rule in POLICY.items() if getattr(rule, capability, False))
