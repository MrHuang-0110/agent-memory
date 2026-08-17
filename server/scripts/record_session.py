#!/usr/bin/env python
"""MemoryHub — 会话采集闭环：把一次对话写入记忆库。

用法:
    python server/scripts/record_session.py --project myproj --session s-001 --file conv.json
    echo '{"messages":[{"role":"user","content":"今天学了 FastAPI 的路由"}]}' | \\
        python server/scripts/record_session.py --project myproj

消息文件格式（--file / stdin）:
    {"sender_id": "alice", "messages": [{"role": "user", "content": "..."}, ...]}

流程: POST /memory/add（累积） → POST /memory/flush（强制提取）
EverOS 的 boundary detector 也会在 /add 时自动触发提取。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from memoryhub.everos_client import EverosClient, clean_id, now_ms  # noqa: E402


def default_user() -> str:
    """git config user.name → %USERNAME% → 'default'（清洗为合法 id）"""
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
    """git 仓库根目录名 → 当前目录名（并清洗为合法 project_id）"""
    import re

    try:
        root = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=5
        ).stdout.strip()
        if root:
            name = Path(root).name
        else:
            name = Path.cwd().name
    except Exception:
        name = Path.cwd().name
    cleaned = re.sub(r"[^a-zA-Z0-9_.-]", "-", name).strip("-")
    return cleaned or "default"


def load_messages(path: str | None) -> tuple[str, list[dict]]:
    raw = ""
    if path:
        raw = Path(path).read_text(encoding="utf-8")
    else:
        raw = sys.stdin.read()
    data = json.loads(raw)
    sender = data.get("sender_id") if isinstance(data, dict) else None
    messages = data.get("messages", data) if isinstance(data, dict) else data
    return sender, messages


def main() -> int:
    ap = argparse.ArgumentParser(description="把一次会话写入记忆库（add → flush）")
    ap.add_argument("--user", default=None, help="user_id（默认取 git user.name）")
    ap.add_argument("--project", default=None, help="project_id（默认取仓库/目录名）")
    ap.add_argument("--app", default=None, help="app_id（默认 memoryhub）")
    ap.add_argument("--session", default=None, help="session_id（默认 <user>_<时间戳>）")
    ap.add_argument("--file", default=None, help="消息 JSON 文件（缺省读 stdin）")
    ap.add_argument("--no-flush", action="store_true", help="只 add 不 flush（由边界检测器决定时机）")
    ap.add_argument("--base-url", default=None, help="EverOS 地址（默认 http://127.0.0.1:8000）")
    args = ap.parse_args()

    client = EverosClient(base_url=args.base_url or os.environ.get("MEMORYHUB_BASE_URL", "http://127.0.0.1:8000"))
    user = args.user or default_user()
    project = args.project or default_project()
    app = args.app or os.environ.get("MEMORYHUB_APP_ID", "memoryhub")
    session = args.session or f"{user}_{int(time.time())}"

    sender, messages = load_messages(args.file)
    if not messages:
        sys.exit("没有可写入的消息（messages 为空）")

    ts = now_ms()
    items = []
    for i, m in enumerate(messages):
        role = m.get("role", "user")
        content = m.get("content", "")
        items.append(
            {
                "sender_id": sender or user,
                "sender_name": user,
                "role": role,
                "timestamp": ts + i,
                "content": content,
            }
        )

    print(f"[i] user={user} project={project} app={app} session={session} messages={len(items)}")
    r = client.add(session, items, app_id=app, project_id=project, defer_extraction=bool(args.no_flush))
    print(f"[i] /add → {r.get('status')}")

    if not args.no_flush:
        r = client.flush(session, app_id=app, project_id=project)
        print(f"[i] /flush → {r.get('status')}")

    print(f"[ok] 已写入项目 {project} 的记忆（Markdown 真相源见 ~/.everos/{app}/{project}/）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
