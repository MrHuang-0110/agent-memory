#!/usr/bin/env python
"""MemoryHub — 记忆图谱构建：把 EverOS 记忆转成「神经网络」可视化数据。

节点（神经网络的神经元）:
    episode    一次会话记忆（summary）
    fact       原子事实（atomic_facts）
    trait      用户画像推断特质（implicit_traits）
边（神经连接）:
    episode → fact       包含关系
    episode → trait      画像特质关联到会话
    fact ↔ fact          共享关键词（jieba 分词共现）

输出 JSON: {"nodes": [{id,label,type,size}], "edges": [{from,to,label,value}]}

用法:
    python server/memoryhub/graph.py --user demo_user --project memoryhub-test
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from memoryhub.everos_client import EverosClient  # noqa: E402

try:
    import jieba  # type: ignore
    import jieba.analyse  # type: ignore
except ImportError:  # pragma: no cover
    jieba = None

NODE = "nodes"
EDGE = "edges"


def default_user() -> str:
    try:
        name = subprocess.run(
            ["git", "config", "user.name"], capture_output=True, text=True, timeout=5
        ).stdout.strip()
        if name:
            return name
    except Exception:
        pass
    return os.environ.get("USERNAME") or os.environ.get("USER") or "default"


def _keywords(text: str, top_k: int = 4) -> list[str]:
    if not text or jieba is None:
        return []
    try:
        # extract_tags 返回 [(word, weight, ...)]，仅取 word（不同版本元组长度不同）；
        # 过滤单字符噪声（英文字母/数字碎片）
        return [w[0] for w in jieba.analyse.extract_tags(text, topK=top_k) if len(w[0]) >= 2]
    except Exception:
        return []


def build_graph(
    client: EverosClient,
    user_id: str,
    *,
    app_id: str = "memoryhub",
    project_id: str = "default",
    recent_n: int = 50,
) -> dict:
    """从 EverOS 拉取记忆并构建可视化图数据。"""
    nodes: list[dict] = []
    edges: list[dict] = []
    node_ids: set[str] = set()

    def add_node(nid: str, label: str, ntype: str, size: int = 8) -> None:
        if nid not in node_ids:
            node_ids.add(nid)
            nodes.append({"id": nid, "label": label, "type": ntype, "size": size})

    def add_edge(src: str, dst: str, label: str = "", value: int = 1) -> None:
        edges.append({"from": src, "to": dst, "label": label, "value": value})

    # 1) 最近会话 + 原子事实
    try:
        r = client.get(user_id, "episode", app_id=app_id, project_id=project_id,
                       page_size=recent_n, sort_order="desc")
        episodes = r.get("episodes", [])
    except Exception:
        episodes = []

    for ep in episodes:
        ep_id = f"ep:{ep.get('id')}"
        add_node(ep_id, (ep.get("subject") or ep.get("summary") or "会话")[:40], "episode", 14)

        # 该 episode 的关键词 → 共享关键词节点（主题）
        ep_kws = _keywords(ep.get("summary") or "", top_k=3)
        for kw in ep_kws:
            kw_id = f"kw:{kw}"
            add_node(kw_id, kw, "topic", 6)
            add_edge(ep_id, kw_id, "主题", 1)

        # 画像特质连接到会话
    # 2) 用户画像特质
    try:
        r = client.get(user_id, "profile", app_id=app_id, project_id=project_id, page_size=1)
        profiles = r.get("profiles", [])
    except Exception:
        profiles = []
    for prof in profiles:
        data = prof.get("profile_data") or {}
        for item in data.get("implicit_traits", []) or []:
            trait = item.get("trait") or ""
            if not trait:
                continue
            t_id = f"trait:{trait}"
            add_node(t_id, trait, "trait", 10)
            for ep in episodes[:10]:
                add_edge(f"ep:{ep.get('id')}", t_id, "特质", 1)

    # 3) fact 节点：从每个 episode 的 summary 关键词扩展（原子事实由 /get 未内嵌，
    #    用 episode 的 summary 关键词 + 会话标题构成信息面）
    #    （atomic_facts 在 /search 响应内嵌；此处用 summary 关键词作为事实面）

    # 4) 关键词共现：同 episode 内的关键词互连（形成"神经网"簇）
    kw_to_eps: dict[str, list[str]] = {}
    for ep in episodes:
        for kw in _keywords(ep.get("summary") or "", top_k=3):
            kw_to_eps.setdefault(kw, []).append(f"ep:{ep.get('id')}")
    for kw, eps in kw_to_eps.items():
        kw_id = f"kw:{kw}"
        for i in range(len(eps)):
            for j in range(i + 1, len(eps)):
                if i != j:
                    add_edge(kw_id, eps[j], "共现", 1)

    return {"nodes": nodes, "edges": edges, "meta": {
        "user_id": user_id, "app_id": app_id, "project_id": project_id,
        "episode_count": len(episodes), "profile_count": len(profiles),
    }}


def main() -> int:
    ap = argparse.ArgumentParser(description="构建记忆图谱数据（JSON）")
    ap.add_argument("--user", default=None)
    ap.add_argument("--project", default=None)
    ap.add_argument("--app", default=None)
    ap.add_argument("--recent-n", type=int, default=50)
    ap.add_argument("--out", default=None, help="输出文件（缺省打印到 stdout）")
    ap.add_argument("--base-url", default=None)
    args = ap.parse_args()

    client = EverosClient(base_url=args.base_url or os.environ.get("MEMORYHUB_BASE_URL", "http://127.0.0.1:8000"))
    user = args.user or default_user()
    project = args.project or "default"
    graph = build_graph(client, user, app_id=args.app or "memoryhub", project_id=project, recent_n=args.recent_n)

    text = json.dumps(graph, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"[ok] 图谱数据已写入 {args.out}（{len(graph['nodes'])} 节点 / {len(graph['edges'])} 边）")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
