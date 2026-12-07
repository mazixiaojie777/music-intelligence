# MUSIC INTELLIGENCE

个人音乐数据工作区。导入文件后可搜索曲目、比较录音、整理歌单、分析真实收藏和播放事件、生成报告，并从授权候选库获得可解释推荐。

## Docker Compose 启动

1. 将 `.env.example` 复制到 `.env`，填写随机的 JWT_SECRET、POSTGRES_PASSWORD 和 POSTGRES_APP_PASSWORD。
2. 运行 `docker compose up --build --wait`。
3. 打开 `http://localhost:8080` 注册帐号。服务健康检查位于 `/api/v1/health`。

Compose 配置包含 PostgreSQL、Redis、FastAPI、React、Celery Worker、Celery Beat 和 Nginx。数据库迁移随后台启动执行。生产 TLS、凭据、备份和恢复详见 [运行手册](docs/deployment/RUNBOOK.md)。

## 本地开发

需要 Python 3.12+ 与 Node.js 22.12+（推荐 24）。创建工作区虚拟环境并安装 `backend/requirements-dev.txt`。从 `backend` 目录执行以下命令，默认使用 SQLite 数据库。可以通过 DATABASE_URL 切换 PostgreSQL。

```sh
python -m alembic upgrade head
python -m uvicorn app.main:app --port 8000 --no-access-log
```

从 `frontend` 目录启动 Vite。默认入口使用 `http://localhost:5173`，开发代理将 `/api` 转发至 8000。若复制了 Compose 的 .env，启动开发 API 时将 APP_ORIGIN 改为 Vite 地址。

```sh
npm ci
npm run dev
```

Windows 如遇系统 Python 别名，使用实际安装的 Python 路径。虚拟环境中的解释器为 `.venv\Scripts\python.exe`。
安装两端依赖后，也可以在工作区根目录运行 `./scripts/dev.ps1`，由脚本执行迁移并启动后端与前端。

## 数据导入和分析

- 网易云、本地文件和授权候选库支持 UTF-8、UTF-8 BOM、部分 GB18030 CSV/JSON 文件。CSV 需要表头，JSON 可以是数组或带 `tracks` 数组的对象。可识别常见的中文表头及网易云字段 `ar`、`al`、`dt`。
- 必需字段为 `title` 和 `artist`。可选字段含 `album`、`version`、`external_id`、`isrc`、`mbid`、`duration_ms`、`release_date`、`language`、`genres` 和 `tags`。CSV 多标签用竖线或分号。
- 仅当文件具有带时区的 `played_at`（如 `2025-01-01T12:34:56+08:00`）时，才产生播放事件。`collected_at` 可上传实际收藏时间，缺失时使用导入时间。
- 预览标出无效行、文件内重复和已有记录。确认后写入，歌单首次导入或内容变化时生成快照。同一来源的导出 JSON 可以重新导入。含混合来源的现有歌单可以从站内快照恢复。Spotify SGA Heat Check 支持有权限的文件快照。
- 在「音乐资料库」可逐首「检查重复」，也可用「一键清理重复」扫描整库。确认后删除同一来源的重复记录，歌单和收听记录会指向保留的曲目。批量清理优先保留有专辑信息的记录，资料冲突的组留待人工核对。
- 推荐使用本地 scikit-learn 向量相似度，需提供收藏和授权候选数据。无历史或候选时界面显示对应状态。
- 总览的「收藏流派」支持「自动补全流派」。点击后按批向 MusicBrainz 查询本地或网易云收藏中尚无流派的曲目元数据。准确匹配到录音的流派会自动计入图表，专辑和歌手标签可在「确认流派建议」中逐首采用。查询进度在库中保留，暂停后可继续。MusicBrainz 社区流派标签适用于非商业使用，商用请参见 [MusicBrainz API 条款](https://musicbrainz.org/doc/MusicBrainz_API) 和 [MetaBrainz 数据集许可](https://metabrainz.org/datasets)。
- 网易云支持上传文件。链接和浏览器读取需取得网易云许可后由管理员启用 `NETEASE_LINK_IMPORT_ENABLED`。若公开链接只返回部分曲目，在网易云导入页将「读取网易云歌单」拖到 Edge 收藏夹栏。以后在已登录的网易云歌单页点该书签，再回导入页点「从剪贴板预览」。浏览器拒绝读取剪贴板时也可以手动粘贴。部分结果会另存为新歌单。
- AI 需要配置 OpenAI 兼容模型并由用户显式许可。推荐工具仅发送候选库中逐次导入授权的元数据。常规统计及 Markdown 报告可以离线生成，并明确外部模型使用情况。

## 复现音乐导入

可使用上面的 Docker Compose 启动流程，或在仓库根目录运行以下 PowerShell 命令启动本地全栈。默认使用 SQLite。如需验证 PostgreSQL，在启动前将 `DATABASE_URL` 指向已创建的独立测试库，格式为 `postgresql+asyncpg://USER:PASSWORD@HOST:PORT/DB`。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
npm.cmd --prefix frontend ci
./scripts/dev.ps1
```

在另一个终端生成一个小样本。脚本会保留已有文件，同名路径已存在时可使用旧样本或换一个文件名。

```powershell
.\.venv\Scripts\python.exe scripts/verify_import.py --write-sample .runtime/import-demo.csv
```

1. 在 [本地开发页面](http://localhost:5173) 注册，打开「网易云音乐」。使用 Compose 时进入 [容器页面](http://localhost:8080)。
2. 上传样本，勾选数据使用确认，点击「生成预览」。应显示 `3/4 条有效`。展开错误明细，第 5 行显示缺少 `artist` 和 `duration_ms` 格式错误。第 4 行显示与第 2 行的来源歌曲 ID 重复。
3. 保持「合并重复曲目」勾选，点击「确认并保存」。使用新账户时应导入 2 首、新增 2 首并合并 1 条重复记录。点击「查看歌单」，刷新后仍应看到 2 首和首个版本。

预览中的 CSV 位置为记录起始文件行，包含表头和空行在内计数。JSON 字段错误使用从 1 开始的曲目序号，JSON 语法错误使用文件行和列。有效数包含文件内的重复记录。关闭合并时，重复的歌单位置可以保留。曲目实体仍在同一用户、同一来源内按外部 ID 优先、指纹其次的顺序复用。

### 2,000 条导入实测

从仓库根目录对开发实例运行。脚本使用固定结构的生成曲目，每次注册独立测试账户，自动核对预览、确认、再次确认、入库曲目数和歌单版本数。

```powershell
.\.venv\Scripts\python.exe scripts/verify_import.py --base-url http://localhost:5173
```

使用 Compose 时将端口改为 `8080`。2026 年 12 月 3 日，在 Windows、Python 3.13.5、单进程 Uvicorn 和本机 PostgreSQL 17.12 上通过 HTTP 测得以下单次结果。

| 输入记录 | 文件大小 | 入库成功 | 校验失败 | 合并重复 | 重试后歌单版本 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 2,000 | 106,453 字节 | 1,950 | 20 | 30 | 1 |

预览 156.0 ms，确认 687.9 ms，合计 843.9 ms。再次确认 6.3 ms，并返回同一回执。计时覆盖各 HTTP 请求和响应解析，注册、生成样本和入库后的核对另计。该结果描述一次本地运行。

### 导入回归测试

在仓库根目录运行以下命令。后端默认使用临时 SQLite，若设置 `MI_TEST_DATABASE_URL` 则使用该测试库。浏览器测试依赖已启动的前后端和已安装的 Playwright Chromium，使用 Compose 时可通过 `MI_E2E_URL` 改为 `http://localhost:8080`。

```powershell
Push-Location backend
..\.venv\Scripts\python.exe -m pytest -q tests/test_imports.py
Pop-Location
npm.cmd --prefix frontend exec -- playwright install chromium
npm.cmd --prefix frontend run e2e -- --grep '注册、文件导入'
```

## 验证与设计资料

- 后端运行 `python -m ruff check app tests migrations`、`python -m mypy app`、`python -m pytest --cov=app`。
- 前端运行 `npm run lint`、`npm test`、`npm run build`。启动全栈之后运行 `npx playwright install chromium` 与 `npm run e2e`。
- [项目状态](docs/PROJECT_STATUS.md) · [架构](docs/architecture/SYSTEM.md) · [ER 图](docs/database/ER.md) · [API 契约](docs/api/CONTRACT.md)
- [测试结果](docs/testing/TEST_RESULTS.md) · [性能数据](docs/testing/PERFORMANCE.md) · [安全检查](docs/testing/SECURITY.md)
- 实际 OpenAPI 文档在开发环境的 `/api/v1/docs`。
