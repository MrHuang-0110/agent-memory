# 故障排查（Troubleshooting）

## 1. EverOS 在 Windows 上 `ModuleNotFoundError: No module named 'fcntl'`

EverOS 官方暂不支持 Windows（`fcntl` 为 POSIX 专属）。本仓库提供兼容层：

- `server/winshim/fcntl.py`：用 `msvcrt.locking` 实现 `flock`（
  `LOCK_EX|LOCK_NB` 争用抛 `BlockingIOError`，`LOCK_UN` 解锁）。
- 通过 `PYTHONPATH` 注入：`scripts\everos.bat` / `server\everos_env.bat`
  已封装；手动运行时：

```bat
set PYTHONPATH=E:\memory-data\server\winshim;%PYTHONPATH%
everos server start
```

## 2. 服务启动报 `LLMNotConfiguredError`

EverOS 服务端强制要求配置 LLM 后才能启动。运行：

```bash
python scripts/configure_llm.py --provider reasonix   # 借用本机 Reasonix key
# 或 dashscope / openrouter / ollama / custom
```

> `reasonix` 预设从 `%APPDATA%\Reasonix\.env` 读取
> `TOKEN_RHYTHM_API_KEY`（token-rhythm / DeepSeek，OpenAI 兼容）。

## 3. 控制台中文乱码

Windows 控制台默认 GBK。所有脚本已强制 UTF-8 输出；`scripts\everos.bat`
内含 `chcp 65001`。若仍乱码，在 PowerShell 执行前运行 `chcp 65001`。

## 4. DeepSeek 系没有 embedding，检索只能用 keyword

token-rhythm / DeepSeek 官方 API 无 embedding 端点。当前行为：

- `everos_client` 自动探测 `/health` 的 `capabilities.embed`，无 embedding
  时 `method=keyword`（BM25 + jieba 中文分词），配置后自动 `hybrid`。
- 「用户画像 / 原子事实」提取**仅需 LLM**，默认自动运行。
- 「episode 深度整合（reflection）/ 技能提取 / 知识 Wiki」需要 embedding；
  想解锁请配置 `[embedding]`（如 DashScope `text-embedding-v4`，一个 key
  复用即可），然后重启服务。

## 5. LLM 调用偶发 500 / 超时重试

记忆提取为同步 LLM 调用，服务商波动时会重试或报 500。对策：

- 重试一次请求（幂等：`flush` 重复调用无害）。
- 若频繁超时，换更快的模型（如 `deepseek-v4-flash`）或检查网络/代理。

## 6. Electron 打包失败

| 症状 | 原因 | 解决 |
|---|---|---|
| `winCodeSign` 解压符号链接失败 | 签名工具需符号链接权限 | 已配置 `signAndEditExecutable: false` |
| NSIS 下载超时 | 访问 GitHub releases 慢 | `ELECTRON_BUILDER_BINARIES_MIRROR=https://npmmirror.com/mirrors/electron-builder-binaries/` |
| Electron 二进制下载卡住 | 同上 | `ELECTRON_MIRROR=https://npmmirror.com/mirrors/electron/` |
| `ERR_ELECTRON_BUILDER_CANNOT_EXECUTE` | 工具链下载失败 | 清空 `%LOCALAPPDATA%\electron-builder\Cache` 后带镜像重试 |

## 7. curl 发中文 JSON 报 `Request body size did not match Content-Length`

git-bash 下 `curl -d '{"中文"...}'` 的已知编码问题。改用文件：

```bash
curl -X POST http://127.0.0.1:8000/api/v2/memory/search \
  -H "Content-Type: application/json" --data-binary @body.json
```

或直接使用仓库脚本（`record_session.py` / `inject_context.py` /
MCP 工具）。

## 8. 图谱页空白 / 服务未启动

桌面应用依赖记忆服务。确认：

```bash
curl http://127.0.0.1:8000/health   # {"status":"ok",...}
```

若项目尚无记忆，图谱为空属正常；写入几条对话后自动出现节点。

## 9. 记忆数据在哪里、如何备份

记忆真相源是 Markdown（`~/.everos/<app>/<project>/...`），索引（SQLite/
LanceDB）可重建。备份 = 复制 `~/.everos`；或直接对 Markdown 做 git 版本化。
**注意**：`~/.everos/everos.toml` 含明文 API Key —— 若把记忆目录纳入
git，请先删除 `everos.toml` 中的 `api_key`（或改用 `EVEROS_LLM__API_KEY`
环境变量注入），避免密钥进入版本历史。
