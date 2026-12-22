#!/usr/bin/env python3
"""把量化诊断 JSON 渲染为结构化优化报告（Markdown）。

报告结构对齐 references/00 §0.4 与 06 §6.7：
总览 → 五域分项（0/50/100）→ 配色调整（hex + 前后对比度）→ 优先级矩阵 → 前后对比总表 → 待确认。

用法：
    python scripts/quantify.py page.html --json audit.json
    python scripts/report.py audit.json --out report.md
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from colors import contrast_hex, ensure_contrast, from_hsl, is_neutral, parse_color, palette_from_brand, to_hex, to_hsl, wcag_level

DOMAIN_NAMES = {
    "layout": "① 页面布局",
    "color": "② 配色方案",
    "typography": "③ 字体字号",
    "modules": "④ 板块模块",
    "strategy": "⑤ 美化策略与可维护性",
}
DOMAIN_REF = {
    "layout": "01 · L1–L6",
    "color": "02 · C1–C6",
    "typography": "03 · F1–F6",
    "modules": "04 · M1–M6",
    "strategy": "05 · S1–S3",
}


def grade(score: int) -> str:
    if score >= 80:
        return "🟢 优"
    if score >= 40:
        return "🟡 中"
    return "🔴 差"


def fmt(n: float | None, unit: str = "") -> str:
    if n is None:
        return "—"
    if isinstance(n, float) and n.is_integer():
        n = int(n)
    return f"{n}{unit}"


def dominant_chromatic(a: dict) -> str:
    """品牌主色：优先「用作大面积背景 / 按钮底」的有彩色，而不是链接文字色。"""
    usage = {i["hex"]: i["count"] for i in a["colors"]["usage"]}
    bg = {i["hex"]: i["count"] for i in a["colors"].get("background_usage", [])}
    scored = []
    for hexv, count in usage.items():
        rgb = parse_color(hexv)
        if not rgb or is_neutral(rgb):
            continue
        h, s, l = to_hsl(rgb)
        if s < 35 or not (15 <= l <= 90):
            continue
        score = bg.get(hexv, 0) * 3 + (count - bg.get(hexv, 0))
        scored.append((score, s, count, hexv))
    if not scored:
        return "#1a56db"
    scored.sort(reverse=True)
    return scored[0][3]


def find_role_before(a: dict) -> dict[str, str]:
    m = a["metrics"]
    before = {"bg": m["body_bg"], "text": "#999999", "muted": "#999999", "surface": "#f5f6f8",
              "border": "#dddfe3", "border_strong": "#9aa3af"}
    for p in a["colors"]["text_pairs"]:
        if any("body" in s for s in p["selectors"]) and not p["large"]:
            before["text"] = p["fg"]
            break
    # 弱化文字：与正文不同的中性灰，且与底色至少 3.5:1
    muted_cands = []
    for item in a["colors"]["usage"]:
        rgb = parse_color(item["hex"])
        if not rgb:
            continue
        h, sat, light = to_hsl(rgb)
        ratio = contrast_hex(item["hex"], before["bg"]) or 0
        if sat <= 25 and 30 <= light <= 70 and item["hex"] != before["text"] and ratio >= 3.5:
            muted_cands.append((item["count"], abs(light - 45), item["hex"]))
    if muted_cands:
        muted_cands.sort(key=lambda x: (-x[0], x[1]))
        before["muted"] = muted_cands[0][2]
    else:
        before["muted"] = before["text"]
    surface_cands = []
    for item in a["colors"]["usage"]:
        rgb = parse_color(item["hex"])
        if not rgb:
            continue
        h, s, l = to_hsl(rgb)
        if l >= 88 and 4 <= s < 100:
            surface_cands.append((item["count"], item["hex"]))
    if surface_cands:
        surface_cands.sort(key=lambda x: -x[0])
        before["surface"] = surface_cands[0][1]
    before["primary"] = dominant_chromatic(a)
    border_all = a["colors"].get("border_usage", [])
    light_borders = []
    mid_borders = []
    for item in border_all:
        rgb = parse_color(item["hex"])
        if not rgb:
            continue
        h, sat, light = to_hsl(rgb)
        if sat <= 25 and light >= 70:
            light_borders.append((item["count"], item["hex"]))
        if sat <= 25 and 30 <= light <= 65:
            mid_borders.append((item["count"], item["hex"]))
    if light_borders:
        light_borders.sort(key=lambda x: -x[0])
        before["border"] = light_borders[0][1]
    elif border_all:
        before["border"] = border_all[0]["hex"]
    if mid_borders:
        mid_borders.sort(key=lambda x: -x[0])
        before["border_strong"] = mid_borders[0][1]
    elif border_all:
        before["border_strong"] = border_all[0]["hex"]
    return before


def color_section(a: dict) -> tuple[list[str], dict]:
    m = a["metrics"]
    before = find_role_before(a)
    pal = palette_from_brand(before["primary"], "#ffffff")
    bg_new = pal["color-bg"]

    rows = [
        {"role": "背景 --color-bg", "old": before["bg"], "new": pal["color-bg"],
         "use": "60% 页面底色", "target": "body / 页面背景", "check": False},
        {"role": "区块 --color-surface", "old": before["surface"], "new": pal["color-surface"],
         "use": "30% 卡片与分区", "target": "卡片、统计条、故事区底色", "check": False},
        {"role": "主色 --color-primary", "old": before["primary"], "new": pal["color-primary"],
         "use": "10% CTA / 强调", "target": "主按钮、链接、强调文字", "check": True, "against": "bg"},
        {"role": "正文 --color-text", "old": before["text"], "new": pal["color-text"],
         "use": "正文主色", "target": "段落、列表、说明", "check": True, "against": "bg"},
        {"role": "弱化 --color-text-muted", "old": before["muted"], "new": pal["color-text-muted"],
         "use": "辅助信息", "target": "时间、来源、表单提示", "check": True, "against": "bg"},
        {"role": "描边 --color-border", "old": before["border"], "new": pal["color-border"],
         "use": "装饰性分割线", "target": "卡片描边、分隔线", "check": False},
        {"role": "输入边框 --color-border-strong", "old": before["border_strong"], "new": pal["color-border-strong"],
         "use": "控件边界（需 3:1）", "target": "输入框、选择器、可点区域边界", "check": True,
         "against": "bg", "nontext": True},
        {"role": "反白 --color-on-primary", "old": "#ffffff", "new": pal["color-on-primary"],
         "use": "主按钮文字", "target": "主色按钮", "check": True, "against": "primary"},
    ]

    lines = ["### 2.1 现状", ""]
    lines.append(
        f"实测 {m['color_count']} 个颜色、{m['hue_count']} 个有色色相桶，中性色占 {m['neutral_share']:.0%}；"
        f"文字对比度不达标 {m['failing_pairs']}/{m['text_pairs']} 组。"
    )
    lines.append("")
    lines.append("| 角色 | 现状 | 建议 hex（可直接复制） | 用量 | 替换对象 | 调整前对比度 | 调整后对比度 | 置信度 |")
    lines.append("|---|---|---|---|---|---|---|---|")

    def ratio_of(fg: str, against: str, old: bool) -> float:
        base = before["bg"] if against == "bg" else before["primary"]
        if not old:
            base = bg_new if against == "bg" else pal["color-primary"]
        return contrast_hex(fg, base) or 0.0

    for r in rows:
        if not r["check"]:
            lines.append(
                f"| {r['role']} | `{r['old']}` | **`{r['new']}`** | {r['use']} | {r['target']} | — | — | 🟡 |"
            )
            continue
        old_ratio = ratio_of(r["old"], r["against"], True)
        new_ratio = ratio_of(r["new"], r["against"], False)
        if r.get("nontext"):
            level = "AA 非文本" if new_ratio >= 3 else "FAIL"
            conf = "🟢" if new_ratio >= 3 else "🟡"
        else:
            level = wcag_level(new_ratio)
            conf = "🟢" if new_ratio >= 4.5 else "🟡"
        lines.append(
            f"| {r['role']} | `{r['old']}` | **`{r['new']}`** | {r['use']} | {r['target']} | "
            f"{old_ratio:.2f}:1 | {new_ratio:.2f}:1 {level} | {conf} |"
        )

    lines.append("")
    lines.append(
        "> 说明：背景/区块/装饰描边不参与文字对比度判定（WCAG 1.4.3 只约束文字与文字图像）；"
        "但**输入框边界**若为其唯一视觉边界，需 ≥3:1（WCAG 1.4.11）。新描边 `--color-border` 只做装饰，"
        "控件边界请用 `--color-border-strong`。"
    )
    lines.append("")
    lines.append("### 2.2 可直接粘贴的 token")
    lines.append("")
    lines.append("```css")
    lines.append(":root {")
    for k in ("color-bg", "color-surface", "color-border", "color-border-strong", "color-text",
              "color-text-muted", "color-primary", "color-primary-hover", "color-on-primary", "color-accent"):
        lines.append(f"  --{k}: {pal[k]};")
    lines.append("}")
    lines.append("```")
    lines.append("")
    lines.append("### 2.3 60-30-10 落点")
    lines.append("")
    lines.append(
        f"- **60%** `{pal['color-bg']}` 页面底色；**30%** `{pal['color-surface']}` 卡片/分区；"
        f"**10%** `{pal['color-primary']}` 仅 CTA、链接与关键数字。"
    )
    lines.append(
        f"- 强调色 `{pal['color-accent']}` 只做 ≤10% 的高亮点缀，不承担正文与状态含义"
        "（避免只靠颜色传达信息，WCAG 1.4.1）。"
    )
    lines.append("- 60-30-10 是经验配比而非感知定律，真正卡的是对比度与层级；不要把它当精确指标（🟡）。")
    lines.append("")
    lines.append("### 2.4 行业心智核对")
    lines.append("")
    page_type = a["page"]["type"]
    if "活动" in page_type or "落地" in page_type:
        lines.append(
            "活动/公益落地页：主色宜稳重可信（蓝/绿），暖色只做行动按钮的点缀；"
            "当前多色并用会稀释「可信」信号。⚠️[建议结合品牌主色复核]（🟡）"
        )
    else:
        lines.append(
            "配色需与行业心智一致：金融偏稳重、医疗偏低饱和蓝绿、电商用暖色促行动。"
            "⚠️[建议结合品牌主色复核；色彩心理学的营销结论证据有限，不作为硬指标]（🟡）"
        )
    return lines, {"palette": pal, "before": before, "rows": rows}


def type_section(a: dict) -> list[str]:
    m = a["metrics"]
    sizes = m["distinct_font_sizes"]
    lines = ["### 3.1 现状", ""]
    lines.append(
        f"正文基准 `{m['body_font_px']:g}px`，共 {len(sizes)} 档字号：{sizes or '未声明'}；"
        f"行高样本见 ③ 表。中文字体栈 {len(m['font_stacks'])} 组。"
    )
    lines.append("")
    lines.append("### 3.2 建议阶梯（基准 16px，比率 1.25，四舍五入到 4px 网格）")
    lines.append("")
    lines.append("| 角色 | 字号 | 行高 | 字重 | 用途 |")
    lines.append("|---|---|---|---|---|")
    ladder = [
        ("H1", "40px / clamp(28px, 5vw, 40px)", "1.2", "700", "首屏主标题，一页一个"),
        ("H2", "32px / clamp(24px, 4vw, 32px)", "1.25", "700", "分区标题"),
        ("H3", "24px", "1.35", "600", "卡片标题"),
        ("Lead", "20px", "1.6", "400", "首屏副标题/导语"),
        ("Body", "16px", "1.7", "400", "正文（中文 1.6–1.8）"),
        ("Caption", "14px", "1.5", "400", "辅助说明、表单提示"),
    ]
    for r in ladder:
        lines.append("| {} | {} | {} | {} | {} |".format(*r))
    lines.append("")
    lines.append(
        "- 中文字体栈：`-apple-system, \"PingFang SC\", \"Microsoft YaHei\", \"Source Han Sans SC\", \"Noto Sans CJK SC\", sans-serif`；"
        "不加载 webfont 也不会掉字。"
    )
    lines.append(
        "- 行长：中文 24–40 字、上限 48 字（W3C clreq）；西文 45–75 字符（Bringhurst）。正文容器 `max-width: 40em`。"
    )
    return lines


def layout_section(a: dict) -> list[str]:
    m = a["metrics"]
    lines = ["### 1.1 实测", ""]
    lines.append("| 指标 | 实测 | 判读 |")
    lines.append("|---|---|---|")
    lines.append(f"| 文本容器 | {fmt(m['text_container_px'], 'px')} | {'有 max-width' if m['text_container_px'] else '未设 max-width，宽屏行长失控'} |")
    lines.append(f"| 间距值 | {len(m['distinct_spacing'])} 种 | 4px 网格占比 {m['spacing_grid_share']:.0%} |")
    lines.append(f"| 断点 | {m['breakpoints'] or '无'} | {'响应式可用' if len(m['breakpoints']) >= 2 else '断档风险'} |")
    lines.append(f"| 固定宽规则 | {len(m['fixed_wide_rules'])} 处 | {'需改 max-width' if m['fixed_wide_rules'] else '无'} |")
    lines.append(f"| overflow-x:hidden | {'有' if m['overflow_x_hidden'] else '无'} | {'可能掩盖塌方' if m['overflow_x_hidden'] else '正常'} |")
    lines.append(f"| 标题层级 | {len(m['headings'])} 个，跳级 {m['heading_skips']} 处 | {'需修层级' if m['heading_skips'] else '顺序正常'} |")
    lines.append("")
    lines.append("### 1.2 建议")
    lines.append("")
    lines.append("- 版心：`max-width: 1160px`（或 1200px），左右 padding 24/32；正文单独 `max-width: 40em`。")
    lines.append("- 12 栅格：桌面 12 列、平板 8 列、手机 4 列；间距用 `--space-*` token。")
    lines.append("- 断点：`640 / 768 / 1024 / 1280`，移动优先写 `min-width`；在内容开始难看的地方加断点，而不是按机型。")
    lines.append("- 间距：4/8/12/16/24/32/48/64/96，全站只保留 8–10 个值。")
    return lines


def module_section(a: dict) -> list[str]:
    m = a["metrics"]
    lines = ["### 4.1 实测", ""]
    lines.append("| 指标 | 实测 | 判读 |")
    lines.append("|---|---|---|")
    lines.append(f"| 圆角种类 | {len(m['distinct_radii'])} 种 | {m['distinct_radii'][:8]} |")
    lines.append(f"| 阴影种类 | {m['distinct_shadows']} 种 | {'≤2 档为宜' if m['distinct_shadows'] <= 2 else '过多'} |")
    lines.append(f"| 按钮底色 | {m['button_bg_count']} 种 | {'主 CTA 唯一' if m['button_bg_count'] <= 1 else '需收敛'} |")
    lines.append(f"| BEM 类名 | {m['bem_ratio']:.0%} | {'可复用' if m['bem_ratio'] >= 0.4 else '语义弱'} |")
    lines.append(f"| 语义标签 | {m['semantic_tags']} 个 | {'有 main' if m['has_main'] else '缺 main/landmark'} |")
    lines.append("")
    lines.append("### 4.2 建议")
    lines.append("")
    lines.append("- 按原子/分子/组织拆分：按钮、输入框 → 卡片、表单行 → 区块；组件只读 token，不写死 hex。")
    lines.append("- 圆角 3 档（4/8/16），阴影 1–2 档；同一页面只保留 1 个实心主 CTA，其余描边或文字按钮。")
    lines.append("- 每个 section 的上下留白 48/64/96，卡片内 16/24；标题与正文间距 16。")
    return lines


def strategy_section(a: dict) -> list[str]:
    issues = a["issues"]
    order = {"P0": 0, "P1": 1, "P2": 2}
    issues = sorted(issues, key=lambda x: (order.get(x["priority"], 9), x["code"]))
    lines = ["### 5.1 优先级矩阵（影响 × 成本）", ""]
    lines.append("| 优先级 | 含义 | 本页事项 |")
    lines.append("|---|---|---|")
    for p, label in (
        ("P0", "高影响 / 低成本，先做；红线必须清零"),
        ("P1", "中影响 / 中成本，第二梯队"),
        ("P2", "体验增强，红线过后再做"),
    ):
        items = [f"{i['code']} {i['title']}" for i in issues if i["priority"] == p]
        lines.append(f"| **{p}** | {label} | {('、'.join(items) if items else '无')} |")
    lines.append("")
    lines.append("### 5.2 逐项清单")
    lines.append("")
    lines.append("| # | 优先级 | 问题 | 实测证据 | 处理 |")
    lines.append("|---|---|---|---|---|")
    for idx, i in enumerate(issues, 1):
        lines.append(f"| {idx} | {i['priority']} | {i['title']} | {i['detail']} | {i['fix']} |")
    if not issues:
        lines.append("| — | — | 未发现红线问题 | — | 可直接进入 P2 体验增强 |")
    lines.append("")
    lines.append(
        "> 禁止跳过红线（🔴）与 P0 直接做 P2。P0 未清零时，动效与主题化会放大问题而不是掩盖问题。"
    )
    return lines


def comparison_section(a: dict, pal: dict) -> list[str]:
    m = a["metrics"]
    before_text = None
    for p in a["colors"]["text_pairs"]:
        if any("body" in s for s in p["selectors"]) and not p["large"]:
            before_text = p
            break
    if before_text is None and a["colors"]["text_pairs"]:
        before_text = a["colors"]["text_pairs"][0]
    body_ratio = before_text["ratio"] if before_text else None
    new_ratio = contrast_hex(pal["color-text"], pal["color-bg"]) or 0
    chars = None
    if m["text_container_px"] and m["body_font_px"]:
        chars = m["text_container_px"] / m["body_font_px"]

    rows = [
        ("正文对比度", f"{body_ratio:.2f}:1 🔴" if body_ratio and body_ratio < 4.5 else f"{body_ratio:.2f}:1" if body_ratio else "未解析",
         f"≥4.5:1（目标 {new_ratio:.2f}:1）", "WCAG 2.1 SC 1.4.3", "🟢"),
        ("色相数", f"{m['hue_count']}", "≤3 有色家族 + 中性骨架", "60-30-10 经验配比", "🟡"),
        ("字号档位", f"{len(m['distinct_font_sizes'])} 档", "5–6 档（16/20/24/32/40）", "modular scale 1.25", "🟡"),
        ("最小正文", f"{m['body_font_px']:g}px", "≥16px", "本技能工程基线（WCAG 不设最小字号）", "🟡"),
        ("间距档位", f"{len(m['distinct_spacing'])} 种", "≤8 种，4/8 倍数占比 ≥80%", "MD3 8dp / 4px 网格", "🟡"),
        ("行长", f"约 {chars:.0f} 字" if chars else "不可控", "24–40 字（上限 48）", "W3C clreq §7.1", "🟢"),
        ("响应式断点", f"{len(m['breakpoints'])} 个", "≥3 个：640/768/1024", "移动优先实践", "🟡"),
        ("颜色变量覆盖", f"{m['token_color_ratio']:.0%}", "≥80%", "设计 token / CSS 变量", "🟢"),
        ("a11y 缺陷", f"alt {m['images_missing_alt']} / label {m['inputs_unlabeled']} / 对比 {m['failing_pairs']}",
         "全部为 0", "WCAG 2.1 + GB/T 37668-2019", "🟢"),
    ]
    lines = ["| 指标 | 优化前（实测） | 目标值 | 依据 | 置信度 |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append("| {} | {} | {} | {} | {} |".format(*r))
    lines.append("")
    lines.append(
        "> 「优化前」为脚本静态解析值；外链 CSS、伪元素、运行时注入样式未计入，相关项标 ⚠️。"
        "置信度：🟢 可复算/标准明文；🟡 经验阈值；🔴 高风险个案需人工复核。"
    )
    return lines


def build_markdown(a: dict) -> str:
    page, m, s = a["page"], a["metrics"], a["scores"]
    color_lines, color_ctx = color_section(a)
    pal = color_ctx["palette"]

    lines = []
    lines.append(f"# {page['title'] or Path(a['file']).stem} · 单网页五域诊断优化报告（v1.0）")
    lines.append("")
    lines.append("## 0. 诊断总览")
    lines.append("")
    lines.append(f"- 文件：`{Path(a['file']).name}`（sha256: `{a['sha256_12']}`，{page['bytes'] / 1024:.1f} KB）")
    lines.append(f"- 页面类型：{page['type']}；技术栈：{page['stack']}；语言：{'中文' if m['language_mix'] == 'zh' else '英文'}")
    lines.append(f"- **总评分 {s['total']}/100（{grade(s['total'])}）**；红线 {a['priority']['P0']} 项；"
                 f"P0 {a['priority']['P0']} / P1 {a['priority']['P1']} / P2 {a['priority']['P2']}")
    lines.append("")
    lines.append("| 能力域 | 得分 | 档位 | 一句话结论 |")
    lines.append("|---|---|---|---|")
    conclusions = {
        "layout": "版心与断点" + ("可用" if s["layout"] >= 60 else "需重建"),
        "color": "色相与对比度" + ("基本达标" if s["color"] >= 60 else "是主要短板"),
        "typography": "字号与行长" + ("有层次" if s["typography"] >= 60 else "需重排"),
        "modules": "组件一致性" + ("较好" if s["modules"] >= 60 else "需收敛"),
        "strategy": "可维护性" + ("较好" if s["strategy"] >= 60 else "需治理"),
    }
    for dom in ("layout", "color", "typography", "modules", "strategy"):
        lines.append(f"| {DOMAIN_NAMES[dom]}（{DOMAIN_REF[dom]}） | {s[dom]}/100 | {grade(s[dom])} | {conclusions[dom]} |")
    lines.append("")
    lines.append("评分口径：每项 0/50/100 三档，域得分加权平均；总分为 布局 20% + 配色 30% + 字号 25% + 模块 15% + 策略 10%。")
    lines.append("")

    # 五域
    for dom in ("layout", "color", "typography", "modules", "strategy"):
        lines.append(f"## {DOMAIN_NAMES[dom]}")
        lines.append("")
        lines.append(f"**得分 {s[dom]}/100（{grade(s[dom])}）**")
        lines.append("")
        lines.append("| 检查项 | 分数 | 实测证据 | 建议 |")
        lines.append("|---|---|---|---|")
        for c in a["checks"][dom]:
            mark = " ⚠️" if c.get("inferred") else ""
            lines.append(f"| {c['id']} {c['name']}{mark} | {c['score']} | {c['evidence']} | {c['advice']} |")
        lines.append("")
        if dom == "layout":
            lines += layout_section(a)
        elif dom == "color":
            lines += color_lines
        elif dom == "typography":
            lines += type_section(a)
        elif dom == "modules":
            lines += module_section(a)
        else:
            lines += strategy_section(a)
        lines.append("")

    lines.append("## 6. 前后量化对比总表")
    lines.append("")
    lines += comparison_section(a, pal)
    lines.append("")

    lines.append("## 7. 待确认（改码前）")
    lines.append("")
    lines.append(f"- **配色方案**：主色建议 `{pal['color-primary']}`、正文 `{pal['color-text']}`、区块 `{pal['color-surface']}`；"
                 "行业心智与品牌色请复核（🟡 ⚠️[建议结合品牌复核]）。")
    lines.append("- **断点**：640/768/1024/1280 是否覆盖你的真实流量机型；若主流量是平板，优先补 768。")
    lines.append("- **功能边界**：表单 action、字段 name、埋点、外链保持原样（R1/R2），只改表现层。")
    lines.append("- **字体**：若品牌已指定 web 字体，保留字体名但补系统回退栈与 `font-display: swap`。")
    lines.append("")
    lines.append("→ 确认配色与 P0 清单后，按 `references/06 §6.7` 输出可直接替换的完整代码与 R1–R7 自检。")
    lines.append("")
    lines.append("## 8. 复现与口径")
    lines.append("")
    lines.append("```bash")
    lines.append(f"python scripts/quantify.py {Path(a['file']).name} --json audit.json")
    lines.append("python scripts/report.py audit.json --out report.md")
    lines.append("```")
    lines.append("")
    lines.append("- 对比度按 WCAG 2.1 相对亮度公式计算，不四舍五入（4.499:1 不达标）。")
    lines.append("- 大字定义：≥24px，或 ≥18.66px 且字重 ≥600（对应 18pt / 14pt bold）。")
    lines.append("- 静态解析不到的值标 ⚠️；伪元素、外链 CSS、JS 注入样式需人工复核。")
    lines.append("- 本报告是方法与度量，不承诺「一定更美观/提升转化」；视觉与转化受内容、流量、业务多因素影响。")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="生成结构化优化报告")
    ap.add_argument("json", help="quantify.py 输出的 JSON")
    ap.add_argument("--out", help="输出 Markdown 路径，默认同目录 -report.md")
    args = ap.parse_args()
    data = json.loads(Path(args.json).read_text(encoding="utf-8"))
    md = build_markdown(data)
    out = Path(args.out) if args.out else Path(args.json).with_name(Path(args.json).stem + "-report.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(f"报告已生成：{out}（{len(md)} 字符）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())