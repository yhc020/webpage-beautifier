# 研制与依据核验（RESEARCH）

本技能的关键阈值不是拍脑袋：每条硬结论尽量指到标准条款或可复算公式；经验值一律标 🟡。完整调研记录见发布说明，下面是可审计摘要。

## 1. 可访问性阈值

| 结论 | 取值 | 来源 | 置信度 |
|---|---|---|---|
| 正文对比度 AA | 4.5:1 | WCAG 2.1 SC 1.4.3 | 🟢 |
| 大字对比度 AA | 3:1 | WCAG 2.1 SC 1.4.3 | 🟢 |
| 大字定义 | ≥18pt 或 ≥14pt bold；1pt=1.333px（24px / 18.66px） | W3C WAI Understanding 1.4.3 | 🟢 |
| 非文本对比度 | 3:1 | WCAG 2.1 SC 1.4.11 | 🟢 |
| 对比度公式 | (L1+0.05)/(L2+0.05)；线性化阈值 0.04045（勘误） | W3C WAI Relative luminance | 🟢 |
| 200% 缩放 | 不丢内容/功能 | WCAG 2.1 SC 1.4.4 | 🟢 |
| 触控 | 44×44（AAA / GB 三级）；AA 最低 24×24（2.5.8） | WCAG 2.1 / 2.2；GB/T 37668-2019 | 🟢 |

**更正原稿**：`#1f2933` 与白底复算为 **14.76:1**（非 15.3）；`#5b6b7b` 为 5.48:1。技能统一用可复算值。

## 2. 中文排版

- W3C clreq §7.1：正文行长 17–40 字，横排上限 **48 字**；行距为字号 50%–100%（line-height 1.5–2.0）。
- 因此**不采用**原稿「中文 40–60 字」；屏幕建议 24–40 字，硬上限 48。
- 行高正文建议 1.6–1.8；标题 1.2–1.35。
- 标点：全角占一字，行末占半字（GB/T 15834-2011）。
- 西文行长 45–75 字符（Bringhurst），66 理想；不要与中文数值混用。

## 3. 间距 / 字阶 / 断点

- MD3 spacing 以 8dp 为基准（space100），允许 2/4/6/10 嵌套；网页落地 4/8/12/16/24/32/48/64。
- 字号 modular scale：基准 16，比率 1.25，取整到 4px 网格 → 16/20/24/32/40；5–6 档。
- 断点 640/768/1024/1280（Tailwind 等常见起点），按内容加断点（🟡）。

## 4. 配色方法论与证据边界

- 60-30-10 来自室内设计，是面积配比口诀；无实验证明、无可考发明人。用作「主角/配角/强调」思考工具，不替代对比度（🟡）。
- 行业配色（金融稳重/医疗蓝绿/电商暖色）是经验归纳；色彩心理学营销结论多为小样本、难复现（Elliot & Maier；Labrecque）。因此 C6 只作方向性提示，需品牌复核。
- 真正可验证：对比度、色相数量、中性骨架、强调色面积、token 覆盖率。

## 5. 工程实践

- CLS ≤0.1（75 分位）；图片 width/height 或 aspect-ratio。
- 字体 `font-display: swap`，中文优先系统栈，避免 2–8MB 字体包。
- Design token 三层（primitive/semantic/component）；DTCG Format Module 2025.10。

## 6. 主要来源

- W3C WCAG 2.1 / 2.2：https://www.w3.org/TR/WCAG21/ · https://www.w3.org/TR/WCAG22/
- W3C clreq：https://www.w3.org/TR/clreq/
- GB/T 37668-2019；工信部工信厅信管函〔2021〕67 号。
- Material Design 3：https://m3.material.io/
- web.dev CLS / Fonts：https://web.dev/articles/optimize-cls
- WebAIM Contrast：https://webaim.org/articles/contrast/
- Bringhurst, *The Elements of Typographic Style*.
- Design Tokens Community Group, Format Module 2025.10.

> 完整检索日志、冲突处理与限制见 `references/99-知识更新日志.md` 与发布说明。