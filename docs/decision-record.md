# 决策记录：专属记忆数据库（MemoryHub）技术选型

> 状态：**已采纳（Approved）** · 日期：2026-08-17 · 决策者：用户 + Reasonix

## 1. 背景与需求

开发一个「专属记忆数据库」，要求：

1. 任何 Agent 均可接入（跨 harness）
2. 自动采集日常对话、项目知识、技术知识
3. 自动整理记忆，揣测用户爱好/兴趣（用户画像）
4. 项目级记忆存储（项目间隔离）
5. 跨会话自动注入记忆（新会话自动带上相关旧记忆）
6. Windows 桌面程序（.exe），含「神经网络」记忆图谱实时可视化
7. 通过 MCP 轻松接入
8. 只需配置一个 LLM 模型即可自动管理

## 2. 调研范围（GitHub 实测，2026-08-17）

通过 GitHub Search API 检索 `agent memory LLM` / `LLM memory MCP agent`，
并抓取候选项目 README 与官方文档核实：

| 项目 | Stars | 许可证 | 关键能力 | 与需求的差距 |
|---|---|---|---|---|
| **mem0ai/mem0** | 63.4k | Apache-2.0 | 最流行记忆层；自动提取 FACT/PERSONA；多用户隔离 | 官方 `mem0-mcp` 已 archived（2026-03）；无 GUI；`OpenMemory` 已转型为会话同步器，不再是记忆 UI |
| **EverMind-AI/EverOS** | 12k | Apache-2.0 | 本地优先 Markdown+SQLite+LanceDB；**单 LLM key 全流程**；用户 profile；`user_id/agent_id/app_id/project_id/session_id` 正交检索（磁盘级项目隔离）；OME 自动整理；Reflection 离线整合；知识 Wiki；中文文档 | 无 Windows exe；图谱可视化 demo 后端未完成；MCP 为社区集成 |
| **TencentCloud/TencentDB-Agent-Memory** | 22.5k | MIT | L0→L3 分层（对话→事实→场景→Persona）；知识 Wiki；本地 SQLite 零配置 | OpenClaw/Hermes 插件形态，需宿主 harness；可视化 dashboard 在 roadmap 未完成 |
| **MemTensor/MemOS** | 10.7k | Apache-2.0 | 图结构记忆；Memory Viewer 仪表盘 | 自托管需 Neo4j+Qdrant+Docker；本地插件需 OpenClaw/Hermes，违背「只配一个 LLM」 |
| **letta-ai/letta** | 24.2k | Apache-2.0 | stateful agents 平台 | 重型自托管（PostgreSQL），偏向 agent 框架而非独立记忆库 |
| **campfirein/byterover-cli** | 4.9k | 专有 | CLI + MCP 记忆层 | 面向 coding agents 小众工具，无画像/整理 |

## 3. 选型结论

**核心引擎：EverOS（EverMind-AI/EverOS）**

**备选：mem0**（若用户更看重社区规模与生态，可替换，但需自研 GUI/可视化/MCP 维护）

### 选择理由

1. **「只配置一个 LLM 模型即可自动管理」原生满足**：官方文档明确「One API key is enough to start EverOS」；一个 OpenAI 兼容 key（OpenRouter / 阿里云百炼 DashScope / DeepSeek 等）即可跑通 采集→提取→整理→召回 全流程。
2. **本地优先、数据归属用户**：Markdown 为源真相（可读、可 Git 版本化），SQLite+LanceDB 为可重建索引；无需任何外部数据库服务，适合「专属」记忆库。
3. **项目级存储为磁盘级硬隔离**：记忆按 `<app_id>/<project_id>` 分区，搜索/列表绝不跨项目（官方文档原文确认）。
4. **自动整理与用户画像内置**：boundary detector 自动触发提取；OME 异步自动生成 atomic_facts / foresight / user profile / agent case / agent skill；`reflect_episodes` 策略（cron，默认关闭，一行配置开启）做离线整合。
5. **中文文档与中文社区**（微信/企微），符合用户语言环境。

### 需要自研补齐的三块（本仓库的定制层）

| 缺口 | 方案 |
|---|---|
| MCP 接入 | 自研 MCP server（stdio+HTTP 双模式），包装 EverOS API |
| Windows .exe | Electron 桌面壳 + PyInstaller 打包 EverOS 服务 |
| 记忆图谱实时可视化 | 读取 EverOS Markdown/SQLite 数据，前端图渲染（cytoscape.js / vis-network） |

## 4. 关键机制确认（EverOS 官方文档核实）

### 4.1 项目级存储 ✅ 磁盘级硬隔离
- 路径分区：`<memory-root>/<app_id>/<project_id>/users/<user_id>/...` 与 `.../agents/<agent_id>/...`
- 文档原文：*"Memory is partitioned by `<app_id>/<project_id>` before the user-visible directories, so different `(app, project)` spaces never share a directory or cross in search."*
- API：`/add`、`/flush`、`/search`、`/get` 均携带 `app_id`/`project_id`（默认 `"default"`），检索结果永不跨项目。

### 4.2 自动化边界（重要，决定自研范围）
| 能力 | EverOS 内置？ | 说明 |
|---|---|---|
| 自动采集（对话→记忆） | ✅ | `POST /add` 累积消息，**boundary detector 自动判定会话边界并触发 LLM 提取**；`/flush` 强制立即提取 |
| 自动整理 | ✅ | OME 事件驱动异步生成 facts/profile/case/skill；`reflect_episodes` 离线整合（cron，默认关，`ome.toml` 开启） |
| 跨会话注入 | ⚠️ **半自动** | EverOS 只提供检索 API；「把记忆拼进新会话上下文」的注入动作须由集成层实现（本仓库的注入钩子 / MCP server 负责） |

### 4.3 检索 API 要点
- `/search`：`query` + `user_id`/`agent_id`（二选一）+ `app_id`/`project_id` + `method`（keyword/vector/hybrid/agentic）+ `include_profile`（附带用户画像）+ `filters.timestamp`（时间范围过滤）
- `/get`：按 `memory_type`（episode/profile/agent_case/agent_skill）+ `sort_by=timestamp&sort_order=desc` 列出 → **「该项目最近会话」的取法**；支持 `filters` DSL
- 一致性：写入强一致（md 落盘后才返回），索引最终一致（sub-second~15s）

## 5. 架构决策

```
┌────────────────────────────────────────────────────────┐
│  Agent 层（Claude Code / Codex / Cursor / 任意 MCP 客户端）│
└───────────────┬───────────────────────┬────────────────┘
                │ MCP (stdio/HTTP)      │ 注入钩子（会话开始 recall）
┌───────────────▼──────────┐   ┌────────▼─────────────────┐
│  mcp/  MCP Server        │   │  server/scripts/inject   │
│  (memory_add/search/...) │   │  会话注入器              │
└───────────────┬──────────┘   └────────┬─────────────────┘
                └──────────┬────────────┘
              ┌────────────▼─────────────┐
              │  EverOS HTTP API (8000)  │  ← server/ 负责启动/配置
              └────────────┬─────────────┘
                           │ Markdown + SQLite + LanceDB（~/.everos 或自定义根）
              ┌────────────▼─────────────┐
              │  desktop/ Electron (.exe)│  记忆浏览 + 图谱可视化 + LLM 配置向导
              └──────────────────────────┘
```

- **记忆根目录**：默认 `~/.everos`（`everos init --root <path>` 可自定义）
- **LLM 配置**：单一 OpenAI 兼容端点（`everos.toml [llm]`），可选 `[embedding]`/`[rerank]` 提升检索质量（复用同一 key）

## 6. 已排除选项（含纠偏）

- **mem0ai/OpenMemory**：⚠️ 已被重构为「跨编码 harness 会话同步器」，不再是带 UI 的记忆数据库，不可用作记忆库前端。
- **MemOS**：自托管依赖 Neo4j+Qdrant+Docker，违背「只配置一个 LLM」的硬性要求。
- **TencentDB-Agent-Memory**：能力优秀（L0→L3 分层+Persona），但绑定 OpenClaw/Hermes 宿主，非独立记忆服务；且可视化 dashboard 未完成。
