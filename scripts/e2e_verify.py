#!/usr/bin/env python
"""MemoryHub — 端到端验收脚本。

模拟一次完整用户旅程并逐项断言：

  1. 记忆服务健康（llm 能力在线）
  2. 新会话注入（跨会话记忆：画像 + 最近会话 + 相关记忆）
  3. 会话采集（写入对话 → LLM 提取）
  4. OME 自动整理（原子事实 + 用户画像更新）
  5. 检索命中（keyword 召回）
  6. 图谱数据可构建（神经网可视化数据源）

用法:
    python scripts/e2e_verify.py --project memoryhub-test --user demo_user
    # 可选 --expect-inject：期望注入块含"记忆注入"标记
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from memoryhub.everos_client import EverosClient, now_ms  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
PASS, FAIL = [], []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASS if ok else FAIL).append(name)
    print(f"  [{'PASS' if ok else 'FAIL'}] {name} {detail}")


def main() -> int:
    ap = argparse.ArgumentParser(description="MemoryHub 端到端验收")
    ap.add_argument("--user", default=None)
    ap.add_argument("--project", default=None)
    ap.add_argument("--app", default="memoryhub")
    ap.add_argument("--base-url", default=None)
    ap.add_argument("--expect-inject", action="store_true",
                    help="断言注入块包含「记忆注入」标记（有历史记忆时）")
    args = ap.parse_args()

    base = args.base_url or os.environ.get("MEMORYHUB_BASE_URL", "http://127.0.0.1:8000")
    client = EverosClient(base_url=base)
    user = args.user or "demo_user"
    project = args.project or "memoryhub-test"
    app = args.app

    print(f"== MemoryHub E2E（user={user} project={project}）==")

    # 1. 健康
    try:
        h = client.health()
        caps = h.get("capabilities", {})
        check("服务健康", h.get("status") == "ok" and caps.get("llm"),
              f"→ llm={caps.get('llm')} embed={caps.get('embed')}")
        check("向量能力", bool(caps.get("embed")),
              "→ 本地向量模型已就绪（hybrid 检索/reflection 解锁）")
    except Exception as e:
        check("服务健康", False, f"→ {e}")
        print("请先启动记忆服务：scripts\\everos.bat server start")
        return 1

    # 2. 新会话注入（跨会话）
    try:
        ctx = client.recall_context(user, app_id=app, project_id=project,
                                    query="记忆数据库", recent_n=5, search_top_k=5)
        injected = client.render_injection(ctx)
        has_profile = bool(ctx.get("profiles"))
        has_recent = bool(ctx.get("recent"))
        check("新会话注入", "记忆注入" in injected and (has_profile or has_recent),
              f"→ 画像={has_profile} 最近会话={len(ctx.get('recent', []))} 相关={len(ctx.get('related', []))}")
    except Exception as e:
        check("新会话注入", False, f"→ {e}")

    # 3. 会话采集（写入 → 提取）
    session_id = f"e2e-{int(time.time())}"
    ts = now_ms()
    messages = [
        {"sender_id": user, "sender_name": user, "role": "user", "timestamp": ts,
         "content": f"验收测试：{project} 项目的技术要点是使用 EverOS 做记忆引擎，支持 Windows。"},
        {"sender_id": user, "sender_name": user, "role": "user", "timestamp": ts + 1,
         "content": "验收测试：我偏好简洁的工具链，倾向使用 DeepSeek 系列模型。"},
    ]
    try:
        r = client.add(session_id, messages, app_id=app, project_id=project)
        r2 = client.flush(session_id, app_id=app, project_id=project)
        check("会话采集（add→flush）", r2.get("status") == "extracted",
              f"→ add={r.get('status')} flush={r2.get('status')}")
    except Exception as e:
        check("会话采集（add→flush）", False, f"→ {e}")

    # 4. OME 自动整理（等异步策略 + cascade 索引）
    print("  [i] 等待 OME 自动整理与索引同步（12s）…")
    time.sleep(12)
    try:
        r = client.get(user, "profile", app_id=app, project_id=project, page_size=1)
        prof = r.get("profiles", [])
        traits = 0
        if prof:
            data = prof[0].get("profile_data") or {}
            traits = len(data.get("implicit_traits", []) or [])
        check("自动整理（用户画像）", bool(prof), f"→ 隐式特质数={traits}")
    except Exception as e:
        check("自动整理（用户画像）", False, f"→ {e}")

    # 5. 检索命中（keyword）
    try:
        r = client.search(user, "DeepSeek", app_id=app, project_id=project, top_k=3)
        check("检索命中（keyword）", bool(r.get("episodes")), f"→ {len(r.get('episodes', []))} 条")
    except Exception as e:
        check("检索命中（keyword）", False, f"→ {e}")

    # 6. 图谱数据
    try:
        graph_py = REPO_ROOT / "server" / "memoryhub" / "graph.py"
        out = subprocess.run(
            [sys.executable, str(graph_py), "--user", user, "--project", project],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
        )
        # jieba 可能向 stdout 打印前缀日志，容错提取 JSON 主体
        raw = out.stdout
        start = raw.find("{")
        g = json.loads(raw[start:]) if start >= 0 else None
        check("图谱数据可构建", len(g.get("nodes", [])) > 0 and len(g.get("edges", [])) > 0,
              f"→ {len(g.get('nodes', []))} 节点 / {len(g.get('edges', []))} 边")
    except Exception as e:
        check("图谱数据可构建", False, f"→ {e}")

    print(f"\n== 结果：{len(PASS)} 通过 / {len(FAIL)} 失败 ==")
    if FAIL:
        print("失败项：" + ", ".join(FAIL))
        return 1
    print("全部通过 ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
