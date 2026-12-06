# 数据库 ER 图

```mermaid
erDiagram
  users ||--|| user_profiles : owns
  users ||--|| user_settings : configures
  users ||--o{ user_sessions : authenticates
  users ||--o{ user_provider_connections : authorizes
  music_providers ||--o{ provider_permissions : governs
  music_providers ||--o{ user_provider_connections : connects
  users ||--o{ provider_sync_jobs : requests
  provider_sync_jobs ||--o{ provider_sync_logs : records
  users ||--o{ tracks : owns
  artists ||--o{ albums : releases
  artists ||--o{ tracks : performs
  albums ||--o{ tracks : contains
  tracks ||--o{ recordings : identifies
  tracks ||--o{ external_identifiers : maps
  tracks ||--o{ track_tags : classifies
  artists ||--o{ artist_tags : classifies
  tags ||--o{ track_tags : joins
  tags ||--o{ artist_tags : joins
  genres ||--o{ tracks : groups
  users ||--o{ user_listens : plays
  users ||--o{ user_favorites : collects
  users ||--o{ user_artist_preferences : configures
  users ||--o{ user_track_feedback : rates
  tracks ||--o{ user_listens : references
  tracks ||--o{ user_favorites : references
  users ||--o{ playlists : manages
  playlists ||--o{ playlist_tracks : orders
  tracks ||--o{ playlist_tracks : contains
  playlists ||--o{ playlist_snapshots : versions
  playlist_snapshots ||--o{ playlist_changes : explains
  users ||--o{ ai_conversations : owns
  ai_conversations ||--o{ ai_messages : contains
  users ||--o{ ai_reports : owns
  users ||--o{ ai_recommendations : receives
  ai_recommendations ||--o{ recommendation_feedback : evaluates
  users ||--o{ analytics_daily : measures
  users ||--o{ analytics_monthly : measures
  users ||--o{ analytics_snapshots : saves
  users ||--o{ analytics_jobs : schedules
  users ||--o{ background_tasks : requests
  users ||--o{ audit_logs : performs
  users ||--o{ notifications : receives
  users ||--o{ import_previews : approves
  users ||--o{ match_decisions : reviews
```

这是目标结构。第一版以 UUID 为内部标识，将可选音乐字段保存在来源限定的曲目记录中，单独保存外部标识、收藏、收听和歌单顺序。艺人、专辑、流派榜单由曲目字段计算。物化统计、实体关系和独立推荐批次随相应功能迁移。生产表以 Alembic 版本为准。

所有私人实体由用户所有。API 必须先按所有者解析资源。曲目以所有者、来源和指纹约束重复写入，外部标识不直接作为主键。历史快照包含稳定曲目标识和展示字段，账户删除级联清理私人记录。数据库时间按 UTC 处理。
