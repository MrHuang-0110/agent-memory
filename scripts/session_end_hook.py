#!/usr/bin/env python
"""MemoryHub — 会话结束钩子：把指定会话的缓冲强制提取为记忆。

用于「Agent 会话结束自动 flush」：任意 Agent harness 在会话结束时
调用本脚本即可把该会话累积的对话写入记忆库（EverOS /api/v2/memory/flush）。

接入示例（Claude Code SessionEnd hook / 任意 harness 的会话结束回调）：
    python scripts/session_end_hook.py --session <session_id> --user <user_id> --project <project_id>

若会话期间用 defer_extraction 累积（MCP memory_add defer / record_session --no-flush），
结束时调用本脚本即完成「采集 → 提取 → 入库」闭环。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from memoryhub.everos_client import EverosClient, clean_id  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="会话结束自动 flush 钩子")
    ap.add_argument("--session", required=True, help="要 flush 的 session_id")
    ap.add_argument("--user", default=None, help="user_id（默认取 git user.name）")
    ap.add_argument("--project", default=None, help="project_id（默认 default）")
    ap.add_argument("--base-url", default=None)
    args = ap.parse_args()

    try:
        user = clean_id(args.user or subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, timeout=5).stdout.strip(), "")
    except Exception:
        user = clean_id(os.environ.get("USERNAME") or "", "")
    user = user or "default"
    project = clean_id(args.project or "", "default")

    client = EverosClient(base_url=args.base_url or os.environ.get("MEMORYHUB_BASE_URL", "http://127.0.0.1:8000"))
    r = client.flush(args.session, app_id="memoryhub", project_id=project)
    print(f"[ok] session {args.session} → {r.get('status')}（project={project}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
