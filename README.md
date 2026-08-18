# 🧠 MemoryHub — 专属记忆数据库

一个**只配置一个 LLM 即可自动管理**的本地专属记忆库：自动采集对话与
项目知识、自动整理记忆、揣测你的爱好与兴趣（用户画像）、按项目隔离存储、
跨会话自动注入记忆，并可通过 **MCP** 接入任意 Agent，附带 **Windows
桌面应用（.exe）** 实时观看「神经网络」记忆图谱。

> 核心引擎：[EverOS](https://github.com/EverMind-AI/EverOS)（Apache-2.0）
> + 自研 MCP 桥 / 会话注入钩子 / 图谱可视化 / 桌面壳。选型依据见
> [docs/decision-record.md](docs/decision-record.md)。

---

## ✨ 功能一览

| 能力 | 说明 |
|---|---|
| 🤖 任何 Agent 接入 | MCP stdio/HTTP 双模式，Claude Code / Codex / Cursor 等一键接入（7 个工具） |
| 📝 自动采集 | 对话消息经 `/add` 累积，EverOS 边界检测器自动触发 LLM 提取；后台采集器监听笔记目录自动入库 |
| 🧹 自动整理 | OME 异步生成原子事实 / 用户画像 / Agent 技能；每周自动整合（reflection，已解锁） |
| 🧑🎤 揣测用户 | 画像含 `explicit_info`（职业/偏好/爱好）与 `implicit_traits`（推断特质） |
| 📦 项目级存储 | 记忆按 `<app_id>/<project_id>` 磁盘级分区，检索绝不跨项目 |
| 🔁 跨会话注入 | 新会话自动注入「用户画像 + 本项目最近会话 + 相关记忆」 |
| 🧠 语义检索 | 本地 Ollama + bge-m3 向量模型，hybrid 检索（无需外部 embedding 服务） |
| 📂 免输入文件树 | 桌面端左侧记忆文件树：全局/项目浏览，点击即绑定上下文，无需手动填 user/project |
| 🕸️ 神经网络图谱 | sigma.js 神经元科技风：荧光节点 + 光晕连线 + 粒子动效 + 统计卡片 + 类型过滤 |
| 🕘 历史会话导入 | 一键把本机 Reasonix / Codex 历史会话批量整理进记忆库（幂等去重） |
| 🖥️ Windows .exe | NSIS 安装程序 + 免安装版，含 LLM 配置向导 |
| 🔑 单 LLM 配置 | 一个 OpenAI 兼容 key（DashScope / OpenRouter / Ollama / 自定义）即可 |

---

## 🚀 快速开始（Windows）

### 1. 安装依赖

```bash
python -m pip install everos tomli-w requests "mcp[cli]"
```

> EverOS 官方暂不支持 Windows，本仓库提供 `server/winshim/fcntl.py`
> 兼容层，通过 `PYTHONPATH` 注入（见 `server/everos_env.bat`）。

### 2. 配置一个 LLM（+ 可选本地向量模型）

```bash
everos init                                        # 生成 ~/.everos/everos.toml
python scripts/configure_llm.py --provider reasonix   # 或 dashscope / openrouter / ollama / custom
# 可选：解锁语义检索 / reflection / 技能提取（本地向量模型）
python scripts/configure_llm.py --provider ollama --only-embedding   # 需先安装 Ollama 并 ollama pull bge-m3
```

- `reasonix`：借用本机 Reasonix（token-rhythm / DeepSeek）的 key，无需手填
- `dashscope`：一个阿里云百炼 key 同时覆盖 LLM + Embedding + Rerank（推荐）
- `ollama`：本地模型，无需 key；`--only-embedding` 用 Ollama bge-m3 做向量检索（LLM 保持不变）

### 3. 启动记忆服务

```bash
scripts\everos.bat server start       # 记忆服务 → http://127.0.0.1:8000
curl http://127.0.0.1:8000/health     # {"status":"ok","capabilities":{"llm":true,...}}
```

### 4. 采集记忆 / 跨会话注入

```bash
# 会话结束：把本次对话写入记忆库（自动提取）
python server/scripts/record_session.py --project <项目名> --file conv.json

# 新会话开始：自动注入项目近会话 + 相关记忆 + 用户画像
python server/scripts/inject_context.py --project <项目名> --query "当前任务描述"
```

### 5. 通过 MCP 接入任意 Agent

把根目录 [`.mcp.json`](.mcp.json) 交给你的 Agent（Claude Code / Cursor /
Codex 等），即可调用 7 个记忆工具（`memory_add` / `memory_search` /
`memory_recall` / `memory_flush` / `memory_list` / `memory_profile` /
`memory_status`）。详见 [docs/mcp.md](docs/mcp.md)。

### 6. 桌面应用（.exe）

- 免安装版：`desktop/release/win-unpacked/MemoryHub.exe`
- 安装程序：`desktop/release/MemoryHub Setup 0.1.0.exe`
- 重新打包：`cd desktop && npm install && npm run dist`（详见
  [docs/desktop.md](docs/desktop.md)）

---

## 🧩 端到端验收

```bash
python scripts/e2e_verify.py --project memoryhub-test --user demo_user
# → 6/6 全部通过（健康/注入/采集/整理/检索/图谱）
```

---

## 🏗️ 架构

```
┌───────────────────────────────────────────────────────────┐
│  Agent 层（Claude Code / Codex / Cursor / 任意 MCP 客户端）│
└──────────────┬──────────────────────┬─────────────────────┘
               │ MCP (stdio/HTTP)     │ 注入钩子（会话开始 recall）
      ┌────────▼────────┐     ┌───────▼────────┐
      │ mcp/server.py   │     │ inject_context │
      │ 7 个记忆工具    │     │ 三合一注入     │
      └────────┬────────┘     └───────┬────────┘
               └──────────┬───────────┘
              ┌───────────▼────────────┐
              │  EverOS HTTP API:8000  │ ← server/winshim（Windows 兼容层）
              └───────────┬────────────┘
              ┌───────────▼────────────┐
              │ Markdown + SQLite + LanceDB（~/.everos）│
              └───────────┬────────────┘
      ┌───────────────────▼───────────────────┐
      │ desktop/（Electron .exe）记忆浏览 +     │
      │ 神经网络图谱（vis-network）+ 配置向导   │
      └───────────────────────────────────────┘
```

- 命名空间：`user_id × app_id × project_id × session_id`（详见
  [docs/namespaces.md](docs/namespaces.md)）
- 记忆记录按项目**硬隔离**；用户画像**跨项目共享**（揣测的用户画像全局生效）

## 📁 目录结构

```
├── docs/               决策记录、命名空间、MCP/桌面/排障文档
├── server/
│   ├── winshim/        EverOS Windows 兼容层（fcntl → msvcrt）
│   ├── memoryhub/      API 客户端 + 图谱构建
│   ├── scripts/        会话采集、注入钩子
│   └── config/         配置模板（单 LLM key）
├── mcp/                MCP Server + 冒烟测试
├── desktop/            Electron 桌面应用 + 打包配置
├── scripts/            配置脚本、端到端验收
└── .mcp.json           任意 MCP 客户端接入配置
```

## ⚠️ 已知边界（实测确认）

- **向量模型**：本地 Ollama bge-m3（默认已配，`embed=true`）；语义检索/reflection/技能提取已解锁。若未配置 embedding 则自动退回 keyword（jieba 中文分词），`everos_client` 会自动探测。
- **历史导入**：Reasonix / Codex 会话可一键导入；DSH 会话文件当前仅含元数据（无对话内容）；Claude Code 本机无会话目录（实测确认）。
- **外部 LLM 服务偶发 503**（token-rhythm 限流）→ add/flush 偶发 500，重试可恢复。
- 详见 [docs/troubleshooting.md](docs/troubleshooting.md)。

## 📄 许可证

本项目 Apache-2.0；核心引擎 EverOS 为 Apache-2.0。
