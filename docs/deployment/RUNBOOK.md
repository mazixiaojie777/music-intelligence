# 部署与运行手册

## 容器部署

1. 准备 Docker Engine 或 Docker Desktop 及 Compose v2。
2. 从 `.env.example` 创建 `.env`。分别设置随机的 JWT_SECRET、POSTGRES_PASSWORD 和 POSTGRES_APP_PASSWORD。为连接串兼容性，数据库口令可使用至少 32 位随机十六进制字符串。初次初始化时，容器创建独立的应用数据库角色。已有数据库卷需要先配置相应的数据角色和所有权。
3. 本地运行 `docker compose up --build --wait`。地址默认是 `http://localhost:8080`。
4. 生产使用 `APP_ENV=production` 和与浏览器一致的 HTTPS `APP_ORIGIN`。Nginx 默认只绑定本地环回地址。在前置网关完成 TLS 终结并只开放该网关。生产会话 Cookie 要求 HTTPS。
5. 执行 `docker compose ps` 和 `docker compose logs --tail=100`。健康接口是 `/api/v1/health`。后台 Worker 与 Beat 负责定期清理过期预览和会话。

Apple 开发者配置可以使用现成短期 Token，或用 Team ID、Key ID、PEM 签名。将多行私钥通过受控密钥部署策略提供，可用字面量反斜杠 n 表示换行。页面通过 Apple 官方 CDN 加载 MusicKit。网关 CSP 在正式接入时须通过真实授权回归验证。模型默认关闭，配置 LLM_BASE_URL、LLM_API_KEY 和 LLM_MODEL 后，还需用户在设置中授权。生产只向受信任模型目的地址发送可用来源。

## 备份与恢复

- Linux/macOS 使用 `sh scripts/backup.sh`。Windows PowerShell 7.4+ 使用 `./scripts/backup.ps1`。
- 使用 `sh scripts/restore.sh backups/文件.dump new_music_db` 恢复至一个新建库。示例通过 Git Bash 或 Linux 执行。
- 将备份放入访问受限、加密的存储，并按业务删除政策处理历史备份。恢复前后隔离恢复库，验证 Alembic 版本和关键查询后，才考虑切换连接。
- PostgreSQL 备份包含应用数据。Redis 用于任务及速率限制，队列恢复按部署运行策略处理。
