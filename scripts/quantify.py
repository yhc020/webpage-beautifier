#!/usr/bin/env python3
"""网页量化诊断：从单个 HTML 文件提取可测量指标，按五域打 0/50/100 分。

设计口径（详见 references/00 与 05）：
- 只读单个文件：内联 <style>、<style> 标签、inline style；外链 CSS 只记录不解析。
- 所有「实测值」来自代码静态解析；解析不到的标 inferred=True，报告中标 ⚠️。
- 评分是启发式，不是审美判决；输出的 evidence 必须能被人工复核。

用法：
    python scripts/quantify.py examples/before-activity-landing.html
    python scripts/quantify.py page.html --json out/audit.json --md out/audit.md
    python scripts/quantify.py page.html --delivery          # 额外输出 R1–R7 交付自检
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

from colors import (
    contrast,
    contrast_hex,
    from_hsl,
    is_neutral,
    parse_color,
    to_hex,
    to_hsl,
    wcag_level,
)

# ---------------------------------------------------------------- 常量

SPACING_PROPS = {
    "margin", "margin-top", "margin-right", "margin-bottom", "margin-left",
    "padding", "padding-top", "padding-right", "padding-bottom", "padding-left",
    "gap", "row-gap", "column-gap", "grid-gap",
}
FONT_SIZE_PROPS = {"font-size"}
COLOR_PROPS = {
    "color", "background", "background-color", "border", "border-color",
    "border-top", "border-right", "border-bottom", "border-left",
    "border-top-color", "border-right-color", "border-bottom-color", "border-left-color",
    "outline", "outline-color", "box-shadow", "text-shadow", "fill", "stroke",
    "caret-color", "accent-color",
}
LENGTH_RE = re.compile(r"(-?\d*\.?\d+)\s*(px|rem|em|pt|%|vw|vh|ch)?", re.I)
NUM_RE = re.compile(r"(-?\d*\.?\d+)\s*(px|rem|em|pt|%)?", re.I)
HEX_RE = re.compile(r"#([0-9a-fA-F]{3,8})\b")
RGB_RE = re.compile(r"rgba?\([^)]*\)", re.I)
HSL_RE = re.compile(r"hsla?\([^)]*\)", re.I)
VAR_RE = re.compile(r"var\(\s*--[\w-]+")
GENERIC_FAMILIES = {
    "sans-serif", "serif", "monospace", "cursive", "fantasy", "system-ui",
    "ui-sans-serif", "ui-serif", "ui-monospace", "-apple-system", "blinkmacsystemfont",
    "inherit", "initial", "unset",
}
SEMANTIC_TAGS = {"header", "nav", "main", "section", "article", "aside", "footer", "figure"}
INTERACTIVE_TAGS = {"a", "button", "input", "select", "textarea", "summary", "label"}


def to_px(value: str, base: float = 16.0) -> float | None:
    m = NUM_RE.search(value)
    if not m:
        return None
    n = float(m.group(1))
    unit = (m.group(2) or "px").lower()
    if unit == "px":
        return n
    if unit == "rem":
        return n * base
    if unit == "em":
        return n * base
    if unit == "pt":
        return n * 1.3333
    if unit == "%":
        return n / 100.0 * base
    return None


def clamp_ends(value: str) -> tuple[float | None, float | None]:
    """clamp(min, preferred, max) -> (min_px, max_px)，用于流式字号。"""
    m = re.search(r"clamp\(([^)]*)\)", value, re.I)
    if not m:
        return None, None
    parts = [p.strip() for p in re.split(r",(?![^()]*\))", m.group(1))]
    vals = [to_px(p) for p in parts if to_px(p) is not None]
    if not vals:
        return None, None
    return vals[0], vals[-1]


def build_token_map(css: str) -> dict[str, str]:
    tokens = {}
    for m in re.finditer(r"(--[\w-]+)\s*:\s*([^;{}]+);", css):
        tokens[m.group(1)] = m.group(2).strip()
    return tokens


def resolve_vars(value: str, tokens: dict[str, str], depth: int = 0) -> str:
    """展开 var(--x) / var(--x, fallback)，最多 8 层。"""
    if depth > 8 or "var(" not in value:
        return value

    def repl(m: re.Match) -> str:
        name, fallback = m.group(1), m.group(2)
        if name in tokens:
            return tokens[name]
        return (fallback or "").strip()

    resolved = re.sub(r"var\(\s*(--[\w-]+)\s*(?:,\s*([^)]*))?\)", repl, value)
    return resolve_vars(resolved, tokens, depth + 1) if resolved != value else resolved


# ---------------------------------------------------------------- CSS 解析


def match_brace(text: str, start: int) -> int:
    depth = 0
    i = start
    while i < len(text):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return len(text) - 1


def split_css(css: str) -> list[tuple[str, str, str]]:
    """返回 [(media_context, selector, declarations)]，支持嵌套 @media。"""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    rules: list[tuple[str, str, str]] = []
    stack: list[str] = []
    buf = ""
    i = 0
    while i < len(css):
        ch = css[i]
        if ch == "{":
            prelude = " ".join(buf.split())
            buf = ""
            end = match_brace(css, i)
            body = css[i + 1 : end]
            stack.append(prelude)
            if "{" not in body:
                media = " ".join(s for s in stack[:-1] if s.startswith("@"))
                rules.append((media, stack[-1], body))
                stack.pop()
                i = end + 1
                continue
            i += 1
            continue
        if ch == "}":
            if stack:
                stack.pop()
            buf = ""
        else:
            buf += ch
        i += 1
    return rules


def parse_decls(body: str) -> list[tuple[str, str]]:
    out = []
    for part in body.split(";"):
        if ":" not in part:
            continue
        prop, val = part.split(":", 1)
        prop, val = prop.strip().lower(), val.strip()
        if prop and val and not prop.startswith("@"):
            out.append((prop, val))
    return out


# ---------------------------------------------------------------- HTML 解析


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[str] = []
        self.stack: list[str] = []
        self.attrs: list[tuple[str, dict]] = []
        self.text_chunks: list[str] = []
        self.labels_for: set[str] = set()
        self.inputs: list[dict] = []
        self.images: list[dict] = []
        self.links: list[dict] = []
        self.scripts = 0
        self.styles_inline = 0
        self.style_attrs: list[str] = []
        self.title = ""
        self.lang = ""
        self.has_viewport = False
        self.has_skip = False
        self.has_noscript = False
        self.has_meta_description = False
        self.in_title = False
        self.in_style = False
        self.in_script = False
        self.headings: list[tuple[int, str]] = []
        self.in_heading: int | None = None
        self.heading_buf = ""
        self.aria_labels = 0
        self._raw_scripts = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        d = {k.lower(): (v or "") for k, v in attrs}
        self.tags.append(tag)
        self.attrs.append((tag, d))
        if tag not in {"img", "input", "br", "hr", "meta", "link", "source", "area", "base", "col", "embed", "param", "track", "wbr"}:
            self.stack.append(tag)
        if tag == "html":
            self.lang = d.get("lang", "")
        if tag == "title":
            self.in_title = True
        if tag == "meta":
            if d.get("name", "").lower() == "viewport":
                self.has_viewport = True
            if d.get("name", "").lower() == "description":
                self.has_meta_description = True
        if tag == "style":
            self.styles_inline += 1
            self.in_style = True
        if tag == "script":
            self.scripts += 1
            self.in_script = True
        if tag == "noscript":
            self.has_noscript = True
        if tag == "label" and d.get("for"):
            self.labels_for.add(d["for"])
        if tag == "input":
            self.inputs.append(d)
        if tag == "img":
            self.images.append(d)
        if tag == "a":
            self.links.append(d)
            if d.get("href", "").startswith("#main") or "跳过" in d.get("href", ""):
                self.has_skip = True
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.in_heading = int(tag[1])
            self.heading_buf = ""
        if d.get("style"):
            self.style_attrs.append(d["style"])
        if any(k.startswith("aria-") for k in d):
            self.aria_labels += 1

    def handle_endtag(self, tag: str) -> None:
        if self.stack and tag in self.stack:
            while self.stack and self.stack.pop() != tag:
                pass
        if tag == "title":
            self.in_title = False
        if tag == "style":
            self.in_style = False
        if tag == "script":
            self.in_script = False
        if self.in_heading and tag == f"h{self.in_heading}":
            self.headings.append((self.in_heading, " ".join(self.heading_buf.split())))
            self.in_heading = None

    def handle_data(self, data: str) -> None:
        if self.in_style or self.in_script:
            return
        if self.in_title:
            self.title += data
        if self.in_heading:
            self.heading_buf += data
        if data.strip():
            self.text_chunks.append(data.strip())


# ---------------------------------------------------------------- 核心审计


def audit_html(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8", errors="replace")
    parser = PageParser()
    parser.feed(raw)

    style_blocks = re.findall(r"<style[^>]*>(.*?)</style>", raw, re.S | re.I)
    linked_css = re.findall(r"<link[^>]+href=[\"']([^\"']+\.css[^\"']*)[\"']", raw, re.I)
    css = "\n".join(style_blocks)
    rules = split_css(css)
    tokens = build_token_map(css)

    # 规则表：selector -> {prop: value}（值先展开 CSS 变量）
    rule_decls: list[dict] = []
    for media, sel, body in rules:
        raw_decls = parse_decls(body)
        if not raw_decls:
            continue
        decls = {p: resolve_vars(v, tokens) for p, v in raw_decls}
        d = {"selector": sel, "media": media, "decls": dict(decls), "raw": body}
        rule_decls.append(d)

    inline_decls: list[dict] = []
    for i, style in enumerate(parser.style_attrs):
        raw_decls = parse_decls(style)
        inline_decls.append({
            "selector": f"[style#{i + 1}]", "media": "",
            "decls": {p: resolve_vars(v, tokens) for p, v in raw_decls}, "raw": style,
        })
    all_rules = rule_decls + inline_decls

    # ---------- 颜色
    color_counts: dict[str, int] = {}
    color_uses: list[dict] = []
    for r in all_rules:
        for prop, val in r["decls"].items():
            if prop not in COLOR_PROPS:
                continue
            found: list[str] = []
            for m in HEX_RE.finditer(val):
                found.append("#" + m.group(1))
            found += [m.group(0) for m in RGB_RE.finditer(val)]
            found += [m.group(0) for m in HSL_RE.finditer(val)]
            for f in found:
                rgb = parse_color(f)
                if not rgb:
                    continue
                hx = to_hex(rgb)
                color_counts[hx] = color_counts.get(hx, 0) + 1
                color_uses.append({"selector": r["selector"], "prop": prop, "hex": hx, "value": f})

    # body 底色
    body_bg = "#ffffff"
    body_font_px = 16.0
    body_font_declared = False
    for r in rule_decls:
        sel = r["selector"].lower()
        if re.search(r"(^|,)\s*(body|html|:root)\b", sel):
            bg = r["decls"].get("background-color") or r["decls"].get("background", "")
            if bg and "gradient" not in bg.lower() and "url(" not in bg.lower():
                rgb = parse_color(bg)
                if rgb:
                    body_bg = to_hex(rgb)
            fs = r["decls"].get("font-size")
            if fs:
                px = to_px(fs)
                if px:
                    body_font_px = px
                    body_font_declared = True

    # 背景解析：规则自身 > 祖先选择器（.top .menu a -> .top）> body
    rule_bg_map: dict[str, str] = {}
    for r in rule_decls:
        bg = r["decls"].get("background-color")
        if not bg:
            raw_bg = r["decls"].get("background", "")
            bg = raw_bg if raw_bg and "gradient" not in raw_bg.lower() and "url(" not in raw_bg.lower() else ""
        rgb = parse_color(bg) if bg else None
        if rgb:
            for part in r["selector"].split(","):
                rule_bg_map[part.strip()] = to_hex(rgb)

    def resolve_bg(selector: str) -> str:
        for part in selector.split(","):
            tokens = part.strip().split()
            for i in range(len(tokens) - 1, 0, -1):
                prefix = " ".join(tokens[:i])
                if prefix in rule_bg_map:
                    return rule_bg_map[prefix]
        return body_bg

    # 文本/背景配对（近似：规则自身背景 > 祖先选择器 > body）
    pairs: dict[tuple, dict] = {}
    for r in all_rules:
        fg_val = r["decls"].get("color")
        if not fg_val or fg_val.strip().lower() in {"inherit", "currentcolor", "transparent"}:
            continue
        fg = parse_color(fg_val)
        if not fg:
            continue
        bg_val = r["decls"].get("background-color")
        if not bg_val:
            bg_raw = r["decls"].get("background", "")
            bg_val = bg_raw if bg_raw and "gradient" not in bg_raw.lower() and "url(" not in bg_raw.lower() else ""
        bg = parse_color(bg_val) if bg_val else parse_color(resolve_bg(r["selector"]))
        if not bg:
            continue
        size = to_px(r["decls"].get("font-size", "")) or body_font_px
        weight_raw = r["decls"].get("font-weight", "400")
        weight = 700 if weight_raw in {"bold", "bolder", "700", "800", "900"} else 400
        large = size >= 24 or (size >= 18.66 and weight >= 600)
        ratio = contrast(fg, bg)
        key = (to_hex(fg), to_hex(bg), large)
        item = pairs.get(key)
        if item:
            item["selectors"].append(r["selector"])
            item["count"] += 1
            if ratio < item["ratio"]:
                item["ratio"] = ratio
        else:
            pairs[key] = {
                "fg": to_hex(fg),
                "bg": to_hex(bg),
                "large": large,
                "font_px": round(size, 1),
                "ratio": ratio,
                "selectors": [r["selector"]],
                "count": 1,
            }
    text_pairs = sorted(pairs.values(), key=lambda x: x["ratio"])
    failing_pairs = [p for p in text_pairs if p["ratio"] < (3 if p["large"] else 4.5)]

    # 文字色、背景色、边框色分开计数（用于判断品牌主色/底色/描边）
    text_counts: dict[str, int] = {}
    bg_counts: dict[str, int] = {}
    border_counts: dict[str, int] = {}
    for use in color_uses:
        prop = use["prop"]
        bucket = bg_counts if prop.startswith("background") else border_counts if prop.startswith("border") or prop == "outline" else text_counts
        bucket[use["hex"]] = bucket.get(use["hex"], 0) + 1

    # 色相统计
    opaque_colors = [c for c in color_counts if c]
    neutral_colors = [c for c in opaque_colors if is_neutral(parse_color(c) or (0, 0, 0))]
    chromatic = [c for c in opaque_colors if c not in neutral_colors]
    hue_buckets: dict[int, list[str]] = {}
    for c in chromatic:
        rgb = parse_color(c)
        if not rgb:
            continue
        h, s, l = to_hsl(rgb)
        bucket = int(h // 30)
        hue_buckets.setdefault(bucket, []).append(c)

    # 颜色变量化
    raw_decls_all = [parse_decls(r["raw"]) for r in all_rules]
    color_decls = sum(len([p for p, _ in ds if p in COLOR_PROPS]) for ds in raw_decls_all)
    var_color_decls = sum(
        len([p for p, v in ds if p in COLOR_PROPS and VAR_RE.search(v)]) for ds in raw_decls_all
    )
    token_defs = len(tokens)
    token_ratio = var_color_decls / color_decls if color_decls else 0.0

    # ---------- 字体
    font_sizes_px: dict[float, int] = {}
    font_stacks: dict[str, int] = {}
    line_heights: list[tuple[float, float]] = []
    weights: dict[str, int] = {}
    for r in all_rules:
        fs = r["decls"].get("font-size")
        if fs:
            lo, hi = clamp_ends(fs)
            if lo is not None and hi is not None and lo != hi:
                v = hi  # 阶梯按桌面档统计，避免 clamp 上下限重复计档
                if 8 <= v <= 120:
                    font_sizes_px[round(v)] = font_sizes_px.get(round(v), 0) + 1
            else:
                px = to_px(fs)
                if px and 8 <= px <= 120:
                    font_sizes_px[round(px)] = font_sizes_px.get(round(px), 0) + 1
        ff = r["decls"].get("font-family")
        if ff:
            norm = ", ".join(p.strip().strip("\"'").lower() for p in ff.split(","))
            font_stacks[norm] = font_stacks.get(norm, 0) + 1
        lh = r["decls"].get("line-height")
        if lh:
            px = to_px(r["decls"].get("font-size", "")) or body_font_px
            if re.fullmatch(r"[\d.]+", lh.strip()):
                line_heights.append((round(float(lh), 2), px))
            else:
                lhp = to_px(lh)
                if lhp and px:
                    line_heights.append((round(lhp / px, 2), px))
        fw = r["decls"].get("font-weight")
        if fw:
            weights[fw.strip()] = weights.get(fw.strip(), 0) + 1

    distinct_sizes = sorted(font_sizes_px)
    body_rule_sizes = [s for s in distinct_sizes if s >= 12]
    # 正文基准：优先 body 声明，否则最常见的 ≥14px 字号
    if not body_font_declared and distinct_sizes:
        candidates = [(s, font_sizes_px[s]) for s in distinct_sizes if s >= 14]
        if candidates:
            body_font_px = max(candidates, key=lambda x: x[1])[0]

    # 文本容器宽度（行长）：只看 max-width，优先正文容器，排除标题/表单控件/图片
    text_width_px = None
    text_width_evidence = ""
    body_width_px = None
    width_candidates: list[tuple[int, float, str]] = []
    for r in all_rules:
        sel = r["selector"].lower()
        if re.search(r"(input|select|textarea|button|img|svg|icon|\bbtn\b|h1|h2|h3|h4|title|headline|display)", sel):
            continue
        val = r["decls"].get("max-width")
        if not val:
            continue
        m = re.search(r"([\d.]+)\s*(ch|em|rem|px)", val)
        if not m:
            continue
        n = float(m.group(1))
        unit = m.group(2)
        px = n * 16 if unit in {"em", "rem"} else n * 8.5 if unit == "ch" else n
        if not px:
            continue
        if re.search(r"(prose|article|content|entry|post|body)", sel):
            priority = 3
        elif re.search(r"\bp\b|paragraph", sel):
            priority = 2
        elif re.search(r"(container|wrapper|main|section)", sel):
            priority = 1
        else:
            priority = 0
        width_candidates.append((priority, px, f"{r['selector']} {{ max-width: {val} }}"))
    if width_candidates:
        width_candidates.sort(key=lambda x: (-x[0], x[1]))
        _, text_width_px, text_width_evidence = width_candidates[0]
    for r in rule_decls:
        if re.search(r"(^|,)\s*(body|html|:root)\b", r["selector"].lower()):
            w = to_px(r["decls"].get("width", ""))
            if w and w >= 320:
                body_width_px = w

    # ---------- 间距 / 圆角 / 阴影
    spacing_values: list[float] = []
    for r in all_rules:
        for prop, val in r["decls"].items():
            if prop in SPACING_PROPS:
                for m in LENGTH_RE.finditer(val):
                    if m.group(2) is None:
                        continue
                    px = to_px(m.group(0))
                    if px is not None and abs(px) > 0:
                        spacing_values.append(round(px, 1))
    distinct_spacing = sorted(set(spacing_values))
    on_grid = [v for v in spacing_values if abs(v % 4) < 0.01]
    grid_share = len(on_grid) / len(spacing_values) if spacing_values else 0.0

    radii = []
    shadows = []
    for r in all_rules:
        for prop, val in r["decls"].items():
            if prop == "border-radius":
                for m in LENGTH_RE.finditer(val):
                    px = to_px(m.group(0))
                    if px is not None:
                        radii.append(round(px, 1))
            if prop == "box-shadow" and val.strip() not in {"none", "0"}:
                norm = " ".join(val.split())
                if not re.match(r"^0+\s+0+\s+0+", norm):
                    shadows.append(norm)

    # ---------- 布局 / 响应式
    media_queries = sorted({m for m, _, _ in rules if m.startswith("@media")})
    breakpoints = sorted(
        {float(x) for m in media_queries for x in re.findall(r"(?:min|max)-width:\s*([\d.]+)px", m)}
    )
    fixed_wide = []
    for r in all_rules:
        w = r["decls"].get("width", "")
        if w.endswith("px") and "max-width" not in r["decls"]:
            px = to_px(w)
            if px and px >= 480:
                fixed_wide.append({"selector": r["selector"], "width": w})
    overflow_mask = any(
        r["decls"].get("overflow-x") == "hidden" and "body" in r["selector"].lower()
        for r in all_rules
    )

    # ---------- HTML 可访问性
    imgs_missing_alt = [i for i in parser.images if "alt" not in i]
    imgs_missing_dim = [i for i in parser.images if not ("width" in i and "height" in i)]
    inputs_unlabeled = [
        i for i in parser.inputs
        if i.get("type", "text") not in {"hidden", "submit", "button", "reset"}
        and not (i.get("id") and i["id"] in parser.labels_for)
        and not i.get("aria-label")
        and not i.get("aria-labelledby")
        and not i.get("title")
    ]
    div_onclick = [d for t, d in parser.attrs if t in {"div", "span"} and "onclick" in d]
    generic_links = [
        l for l in parser.links
        if l.get("href") and not l.get("href", "").startswith("#")
        and l.get("href", "") not in {"", "javascript:void(0)"}
        and not l.get("aria-label")
    ]
    heading_levels = [h[0] for h in parser.headings]
    heading_skips = 0
    for a, b in zip(heading_levels, heading_levels[1:]):
        if b > a + 1:
            heading_skips += 1
    semantic_count = sum(1 for t in parser.tags if t in SEMANTIC_TAGS)
    has_main = "main" in parser.tags
    has_focus_visible = ":focus-visible" in css or ":focus" in css
    has_reduced_motion = "prefers-reduced-motion" in css
    inline_style_count = len(parser.style_attrs)
    important_count = sum(
        r["raw"].count("!important") for r in all_rules
        if "prefers-reduced-motion" not in r["media"]
    )
    forms = [d for t, d in parser.attrs if t == "form"]
    form_ok = any(f.get("action") and f.get("method", "").lower() == "post" for f in forms)
    text = " ".join(parser.text_chunks)
    cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin_words = len(re.findall(r"[A-Za-z]+", text))
    language_mix = "zh" if cjk_chars > latin_words else "en"

    # ---------- 组件 / 一致性
    component_classes = set()
    for t, d in parser.attrs:
        for c in d.get("class", "").split():
            if c:
                component_classes.add(c)
    bem_like = len([c for c in component_classes if "__" in c or "--" in c])
    bem_ratio = bem_like / len(component_classes) if component_classes else 0.0
    button_rules = [
        r for r in rule_decls
        if re.search(r"(btn|button|cta)", r["selector"], re.I)
        and "background" in r["decls"]
        and not re.search(r":(hover|focus|active|visited)", r["selector"], re.I)
    ]
    button_bgs = {
        (r["decls"].get("background-color") or r["decls"].get("background", "")).strip()
        for r in button_rules
        if (r["decls"].get("background-color") or r["decls"].get("background", "")).strip()
        not in {"", "transparent", "none"}
    }

    # ---------- 打分
    checks: dict[str, list[dict]] = {}

    def add(dom: str, cid: str, name: str, score: int, evidence: str, advice: str, inferred: bool = False) -> None:
        checks.setdefault(dom, []).append({
            "id": cid, "name": name, "score": score, "evidence": evidence,
            "advice": advice, "inferred": inferred,
        })

    # ① 布局
    add("layout", "L1", "容器与栅格",
        100 if text_width_px else (50 if ("grid" in css or "flex" in css) else 0),
        f"文本容器 max-width {round(text_width_px)}px" if text_width_px
        else "未发现文本容器 max-width" + ("，有 flex/grid" if ("grid" in css or "flex" in css) else "，无 flex/grid"),
        "给正文容器设 max-width（中文 24–40 字，西文 45–75 字符）并与栅格对齐", text_width_px is None)
    add("layout", "L2", "间距节奏",
        100 if grid_share >= 0.8 else 50 if grid_share >= 0.6 else 0,
        f"{len(distinct_spacing)} 个不同间距值，4px 网格占比 {grid_share:.0%}",
        "间距收敛到 4/8 倍数：4/8/12/16/24/32/48/64，用 token 统一")
    add("layout", "L3", "响应式断点",
        100 if len(breakpoints) >= 2 and parser.has_viewport else 50 if parser.has_viewport else 0,
        f"viewport={'有' if parser.has_viewport else '缺失'}，断点 {breakpoints or '无'}",
        "补 viewport meta，按内容需要设 640/768/1024/1280 断点，移动优先")
    add("layout", "L4", "横向溢出风险",
        0 if fixed_wide or overflow_mask else 100,
        f"固定宽 {len(fixed_wide)} 处，overflow-x:hidden {'存在' if overflow_mask else '无'}",
        "去掉大固定宽，改 max-width:100%；不要用 overflow-x:hidden 掩盖塌方")
    add("layout", "L5", "视觉动线与层级",
        100 if len(distinct_sizes) >= 4 and bem_ratio > 0 else 50 if len(distinct_sizes) >= 3 else 0,
        f"{len(distinct_sizes)} 个字号档位，BEM 类名占比 {bem_ratio:.0%}",
        "主标题 > 副标题 > 正文 > 辅助 四级；同一屏只留 1 个主 CTA")
    add("layout", "L6", "内容密度与留白",
        100 if 3 <= len(parser.headings) and len(parser.text_chunks) > 20 else 50 if parser.text_chunks else 0,
        f"{len(parser.headings)} 个标题，{len(parser.text_chunks)} 段文本",
        "每个 section 上下 padding 48/64/96，标题与正文间距 16/24")

    # ② 配色
    hue_count = len(hue_buckets)
    add("color", "C1", "色相收敛",
        100 if hue_count <= 3 else 50 if hue_count <= 5 else 0,
        f"{len(opaque_colors)} 个颜色，{hue_count} 个有色色相桶",
        "有彩色 ≤3 家族（主色/辅色/强调），其余用中性骨架")
    pass_rate = 1 - (len(failing_pairs) / len(text_pairs) if text_pairs else 0)
    add("color", "C2", "正文对比度",
        100 if not failing_pairs else 50 if pass_rate >= 0.8 else 0,
        f"{len(failing_pairs)}/{len(text_pairs)} 组文字对比度不达标；最低 {text_pairs[0]['ratio']:.2f}:1" if text_pairs else "未解析到文字颜色",
        "正文 ≥4.5:1，大字（≥24px 或 ≥18.66px 粗体）≥3:1；不四舍五入")
    sat_hues = set()
    for c in chromatic:
        rgb = parse_color(c)
        if not rgb:
            continue
        h, sat, light = to_hsl(rgb)
        if sat >= 45 and 18 <= light <= 72:
            sat_hues.add(int(h // 30))
    add("color", "C3", "强调色克制",
        100 if len(sat_hues) <= 2 else 50 if len(sat_hues) <= 3 else 0,
        f"{len(sat_hues)} 个高饱和色相家族（S≥45%，L 18–72）",
        "强调色只给 CTA/高亮，面积 ≤10%；其余降饱和")
    neutral_share = len(neutral_colors) / len(opaque_colors) if opaque_colors else 0
    add("color", "C4", "中性骨架",
        100 if neutral_share >= 0.5 else 50 if neutral_share >= 0.3 else 0,
        f"中性色占 {neutral_share:.0%}",
        "白/浅灰/深灰做骨架，保证 60-30-10 的 60 与 30 有落点")
    add("color", "C5", "颜色变量化",
        100 if token_ratio >= 0.8 else 50 if token_ratio >= 0.3 else 0,
        f"颜色声明中 var() 占 {token_ratio:.0%}，token 定义 {token_defs} 个",
        "颜色全部落到 --color-* 语义 token，禁止散落 hex")
    add("color", "C6", "行业心智匹配", 50,
        "无法从代码判断（需品牌/行业信息）",
        "⚠️[建议结合品牌复核] 金融稳重、医疗低饱和蓝绿、电商暖色促行动；以品牌主色为准", True)

    # ③ 字体
    stack_count = len([s for s in font_stacks if not all(p in GENERIC_FAMILIES for p in s.split(", "))])
    add("typography", "F1", "字体配对",
        100 if stack_count <= 2 else 50 if stack_count == 3 else 0,
        f"{stack_count} 组字体栈",
        "1 标题 + 1 正文；中文优先系统栈（PingFang SC / 微软雅黑 / 思源黑体）")
    ratios = []
    for a, b in zip(distinct_sizes, distinct_sizes[1:]):
        if a > 0:
            ratios.append(b / a)
    ratio_ok = ratios and sum(1 for r in ratios if 1.12 <= r <= 1.65) / len(ratios) >= 0.7
    add("typography", "F2", "字号阶梯",
        100 if 4 <= len(distinct_sizes) <= 8 and ratio_ok else 50 if 3 <= len(distinct_sizes) <= 10 else 0,
        f"{len(distinct_sizes)} 个字号：{distinct_sizes}",
        "用 modular scale（基准 16px，比率 1.2 / 1.25）：16/20/24/32/40")
    if text_width_px:
        chars = text_width_px / body_font_px if body_font_px else 999
        add("typography", "F3", "行长",
            100 if chars <= 48 else 50 if chars <= 60 else 0,
            f"约 {chars:.0f} 字/行（估算，中文上限 48 字）",
            "中文行长 24–40 字，上限 48 字（W3C clreq）；西文 45–75 字符")
    else:
        est_chars = (body_width_px / body_font_px) if body_width_px and body_font_px else None
        add("typography", "F3", "行长", 0,
            f"未设 max-width；按容器 {round(body_width_px)}px 估算约 {est_chars:.0f} 字/行" if est_chars
            else "未设文本容器 max-width，行长不可控",
            "给正文容器设 max-width: 40em（约 40 个汉字）或 65ch", True)
    add("typography", "F4", "正文基准字号",
        100 if body_font_px >= 16 else 50 if body_font_px >= 14 else 0,
        f"正文基准 {body_font_px:g}px；最小 {min(distinct_sizes) if distinct_sizes else 16}px",
        "正文 ≥16px（本技能硬门槛）；<12px 仅限装饰性数字")
    lh_ok = [lh for lh, _ in line_heights if 1.45 <= lh <= 2.0]
    lh_mid = [lh for lh, _ in line_heights if 1.35 <= lh < 1.45]
    add("typography", "F5", "行高",
        100 if line_heights and len(lh_ok) / len(line_heights) >= 0.6
        else 50 if line_heights and (len(lh_ok) + len(lh_mid)) / len(line_heights) >= 0.6
        else 0,
        f"行高样本 {[lh for lh, _ in line_heights][:6] or '未声明'}",
        "中文正文 1.6–1.8；标题 1.2–1.3；clreq 行距为字号 50%–100%")
    add("typography", "F6", "字重与字距",
        50 if not weights else 100 if len(weights) <= 3 else 50 if len(weights) <= 5 else 0,
        f"字重 {list(weights) or ['未声明']}",
        "字重 3 档以内（400/500/700）；中文不设负字距")

    # ④ 模块
    add("modules", "M1", "模块原子化",
        100 if bem_ratio >= 0.45 else 50 if bem_ratio > 0.2 else 0,
        f"BEM 风格类名 {bem_like}/{len(component_classes)}（{bem_ratio:.0%}）",
        "按 原子/分子/组织 拆分，类名 .card__title / .btn--primary")
    radius_count = len(set(radii))
    add("modules", "M2", "圆角一致性",
        100 if radius_count <= 3 else 50 if radius_count <= 5 else 0,
        f"{radius_count} 种圆角：{sorted(set(radii))[:8]}",
        "圆角收敛到 2–3 档 token：4/8/16")
    shadow_count = len(set(shadows))
    add("modules", "M3", "阴影一致性",
        100 if shadow_count <= 2 else 50 if shadow_count <= 4 else 0,
        f"{shadow_count} 种阴影",
        "阴影只用 1–2 档，统一方向与模糊半径；能不用就不用")
    add("modules", "M4", "视觉重量分配",
        100 if len(button_bgs) <= 2 and len(parser.headings) >= 2 else 50 if len(button_bgs) <= 3 else 0,
        f"按钮底色 {len(button_bgs)} 种，标题 {len(parser.headings)} 个",
        "主 CTA 唯一且对比最高；报名/次要操作降为描边按钮")
    add("modules", "M5", "分区节奏",
        100 if grid_share >= 0.8 and len(distinct_spacing) <= 10
        else 50 if grid_share >= 0.5 and len(distinct_spacing) <= 12 else 0,
        f"{len(distinct_spacing)} 种间距，网格占比 {grid_share:.0%}",
        "section 上下留白统一 64/96，卡片内 16/24")
    add("modules", "M6", "可复用组件",
        100 if token_ratio >= 0.5 and bem_ratio >= 0.4
        else 50 if token_ratio >= 0.2 or bem_ratio >= 0.3 else 0,
        f"token 覆盖 {token_ratio:.0%}，BEM {bem_ratio:.0%}",
        "把卡片/按钮/表单抽成可复用结构与 token，禁止复制粘贴改色")

    # ⑤ 策略（可维护性）
    add("strategy", "S1", "问题可定位",
        100 if parser.has_viewport and parser.title.strip() else 50,
        f"title {'有' if parser.title.strip() else '缺失'}，lang {'有' if parser.lang else '缺失'}，viewport {'有' if parser.has_viewport else '缺失'}",
        "补齐 title/lang/viewport，保证基线可测")
    add("strategy", "S2", "魔法数与内联样式",
        100 if important_count <= 2 and inline_style_count <= 3 else 50 if important_count <= 5 and inline_style_count <= 8 else 0,
        f"!important {important_count} 处，inline style {inline_style_count} 处",
        "清掉 !important 与行内样式，改类名 + token")
    add("strategy", "S3", "可回归度量",
        100 if semantic_count >= 5 and has_main else 50 if semantic_count >= 3 else 0,
        f"语义标签 {semantic_count} 个，main {'有' if has_main else '无'}",
        "语义标签 + 稳定类名，保证改版后可用脚本复测同一批指标")

    weights_map = {
        "layout": {"L1": 0.2, "L2": 0.2, "L3": 0.25, "L4": 0.15, "L5": 0.1, "L6": 0.1},
        "color": {"C1": 0.2, "C2": 0.35, "C3": 0.1, "C4": 0.15, "C5": 0.15, "C6": 0.05},
        "typography": {"F1": 0.15, "F2": 0.2, "F3": 0.2, "F4": 0.25, "F5": 0.15, "F6": 0.05},
        "modules": {"M1": 0.2, "M2": 0.15, "M3": 0.15, "M4": 0.2, "M5": 0.15, "M6": 0.15},
        "strategy": {"S1": 0.4, "S2": 0.3, "S3": 0.3},
    }
    scores = {}
    for dom, wmap in weights_map.items():
        total = sum(
            next(c["score"] for c in checks[dom] if c["id"] == cid) * w
            for cid, w in wmap.items()
        )
        scores[dom] = round(total)

    total_score = round(
        scores["layout"] * 0.2 + scores["color"] * 0.3 + scores["typography"] * 0.25
        + scores["modules"] * 0.15 + scores["strategy"] * 0.1
    )

    # ---------- 红线与优先级
    issues: list[dict] = []

    def issue(code: str, title: str, domain: str, priority: str, detail: str, fix: str, inferred: bool = False) -> None:
        issues.append({
            "code": code, "title": title, "domain": domain, "priority": priority,
            "detail": detail, "fix": fix, "inferred": inferred,
        })

    if any(p["ratio"] < 4.5 and not p["large"] for p in text_pairs):
        body_pair = next(
            (p for p in text_pairs if not p["large"] and any("body" in s for s in p["selectors"])),
            min([p for p in text_pairs if not p["large"]], key=lambda x: x["ratio"]),
        )
        issue("C2", "正文对比度不足", "color", "P0",
              f"正文 {body_pair['fg']} 配 {body_pair['bg']} 底仅 {body_pair['ratio']:.2f}:1；"
              f"全页 {len(failing_pairs)}/{len(text_pairs)} 组不达标，最低 {text_pairs[0]['ratio']:.2f}:1",
              f"正文改至 ≥4.5:1（白底 #767676 为 4.54:1 下限），大字 ≥3:1")
    if hue_count > 5:
        issue("C1", "色相杂乱", "color", "P0",
              f"{hue_count} 个色相桶：{sorted(hue_buckets)}",
              "收敛到 1 主色 + 1 辅色 + 中性骨架，强调色面积 ≤10%")
    if not parser.has_viewport:
        issue("L3", "缺少 viewport，移动端断档", "layout", "P0",
              "无 <meta name=viewport>，手机上会按 980px 缩放",
              '补 <meta name="viewport" content="width=device-width, initial-scale=1">')
    if len(breakpoints) < 2 and (fixed_wide or text_width_px is None):
        issue("L3", "响应式断点不足", "layout", "P0",
              f"断点 {breakpoints or '无'}，固定宽 {len(fixed_wide)} 处",
              "移动优先补 640/768/1024 断点，去掉大固定宽")
    if body_font_px < 16:
        issue("F4", "正文基准字号偏小", "typography", "P0",
              f"正文 {body_font_px:g}px，最小 {min(distinct_sizes) if distinct_sizes else '?'}px",
              "正文提到 16px；辅助 14px；<12px 禁用")
    if not text_width_px:
        issue("F3", "行长不可控", "typography", "P1",
              "正文容器未设 max-width，宽屏下行长会超过 48 字",
              "正文容器 max-width: 40em（约 40 个汉字）或 65ch")
    if imgs_missing_alt:
        issue("A11Y-ALT", "图片缺 alt", "modules", "P0",
              f"{len(imgs_missing_alt)}/{len(parser.images)} 张图无 alt",
              "信息图给准确 alt，装饰图 alt=\"\"")
    if inputs_unlabeled:
        issue("A11Y-LABEL", "表单控件缺标签", "modules", "P0",
              f"{len(inputs_unlabeled)}/{len(parser.inputs)} 个输入框无 label/aria-label",
              "每个控件配 <label for>，或用 aria-label")
    if div_onclick:
        issue("A11Y-KEY", "div/span 绑定点击", "modules", "P0",
              f"{len(div_onclick)} 处",
              "换成 <button>/<a>，保留键盘可达与语义")
    if not parser.lang:
        issue("A11Y-LANG", "缺 lang", "modules", "P1", "<html> 无 lang", '补 lang="zh-CN"')
    if token_ratio < 0.3:
        issue("C5", "颜色未变量化", "strategy", "P1",
              f"颜色声明 var() 覆盖 {token_ratio:.0%}",
              "把颜色/字号/间距/圆角落到 :root token")
    if len(distinct_sizes) < 4:
        issue("F2", "字号缺少阶梯", "typography", "P1",
              f"{len(distinct_sizes)} 档：{distinct_sizes}",
              "建 4–6 档阶梯（16/20/24/32/40），标题与正文拉开层级")
    if grid_share < 0.7:
        issue("L2", "间距无节奏", "layout", "P1",
              f"4px 网格占比 {grid_share:.0%}，{len(distinct_spacing)} 种间距",
              "收敛到 4/8/12/16/24/32/48/64")
    if important_count > 3 or inline_style_count > 5:
        issue("S2", "样式覆盖混乱", "strategy", "P1",
              f"!important {important_count} 处，行内样式 {inline_style_count} 处",
              "清 !important，样式回收到 class")
    if not failing_pairs and hue_count <= 5 and parser.has_viewport and body_font_px >= 16:
        issue("P2-MOTION", "可选的体验增强", "strategy", "P2",
              "红线已过，可考虑动效与深色模式",
              "加 150–200ms 过渡、prefers-reduced-motion 降级、可选深色主题")

    p0 = [i for i in issues if i["priority"] == "P0"]
    p1 = [i for i in issues if i["priority"] == "P1"]
    p2 = [i for i in issues if i["priority"] == "P2"]

    # ---------- 页面画像
    page_type = "内容页"
    if forms and parser.headings:
        page_type = "活动/报名落地页"
    if len(parser.headings) >= 4 and len(parser.text_chunks) > 30 and not forms:
        page_type = "官网首页/长页"
    if any("文章" in h[1] or "详情" in h[1] for h in parser.headings):
        page_type = "详情页"
    stack = "原生 HTML"
    if re.search(r"<div id=[\"'](app|root)[\"']", raw) or "__VUE__" in raw:
        stack = "Vue"
    if "data-reactroot" in raw or "_react" in raw:
        stack = "React"

    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]

    return {
        "file": str(path),
        "sha256_12": digest,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "page": {
            "title": parser.title.strip(),
            "lang": parser.lang,
            "type": page_type,
            "stack": stack,
            "bytes": len(raw.encode("utf-8")),
            "external_css": linked_css,
            "scripts": parser.scripts,
        },
        "metrics": {
            "body_bg": body_bg,
            "body_font_px": round(body_font_px, 1),
            "distinct_font_sizes": distinct_sizes,
            "font_stacks": list(font_stacks),
            "text_container_px": round(text_width_px) if text_width_px else None,
            "text_container_evidence": text_width_evidence,
            "distinct_spacing": distinct_spacing,
            "spacing_grid_share": round(grid_share, 3),
            "distinct_radii": sorted(set(radii)),
            "distinct_shadows": len(set(shadows)),
            "color_count": len(opaque_colors),
            "hue_count": hue_count,
            "hue_buckets": {str(k): v for k, v in sorted(hue_buckets.items())},
            "neutral_share": round(neutral_share, 3),
            "token_defs": token_defs,
            "token_color_ratio": round(token_ratio, 3),
            "media_queries": media_queries,
            "breakpoints": breakpoints,
            "fixed_wide_rules": fixed_wide,
            "overflow_x_hidden": overflow_mask,
            "important_count": important_count,
            "inline_style_count": inline_style_count,
            "images": len(parser.images),
            "images_missing_alt": len(imgs_missing_alt),
            "images_missing_dimensions": len(imgs_missing_dim),
            "inputs": len(parser.inputs),
            "inputs_unlabeled": len(inputs_unlabeled),
            "links": len(parser.links),
            "generic_links": len(generic_links),
            "semantic_tags": semantic_count,
            "headings": [{"level": l, "text": t[:60]} for l, t in parser.headings],
            "heading_skips": heading_skips,
            "has_main": has_main,
            "has_skip_link": parser.has_skip,
            "has_lang": bool(parser.lang),
            "has_title": bool(parser.title.strip()),
            "has_viewport": parser.has_viewport,
            "has_focus_visible": has_focus_visible,
            "has_reduced_motion": has_reduced_motion,
            "has_noscript": parser.has_noscript,
            "form_action": forms[0].get("action", "") if forms else "",
            "form_method": forms[0].get("method", "") if forms else "",
            "cjk_chars": cjk_chars,
            "language_mix": language_mix,
            "bem_ratio": round(bem_ratio, 3),
            "button_bg_count": len(button_bgs),
            "text_pairs": len(text_pairs),
            "failing_pairs": len(failing_pairs),
        },
        "colors": {
            "usage": sorted(
                [{"hex": c, "count": n} for c, n in color_counts.items()],
                key=lambda x: -x["count"],
            )[:24],
            "background_usage": sorted(
                [{"hex": c, "count": n} for c, n in bg_counts.items()],
                key=lambda x: -x["count"],
            )[:16],
            "border_usage": sorted(
                [{"hex": c, "count": n} for c, n in border_counts.items()],
                key=lambda x: -x["count"],
            )[:16],
            "neutrals": neutral_colors,
            "chromatic": chromatic,
            "text_pairs": text_pairs[:40],
            "failing_pairs": failing_pairs,
        },
        "scores": {**scores, "total": total_score},
        "checks": checks,
        "issues": issues,
        "priority": {"P0": len(p0), "P1": len(p1), "P2": len(p2)},
    }


# ---------------------------------------------------------------- 交付自检


def check_delivery(html_path: Path, before_path: Path | None = None) -> dict:
    """R1–R7 交付自检（静态启发式）。用于生成改码交付模板。"""
    raw = html_path.read_text(encoding="utf-8", errors="replace")
    p = PageParser()
    p.feed(raw)
    report = audit_html(html_path)
    m = report["metrics"]

    r: dict[str, dict] = {}
    r["R1"] = {
        "name": "保留原内容语义",
        "pass": None,
        "detail": "需与原文对比；demo.py 会做字符级保留率检查",
    }
    if before_path and before_path.exists():
        before_text = PageParser()
        before_text.feed(before_path.read_text(encoding="utf-8", errors="replace"))
        src = "".join(before_text.text_chunks)
        dst = "".join(p.text_chunks)
        kept = sum(1 for ch in src if ch in dst)
        ratio = kept / len(src) if src else 0
        r["R1"].update({
            "pass": ratio >= 0.95,
            "detail": f"原文字符保留率 {ratio:.1%}（忽略空白与标签）",
        })
    r["R2"] = {
        "name": "不破坏原功能",
        "pass": bool(m["form_action"] or not p.inputs) and p.scripts >= 0,
        "detail": f"form action={m['form_action'] or '无'}，method={m['form_method'] or '无'}，script {p.scripts} 个",
    }
    ext_local = [u for u in re.findall(r"<(?:img|script|link)[^>]+(?:src|href)=[\"']([^\"']+)[\"']", raw)
                 if not u.startswith(("http", "//", "data:", "#"))]
    r["R3"] = {
        "name": "可单文件替换",
        "pass": not ext_local,
        "detail": f"本地外链资源 {len(ext_local)} 个" + (f"：{ext_local[:3]}" if ext_local else ""),
    }
    r["R4"] = {
        "name": "颜色/字号变量化",
        "pass": m["token_color_ratio"] >= 0.8 and m["token_defs"] >= 8,
        "detail": f"token {m['token_defs']} 个，颜色 var() 覆盖 {m['token_color_ratio']:.0%}",
    }
    r["R5"] = {
        "name": "a11y 基线",
        "pass": m["images_missing_alt"] == 0 and m["inputs_unlabeled"] == 0 and m["has_lang"]
                and m["has_main"] and m["has_title"] and m["failing_pairs"] == 0
                and m["has_focus_visible"],
        "detail": (f"alt 缺失 {m['images_missing_alt']}，label 缺失 {m['inputs_unlabeled']}，"
                   f"lang {'有' if m['has_lang'] else '无'}，main {'有' if m['has_main'] else '无'}，"
                   f"对比度不达标 {m['failing_pairs']}，focus-visible {'有' if m['has_focus_visible'] else '无'}"),
    }
    r["R6"] = {
        "name": "响应式保留",
        "pass": m["has_viewport"] and len(m["breakpoints"]) >= 2 and not m["overflow_x_hidden"]
                and not m["fixed_wide_rules"],
        "detail": f"viewport {'有' if m['has_viewport'] else '无'}，断点 {m['breakpoints']}，"
                  f"overflow-x:hidden {'有' if m['overflow_x_hidden'] else '无'}",
    }
    r["R7"] = {
        "name": "无 JS 仍可用",
        "pass": (m["has_noscript"] or "<details" in raw or m["form_action"] != ""),
        "detail": f"noscript {'有' if m['has_noscript'] else '无'}，form action {'有' if m['form_action'] else '无'}，"
                  f"details {'有' if '<details' in raw else '无'}",
    }
    return {
        "file": str(html_path),
        "checks": r,
        "all_pass": all(v["pass"] is True for v in r.values()),
        "audit": {
            "scores": report["scores"],
            "priority": report["priority"],
            "fail_pairs": m["failing_pairs"],
            "hues": m["hue_count"],
            "sizes": m["distinct_font_sizes"],
            "breakpoints": m["breakpoints"],
        },
    }


# ---------------------------------------------------------------- CLI


def main() -> int:
    ap = argparse.ArgumentParser(description="单网页五域量化诊断")
    ap.add_argument("html", help="单个 HTML 文件")
    ap.add_argument("--json", help="输出 JSON 路径")
    ap.add_argument("--md", help="输出 Markdown 摘要路径")
    ap.add_argument("--delivery", action="store_true", help="额外做 R1–R7 交付自检")
    ap.add_argument("--before", help="对比原文（配合 --delivery 做 R1 内容保留率）")
    args = ap.parse_args()

    path = Path(args.html)
    if not path.exists():
        print(f"文件不存在：{path}", file=sys.stderr)
        return 2
    result = audit_html(path)
    print(json.dumps({
        "file": result["file"],
        "scores": result["scores"],
        "priority": result["priority"],
        "metrics": {k: result["metrics"][k] for k in (
            "body_font_px", "distinct_font_sizes", "hue_count", "failing_pairs",
            "text_container_px", "breakpoints", "token_color_ratio",
        )},
    }, ensure_ascii=False, indent=2))

    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nJSON -> {out}")

    if args.md:
        from report import build_markdown
        out = Path(args.md)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(build_markdown(result), encoding="utf-8")
        print(f"MD   -> {out}")

    if args.delivery:
        d = check_delivery(path, Path(args.before) if args.before else None)
        print("\nR1–R7 交付自检：")
        for k, v in d["checks"].items():
            mark = "✅" if v["pass"] else ("⚠️" if v["pass"] is None else "❌")
            print(f"  {k} {v['name']} {mark} {v['detail']}")
        dpath = Path(args.json).with_suffix(".delivery.json") if args.json else None
        if dpath:
            dpath.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"Delivery -> {dpath}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())