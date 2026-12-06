# 平台接口与权限

文档核查日期为 2026 年 11 月 30 日。接口可调用性及业务用途许可分别判定。规则缺失即拒绝。

## Apple Music

| 能力 | 官方路径或约束 | 应用策略 |
| --- | --- | --- |
| Web 授权 | Apple 托管 MusicKit JS，Developer Token 和 Music User Token | JWT ES256 服务端签发或使用配置的短期 Developer Token，用户 Token 保留在客户端会话内 |
| 验证授权 | `GET /v1/me/storefront` | 返回 storefront，未确认独立用户资料接口 |
| 资料库歌曲 | `GET /v1/me/library/songs` | 授权后在 Apple 专用工作区浏览 |
| 资料库艺术家与专辑 | `GET /v1/me/library/artists`、`GET /v1/me/library/albums` | 专用工作区分页读取 |
| 歌单与歌曲 | `GET /v1/me/library/playlists`、`GET /v1/me/library/playlists/{id}/tracks` | 专用工作区分页读取 |
| 创建、追加 | `POST /v1/me/library/playlists`、`POST /v1/me/library/playlists/{id}/tracks` | 用户逐次确认。其余 REST 写操作待官方契约验证 |
| 最近播放 | `GET /v1/me/recent/played/tracks`，每页最多 30 | 按有限最近播放结果展示，不推算播放次数或时间 |
| 个性化推荐 | `GET /v1/me/recommendations` | 独立工作区展示 Apple 返回的结果 |
| Replay | `GET /v1/me/music-summaries?filter[year]=latest`，支持 `top-artists`、`top-albums` 和 `top-songs` | 展示最新符合资格的年份。订阅资格仍待真实账户验证 |

Apple 条款 3.3.6(D) 将使用目的关联到用户订阅访问，并限制音乐相关文本、图片和用户元数据的使用。初始策略允许专用工作区的按需授权及歌单管理。持久保存、跨源匹配、通用分析、AI、导出和跨平台传输保持关闭，直到获得对应使用依据。无封面缓存、音频存储或转托管。状态文档记录真实服务验收情况。

- [Apple Music API](https://developer.apple.com/documentation/applemusicapi)
- [MusicKit on the Web](https://developer.apple.com/documentation/musickitjs)
- [Developer Token](https://developer.apple.com/documentation/applemusicapi/generating-developer-tokens)
- [Music User Token](https://developer.apple.com/documentation/applemusicapi/user-authentication-for-musickit)
- [最近播放](https://developer.apple.com/documentation/applemusicapi/get-v1-me-recent-played-tracks)
- [用户 Replay 数据](https://developer.apple.com/documentation/applemusicapi/get-the-user%27s-replay-data)
- [Apple 艺术家接口](https://developer.apple.com/documentation/applemusicapi/artists-api)
- [读取资料库专辑](https://developer.apple.com/documentation/applemusicapi/get-all-library-albums)
- [创建歌单](https://developer.apple.com/documentation/applemusicapi/create-a-new-library-playlist)
- [追加歌曲](https://developer.apple.com/documentation/applemusicapi/add-tracks-to-a-library-playlist)
- [Apple 开发者协议](https://developer.apple.com/support/terms/apple-developer-program-license-agreement/)

## 网易云音乐

官方协议将歌曲列表列入受知识产权保护的内容。现有 CSV/JSON 导入接受用户有权处理的文件。链接导入默认关闭，只有取得覆盖自动读取和保存曲目清单的网易云许可后才启用 `NETEASE_LINK_IMPORT_ENABLED`。开启时依据固定官方域名的公开网页文字字段生成预览。页面总数与成功读取数量不一致时，导入结果另存为新歌单。 [网易云服务条款](https://music.163.com/html/web2/service.html)

## Spotify SGA Heat Check

采用用户有权处理的文件快照。自动读取需要合法凭据、确认可访问目标歌单及合规审查。Spotify 平台内容禁入 AI 和机器学习。 [Spotify 开发者政策](https://developer.spotify.com/policy) · [2026 开发模式变更](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide)

## 初始权限矩阵

| 来源 | 读取 | 保存 | 通用分析 | 外部 AI | 导出 | 跨平台传输 | 保留 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Apple 官方 | 专用歌单管理 | 关闭 | 关闭 | 关闭 | 关闭 | 关闭 | 单次请求 |
| 网易云用户文件 | 用户确认 | 允许 | 允许 | 关闭 | 用户确认范围内 | 关闭 | 至资源或账户删除 |
| 本地文件 | 用户确认 | 允许 | 允许 | 逐账户授权 | 允许 | 关闭 | 至资源或账户删除 |
| 授权候选库 | 用户确认 | 允许 | 推荐算法 | 账户授权及逐次导入授权 | 允许 | 关闭 | 至资源或账户删除 |
| Spotify 用户文件 | 用户确认 | 允许 | 仅快照比较 | 关闭 | 关闭 | 关闭 | 至资源或账户删除 |
| 未注册来源 | 关闭 | 关闭 | 关闭 | 关闭 | 关闭 | 关闭 | 无 |
