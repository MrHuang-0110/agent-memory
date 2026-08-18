#!/usr/bin/env python
"""MemoryHub — 记忆图谱构建：把 EverOS 记忆转成「神经网络」可视化数据。

节点（神经网络的神经元）:
    episode    一次会话记忆（summary）
    fact       原子事实（atomic_facts）
    trait      用户画像推断特质（implicit_traits）
    topic      主题/关键词（jieba 提取）
边（神经连接）:
    episode → fact       包含关系
    episode → trait      画像特质关联到会话
    fact ↔ fact          共享关键词（jieba 分词共现）

支持 project_id="all"（默认）：汇总记忆根目录下所有项目的记忆，
节点带 project 归属（id 前缀 + project 属性），供前端按项目筛选。

用法:
    python server/memoryhub/graph.py                          # 全部项目
    python server/memoryhub/graph.py --project memoryhub-test # 单项目
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from memoryhub.everos_client import EverosClient, clean_id  # noqa: E402

try:
    import jieba  # type: ignore
    import jieba.analyse  # type: ignore
except ImportError:  # pragma: no cover
    jieba = None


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


def _keywords(text: str, top_k: int = 4) -> list[str]:
    if not text or jieba is None:
        return []
    try:
        # extract_tags 返回 [(word, weight, ...)]，仅取 word（不同版本元组长度不同）；
        # 过滤单字符噪声（英文字母/数字碎片）
        return [w[0] for w in jieba.analyse.extract_tags(text, topK=top_k) if len(w[0]) >= 2]
    except Exception:
        return []


def list_projects(memory_root: str, app_id: str) -> list[str]:
    """列出记忆根目录下某 app 的所有项目（目录名，跳过系统目录）。"""
    base = Path(memory_root) / app_id
    if not base.exists():
        return []
    return sorted(p.name for p in base.iterdir() if p.is_dir() and not p.name.startswith("."))


def detect_user(memory_root: str, app_id: str, project_id: str = "all") -> str:
    """自动检测记忆库中的用户（扫描项目 users/ 目录，取最近项目下的第一个）。"""
    root = Path(memory_root) / app_id
    if not root.exists():
        return "default"
    projects = list_projects(memory_root, app_id)
    if project_id != "all":
        projects = [project_id]
    for proj in reversed(projects):  # 目录排序靠后的多为较新项目
        users_dir = root / proj / "users"
        if users_dir.is_dir():
            users = [p.name for p in users_dir.iterdir() if p.is_dir()]
            if users:
                return users[0]
    return "default"


def _parse_atomic_facts(memory_root: str, app_id: str, project_id: str, user_id: str) -> list[tuple[str, str, str | None]]:
    """从记忆根目录解析 .atomic_facts/*.md 条目：[(fact_id, 事实文本, parent_episode_id)]"""
    facts: list[tuple[str, str, str | None]] = []
    base = Path(memory_root) / app_id / project_id / "users" / user_id / ".atomic_facts"
    if not base.exists():
        return facts
    for md in sorted(base.glob("*.md")):
        try:
            text = md.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in re.finditer(r"<!-- entry:(\S+) -->(.*?)<!-- /entry:\S+ -->", text, re.S):
            fid, body = m.group(1), m.group(2)
            pm = re.search(r"\*\*parent_id\*\*: (\S+)", body)
            fm = re.search(r"### Fact\s*\n(.*)", body, re.S)
            if fm:
                facts.append((fid, fm.group(1).strip(), pm.group(1) if pm else None))
    return facts


def _build_project_graph(
    client: EverosClient,
    user_id: str,
    *,
    app_id: str,
    project_id: str,
    recent_n: int,
    root: str,
) -> tuple[list[dict], list[dict]]:
    """构建单个项目的子图：返回 (nodes, edges)，id 不含项目前缀。"""
    nodes: list[dict] = []
    edges: list[dict] = []
    node_ids: set[str] = set()

    def add_node(nid: str, label: str, ntype: str, size: int = 8) -> None:
        if nid not in node_ids:
            node_ids.add(nid)
            nodes.append({"id": nid, "label": label, "type": ntype, "size": size})

    def add_edge(src: str, dst: str, label: str = "", value: int = 1) -> None:
        edges.append({"from": src, "to": dst, "label": label, "value": value})

    # 1) 最近会话
    try:
        r = client.get(user_id, "episode", app_id=app_id, project_id=project_id,
                       page_size=min(recent_n, 100), sort_order="desc")
        episodes = r.get("episodes", [])
    except Exception:
        episodes = []

    for ep in episodes:
        ep_id = f"ep:{ep.get('id')}"
        add_node(ep_id, (ep.get("subject") or ep.get("summary") or "会话")[:40], "episode", 14)
        for kw in _keywords(ep.get("summary") or "", top_k=3):
            kw_id = f"kw:{kw}"
            add_node(kw_id, kw, "topic", 6)
            add_edge(ep_id, kw_id, "主题", 1)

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

    # 3) 原子事实节点（解析 .atomic_facts/*.md，事实 → 关联所属会话）
    ep_by_short = {}
    for ep in episodes:
        eid = str(ep.get("id") or "")
        short = eid.split("_ep_")[-1] if "_ep_" in eid else eid
        ep_by_short[short] = f"ep:{eid}"
    try:
        for fid, ftext, parent in _parse_atomic_facts(root, app_id, project_id, user_id):
            if not ftext:
                continue
            f_id = f"fact:{fid}"
            add_node(f_id, ftext[:42], "fact", 7)
            if parent:
                target = ep_by_short.get(parent) or ep_by_short.get(str(parent).replace("ep_", ""))
                if target:
                    add_edge(target, f_id, "事实", 1)
    except Exception:
        pass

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

    return nodes, edges


def build_graph(
    client: EverosClient,
    user_id: str,
    *,
    app_id: str = "memoryhub",
    project_id: str = "all",
    recent_n: int = 50,
    memory_root: str | None = None,
) -> dict:
    """从 EverOS 拉取记忆构建可视化图数据。

    project_id="all"（默认）：汇总记忆根目录下所有项目；否则仅指定项目。
    user_id 为 None 时自动检测记忆库中的用户。
    跨项目节点 id 用 "<project>/<id>" 前缀防冲突，节点带 project 属性。
    """
    root = memory_root or os.environ.get("EVEROS_ROOT") or str(Path.home() / ".everos")
    if user_id is None:
        user_id = detect_user(root, app_id, project_id)
    projects = list_projects(root, app_id) if project_id == "all" else [project_id]

    all_nodes: list[dict] = []
    all_edges: list[dict] = []
    seen: set[str] = set()
    for proj in projects:
        try:
            nodes, edges = _build_project_graph(client, user_id, app_id=app_id, project_id=proj,
                                                recent_n=recent_n, root=root)
        except Exception:
            continue
        for n in nodes:
            nid = f"{proj}/{n['id']}"
            if nid in seen:
                continue
            seen.add(nid)
            n["id"] = nid
            n["project"] = proj
            all_nodes.append(n)
        for e in edges:
            all_edges.append({"from": f"{proj}/{e['from']}", "to": f"{proj}/{e['to']}",
                              "label": e.get("label", ""), "value": e.get("value", 1)})

    return {"nodes": all_nodes, "edges": all_edges, "meta": {
        "user_id": user_id, "app_id": app_id,
        "projects": projects, "project_count": len(projects),
    }}


def main() -> int:
    ap = argparse.ArgumentParser(description="构建记忆图谱数据（JSON）")
    ap.add_argument("--user", default=None)
    ap.add_argument("--project", default=None, help="项目名；缺省或 'all' 表示全部项目")
    ap.add_argument("--app", default=None)
    ap.add_argument("--recent-n", type=int, default=50)
    ap.add_argument("--out", default=None, help="输出文件（缺省打印到 stdout）")
    ap.add_argument("--base-url", default=None)
    ap.add_argument("--memory-root", default=None, help="记忆根目录（默认 ~/.everos 或 EVEROS_ROOT）")
    args = ap.parse_args()

    client = EverosClient(base_url=args.base_url or os.environ.get("MEMORYHUB_BASE_URL", "http://127.0.0.1:8000"))
    user = args.user  # None → build_graph 自动检测记忆库用户
    project = args.project or "all"
    graph = build_graph(client, user, app_id=args.app or "memoryhub", project_id=project,
                        recent_n=args.recent_n, memory_root=args.memory_root)

    text = json.dumps(graph, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"[ok] 图谱数据已写入 {args.out}（{len(graph['nodes'])} 节点 / {len(graph['edges'])} 边）")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
