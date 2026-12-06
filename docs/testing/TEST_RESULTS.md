# 功能与工程测试报告

日期为 2026 年 11 月 30 日。执行环境是 Windows、Python 3.13.5、Node.js 24.21.0、Edge 和临时 PostgreSQL 17.12。

| 检查 | 结果 |
| --- | --- |
| Ruff、Mypy | 后端应用、测试、迁移语法和类型检查通过 |
| Alembic | SQLite 升级、回滚至 0001、再次升级和 schema 检查通过。PostgreSQL 升级及 schema 检查通过 |
| PostgreSQL 角色 | 非超级用户、无集群建库与建角色权限，可在其所属数据库执行迁移 |
| Pytest + Coverage | SQLite 14 项通过，66% 语句覆盖率。PostgreSQL 14 项通过，65% 语句覆盖率 |
| 前端 | ESLint、TypeScript 严格检查、Vitest 2 项及 Vite 生产构建通过 |
| Playwright + Edge | 生产前端构建连接 PostgreSQL 后端，两条端到端测试通过 |
| Windows 启动脚本 | 启动隔离 SQLite 实例与 Vite，首页 HTTP 200，健康接口正常 |
| Compose | Docker 官方 Compose CLI 校验通过，解析出前端、后端、PostgreSQL、Redis、Worker、Beat 和 Nginx |
| PostgreSQL 备份与恢复 | 17.12 原生工具实际导出与恢复。独立数据库角色读取到 5,248 条曲目，源库和恢复库计数一致，Alembic 版本为 0002 |
| 脚本语法 | Git Bash 检查备份、恢复、数据库初始化。PowerShell 解析检查本地启动及 Windows 备份 |
| 依赖 | 后端 pip-audit 与前端全量 npm audit 均报告 0 项已知告警 |

后端验证包含会话轮换、来源隔离、跨账户隔离、账户删除、CSV 和 JSON 预览确认、2,000 首导入、录音标识、Spotify 手动快照、收藏与收听分离、实算推荐、跨来源匹配、数据报告、研究 CSV、外部模型工具授权、超时及授权失效错误。

Playwright 在真实浏览器中执行注册、导入、歌单排序、时间线和流派图、Markdown 下载、退出、重新登录、移动导航，以及跨来源曲目审核与推荐反馈。浏览器数据由测试文件生成，不会通过产品初始化流程进入用户资料库。

Apple Music 和外部模型测试通过隔离响应模拟权限与错误行为。真实 Apple Music 用户授权、Replay 资格、Apple 写入、模型响应质量及生产容器服务运行仍待验收。GitHub Actions 配置已写入，尚未在远程仓库执行。性能结果详见 [性能测试报告](PERFORMANCE.md)，安全范围详见 [安全检查报告](SECURITY.md)。
