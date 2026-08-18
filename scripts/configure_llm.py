#!/usr/bin/env python
"""MemoryHub — 一键配置脚本：把「一个 LLM Key」写入 EverOS 配置。

只配置一个 OpenAI 兼容 LLM 端点，即可让 EverOS 自动完成
记忆采集 / 提取 / 整理 / 用户画像 / 检索全流程。

用法（PowerShell / cmd / git-bash）:
    python scripts/configure_llm.py --provider dashscope --api-key <KEY>
    python scripts/configure_llm.py --provider openrouter --api-key <KEY>
    python scripts/configure_llm.py --provider ollama            # 本地，无需 key
    python scripts/configure_llm.py --provider custom --api-key <KEY> ^
        --model <M> --base-url <URL> [--embedding-model <EM>] [--embedding-url <EU>]

参数:
    --provider        dashscope | openrouter | ollama | custom
    --api-key         LLM API Key（ollama 可省略）
    --model / --base-url        自定义 LLM 模型与端点（custom 必填）
    --embedding-model / --embedding-url   可选，为 custom/openrouter 补向量检索
    --memory-root     记忆根目录（默认 %USERPROFILE%/.everos）
    --yes             非交互，覆盖已有配置
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import sys
import tomllib
from typing import Any

# Windows 控制台默认 gbk，强制 UTF-8 输出避免中文乱码
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

try:
    import tomli_w
except ImportError:  # pragma: no cover
    sys.exit("缺少 tomli-w：请先执行  python -m pip install tomli-w")

DEFAULT_ROOT = pathlib.Path.home() / ".everos"
HERE = pathlib.Path(__file__).resolve().parent
OME_TEMPLATE = HERE.parent / "server" / "config" / "ome.toml"

# 各 provider 预设（model / api_key / base_url / rerank_provider / rerank_model / rerank_url）
PRESETS: dict[str, dict[str, str]] = {
    "dashscope": {
        "llm_model": "qwen-plus",
        "llm_base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "embed_model": "text-embedding-v4",
        "embed_base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "rerank_provider": "dashscope",
        "rerank_model": "gte-rerank-v2",
        "rerank_base_url": "https://dashscope.aliyuncs.com",
        "mm_model": "qwen-vl-plus",
    },
    "openrouter": {
        "llm_model": "openai/gpt-4.1-mini",
        "llm_base_url": "https://openrouter.ai/api/v1",
        "mm_model": "google/gemini-3-flash-preview",
        # 无内置 embedding/rerank：不配置则 keyword 检索可用
    },
    "ollama": {
        "llm_model": "qwen2.5:7b",
        "llm_base_url": "http://localhost:11434/v1",
        "embed_model": "bge-m3",
        "embed_base_url": "http://localhost:11434/v1",
        "api_key": "ollama",  # Ollama 忽略 key
    },
    # 借用本机 Reasonix 的 OpenAI 兼容 provider（token-rhythm / DeepSeek）。
    # key 从 %APPDATA%\\Reasonix\\.env 读取（--reasonix-key-env 指定变量名），
    # 不配置 embedding/rerank（DeepSeek 系无 embedding），检索为 keyword。
    "reasonix": {
        "llm_model": "deepseek-v4-flash",
        "llm_base_url": "https://tokenrhythm.studio/v1",
    },
    "custom": {},
}


def reasonix_env_path() -> pathlib.Path:
    """Reasonix 全局 .env 路径（%APPDATA%\\Reasonix\\.env）。"""
    appdata = os.environ.get("APPDATA") or str(pathlib.Path.home() / "AppData" / "Roaming")
    return pathlib.Path(appdata) / "Reasonix" / ".env"


def read_env_key(path: pathlib.Path, name: str) -> str:
    """从 .env 文件读取 <name>=<value>（容忍引号包裹）。"""
    if not path.exists():
        sys.exit(f"未找到 {path}（无法借用 Reasonix provider 的 key）")
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == name:
            return v.strip().strip('"').strip("'")
    sys.exit(f"{path} 中未找到 {name}")


def load_toml(path: pathlib.Path) -> dict[str, Any]:
    with path.open("rb") as fh:
        return tomllib.load(fh)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--provider", required=True, choices=sorted(PRESETS), help="LLM 服务商预设")
    ap.add_argument("--api-key", default="", help="LLM API Key（ollama 可省略）")
    ap.add_argument("--api-key-stdin", action="store_true",
                    help="从 stdin 读取 API Key（避免命令行明文，供 Electron 等调用）")
    ap.add_argument("--model", default=None, help="自定义 LLM 模型名")
    ap.add_argument("--base-url", default=None, help="自定义 LLM 端点")
    ap.add_argument("--embedding-model", default=None, help="自定义 embedding 模型名")
    ap.add_argument("--embedding-url", default=None, help="自定义 embedding 端点")
    ap.add_argument("--reasonix-key-env", default="TOKEN_RHYTHM_API_KEY",
                    help="reasonix 预设：从 Reasonix 全局 .env（AppData\\Roaming\\Reasonix\\.env）读取的 key 变量名（默认 TOKEN_RHYTHM_API_KEY）")
    ap.add_argument("--memory-root", default=None, help="记忆根目录（默认 ~/.everos）")
    ap.add_argument("--yes", action="store_true", help="非交互直接覆盖")
    ap.add_argument("--only-embedding", action="store_true",
                    help="仅配置 [embedding]（如 Ollama bge-m3），不动 LLM/rerank/multimodal")
    args = ap.parse_args()

    root = pathlib.Path(args.memory_root) if args.memory_root else DEFAULT_ROOT
    cfg_path = root / "everos.toml"
    if not cfg_path.exists():
        sys.exit(f"未找到 {cfg_path}，请先运行  everos init  （或 scripts\\everos.bat init）")

    preset = PRESETS[args.provider]
    key = args.api_key or preset.get("api_key", "")
    if args.api_key_stdin:
        key = sys.stdin.read().strip()  # 密钥经 stdin 传递，不落命令行
    if args.provider == "reasonix":
        key = read_env_key(reasonix_env_path(), args.reasonix_key_env)

    # 读取现有配置并更新
    cfg = load_toml(cfg_path)

    def sec(name: str) -> dict[str, Any]:
        return cfg.setdefault(name, {})

    # —— LLM（仅-embedding 模式跳过）——
    if not args.only_embedding:
        sec("llm").update(
            {
                "model": args.model or preset.get("llm_model", "qwen-plus"),
                "api_key": key,
                "base_url": args.base_url or preset.get("llm_base_url", "https://openrouter.ai/api/v1"),
            }
        )

    # —— Embedding（可选）——
    embed_model = args.embedding_model or preset.get("embed_model")
    if embed_model:
        sec("embedding").update(
            {
                "model": embed_model,
                "api_key": key,
                "base_url": args.embedding_url or preset.get("embed_base_url", "https://openrouter.ai/api/v1"),
                "timeout_seconds": 30.0,
                "max_retries": 3,
                "batch_size": 10,
                "max_concurrent": 5,
            }
        )
    elif args.provider in ("custom", "openrouter") and not args.only_embedding:
        cfg.pop("embedding", None)  # 未提供向量端点时移除，退回 keyword 检索

    # —— Rerank（仅-embedding 模式跳过）——
    if not args.only_embedding and preset.get("rerank_provider"):
        sec("rerank").update(
            {
                "provider": preset["rerank_provider"],
                "model": preset["rerank_model"],
                "api_key": key,
                "base_url": preset["rerank_base_url"],
                "timeout_seconds": 30.0,
                "max_retries": 3,
                "batch_size": 10,
                "max_concurrent": 5,
            }
        )
    elif not args.only_embedding:
        cfg.pop("rerank", None)

    # —— Multimodal（仅-embedding 模式跳过）——
    if not args.only_embedding and preset.get("mm_model"):
        sec("multimodal").update(
            {
                "model": preset["mm_model"],
                "api_key": key,
                "base_url": preset.get("llm_base_url", "https://openrouter.ai/api/v1"),
                "max_concurrency": 4,
            }
        )

    # —— 全局项 ——
    sec("memory").update({"timezone": "Asia/Shanghai"})
    sec("memorize").update({"mode": "agent"})

    # 写回
    if not key and args.provider not in ("ollama",) and not args.only_embedding:
        ap.error(f"{args.provider} 需要 --api-key（或 --api-key-stdin）")
    with cfg_path.open("wb") as fh:
        tomli_w.dump(cfg, fh)
    # 收紧配置文件权限（POSIX 0o600；Windows 下依赖用户目录 ACL）
    try:
        os.chmod(cfg_path, 0o600)
    except OSError:
        pass
    print(f"[ok] 已写入 {cfg_path}")

    # 安装推荐 OME 策略配置（开启每周自动整合 + 用户画像）
    ome_dst = root / "ome.toml"
    if OME_TEMPLATE.exists():
        shutil.copy(OME_TEMPLATE, ome_dst)
        print(f"[ok] 已安装 OME 策略配置 {ome_dst}")
    else:
        print(f"[!] 未找到 OME 模板：{OME_TEMPLATE}")

    print(
        "\n下一步：\n"
        f"  1) scripts\\everos.bat server start     （启动记忆服务，端口 8000）\n"
        "  2) curl http://127.0.0.1:8000/health   （检查状态）\n"
        "  3) 通过 MCP / 注入钩子 / 桌面应用使用记忆库"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
