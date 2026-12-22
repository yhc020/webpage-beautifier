#!/usr/bin/env python3
"""颜色工具：解析、转换、WCAG 对比度、语义色板生成。

仅使用标准库。所有数值均可复算，口径见 references/02-配色方案.md。

用法：
    python scripts/colors.py "#1f2933" "#ffffff"      # 计算两色对比度
    python scripts/colors.py --palette "#1a56db"        # 生成一套语义色板
"""

from __future__ import annotations

import argparse
import colorsys
import re
import sys

NAMED = {
    "white": "#ffffff",
    "black": "#000000",
    "gray": "#808080",
    "grey": "#808080",
    "silver": "#c0c0c0",
    "red": "#ff0000",
    "green": "#008000",
    "blue": "#0000ff",
    "orange": "#ffa500",
    "purple": "#800080",
    "pink": "#ffc0cb",
    "yellow": "#ffff00",
    "navy": "#000080",
    "teal": "#008080",
    "maroon": "#800000",
    "olive": "#808000",
    "lime": "#00ff00",
    "aqua": "#00ffff",
    "cyan": "#00ffff",
    "magenta": "#ff00ff",
    "fuchsia": "#ff00ff",
    "beige": "#f5f5dc",
    "ivory": "#fffff0",
    "whitesmoke": "#f5f5f5",
    "lightgray": "#d3d3d3",
    "lightgrey": "#d3d3d3",
    "darkgray": "#a9a9a9",
    "darkgrey": "#a9a9a9",
}

HEX_RE = re.compile(r"#([0-9a-fA-F]{3,8})\b")
RGB_RE = re.compile(r"rgba?\(\s*([\d.]+)\s*[, ]\s*([\d.]+)\s*[, ]\s*([\d.]+)", re.I)
HSL_RE = re.compile(r"hsla?\(\s*([\d.]+)\s*[, ]\s*([\d.]+)%\s*[, ]\s*([\d.]+)%", re.I)


def parse_color(value: str) -> tuple[int, int, int] | None:
    """把 #hex / rgb() / rgba() / hsl() / 常见色名解析为 (r, g, b)，失败返回 None。"""
    if not value:
        return None
    v = value.strip().lower()
    if v in NAMED:
        v = NAMED[v]
    m = HEX_RE.search(v)
    if m:
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h[:3])
        elif len(h) in (6, 8):
            h = h[:6]
        else:
            return None
        return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    m = RGB_RE.search(v)
    if m:
        return tuple(max(0, min(255, int(float(x)))) for x in m.groups())  # type: ignore[return-value]
    m = HSL_RE.search(v)
    if m:
        h, s, l = (float(x) for x in m.groups())
        r, g, b = colorsys.hls_to_rgb(h / 360.0, l / 100.0, s / 100.0)
        return (round(r * 255), round(g * 255), round(b * 255))
    return None


def to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def to_hsl(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    r, g, b = (c / 255.0 for c in rgb)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return round(h * 360, 1), round(s * 100, 1), round(l * 100, 1)


def from_hsl(h: float, s: float, l: float) -> tuple[int, int, int]:
    r, g, b = colorsys.hls_to_rgb((h % 360) / 360.0, l / 100.0, s / 100.0)
    return (round(r * 255), round(g * 255), round(b * 255))


def _linear(channel: float) -> float:
    # WCAG 2.x 正文公式写 0.03928；勘误为 0.04045。8bit 色值两者结果一致。
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def luminance(rgb: tuple[int, int, int]) -> float:
    r, g, b = (_linear(c / 255.0) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    l1, l2 = luminance(fg), luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def contrast_hex(fg: str, bg: str) -> float | None:
    a, b = parse_color(fg), parse_color(bg)
    if not a or not b:
        return None
    return contrast(a, b)


def is_neutral(rgb: tuple[int, int, int], sat_cut: float = 14.0, light_cut: float = 88.0) -> bool:
    """接近无彩色的颜色（骨架色），用于统计「色相数」。"""
    _, s, l = to_hsl(rgb)
    return s < sat_cut or l >= light_cut or l <= 8


def hue_bucket(rgb: tuple[int, int, int]) -> int:
    h, s, l = to_hsl(rgb)
    return int((h % 360) // 30)


def wcag_level(ratio: float, large: bool = False) -> str:
    """返回 AA / AA-large / AAA / AAA-large / FAIL。"""
    if large:
        if ratio >= 4.5:
            return "AAA-large"
        if ratio >= 3:
            return "AA-large"
    else:
        if ratio >= 7:
            return "AAA"
        if ratio >= 4.5:
            return "AA"
    return "FAIL"


def ensure_contrast(
    fg: tuple[int, int, int], bg: tuple[int, int, int], target: float = 4.5, step: int = 4
) -> tuple[tuple[int, int, int], float]:
    """沿亮度方向调整前景色直到达到 target，优先变深；bg 很暗时改为变亮。"""
    h, s, l = to_hsl(fg)
    darker = luminance(bg) > 0.35
    best = fg
    for i in range(0, 60):
        nl = l - step * i if darker else l + step * i
        if nl < 4 or nl > 96:
            break
        cand = from_hsl(h, s, nl)
        if contrast(cand, bg) >= target:
            return cand, contrast(cand, bg)
        best = cand
    return best, contrast(best, bg)


def palette_from_brand(brand: str, bg: str = "#ffffff") -> dict[str, str]:
    """由品牌主色生成一套语义色板；每个前景色都保证与给定底色达到 AA。

    规则（详见 references/02 §2.5）：
    - 中性骨架：白底 + 同色相极低饱和 surface / border
    - 正文：固定深灰蓝 #1f2933（与白底约 14:1）
    - 主色：品牌色不足 4.5:1 时沿亮度压暗，直到达标
    - 弱化文字：同色相低饱和、亮度压到刚好 ≥4.5:1
    """
    brand_rgb = parse_color(brand)
    if not brand_rgb:
        raise ValueError(f"无法解析品牌色：{brand}")
    bg_rgb = parse_color(bg) or (255, 255, 255)
    h, s, _ = to_hsl(brand_rgb)

    surface = to_hex(from_hsl(h, min(24, max(10, s * 0.25)), 97 if luminance(bg_rgb) > 0.5 else 12))
    border = to_hex(from_hsl(h, 10, 88 if luminance(bg_rgb) > 0.5 else 24))
    border_strong, _ = ensure_contrast(from_hsl(h, 8, 63), bg_rgb, 3.0)
    text = "#1f2933"
    text_rgb = parse_color(text) or (31, 41, 51)
    if contrast(text_rgb, bg_rgb) < 7:
        text_rgb, _ = ensure_contrast(text_rgb, bg_rgb, 7.0)
        text = to_hex(text_rgb)

    primary = brand_rgb
    if contrast(primary, bg_rgb) < 4.5:
        primary, _ = ensure_contrast(primary, bg_rgb, 4.5)
    primary_h = to_hsl(primary)[0]
    primary_s = max(to_hsl(primary)[1], 45)

    hover_rgb = from_hsl(primary_h, primary_s, max(6, to_hsl(primary)[2] - 8))
    accent_rgb = from_hsl((primary_h + 180) % 360, min(85, max(55, primary_s)), 38)
    accent_rgb, _ = ensure_contrast(accent_rgb, bg_rgb, 4.5)
    muted_rgb, _ = ensure_contrast(from_hsl(h, 10, 45), bg_rgb, 4.5)

    white_rgb = (255, 255, 255)
    btn_fg = white_rgb if contrast(white_rgb, primary) >= 4.5 else (17, 24, 39)

    return {
        "color-bg": to_hex(bg_rgb),
        "color-surface": surface,
        "color-border": border,
        "color-border-strong": to_hex(border_strong),
        "color-text": text,
        "color-text-muted": to_hex(muted_rgb),
        "color-primary": to_hex(primary),
        "color-primary-hover": to_hex(hover_rgb),
        "color-on-primary": to_hex(btn_fg),
        "color-accent": to_hex(accent_rgb),
    }


def palette_report(brand: str, bg: str = "#ffffff") -> str:
    pal = palette_from_brand(brand, bg)
    bg_rgb = parse_color(pal["color-bg"]) or (255, 255, 255)
    rows = [
        ("背景 --color-bg", pal["color-bg"], "60% 页面底色", False),
        ("区块 --color-surface", pal["color-surface"], "30% 卡片/分区底色", False),
        ("主色 --color-primary", pal["color-primary"], "10% CTA/强调", True),
        ("正文 --color-text", pal["color-text"], "正文主色", True),
        ("弱化 --color-text-muted", pal["color-text-muted"], "辅助说明", True),
        ("描边 --color-border", pal["color-border"], "装饰性分割线", False),
        ("输入边框 --color-border-strong", pal["color-border-strong"], "输入框/控件边界（需 3:1）", True),
        ("反白 --color-on-primary", pal["color-on-primary"], "主色按钮文字", False),
    ]
    lines = [
        "| 角色 | 色值 | 用量/用途 | 与背景对比度 | WCAG 2.1 |",
        "|---|---|---|---|---|",
    ]
    for name, hexv, use, check in rows:
        if not check:
            lines.append(f"| {name} | `{hexv}` | {use} | — | 非文本，不适用 |")
            continue
        ratio = contrast_hex(hexv, pal["color-bg"]) or 0
        level = wcag_level(ratio, large=(name.startswith("输入边框")))
        if name.startswith("输入边框"):
            level = "AA 非文本" if ratio >= 3 else "FAIL"
        lines.append(f"| {name} | `{hexv}` | {use} | {ratio:.2f}:1 | {level} |")
    ratio_btn = contrast_hex(pal["color-on-primary"], pal["color-primary"]) or 0
    lines.append(
        f"| 按钮文字（对主色底） | `{pal['color-on-primary']}` | 主按钮 | {ratio_btn:.2f}:1 | "
        f"{wcag_level(ratio_btn)} |"
    )
    lines.append("")
    lines.append("```css")
    lines.append(":root {")
    for k, v in pal.items():
        lines.append(f"  --{k}: {v};")
    lines.append("}")
    lines.append("```")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="颜色解析 / WCAG 对比度 / 语义色板")
    ap.add_argument("colors", nargs="*", help="两个颜色：前景 背景")
    ap.add_argument("--palette", metavar="BRAND", help="由品牌色生成语义色板")
    ap.add_argument("--bg", default="#ffffff", help="目标背景色，默认 #ffffff")
    args = ap.parse_args()

    if args.palette:
        print(palette_report(args.palette, args.bg))
        return 0

    if len(args.colors) == 2:
        a, b = parse_color(args.colors[0]), parse_color(args.colors[1])
        if not a or not b:
            print("无法解析颜色，示例：python scripts/colors.py '#1f2933' '#ffffff'", file=sys.stderr)
            return 2
        ratio = contrast(a, b)
        print(f"{to_hex(a)} on {to_hex(b)} = {ratio:.2f}:1 -> 正文 {wcag_level(ratio)} / "
              f"大字 {wcag_level(ratio, True)}")
        return 0

    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())