# 验收与测试执行方式

## 后端

在 `backend` 下执行 `python -m pytest --cov=app`。默认每次使用独立 SQLite 文件。设置 MI_TEST_DATABASE_URL 可对独立 PostgreSQL 测试库执行同一套测试。测试含注册与刷新、同源策略、CSV/JSON 预览及确认、播放与收藏的区分、快照恢复、匹配、推荐、报告、跨账户隔离、Apple 接口契约和外部模型来源过滤。Apple 和模型测试使用隔离夹具。

## 前端

执行 `npm run lint`、`npm test`、`npm run build`。启动本机全栈后运行 `npm run e2e`。可设置 MI_E2E_URL 指向隔离的部署环境，及 MI_BROWSER_CHANNEL=msedge 使用本机安装的 Edge。浏览器测试使用 UTF-8 文件执行实际注册、导入、分析、歌单排序、报告下载、重新登录和手机导航。

## 小规模负载测量

安装 `requirements-performance.txt`，仅在隔离、允许创建测试账号和数据的本机服务上运行下列示例。

```sh
python -m locust -f tests/locustfile.py --host http://127.0.0.1:8000 --headless -u 5 -r 2 -t 20s --csv ../.runtime/load
```

单个环回地址共享应用限流，结果仅描述本次环境和负载。报告必须写明数据库、并发量、时间范围和失败请求。更高负载测试应先约定测试环境及独立的客户端地址策略。
