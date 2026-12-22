#!/usr/bin/env python3
"""知识库检索：索引 references/*.md，支持 query / list / add / validate。

不依赖第三方库。索引是「按标题切块」的轻量全文检索，适合单技能知识库；
中文查询按空格切词 + 2–4 字 n-gram 兜底，避免「对比度 正文」这类短语漏检。

用法：
    python scripts/knowledge.py index
    python scripts/knowledge.py query "正文 对比度"
    python scripts/knowledge.py list
    python scripts/knowledge.py add --note "新增某条阈值" --source "标准号"
    python scripts/knowledge.py validate
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "references"
INDEX = REF / "knowledge.json"
REQUIRED = [
    "00-总纲与诊断框架.md",
    "01-页面布局.md",
    "02-配色方案.md",
    "03-字体与字号规范.md",
    "04-板块与模块设计原则.md",
    "05-常见美化优化策略.md",
    "06-代码输出规范与红线.md",
    "INDEX.md",
    "99-知识更新日志.md",
]


def slug(text: str) -> str:
    s = re.sub(r"[^\w\u4e00-\u9fff]+", "-", text.lower()).strip("-")
    return s[:60] or "section"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def split_sections(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    entries: list[dict] = []
    cur: dict | None = None
    buf: list[str] = []
    for line in lines:
        m = re.match(r"^(#{1,3})\s+(.+?)\s*$", line)
        if m:
            if cur:
                cur["text"] = "\n".join(buf).strip()
                cur["chars"] = len(cur["text"])
                entries.append(cur)
            cur = {
                "id": f"{path.stem}#{slug(m.group(2))}",
                "file": path.name,
                "level": len(m.group(1)),
                "title": m.group(2),
                "text": "",
                "chars": 0,
            }
            buf = []
        else:
            buf.append(line)
    if cur:
        cur["text"] = "\n".join(buf).strip()
        cur["chars"] = len(cur["text"])
        entries.append(cur)
    return entries


def build_index() -> dict:
    files = sorted(REF.glob("*.md"))
    entries: list[dict] = []
    meta: dict[str, dict] = {}
    for f in files:
        secs = split_sections(f)
        entries.extend(secs)
        meta[f.name] = {
            "sections": len(secs),
            "chars": sum(s["chars"] for s in secs),
            "sha256_12": sha(f.read_text(encoding="utf-8")),
        }
    return {
        "schema": 1,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "root": "references",
        "files": meta,
        "entries": entries,
    }


def load_index(auto: bool = True) -> dict:
    if not INDEX.exists():
        if not auto:
            raise FileNotFoundError("knowledge.json 不存在，请先运行 index")
        data = build_index()
        INDEX.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return data
    return json.loads(INDEX.read_text(encoding="utf-8"))


def terms(query: str) -> list[str]:
    raw = [t for t in re.split(r"\s+", query.strip()) if t]
    out: set[str] = set(raw)
    for t in raw:
        if re.search(r"[\u4e00-\u9fff]", t) and len(t) >= 3:
            for n in (2, 3):
                for i in range(len(t) - n + 1):
                    out.add(t[i : i + n])
    return [t.lower() for t in out if t]


def snippet(text: str, hits: list[str], width: int = 120) -> str:
    low = text.lower()
    pos = -1
    for h in hits:
        p = low.find(h)
        if p >= 0 and (pos < 0 or p < pos):
            pos = p
    if pos < 0:
        return " ".join(text.split())[:width]
    start = max(0, pos - width // 3)
    s = " ".join(text[start : start + width].split())
    return ("…" if start else "") + s + ("…" if start + width < len(text) else "")


def cmd_index(_: argparse.Namespace) -> int:
    data = build_index()
    INDEX.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"已索引 {len(data['files'])} 个文件、{len(data['entries'])} 个章节 -> {INDEX}")
    return 0


def cmd_query(args: argparse.Namespace) -> int:
    data = load_index()
    ts = terms(args.query)
    scored = []
    for e in data["entries"]:
        hay = (e["title"] + "\n" + e["text"]).lower()
        score = 0
        for t in ts:
            score += hay.count(t)
        score += 3 * sum(e["title"].lower().count(t) for t in ts)
        if score:
            scored.append((score, e))
    scored.sort(key=lambda x: (-x[0], x[1]["file"], x[1]["id"]))
    if not scored:
        print(f"没有命中：{args.query}")
        return 0
    for score, e in scored[: args.limit]:
        print(f"\n[{score}] {e['file']} · {e['title']}")
        print(f"    {snippet(e['text'], ts)}")
    print(f"\n共 {len(scored)} 个章节命中，显示前 {min(args.limit, len(scored))} 个。")
    return 0


def cmd_list(_: argparse.Namespace) -> int:
    data = load_index()
    print(f"知识库：{len(data['files'])} 个文件，{len(data['entries'])} 个章节\n")
    for name, meta in data["files"].items():
        print(f"- {name:<32} {meta['sections']:>2} 节  {meta['chars']:>6} 字  {meta['sha256_12']}")
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    log = REF / "99-知识更新日志.md"
    if not log.exists():
        print("缺少 99-知识更新日志.md", file=sys.stderr)
        return 2
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    block = (
        f"\n### 追加 · {stamp}\n\n"
        f"- {args.note.strip()}\n"
        + (f"- 来源：{args.source.strip()}\n" if args.source else "")
        + (f"- 置信度：{args.confidence}\n" if args.confidence else "")
    )
    with log.open("a", encoding="utf-8") as f:
        f.write(block)
    cmd_index(argparse.Namespace())
    print(f"已追加到 {log.name} 并重建索引。")
    return 0


def cmd_validate(_: argparse.Namespace) -> int:
    ok = True
    for name in REQUIRED:
        p = REF / name
        if not p.exists():
            print(f"❌ 缺少 {name}")
            ok = False
            continue
        text = p.read_text(encoding="utf-8")
        if not re.search(r"^#\s+", text, re.M):
            print(f"❌ {name} 缺一级标题")
            ok = False
        if len(text) < 400:
            print(f"⚠️  {name} 内容偏少（{len(text)} 字）")
    data = build_index()
    if INDEX.exists():
        old = json.loads(INDEX.read_text(encoding="utf-8"))
        old_map = {n: m["sha256_12"] for n, m in old.get("files", {}).items()}
        new_map = {n: m["sha256_12"] for n, m in data["files"].items()}
        stale = [n for n in new_map if old_map.get(n) != new_map[n]]
        if stale:
            print(f"⚠️  索引已过期：{stale}（运行 index 重建）")
    else:
        print("⚠️  尚未生成 knowledge.json")
    for name in ("00-总纲与诊断框架.md", "01-页面布局.md", "02-配色方案.md",
                 "03-字体与字号规范.md", "04-板块与模块设计原则.md",
                 "05-常见美化优化策略.md", "06-代码输出规范与红线.md"):
        text = (REF / name).read_text(encoding="utf-8")
        pattern = r"R[1-7]" if name.startswith("06") else r"[LCFMS]\d"
        if not re.search(pattern, text):
            print(f"⚠️  {name} 未见速查编号")
    print(f"{'✅ 校验通过' if ok else '❌ 存在缺失'}：{len(data['files'])} 文件 / {len(data['entries'])} 章节")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="references 知识库检索")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("index", help="重建 knowledge.json")
    p.set_defaults(func=cmd_index)

    p = sub.add_parser("query", help="检索")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=5)
    p.set_defaults(func=cmd_query)

    p = sub.add_parser("list", help="列出文件")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("add", help="追加一条维护记录并重建索引")
    p.add_argument("--note", required=True)
    p.add_argument("--source", default="")
    p.add_argument("--confidence", default="🟡", choices=["🟢", "🟡", "🔴"])
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("validate", help="校验完整性")
    p.set_defaults(func=cmd_validate)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())