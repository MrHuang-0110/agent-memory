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
| 📝 自动采集 | 对话消息经 `/add` 累积，EverOS 边界检测器自动触发 LLM 提取 |
| 🧹 自动整理 | OME 异步生成原子事实 / 用户画像 / 前瞻 / Agent 技能；每周自动整合（reflection） |
| 🧑🎤 揣测用户 | 画像含 `explicit_info`（职业/偏好/爱好）与 `implicit_traits`（推断特质） |
| 📦 项目级存储 | 记忆按 `<app_id>/<project_id>` 磁盘级分区，检索绝不跨项目 |
| 🔁 跨会话注入 | 新会话自动注入「用户画像 + 本项目最近会话 + 相关记忆」 |
| 🕸️ 神经网络图谱 | 会话/主题/画像特质三色节点力导向图，30s 实时刷新 |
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

### 2. 配置一个 LLM

```bash
everos init                                        # 生成 ~/.everos/everos.toml
python scripts/configure_llm.py --provider reasonix   # 或 dashscope / openrouter / ollama / custom
```

- `reasonix`：借用本机 Reasonix（token-rhythm / DeepSeek）的 key，无需手填
- `dashscope`：一个阿里云百炼 key 同时覆盖 LLM + Embedding + Rerank（推荐）
- `ollama`：本地模型，无需 key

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

- DeepSeek 系（token-rhythm / DeepSeek 官方）无 embedding API → 默认
  keyword 检索（jieba 中文分词）；`everos_client` 会自动探测，配置
  embedding 后自动升级 hybrid。
- episode 深度整合（reflection）与技能提取需要 embedding（配置后自动解锁）；
  用户画像 / 原子事实提取仅需 LLM，默认自动运行。
- 详见 [docs/troubleshooting.md](docs/troubleshooting.md)。

## 📄 许可证

本项目 Apache-2.0；核心引擎 EverOS 为 Apache-2.0。
