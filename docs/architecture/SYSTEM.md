# MUSIC INTELLIGENCE 系统设计

目标用户是希望整理音乐收藏、研究品味和发现作品的个人用户。P0 验收路径为注册、导入网易云或本地文件、搜索标准化曲目并查看收藏分析。P1 增加权限隔离的 AI 工具、可解释推荐及歌单版本。P2 增加研究指标和更丰富的推荐语料。

```mermaid
flowchart LR
  Browser[React 音乐工作区] --> Edge[Nginx 同源入口]
  Edge --> API[FastAPI /api/v1]
  API --> Auth[账户与会话]
  API --> Import[文件预览、去重与确认]
  API --> Core[收藏、歌单、分析、推荐]
  Auth --> PG[(PostgreSQL)]
  Import --> PG
  Core --> PG
  API --> Redis[(Redis 限流与队列)]
  Beat[Celery Beat] --> Redis
  Redis --> Worker[Celery Worker]
  Worker --> Core
  API --> AI[AI 编排]
  AI --> Tools[所有者与来源授权工具]
  Tools --> Core
  AI --> LLM[可配置模型服务]
```

## 业务边界

- 导入模块解析文件，存储层接受统一的曲目输入。曲目标识按用户和来源隔离，导入时在同一来源内去重。
- 文件原文仅用于生成预览。预览由所有者绑定，短期保留。确认时锁定用户并在一次事务内写入曲目、歌单和快照。
- 歌单快照保存顺序及版本，按曲目与出现次数比较。仅实际变化产生事件。文件来源的手动检查由新一轮确认导入触发。
- 收藏统计使用作品和收藏日期。行为统计只读取带用户提供时间的播放事件。相似度推荐读取单独提供的合规候选库，并排除已收藏及负反馈作品。
- AI 访问业务服务提供的权限过滤视图，按用户明确授权。模型采用固定工具集合和参数校验。报告分别记录数据依据、统计结果及模型推断。

## 目录与开发顺序

`frontend/src` 下按布局、页面、组件、图表和服务组织。`backend/app` 下拆分认证、音乐导入、歌单、分析、推荐、AI、Connector 和任务。`infrastructure` 提供镜像与网关。`docs` 记录接口、部署和验证结果。

各模块的交付和验收情况见 [项目状态](../PROJECT_STATUS.md)。
