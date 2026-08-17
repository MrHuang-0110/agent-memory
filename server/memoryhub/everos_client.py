"""MemoryHub — EverOS API 客户端封装。

对 EverOS HTTP API（/api/v2）的薄封装，供以下模块复用：
  - server/scripts/record_session.py   会话采集闭环
  - server/scripts/inject_context.py   新会话记忆注入
  - mcp/                                MCP server 工具层
  - desktop/                            桌面应用数据读取

文档依据：EverOS docs/api.md（v2 契约）。
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
from typing import Any

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

DEFAULT_BASE = os.environ.get("MEMORYHUB_BASE_URL", "http://127.0.0.1:8000")
DEFAULT_APP = os.environ.get("MEMORYHUB_APP_ID", "memoryhub")

# EverOS 对 app_id/project_id/sender_id 的合法字符集（PathSafeId）与长度限制
_ID_RE = re.compile(r"^[a-zA-Z0-9_.@+-]{1,128}$")
_FORBIDDEN_IDS = {".", ".."}


def clean_id(value, fallback: str = "default") -> str:
    """返回合法 id；非法时返回 fallback（用于 user/project 默认值推断）。"""
    v = str(value or "").strip()
    if _ID_RE.fullmatch(v) and v not in _FORBIDDEN_IDS:
        return v
    return fallback


def require_id(value, field: str) -> str:
    """严格校验 id，非法抛 EverosError（MCP/脚本的纵深防御，不依赖 EverOS 侧）。"""
    v = clean_id(value, "")
    if not v:
        raise EverosError(
            422, "INVALID_ID",
            f"{field} 非法：{value!r}（仅允许 [a-zA-Z0-9_.@+-]，长度 1-128，且不能为 . 或 ..）",
        )
    return v


class EverosError(RuntimeError):
    """EverOS API 调用失败（携带 HTTP 状态与 error.code）。"""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(f"[{status}] {code}: {message}")
        self.status = status
        self.code = code


class EverosClient:
    """EverOS /api/v2 客户端。"""

    def __init__(self, base_url: str = DEFAULT_BASE, timeout: float = 60.0) -> None:
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        self._embed: bool | None = None

    # ---- 底层请求 ----
    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        req = urllib.request.Request(
            f"{self.base}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                err = json.loads(raw).get("error", {})
            except json.JSONDecodeError:
                err = {"code": "HTTP_ERROR", "message": raw}
            raise EverosError(exc.code, err.get("code", "UNKNOWN"), err.get("message", raw)) from exc
        except urllib.error.URLError as exc:
            raise EverosError(0, "CONNECTION", f"无法连接 {self.base}（服务未启动？）: {exc.reason}") from exc
        # 成功响应统一包在 data 里
        return payload.get("data", payload)

    # ---- 运维 ----
    def health(self) -> dict[str, Any]:
        try:
            with urllib.request.urlopen(f"{self.base}/health", timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise EverosError(0, "CONNECTION", f"无法连接 {self.base}: {exc.reason}") from exc

    # ---- 记忆写入 ----
    def add(
        self,
        session_id: str,
        messages: list[dict[str, Any]],
        *,
        app_id: str = DEFAULT_APP,
        project_id: str = "default",
        defer_extraction: bool = False,
    ) -> dict[str, Any]:
        """追加消息到会话缓冲。boundary detector 自动触发提取；defer 时纯累积。"""
        session_id = require_id(session_id, "session_id")
        app_id = require_id(app_id, "app_id")
        project_id = require_id(project_id, "project_id")
        for m in messages:
            m["sender_id"] = require_id(m.get("sender_id") or "", "sender_id")
        return self._post(
            "/api/v2/memory/add",
            {
                "session_id": session_id,
                "app_id": app_id,
                "project_id": project_id,
                "messages": messages,
                "defer_extraction": defer_extraction,
            },
        )

    def flush(self, session_id: str, *, app_id: str = DEFAULT_APP, project_id: str = "default") -> dict[str, Any]:
        """强制提取会话缓冲（会话结束调用）。"""
        session_id = require_id(session_id, "session_id")
        app_id = require_id(app_id, "app_id")
        project_id = require_id(project_id, "project_id")
        return self._post(
            "/api/v2/memory/flush",
            {"session_id": session_id, "app_id": app_id, "project_id": project_id},
        )

    # ---- 记忆读取 ----
    def _embedding_available(self) -> bool:
        """探测服务端是否配置了 embedding（决定 hybrid / keyword 检索）。"""
        if self._embed is None:
            try:
                h = self.health()
                self._embed = bool(h.get("capabilities", {}).get("embed", False))
            except EverosError:
                self._embed = False
        return self._embed

    def search(
        self,
        user_id: str,
        query: str,
        *,
        app_id: str = DEFAULT_APP,
        project_id: str = "default",
        method: str = "auto",
        top_k: int = 5,
        include_profile: bool = True,
        filters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """按用户+项目作用域检索记忆。

        method="auto"（默认）：配置了 embedding 用 hybrid，否则用 keyword
        （DeepSeek 系无 embedding 时的自动降级）。
        """
        if method == "auto":
            method = "hybrid" if self._embedding_available() else "keyword"
        user_id = require_id(user_id, "user_id")
        app_id = require_id(app_id, "app_id")
        project_id = require_id(project_id, "project_id")
        body: dict[str, Any] = {
            "user_id": user_id,
            "app_id": app_id,
            "project_id": project_id,
            "query": query,
            "method": method,
            "top_k": top_k,
            "include_profile": include_profile,
        }
        if filters:
            body["filters"] = filters
        return self._post("/api/v2/memory/search", body)

    def get(
        self,
        user_id: str,
        memory_type: str,
        *,
        app_id: str = DEFAULT_APP,
        project_id: str = "default",
        page: int = 1,
        page_size: int = 20,
        sort_by: str = "timestamp",
        sort_order: str = "desc",
        filters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """分页列出某类记忆（episode/profile/agent_case/agent_skill），默认时间倒序。"""
        user_id = require_id(user_id, "user_id")
        app_id = require_id(app_id, "app_id")
        project_id = require_id(project_id, "project_id")
        body: dict[str, Any] = {
            "user_id": user_id,
            "app_id": app_id,
            "project_id": project_id,
            "memory_type": memory_type,
            "page": page,
            "page_size": page_size,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }
        if filters:
            body["filters"] = filters
        return self._post("/api/v2/memory/get", body)

    # ---- 自动整理 ----
    def ome_trigger(self, name: str, *, force: bool = True, timeout: float = 120.0) -> dict[str, Any]:
        """手动触发 OME 策略（reflect_episodes / extract_user_profile / ...）。"""
        return self._post(
            "/api/v2/ome/trigger",
            {"name": name, "timeout": timeout, "force": force},
        )

    # ---- 组合：新会话注入上下文 ----
    def recall_context(
        self,
        user_id: str,
        *,
        app_id: str = DEFAULT_APP,
        project_id: str = "default",
        query: str | None = None,
        recent_n: int = 5,
        search_top_k: int = 5,
    ) -> dict[str, Any]:
        """生成「新会话注入」的三合一数据：

        - profiles：     用户画像（/get memory_type=profile）
        - recent:        该项目最近的会话 episode（时间倒序）
        - related:       与 query 相关的记忆（/search hybrid）
        - agent_skills:  该项目沉淀的 Agent 技能（如存在）

        全部限定在 (app_id, project_id) 作用域内，绝不跨项目。
        """
        result: dict[str, Any] = {
            "app_id": app_id,
            "project_id": project_id,
            "user_id": user_id,
            "profiles": [],
            "recent": [],
            "related": [],
            "agent_skills": [],
        }
        # 1) 用户画像（不跨项目）
        try:
            r = self.get(user_id, "profile", app_id=app_id, project_id=project_id, page_size=1)
            result["profiles"] = r.get("profiles", [])
        except EverosError:
            pass  # 尚无画像时静默

        # 2) 最近会话（项目内，时间倒序）
        try:
            r = self.get(user_id, "episode", app_id=app_id, project_id=project_id, page_size=recent_n)
            result["recent"] = r.get("episodes", [])
        except EverosError:
            pass

        # 3) 相关记忆（可选 query；未提供时用空串触发召回）
        try:
            r = self.search(
                user_id, query or "", app_id=app_id, project_id=project_id,
                top_k=search_top_k, include_profile=False,
            )
            result["related"] = r.get("episodes", [])
        except EverosError:
            pass

        return result

    def render_injection(self, ctx: dict[str, Any], *, max_recent_chars: int = 600) -> str:
        """把 recall_context 结果渲染为可拼进 system prompt 的 Markdown 块。"""
        lines: list[str] = []
        lines.append(f"## 记忆注入（项目：{ctx['project_id']}）")
        lines.append("> 以下内容来自记忆数据库，供本次会话参考。")

        if ctx.get("profiles"):
            lines.append("\n### 用户画像")
            for p in ctx["profiles"]:
                data = p.get("profile_data") or {}
                for k, v in data.items():
                    if isinstance(v, (list, dict)):
                        v = json.dumps(v, ensure_ascii=False)
                    lines.append(f"- {k}: {v}")

        if ctx.get("recent"):
            lines.append("\n### 最近的会话")
            for ep in ctx["recent"]:
                ts = (ep.get("timestamp") or "")[:10]
                summary = (ep.get("summary") or "")[:max_recent_chars]
                lines.append(f"- [{ts}] {summary}")

        if ctx.get("related"):
            lines.append("\n### 相关记忆")
            seen: set[str] = set()
            for ep in ctx["related"]:
                ep_id = ep.get("id", "")
                if ep_id in seen:
                    continue
                seen.add(ep_id)
                ts = (ep.get("timestamp") or "")[:10]
                summary = (ep.get("summary") or "")[:max_recent_chars]
                lines.append(f"- [{ts}] {summary}")

        return "\n".join(lines)


def now_ms() -> int:
    return int(time.time() * 1000)
