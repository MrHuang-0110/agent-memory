#!/usr/bin/env python
"""MemoryHub — 后台自动采集器：监听笔记/文档目录，把新内容自动写入记忆库。

借鉴 nanxingw/EverMem 的 daemon 架构（增量游标 + 去重 + 调度），
把上传目标换成本地 EverOS /api/v2/memory/add + flush。

用法:
    python scripts/collector.py --watch-dir D:\\notes --project mynotes --once
    python scripts/collector.py --watch-dir D:\\notes --project mynotes     # 持续轮询
    python scripts/collector.py --watch-dir A --project p1 --watch-dir B --project p2
    或重复传 --watch-dir 与 --project（按序配对）

行为:
    - 增量游标：只处理 mtime 变化的文件（state 存 ~/.everos/collector_state.json）
    - 去重：文件内容 sha256 已处理过则跳过
    - 写入：每个文件内容作为一次「user 对话」写入 EverOS（add + flush）
    - --once：扫描一轮退出（配合 Windows 任务计划程序即可常驻采集）
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from memoryhub.everos_client import EverosClient, clean_id, now_ms  # noqa: E402

MEMORY_ROOT = Path(os.environ.get("EVEROS_ROOT") or Path.home() / ".everos")
STATE_PATH = MEMORY_ROOT / "collector_state.json"

TEXT_EXTS = {".md", ".txt", ".markdown", ".rst", ".log", ".json", ".yaml", ".yml", ".toml", ".ini"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vscode", "dist", "build"}
SKIP_NAME_PATTERNS = ("secret", "credential", "password", "api_key", "apikey", "token", ".pem", ".key", ".env")
MAX_FILE_BYTES = 2 * 1024 * 1024  # 跳过超大文件（>2MB）


def load_state() -> dict:
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def file_digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_once(client: EverosClient, watch_dir: Path, project: str, user: str, state: dict, limit: int = 10) -> int:
    """扫描一轮：写入新文件，返回写入数。"""
    if not watch_dir.exists():
        print(f"[!] 目录不存在：{watch_dir}")
        return 0
    written = 0
    key = f"{watch_dir.resolve()}:{project}"
    prev = state.get(key, {})
    for path in sorted(watch_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in TEXT_EXTS:
            continue
        # 排除常见依赖/构建/密钥目录与敏感文件名（M1，子串匹配）
        rel_parts = [str(p).lower() for p in path.relative_to(watch_dir).parts]
        if any(p in SKIP_DIRS for p in rel_parts):
            continue
        if any(s in p for p in rel_parts for s in SKIP_NAME_PATTERNS):
            continue
        try:
            mtime = int(path.stat().st_mtime)
            size = path.stat().st_size
            rel = str(path.relative_to(watch_dir))
        except OSError:
            continue
        if size > MAX_FILE_BYTES:
            continue  # M2：跳过超大文件
        rec = prev.get(rel)
        if rec and rec.get("mtime") == mtime and rec.get("size") == size:
            continue  # 未变化
        digest = file_digest(path)
        if rec and rec.get("sha256") == digest:
            prev[rel] = {"mtime": mtime, "size": size, "sha256": digest}
            continue  # 内容未变
        # 写入记忆库
        try:
            content = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if not content:
            continue
        # M3：session_id 消毒为合法字符（[a-zA-Z0-9_.-]），中文/空格转 _
        session_id = f"collect-{project}-{rel.replace(chr(92), '_').replace('/', '_')[:40]}"
        session_id = clean_id(session_id, f"collect-{project}-file")[:128]
        ts = now_ms()
        items = [{
            "sender_id": user, "sender_name": user, "role": "user",
            "timestamp": ts, "content": f"[笔记采集] {rel}\n{content[:6000]}",
        }]
        try:
            client.add(session_id, items, app_id="memoryhub", project_id=project)
            client.flush(session_id, app_id="memoryhub", project_id=project)
            prev[rel] = {"mtime": mtime, "size": size, "sha256": digest}
            written += 1
            print(f"  [ok] {rel} → {project}（{len(content)} 字符）")
        except Exception as e:
            print(f"  [!] {rel} 写入失败：{e}")
        if limit and written >= limit:
            break
    state[key] = prev
    return written


def main() -> int:
    ap = argparse.ArgumentParser(description="MemoryHub 后台自动采集器")
    ap.add_argument("--watch-dir", action="append", required=True, help="监听目录（可重复）")
    ap.add_argument("--project", action="append", required=True, help="对应 project_id（与 --watch-dir 按序配对，可重复）")
    ap.add_argument("--user", default=None, help="user_id（默认取 git user.name）")
    ap.add_argument("--once", action="store_true", help="扫描一轮即退出（配合任务计划程序常驻）")
    ap.add_argument("--interval", type=float, default=60.0, help="轮询间隔秒（持续模式，默认 60）")
    ap.add_argument("--limit", type=int, default=10, help="每轮最多写入文件数（0=不限）")
    ap.add_argument("--base-url", default=None)
    args = ap.parse_args()

    import subprocess

    try:
        user = clean_id(args.user or subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, timeout=5).stdout.strip(), "default")
    except Exception:
        user = clean_id(os.environ.get("USERNAME") or "", "default")
    if not user:
        user = "default"

    client = EverosClient(base_url=args.base_url or os.environ.get("MEMORYHUB_BASE_URL", "http://127.0.0.1:8000"))
    if len(args.watch_dir) != len(args.project):
        sys.exit(f"--watch-dir（{len(args.watch_dir)}）与 --project（{len(args.project)}）数量不匹配")
    pairs = list(zip(args.watch_dir, args.project))

    state = load_state()
    print(f"[i] 采集器启动（user={user}，目录={len(pairs)} 个）")
    while True:
        total = 0
        for wd, proj in pairs:
            total += collect_once(client, Path(wd), clean_id(proj, "default"), user, state, args.limit)
        save_state(state)
        print(f"[i] 本轮采集 {total} 个文件")
        if args.once:
            break
        time.sleep(args.interval)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
