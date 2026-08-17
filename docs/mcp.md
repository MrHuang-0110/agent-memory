# MCP 接入指南

MemoryHub 通过 MCP（Model Context Protocol）让**任何 Agent** 一键接入
专属记忆库。支持 stdio 与 HTTP 两种传输。

## 快速接入（Claude Code / Cursor / Codex 等）

把仓库根目录的 [`.mcp.json`](../.mcp.json) 提供给客户端即可：

```json
{
  "mcpServers": {
    "memoryhub": {
      "command": "python",
      "args": ["E:\\memory-data\\mcp\\server.py"],
      "env": {
        "MEMORYHUB_BASE_URL": "http://127.0.0.1:8000",
        "MEMORYHUB_APP_ID": "memoryhub",
        "MEMORYHUB_DEFAULT_USER": "你的用户名",
        "MEMORYHUB_DEFAULT_PROJECT": "default"
      }
    }
  }
}
```

> 请把路径与 `MEMORYHUB_DEFAULT_USER` 改成你的环境；`MEMORYHUB_DEFAULT_PROJECT`
> 是未显式传 `project_id` 时的兜底。

## 工具一览

| 工具 | 说明 |
|---|---|
| `memory_add` | 写入一次对话（自动边界检测；`defer_extraction=true` 可延迟提取） |
| `memory_flush` | 会话结束强制提取为记忆（一次 LLM 调用） |
| `memory_search` | 检索相关记忆（自动 hybrid/keyword） |
| `memory_recall` | **新会话注入**：返回可拼进 system prompt 的注入块（画像+最近会话+相关记忆） |
| `memory_list` | 列出某类记忆（episode/profile/agent_case/agent_skill，时间倒序） |
| `memory_profile` | 获取用户画像（揣测的爱好/兴趣/特质） |
| `memory_status` | 记忆服务健康状态 |

## 推荐用法（Agent 侧）

1. **会话开始**：调用 `memory_recall(task_query="本次任务")`，把返回的
   Markdown 注入 system prompt —— 自动带上「本项目最近会话 + 相关记忆 +
   用户画像」。
2. **会话过程中**：把关键对话 / 技术要点逐条 `memory_add`。
3. **会话结束**：`memory_flush(session_id)` 强制提取（或依赖 EverOS
   边界检测器自动触发）。

## 手动验证

```bash
python mcp/smoke_test.py --project memoryhub-test --user demo_user
# → tools(7): [...] → memory_status → memory_recall → memory_add → memory_flush
# → [done] MCP smoke test passed
```

## 配置细节

- 环境变量：`MEMORYHUB_BASE_URL`、`MEMORYHUB_APP_ID`、
  `MEMORYHUB_DEFAULT_USER`、`MEMORYHUB_DEFAULT_PROJECT`。
- HTTP 模式（实验性）：`python mcp/server.py --transport http`。
- 所有工具都接受 `user_id` / `project_id` 参数（缺省取环境变量），
  检索与写入**绝不跨项目**。
