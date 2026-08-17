# 命名空间约定（MemoryHub）

记忆库通过四个正交维度组织记忆，全部来自 EverOS 的
`user_id / agent_id / app_id / project_id / session_id` 检索模型：

| 维度 | 默认取值 | 说明 |
|---|---|---|
| `app_id` | `memoryhub` | 记忆库应用标识；同一台机器上多个记忆库用不同 app_id 隔离 |
| `user_id` | 终端用户名 | 记忆归属者；`git config user.name` → 否则 `%USERNAME%` |
| `project_id` | 工作目录/仓库名 | **项目级记忆存储的关键维度**；不同项目互不可见 |
| `session_id` | `<user>_<时间戳>` | 一次会话的唯一 id，跨会话复用即持续累积同一会话 |

## project_id 取值规则

1. **显式指定优先**：所有脚本/MCP 工具均接受 `--project` / `project_id` 参数。
2. **默认推断**：
   - 若当前目录是 git 仓库 → 取仓库根目录名；
   - 否则取当前目录名；
   - 非法字符（`project_id` 仅允许 `[a-zA-Z0-9_.-]`，长度 1–128）会被清洗。
3. **示例**：在 `E:\memory-data` 下工作 → `project_id = "memory-data"`；
   在 `D:\code\blog` 下工作 → `project_id = "blog"`。

> 同一逻辑项目在不同路径（如克隆到不同目录）会得到不同 project_id。
> 若希望固定，请显式传 `--project <名>`（如 `--project myblog`）。

## 磁盘布局（记忆根目录，默认 `~/.everos`）

```
~/.everos/
└── memoryhub/                        ← app_id
    └── <project_id>/                 ← 项目级隔离
        ├── users/<user_id>/          ← 用户记忆（episode / atomic_fact / profile）
        │   ├── user.md               ← 用户画像（自动整理）
        │   └── episodes/*.md         ← 会话记忆（自动提取）
        ├── agents/<agent_id>/        ← Agent 轨迹 / 技能（agent 模式）
        └── knowledge/                ← 项目内共享知识 Wiki
```

搜索与列表**绝不跨项目**（EverOS 磁盘级分区保证）。

## 三通道采集

| 来源 | 入口 | 写入方式 |
|---|---|---|
| 日常对话 | 任意 Agent 会话 | `record_session.py` / MCP `memory_add`（会话结束 flush） |
| 项目知识 | 文档/笔记/网页 | MCP `knowledge_*` 工具（EverOS Knowledge API） |
| 技术知识 | 代码/方案/踩坑 | 同上，或注入钩子随会话写入 |

## 用户画像的作用域（EverOS 设计语义，实测确认）

实测验证（2026-08-17，EverOS 1.2.3）：

- **记忆记录（episode / atomic_fact / case / skill）：严格按项目隔离**。
  `another-project` 下查询 `memory_type=episode` 返回空。
- **用户画像（profile）：用户级共享，跨项目注入**。
  在 `another-project` 下查询 profile 仍返回该项目之外生成的画像
  （响应中携带来源 `project_id`）。

这一语义符合「揣测用户爱好/兴趣」的全局诉求：在项目 A 学到的
用户偏好（喜欢 Python、爬山），项目 B 的 Agent 同样受益；
而项目上下文、知识、会话记录保持项目级硬隔离。

若需要「身份级严格隔离」（不同身份互不可见画像），请使用不同
`user_id`（或不同 `app_id`）。

## 检索方法（embedding 边界，实测确认）

- DeepSeek 系（token-rhythm / DeepSeek 官方）**无 embedding API**，
  因此本仓库默认配置为 keyword（BM25 + jieba 中文分词）检索；
  `everos_client` 会自动探测 `/health` 的 `capabilities.embed`，
  配置了 embedding 后自动切换 hybrid。
- OME 的「用户画像 / 原子事实」提取仅需 LLM，**自动运行**。
- 「episode 深度整合（reflection）/ 技能提取 / 知识 Wiki」需要
  embedding（必要时 rerank），配置后自动解锁（见
  `docs/decision-record.md` 第 4.2 节）。

## 跨会话注入

新会话开始时调用 `inject_context.py`（或 MCP `memory_recall`），
自动得到：**本项目最近会话 + 相关记忆 + 用户画像**，
全部限定在当前 `project_id` 作用域。
