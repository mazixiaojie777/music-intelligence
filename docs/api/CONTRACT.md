# API 设计

服务前缀 `/api/v1`。普通响应使用 `{data: ...}`，错误使用 `{error: {code, message}}`，列表使用 `{items, total, offset, limit}`。应用认证使用短期 Bearer JWT 与轮换的 HttpOnly 刷新 Cookie。写入与会话端点受同源检查及限流。启动后 `/api/v1/docs` 展示实际 OpenAPI 接口。

| 资源 | 操作 |
| --- | --- |
| `/auth`、`/users/me` | 注册、登录、刷新、退出、修改资料或密码、删除和导出 |
| `/providers` | 可用的数据来源、导入记录、网易云预览与确认 |
| `/tracks`、`/artists`、`/albums` | 搜索、分页、详情、来源限定查询 |
| `/playlists` | 创建、编辑、删除、排序、去重、导出、快照、比较和恢复 |
| `/analytics` | 总览、画像、艺人、专辑、流派、时间统计 |
| `/ai` | 对话、证据、报告及 Markdown 下载 |
| `/recommendations` | 内容推荐、来源、评分解释和反馈 |
| `/research` | 多指标查询、历史、报告与 CSV 导出 |

无收听数据时，播放统计返回空值或空序列。文件上传预览在确认前不得变更资料库。

## 文件导入

在取得数据许可并由管理员启用后，`POST /providers/netease/link` 接收表单字段 `body`（网易云歌单链接）和 `authorized`（是否确认导入权限），返回与文件相同的预览。`remote.advertised_count` 是网页标注的曲目总数，`valid` 是实际可导入曲目数。`remote.partial` 为真时只能另存为新歌单。服务默认关闭远程链接读取。

`POST /providers/netease/browser-preview` 接收用户主动粘贴的已渲染歌单表格数据，包括 `url`、`name`、`advertised_count`、有序的 `tracks` 和 `authorized: true`。每首歌提供 `position`、`external_id`、`title`、`artist`，以及可选的 `album`、`duration_ms`。接口按网页标注总数和曲序判定完整性，返回的 `remote.mode` 为 `browser`。预览和现有导入使用同一个确认接口。

`POST /providers/imports/preview` 和 `POST /providers/netease/import` 接收 multipart 文件。成功时返回预览 `id`、`total`、`valid`、`row_unit`、`duplicate_count`、`issues` 和 `rows`。`valid` 包含格式有效的重复记录。每个 `issue` 提供 `row`、`unit`、`message` 和 `problems`，每个问题包含 `field`、`code` 和 `message`。全部曲目无效或检测到可定位的语法错误时，返回 422，定位信息在 `error.issues`。CSV 数据行和文件语法错误使用 `line`，JSON 曲目序号使用 `record`。

`rows` 中的 `duplicate_of` 指向同一文件首次匹配到该曲目的位置，`duplicate_reason` 可为 `external_id` 或 `fingerprint`。`already_in_library` 表示预览生成时解析到已有曲目。提交时按同一规则读取当前曲库。

`POST /providers/imports/{id}/confirm` 接收 `confirmed: true` 和可选的 `playlist_id`、`deduplicate`。确认回执的 `count` 是所选位置数，`created_tracks` 是新建的曲目实体数，`deduplicated_rows` 是实际合并的有效记录数。预览仅属于上传者，有效期为 30 分钟。有效期内重试同一个已提交的预览会返回首次回执。重新上传会获得新的预览 ID。
