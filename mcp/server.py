#!/usr/bin/env python
"""MemoryHub — MCP Server：让任意 Agent（Claude Code / Codex / Cursor /
任何 MCP 客户端）一键接入专属记忆数据库。

工具一览:
    memory_add        写入一次对话（自动边界检测 / 可 defer）
    memory_flush      会话结束强制提取为记忆
    memory_search     检索相关记忆（keyword/hybrid 自动选择）
    memory_recall     新会话注入（用户画像 + 项目最近会话 + 相关记忆）
    memory_list       列出某类记忆（episode/profile/...）
    memory_profile    获取用户画像
    memory_status     记忆服务健康状态

传输: stdio（默认）；HTTP 可加 --transport http。
环境变量:
    MEMORYHUB_BASE_URL       EverOS 地址（默认 http://127.0.0.1:8000）
    MEMORYHUB_APP_ID         app_id（默认 memoryhub）
    MEMORYHUB_DEFAULT_USER   默认 user_id（默认取 git user.name / %USERNAME%）
    MEMORYHUB_DEFAULT_PROJECT 默认 project_id（默认取仓库/目录名）

用法:
    python mcp/server.py                      # stdio
    python mcp/server.py --transport http     # HTTP（实验性）
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from memoryhub.everos_client import EverosClient, clean_id  # noqa: E402

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

BASE_URL = os.environ.get("MEMORYHUB_BASE_URL", "http://127.0.0.1:8000")
APP_ID = os.environ.get("MEMORYHUB_APP_ID", "memoryhub")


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


DEFAULT_USER = os.environ.get("MEMORYHUB_DEFAULT_USER") or default_user()
DEFAULT_PROJECT = os.environ.get("MEMORYHUB_DEFAULT_PROJECT") or default_project()

from mcp.server.fastmcp import FastMCP  # noqa: E402

mcp = FastMCP("memoryhub", instructions=__doc__)
client = EverosClient(base_url=BASE_URL)


class Msg(BaseModel):
    """一条对话消息。"""

    role: Literal["user", "assistant", "tool"] = Field("user", description="发言人角色")
    content: str = Field(..., description="消息内容")
    sender_name: str | None = Field(None, description="显示名（可选）")


def _user(user_id: str | None) -> str:
    return user_id or DEFAULT_USER


def _project(project_id: str | None) -> str:
    return project_id or DEFAULT_PROJECT


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


@mcp.tool()
def memory_add(
    messages: list[Msg],
    session_id: str = "default-session",
    user_id: str | None = None,
    project_id: str | None = None,
    defer_extraction: bool = False,
) -> str:
    """写入一次对话到记忆库。EverOS 会自动做边界检测，必要时立即提取。

    典型用法：Agent 会话中把关键对话/知识点逐条 add；defer_extraction=true
    时只累积，会话结束再调 memory_flush 统一提取。
    """
    uid, pid = _user(user_id), _project(project_id)
    items = [
        {
            "sender_id": uid,
            "sender_name": m.sender_name or uid,
            "role": m.role,
            "timestamp": 0,  # 由客户端补时间戳
            "content": m.content,
        }
        for m in messages
    ]
    # 补时间戳（避免依赖本地时钟差异）
    import time

    ts = int(time.time() * 1000)
    for i, it in enumerate(items):
        it["timestamp"] = ts + i

    r = client.add(session_id, items, app_id=APP_ID, project_id=pid, defer_extraction=defer_extraction)
    return _dump(
        {
            "status": r.get("status"),
            "message_count": len(items),
            "user_id": uid,
            "project_id": pid,
            "session_id": session_id,
            "note": "会话结束后请调用 memory_flush 强制提取（或 defer_extraction 会自动缓冲）",
        }
    )


@mcp.tool()
def memory_flush(session_id: str, user_id: str | None = None, project_id: str | None = None) -> str:
    """会话结束时强制提取缓冲中的消息为记忆（调用一次 LLM 提取）。"""
    uid, pid = _user(user_id), _project(project_id)
    r = client.flush(session_id, app_id=APP_ID, project_id=pid)
    return _dump({"status": r.get("status"), "user_id": uid, "project_id": pid, "session_id": session_id})


@mcp.tool()
def memory_search(
    query: str,
    user_id: str | None = None,
    project_id: str | None = None,
    top_k: int = 5,
    include_profile: bool = False,
) -> str:
    """检索与 query 相关的记忆（自动选择 hybrid/keyword）。仅限当前项目。"""
    uid, pid = _user(user_id), _project(project_id)
    r = client.search(uid, query, app_id=APP_ID, project_id=pid, top_k=top_k, include_profile=include_profile)
    return _dump({"episodes": r.get("episodes", []), "profiles": r.get("profiles", [])})


@mcp.tool()
def memory_recall(
    task_query: str = "",
    user_id: str | None = None,
    project_id: str | None = None,
    recent_n: int = 5,
) -> str:
    """新会话开始时调用：返回可拼进 system prompt 的记忆注入块
    （用户画像 + 本项目最近会话 + 相关记忆）。"""
    uid, pid = _user(user_id), _project(project_id)
    ctx = client.recall_context(uid, app_id=APP_ID, project_id=pid, query=task_query or None, recent_n=recent_n)
    return client.render_injection(ctx)


@mcp.tool()
def memory_list(
    memory_type: Literal["episode", "profile", "agent_case", "agent_skill"] = "episode",
    user_id: str | None = None,
    project_id: str | None = None,
    page_size: int = 10,
    sort_order: Literal["asc", "desc"] = "desc",
) -> str:
    """列出某类记忆记录（默认 episode，时间倒序=最近优先）。"""
    uid, pid = _user(user_id), _project(project_id)
    r = client.get(uid, memory_type, app_id=APP_ID, project_id=pid, page_size=page_size, sort_order=sort_order)
    key = {"episode": "episodes", "profile": "profiles", "agent_case": "agent_cases", "agent_skill": "agent_skills"}[memory_type]
    return _dump({"items": r.get(key, []), "total_count": r.get("total_count", 0), "project_id": pid})


@mcp.tool()
def memory_profile(user_id: str | None = None, project_id: str | None = None) -> str:
    """获取用户画像（揣测的爱好、兴趣、特质）。"""
    uid, pid = _user(user_id), _project(project_id)
    r = client.get(uid, "profile", app_id=APP_ID, project_id=pid, page_size=1)
    return _dump({"profiles": r.get("profiles", []), "project_id": pid})


@mcp.tool()
def memory_status() -> str:
    """记忆服务健康状态（LLM/embedding 能力、索引队列）。"""
    return _dump(client.health())


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="MemoryHub MCP server")
    ap.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    args = ap.parse_args()
    mcp.run(transport=args.transport)
