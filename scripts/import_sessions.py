#!/usr/bin/env python
"""MemoryHub — 历史会话导入器：把本机已有 AI 会话批量导入记忆库。

支持数据源：
  1. Reasonix（主）：%APPDATA%\\reasonix\\projects\\<编码项目>\\sessions\\*.jsonl
  2. DSH：~/.dsh/sessions/<项目>/<uuid>/session.jsonl.zstd（zstd 压缩）
  3. Codex：~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl（信封式）

设计借鉴：
  - mem0ai/openmemory：容错 JSONL 解析 + ledger 幂等去重
  - nanxingw/EverMem：多 harness 日志路径发现 + 过滤规则（只留 user/assistant）

用法:
    python scripts/import_sessions.py --dry-run             # 预览
    python scripts/import_sessions.py --source reasonix     # 仅 Reasonix
    python scripts/import_sessions.py --user 用户名         # 指定 user_id
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from memoryhub.everos_client import EverosClient, clean_id, now_ms  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
MEMORY_ROOT = Path(os.environ.get("EVEROS_ROOT") or Path.home() / ".everos")
LEDGER_PATH = MEMORY_ROOT / "import_ledger.json"

# 会话消息里需要剥离的注入块（<reasoning-language> 等）
_INJECT_TAG = re.compile(r"<[a-zA-Z_-]+>[\s\S]*?</[a-zA-Z_-]+>|<[a-zA-Z_-]+/>", re.S)


def _clean_user_content(text: str) -> str:
    return _INJECT_TAG.sub("", text or "").strip()


def _filter_messages(rows: list[dict]) -> list[dict]:
    """只保留 user/assistant 的实质内容（借鉴 EverMem 过滤规则）。"""
    out = []
    for r in rows:
        role = str(r.get("role") or "")
        content = str(r.get("content") or "").strip()
        if role == "system":
            continue
        if role == "tool":
            continue
        if role == "user":
            content = _clean_user_content(content)
        if not content or content.startswith("<interrupted-turn-recovery>"):
            continue
        out.append({"role": role, "content": content})
    return out


# ---------- Reasonix ----------
def reasonix_sessions() -> list[Path]:
    root = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "reasonix" / "projects"
    files = []
    if root.exists():
        for f in sorted(root.rglob("*.jsonl")):
            if ".events.jsonl" in f.name or ".trash" in str(f):
                continue
            files.append(f)
    return files


def parse_reasonix(path: Path) -> tuple[str, list[dict]]:
    m = re.search(r"projects[/\\]([^/\\]+)[/\\]sessions", str(path))
    project = m.group(1) if m else "default"
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return project, _filter_messages(rows)


# ---------- DSH ----------
def dsh_sessions() -> list[Path]:
    root = Path.home() / ".dsh" / "sessions"
    return sorted(root.rglob("session.jsonl.zstd")) if root.exists() else []


def parse_dsh(path: Path) -> tuple[str, list[dict]]:
    """DSH session.jsonl.zstd：实测仅含 1 行 session 元数据（cwd 等），
    无对话消息可导入；保留结构以待 DSH 格式扩展。"""
    import zstandard  # type: ignore

    project = path.parent.parent.name  # <proj>/<uuid>/session.jsonl.zstd
    try:
        dctx = zstandard.ZstdDecompressor()
        with path.open("rb") as fh:
            raw = dctx.decompressobj().decompress(fh.read())
    except Exception:
        return project, []
    rows = []
    for line in raw.decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict) and "role" in obj:
                rows.append(obj)
        except json.JSONDecodeError:
            continue
    return project, _filter_messages(rows)


# ---------- Codex ----------
def codex_sessions() -> list[Path]:
    root = Path.home() / ".codex" / "sessions"
    return sorted(root.rglob("rollout-*.jsonl")) if root.exists() else []


def parse_codex(path: Path) -> tuple[str, list[dict]]:
    project = "codex"

    def _text(content):
        if isinstance(content, str):
            return content
        if isinstance(content, list):  # OpenAI 内容块 [{type:input_text|output_text, text}]
            return "\n".join(str(c.get("text") or "") for c in content if isinstance(c, dict) and c.get("text"))
        return ""

    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            env = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(env, dict):
            continue
        if env.get("type") == "session_meta":
            cwd = ((env.get("payload") or {}).get("cwd") or "").replace("\\", "/")
            name = cwd.rstrip("/").split("/")[-1]
            project = clean_id(name, "codex")
        if env.get("type") == "response_item":
            pl = env.get("payload") or {}
            if pl.get("type") == "message":
                role = pl.get("role")
                content = _text(pl.get("content"))
                if role in ("user", "assistant") and content.strip():
                    rows.append({"role": role, "content": content})
    return project, _filter_messages(rows)


# ---------- ledger（幂等去重，借鉴 openmemory） ----------
def load_ledger() -> dict:
    if LEDGER_PATH.exists():
        try:
            return json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def save_ledger(ledger: dict) -> None:
    LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    LEDGER_PATH.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


SOURCES = {"reasonix": (reasonix_sessions, parse_reasonix), "dsh": (dsh_sessions, parse_dsh), "codex": (codex_sessions, parse_codex)}


def main() -> int:
    ap = argparse.ArgumentParser(description="导入历史会话到记忆库")
    ap.add_argument("--source", choices=sorted(SOURCES), default=None, help="数据源（缺省全部）")
    ap.add_argument("--dry-run", action="store_true", help="只预览不写入")
    ap.add_argument("--yes", action="store_true",
                    help="确认导入（内容将经 LLM 提取并长期留存，默认仅 dry-run 预览）")
    ap.add_argument("--user", default=None, help="user_id（默认取 git user.name）")
    ap.add_argument("--limit", type=int, default=0, help="最多导入的会话数（0=不限）")
    ap.add_argument("--base-url", default=None)
    args = ap.parse_args()

    user = clean_id(args.user or "", "") or clean_id(subprocess_user(), "default")
    # 批量导入的 LLM 提取可能超过默认 60s，用更长超时
    client = EverosClient(base_url=args.base_url or os.environ.get("MEMORYHUB_BASE_URL", "http://127.0.0.1:8000"), timeout=300)
    ledger = load_ledger()

    sources = [args.source] if args.source else list(SOURCES)
    total_found = total_new = total_imported = total_skipped = 0
    imported = []

    # 安全默认：不加 --yes 时仅预览，防止历史会话（可能含密钥）未经确认直接入库（M4）
    if not args.dry_run and not args.yes:
        print("[i] 未指定 --yes，进入 dry-run 预览（确认导入请加 --yes）")
        args.dry_run = True

    for src in sources:
        discover, parse = SOURCES[src]
        files = discover()
        print(f"[i] {src}: 发现 {len(files)} 个会话文件")
        for path in files:
            total_found += 1
            digest = file_sha256(path)
            if digest in ledger:
                total_skipped += 1
                continue
            project, messages = parse(path)
            if not messages:
                total_skipped += 1
                continue
            total_new += 1
            if args.limit and total_imported >= args.limit:
                break
            if args.dry_run:
                print(f"  [dry] {src} {path.name} → project={project} 消息={len(messages)}")
                total_imported += 1
                continue
            # 写入记忆库：add（缓冲）→ flush（提取）
            session_id = f"import-{src}-{path.stem[:40]}"
            try:
                ts = now_ms()
                items = [
                    {"sender_id": user, "sender_name": user, "role": m["role"], "timestamp": ts + i, "content": m["content"][:6000]}
                    for i, m in enumerate(messages[:200])
                ]
                client.add(session_id, items, app_id="memoryhub", project_id=clean_id(project, "default"))
                client.flush(session_id, app_id="memoryhub", project_id=clean_id(project, "default"))
                ledger[digest] = {"source": src, "session": session_id, "project": project, "messages": len(items)}
                total_imported += 1
                imported.append((src, path.name, project, len(items)))
            except Exception as e:
                print(f"  [!] {src} {path.name} 写入失败：{e}")

    if not args.dry_run and imported:
        save_ledger(ledger)

    print(f"\n== 结果：发现 {total_found}，新 {total_new}，导入/预览 {total_imported}，跳过(重复/空) {total_skipped} ==")
    if imported and not args.dry_run:
        for src, name, proj, n in imported[:20]:
            print(f"  ✓ {src} {name} → {proj}（{n} 条）")
    return 0


def subprocess_user() -> str:
    import subprocess

    try:
        name = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, timeout=5).stdout.strip()
        if name:
            return name
    except Exception:
        pass
    return os.environ.get("USERNAME") or "default"


if __name__ == "__main__":
    raise SystemExit(main())
