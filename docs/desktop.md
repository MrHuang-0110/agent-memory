# 桌面应用（.exe）使用与打包

MemoryHub 桌面端基于 Electron，提供：**记忆浏览**、**神经网络记忆图谱**
（实时观看）、**LLM 配置向导** 三个页面。

## 运行方式

| 方式 | 路径 |
|---|---|
| 免安装版（推荐测试） | `desktop/release/win-unpacked/MemoryHub.exe` |
| 安装程序（NSIS） | `desktop/release/MemoryHub Setup 0.1.0.exe` |
| 源码开发模式 | `cd desktop && npm start` |

## 页面说明

### 🧠 记忆
按 `project_id` 浏览该项目的会话记忆（subject / 时间 / 摘要 / 原子事实
标签），或输入关键词搜索相关记忆。数据直接来自记忆服务（`/api/v2`）。

### 🕸️ 神经网络图谱
把记忆渲染为**力导向神经网**：
- 🟦 蓝色节点 = 会话记忆（episode）
- 🟩 绿色节点 = 主题 / 关键词（jieba 提取，共现连线）
- 🟪 紫色节点 = 用户画像推断特质

支持拖拽、缩放、悬停查看详情；默认 **30 秒自动刷新**，写入新记忆后
图谱实时生长 ——「实时观看记忆网络」。

### ⚙️ 配置
选择 LLM 服务商（DashScope / 本机 Reasonix / OpenRouter / Ollama /
自定义），填入 API Key 即可写入 `~/.everos/everos.toml`。

## 架构

- `electron/main.js`：主进程。EverOS API 代理（规避渲染进程 CORS）、
  `graph.py` / `configure_llm.py` 子进程桥接。
- `electron/preload.js`：contextBridge 安全暴露 `apiPost / apiGet /
  loadGraph / applyConfig`。
- `ui/`：三页暗色 UI（记忆 / 图谱 / 配置），图谱用 vis-network。

> 桌面应用**假定记忆服务已在运行**（`scripts\everos.bat server start`）；
> 服务未启动时顶部状态栏显示「● 服务未启动」。

## 重新打包

```bash
cd desktop
npm install                 # 首次；Electron 二进制下载慢可设 ELECTRON_MIRROR
npm run dist                # 生成 release/MemoryHub Setup x.x.x.exe
```

打包要点（均已在本仓库配置）：

- `win.signAndEditExecutable = false`：跳过代码签名（避免 Windows 符号链接
  权限问题）。
- NSIS 工具链从 GitHub 下载，国内网络请设镜像：

```bash
set ELECTRON_MIRROR=https://npmmirror.com/mirrors/electron/
set ELECTRON_BUILDER_BINARIES_MIRROR=https://npmmirror.com/mirrors/electron-builder-binaries/
npm run dist
```

- `extraResources` 会连同 `server/`、`scripts/` 一起打入安装包，
  供图谱构建与配置脚本调用（需要目标机器安装 Python 与依赖）。
