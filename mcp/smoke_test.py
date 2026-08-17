#!/usr/bin/env python
"""MemoryHub MCP server 冒烟测试（真实 stdio 连接）。

用法:
    python mcp/smoke_test.py [--project memoryhub-test] [--user demo_user]

验证: initialize → list_tools → 调用 memory_status / memory_recall。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402


def tool_result(result) -> str:
    if result.content:
        return result.content[0].text
    return json.dumps(result, ensure_ascii=False, default=str)


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=None)
    ap.add_argument("--user", default=None)
    args = ap.parse_args()

    server_path = str(Path(__file__).resolve().parent / "server.py")
    server_params = StdioServerParameters(command=sys.executable, args=[server_path])

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = sorted(t.name for t in tools.tools)
            print(f"[ok] tools({len(names)}): {names}")

            r = await session.call_tool("memory_status", {})
            status = json.loads(tool_result(r))
            print(f"[ok] memory_status → status={status.get('status')} llm={status.get('capabilities', {}).get('llm')}")

            kwargs = {}
            if args.project:
                kwargs["project_id"] = args.project
            if args.user:
                kwargs["user_id"] = args.user
            r = await session.call_tool("memory_recall", kwargs)
            text = tool_result(r)
            print(f"[ok] memory_recall → {text[:240].strip()!r}")

            r = await session.call_tool("memory_add", {
                "session_id": "mcp-smoke-test",
                "messages": [{"role": "user", "content": "MCP 冒烟测试：这是一条自动写入的测试记忆。"}],
                **(kwargs or {}),
            })
            print(f"[ok] memory_add → {tool_result(r)[:200].strip()}")

            r = await session.call_tool("memory_flush", {
                "session_id": "mcp-smoke-test",
                **(kwargs or {}),
            })
            print(f"[ok] memory_flush → {tool_result(r)[:120].strip()}")

    print("[done] MCP smoke test passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
