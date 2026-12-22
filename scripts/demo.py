#!/usr/bin/env python3
"""端到端演示：问题页 → 量化 → 报告 → 优化后页 → 交付自检 → 对比。

用法：
    python scripts/demo.py

产物（demo-out/）：
    01-问题页诊断.json / .md
    02-优化后诊断.json / .md
    03-交付自检.json
    04-前后对比.md
    优化后页面.html
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from quantify import audit_html, check_delivery
from report import build_markdown

ROOT = Path(__file__).resolve().parent.parent
EX = ROOT / "examples"
OUT = ROOT / "demo-out"
BEFORE = EX / "before-activity-landing.html"
AFTER = EX / "after-activity-landing.html"


def dump(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    for p in (BEFORE, AFTER):
        if not p.exists():
            print(f"缺少示例：{p}", file=sys.stderr)
            return 2

    OUT.mkdir(exist_ok=True)
    before = audit_html(BEFORE)
    after = audit_html(AFTER)

    dump(OUT / "01-问题页诊断.json", before)
    dump(OUT / "02-优化后诊断.json", after)
    (OUT / "01-问题页诊断报告.md").write_text(build_markdown(before), encoding="utf-8")
    (OUT / "02-优化后诊断报告.md").write_text(build_markdown(after), encoding="utf-8")

    delivery = check_delivery(AFTER, BEFORE)
    dump(OUT / "03-交付自检.json", delivery)
    shutil.copyfile(AFTER, OUT / "优化后页面.html")

    b, a = before["metrics"], after["metrics"]
    lines = [
        "# 前后对比（demo）",
        "",
        f"- 问题页：`{BEFORE.name}` · 总分 {before['scores']['total']}/100 · P0 {before['priority']['P0']}",
        f"- 优化后：`{AFTER.name}` · 总分 {after['scores']['total']}/100 · P0 {after['priority']['P0']}",
        "",
        "## 五域得分",
        "",
        "| 能力域 | 优化前 | 优化后 | 变化 |",
        "|---|---|---|---|",
    ]
    names = {
        "layout": "① 页面布局", "color": "② 配色方案", "typography": "③ 字体字号",
        "modules": "④ 板块模块", "strategy": "⑤ 可维护性",
    }
    for k, name in names.items():
        d = after["scores"][k] - before["scores"][k]
        lines.append(f"| {name} | {before['scores'][k]} | {after['scores'][k]} | {d:+d} |")
    d = after["scores"]["total"] - before["scores"]["total"]
    lines.append(f"| **总分** | **{before['scores']['total']}** | **{after['scores']['total']}** | **{d:+d}** |")
    lines += [
        "",
        "## 关键指标",
        "",
        "| 指标 | 优化前 | 优化后 | 依据 |",
        "|---|---|---|---|",
        f"| 有色色相桶 | {b['hue_count']} | {a['hue_count']} | 60-30-10（经验） |",
        f"| 正文基准字号 | {b['body_font_px']:g}px | {a['body_font_px']:g}px | 本技能工程基线 |",
        f"| 字号档位 | {len(b['distinct_font_sizes'])} | {len(a['distinct_font_sizes'])} | modular scale |",
        f"| 文字对比度不达标 | {b['failing_pairs']}/{b['text_pairs']} | {a['failing_pairs']}/{a['text_pairs']} | WCAG 2.1 1.4.3 |",
        f"| 文本容器 max-width | {b['text_container_px'] or '无'} | {a['text_container_px'] or '无'} | clreq 行长 |",
        f"| 间距 4px 网格占比 | {b['spacing_grid_share']:.0%} | {a['spacing_grid_share']:.0%} | MD3 8dp / 4px |",
        f"| 响应式断点 | {len(b['breakpoints'])} | {len(a['breakpoints'])} | 移动优先 |",
        f"| 颜色 var() 覆盖 | {b['token_color_ratio']:.0%} | {a['token_color_ratio']:.0%} | 设计 token |",
        f"| a11y 缺陷（alt/label/对比） | {b['images_missing_alt']}/{b['inputs_unlabeled']}/{b['failing_pairs']} | {a['images_missing_alt']}/{a['inputs_unlabeled']}/{a['failing_pairs']} | WCAG + GB/T 37668 |",
        "",
        "## R1–R7 交付自检（优化后）",
        "",
        "| 红线 | 结果 | 证据 |",
        "|---|---|---|",
    ]
    for k, v in delivery["checks"].items():
        mark = "✅" if v["pass"] else ("⚠️" if v["pass"] is None else "❌")
        lines.append(f"| {k} {v['name']} | {mark} | {v['detail']} |")
    lines += [
        "",
        f"> 全绿：{'是' if delivery['all_pass'] else '否'}。静态解析限制见 `references/99`。",
    ]
    (OUT / "04-前后对比.md").write_text("\n".join(lines), encoding="utf-8")

    print(f"总分：{before['scores']['total']} -> {after['scores']['total']}")
    print(f"P0：{before['priority']['P0']} -> {after['priority']['P0']}")
    print(f"对比度不达标：{b['failing_pairs']} -> {a['failing_pairs']}")
    print(f"色相桶：{b['hue_count']} -> {a['hue_count']}")
    print("R1–R7：", "全绿" if delivery["all_pass"] else "存在未通过项")
    print(f"产物目录：{OUT}")
    return 0 if delivery["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())