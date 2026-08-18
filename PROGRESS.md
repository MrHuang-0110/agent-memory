# MemoryHub — 项目进度与里程碑

> 更新日期：2026-08-17 · 状态：**核心功能已完成并实测通过，进入体验优化阶段**

## 📌 项目一句话

只配置一个 LLM 即可自动管理的**专属本地记忆数据库**：自动采集对话与项目
知识、自动整理记忆、揣测用户爱好（画像）、按项目隔离存储、跨会话自动注入，
支持 MCP 接入任意 Agent，附带 Windows 桌面应用（.exe）与「神经网络」
记忆图谱实时可视化。

核心引擎：[EverOS](https://github.com/EverMind-AI/EverOS)（Apache-2.0）
+ 自研 MCP 桥 / 会话注入钩子 / 图谱可视化 / 桌面壳。选型依据与架构详见
`docs/decision-record.md`、`README.md`。

---

## 🏁 里程碑（已完成 6 个阶段）

| # | 里程碑 | 内容 | 状态 |
|---|---|---|---|
| M1 | 调研与选型 | GitHub 实测 10+ 开源记忆工具，确定 EverOS 为适配度最高底座（mem0 备选），落档 `docs/decision-record.md` | ✅ |
| M2 | 项目骨架 | 仓库结构、git、Windows 兼容层（`fcntl` shim）、单 LLM key 配置模板与一键配置脚本 | ✅ |
| M3 | 记忆内核与自动管理 | 命名空间（项目级硬隔离）、add→flush→search 闭环、用户画像自动生成（含隐式特质推断）、OME 自动整理（每周整合 cron 已启用）、跨会话注入钩子 | ✅ |
| M4 | MCP Server | 7 个工具（memory_add/flush/search/recall/list/profile/status），stdio+HTTP 双模式，`.mcp.json` 一键接入，冒烟测试通过 | ✅ |
| M5 | 桌面应用（.exe） | Electron 三页 UI（记忆/神经网络图谱/LLM 配置向导），图谱 30s 实时刷新；NSIS 安装程序（82MB）+ 免安装版（173MB）打包成功 | ✅ |
| M6 | 安全加固 | 安全审查（无高危）后修复 4 个中危：ID 参数统一校验、key 改经 stdin 传递、配置文件权限收紧、apiPath 白名单（防 SSRF） | ✅ |

## ✅ 当前进度（实测结果）

- **端到端验收 6/6 通过**（`python scripts/e2e_verify.py`）：服务健康 →
  跨会话注入（画像+最近会话+相关记忆）→ 会话采集（LLM 提取）→ 自动整理
  （画像含 4 条隐式特质）→ 检索命中 → 图谱数据可构建
- **MCP 冒烟测试通过**：7 工具枚举 + 真实 add/flush（`extracted`）
- **测试数据已入库**：`~/.everos/memoryhub/memoryhub-test/users/demo_user/`
  （episode 会话记忆 + atomic_facts + user.md 画像）
- 桌面应用可运行：`desktop/release/win-unpacked/MemoryHub.exe`
- 记忆服务可运行：`scripts\everos.bat server start` → `http://127.0.0.1:8000`

## 🧭 架构一览

```
Agent 层（任意 MCP 客户端）
   │ MCP（stdio/HTTP）           │ 注入钩子（会话开始 recall）
   ▼                            ▼
mcp/server.py（7 工具）   server/scripts/inject_context.py（三合一注入）
   └────────────┬───────────────┘
                ▼
        EverOS HTTP API:8000（server/winshim 提供 Windows 兼容层）
                ▼
   Markdown（真相源）+ SQLite + LanceDB（~/.everos，可重建索引）
                ▼
   desktop/（Electron .exe）：记忆浏览 / 神经网络图谱 / 配置向导
```

- 命名空间：`user_id × app_id × project_id × session_id`；
  记忆记录**项目级硬隔离**，用户画像**跨项目共享**（详见 `docs/namespaces.md`）

## 📋 待完成内容

### 优先（用户确认，2026-08-17 晚）——「数据自动进来」

当前记忆库是**被动投递**（靠 MCP/脚本写入），用户希望**全自动**：

1. **桌面应用免输入**：打开即显示最近/上次项目，记忆页默认展示当前目录
   项目，不再手动填 `user_id` / `project_id`（见效最快）
2. **历史会话自动导入**：把本机已有 AI 会话历史（Reasonix / Claude Code）
   批量清洗、按项目归类、自动写入记忆库
3. **后台自动采集器**：定时扫描新笔记/文档/剪贴板自动写入；或 Agent
   会话结束自动 `flush`（采集-注入闭环）

### 已知边界（已记录于 `docs/troubleshooting.md`）

- **无 embedding**（DeepSeek 系不提供）：检索为 keyword（BM25+jieba）；
  「episode 深度整合 reflection / Agent 技能提取 / 知识 Wiki」未解锁，
  配置 embedding（如 DashScope `text-embedding-v4`，一个 key 复用）后
  自动升级 hybrid，无需改代码
- **外部 LLM 服务偶发 503**（token-rhythm 限流）→ add/flush 偶发 500，
  重试可恢复
- **未验证项**：NSIS 安装程序的安装流程未实际执行；桌面图谱页浏览器内
  渲染未截图验证（窗口启动正常、数据源实测正确）

## 🔧 开发环境（本机）

- Windows / Python 3.13.13 / Node v24.19.0 / npm 11.17.0 / git 2.53
- Python 依赖：`everos 1.2.3`、`tomli-w`、`requests`、`mcp 1.29.0`、`jieba`
- 桌面依赖：`desktop/` 下 `npm install`（Electron 31，镜像见
  `docs/troubleshooting.md` §6）
- LLM 配置：`python scripts/configure_llm.py --provider reasonix`
  （借用本机 Reasonix 的 token-rhythm / DeepSeek key；其他服务商见
  `server/config/everos.toml.example`）

## 🚀 明天开工建议

1. `scripts\everos.bat server start` 启动记忆服务（若已重启电脑）
2. 优先实现「桌面应用免输入」（`desktop/ui/app.js` 记忆页默认值 +
   记住最近项目）
3. 再评估历史会话导入与后台采集器

---

# 2026-08-18 第二阶段：数据自动进来（已完成 ✅）

| # | 里程碑 | 内容 | 状态 |
|---|---|---|---|
| M7 | 本地向量模型 | Ollama v0.32.13 + bge-m3（1.2GB）本地部署；`configure_llm.py` 新增 `--only-embedding`；服务 `embed=true`，**hybrid 语义检索 / reflection 每周整合 / 技能提取全部解锁**（disabled 7→3） | ✅ |
| M8 | 记忆文件树 | 桌面应用左侧「记忆文件」面板：全局/项目树浏览（app→project→user→会话/画像/事实/技能），**点击即绑定 user/project 上下文，免输入**；点击文件渲染 Markdown | ✅ |
| M9 | 图谱重构 | 渲染升级 **sigma.js**（荧光节点+白边发光+hover 脉冲+惯性拖动+星空粒子背景），统计卡片 + 类型过滤（照 EverOS demo 设计）；`graph.py` 加入**原子事实节点**（episode→fact 关联边） | ✅ |
| M10 | 历史会话导入 | `scripts/import_sessions.py`：Reasonix（主，9 会话）+ Codex（3 会话）+ DSH（仅元数据）；借鉴 openmemory 的 ledger 幂等去重 + EverMem 过滤规则；**13 个历史会话导入 5 个项目**，e--memory-data 图谱 245 节点/260 边 | ✅ |
| M11 | 后台采集器 | `scripts/collector.py`：目录监听（增量游标+digest 去重）→ 自动写入记忆库；`scripts/session_end_hook.py`：会话结束自动 flush 钩子（实测 defer→flush→extracted） | ✅ |

## 第二阶段实测结果

- 语义检索：查询「周末户外运动和咖啡」命中「喜欢爬山和手冲咖啡」的会话（bge-m3 向量）
- 历史导入：用户画像从历史对话自动提取出「技术导向且注重细节」「耐心且追求持久化方案」等隐式特质；profile 聚类 cluster_count 增长至 9（embedding 解锁的深度整理）
- 采集器：一轮写入 2 个笔记 → 记忆可查；二轮 0（幂等去重）
- 端到端验收升级为 **7/7 通过**（新增向量能力断言）
- 桌面端：免输入浏览记忆、图谱三色节点 + 原子事实（245 节点/260 边）

## 待完成（后续可选）

- 图谱页时间线/热力图视图（EverOS demo 的 Progress 视图）
- DSH 会话实质内容导入（当前该文件仅含元数据，待 DSH 格式扩展）
- 后台采集器的 Windows 常驻（任务计划程序/托盘 daemon）一键安装
- 图谱节点发光效果深度定制（sigma 自定义 node program / 3D 模式）
