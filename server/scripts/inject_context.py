#!/usr/bin/env python
"""MemoryHub — 新会话记忆注入钩子。

在任意 Agent 新会话开始时调用，自动生成「项目近会话 + 相关记忆 +
用户画像」注入块，拼进 system prompt 即可实现跨会话记忆。

用法:
    # 输出 Markdown 注入块（默认）
    python server/scripts/inject_context.py --project myproj --query "当前任务: 修复登录 bug"

    # 输出 JSON（供程序化处理）
    python server/scripts/inject_context.py --project myproj --format json

设计依据（EverOS 文档核实）:
    - /get memory_type=episode + sort desc → 本项目最近会话
    - /search + include_profile             → 相关记忆 + 用户画像
    - 检索结果由 project_id 作用域硬隔离，绝不跨项目
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from memoryhub.everos_client import EverosClient, clean_id  # noqa: E402


def default_user() -> str:
    try:
        name = subprocess.run(
            ["git", "config", "user.name"], capture_output=True, text=True, timeout=5
        ).stdout.strip()
        if name:
            return clean_id(name, "default")
    except Exception:
        pass
    return clean_id(os.environ.get("USERNAME") or os.environ.get("USER") or "", "default")


def default_project() -> str:
    import re

    try:
        root = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=5
        ).stdout.strip()
        name = Path(root).name if root else Path.cwd().name
    except Exception:
        name = Path.cwd().name
    cleaned = re.sub(r"[^a-zA-Z0-9_.-]", "-", name).strip("-")
    return cleaned or "default"


def main() -> int:
    ap = argparse.ArgumentParser(description="生成新会话记忆注入块")
    ap.add_argument("--user", default=None, help="user_id（默认取 git user.name）")
    ap.add_argument("--project", default=None, help="project_id（默认取仓库/目录名）")
    ap.add_argument("--app", default=None, help="app_id（默认 memoryhub）")
    ap.add_argument("--query", default=None, help="本次会话任务描述（用于召回相关记忆）")
    ap.add_argument("--recent-n", type=int, default=5, help="最近会话条数（默认 5）")
    ap.add_argument("--top-k", type=int, default=5, help="相关记忆条数（默认 5）")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="输出格式")
    ap.add_argument("--base-url", default=None, help="EverOS 地址（默认 http://127.0.0.1:8000）")
    args = ap.parse_args()

    client = EverosClient(base_url=args.base_url or os.environ.get("MEMORYHUB_BASE_URL", "http://127.0.0.1:8000"))
    user = args.user or default_user()
    project = args.project or default_project()
    app = args.app or os.environ.get("MEMORYHUB_APP_ID", "memoryhub")

    ctx = client.recall_context(
        user,
        app_id=app,
        project_id=project,
        query=args.query,
        recent_n=args.recent_n,
        search_top_k=args.top_k,
    )

    if args.format == "json":
        print(json.dumps(ctx, ensure_ascii=False, indent=2))
        return 0

    text = client.render_injection(ctx)
    if not text.strip() or text.count("###") == 0:
        print(f"（项目 {project} 暂无记忆，本次不注入）")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
