# 网页美化专家（webpage-beautifier）

面向**单个网页**的视觉美化与代码交付技能：双视角（资深网页/UI 设计师 + 前端工程师），先量化诊断，再给可复制配色，最后交付可直接替换的代码。

- 只做单页：不做整站架构、后端、多页面工程。
- 不破坏功能：正文、数据、表单 action/name、链接、埋点原样保留。
- 不承诺转化：只承诺方法论严谨、可量化、可追溯。

## 它能做什么

1. **五域量化诊断**：布局（L1–L6）、配色（C1–C6）、字号（F1–F6）、模块（M1–M6）、策略（S1–S3），逐项 0/50/100，域得分加权。
2. **强制配色建议**：每个角色落到可复制 `hex` + 用量 + 替换对象 + **前后对比度** + WCAG 2.1 AA 校验；另给 60-30-10 落点与行业心智提示。
3. **优先级矩阵**：P0（红线）/ P1（系统化）/ P2（体验），禁止跳过红线做动效。
4. **改码交付**：单文件 HTML（内联 CSS）或框架 diff；CSS 变量化、BEM、a11y 基线、响应式、渐进增强降级；附 R1–R7 自检、替换步骤、回退方法。
5. **可复算脚本**：对比度、色板、字号/间距/色相/断点统计、R1–R7 自检，全部只用 Python 标准库。

## 快速开始

需要 Python 3.10+（仅标准库）。在技能根目录运行：

```bash
# 1. 量化诊断（JSON + Markdown 摘要）
python scripts/quantify.py examples/before-activity-landing.html \
  --json audit.json --md audit.md

# 2. 生成结构化报告
python scripts/report.py audit.json --out report.md

# 3. 对比度 / 语义色板
python scripts/colors.py "#999999" "#f5f5f5"
python scripts/colors.py --palette "#1a56db"

# 4. R1–R7 交付自检（可与原文对比内容保留率）
python scripts/quantify.py examples/after-activity-landing.html \
  --delivery --before examples/before-activity-landing.html --json audit.json

# 5. 知识库检索
python scripts/knowledge.py query "正文 对比度 4.5"
python scripts/knowledge.py validate

# 6. 端到端演示
python scripts/demo.py
```

`demo.py` 会把问题页（29/100，6 项 P0）与优化后页（97/100，0 项 P0）的分数、对比度、色相、断点、R1–R7 结果写入 `demo-out/`。

## 目录结构

```text
webpage-beautifier/
├── SKILL.md                  # 技能入口（触发、流程、检查点、输出纪律）
├── README.md
├── PUBLISHING.md             # SkillHub / GitHub 发布指南
├── CHANGELOG.md
├── RESEARCH.md               # 阈值依据与口径更正
├── LICENSE
├── references/               # 9 篇知识库 + 检索索引
│   ├── 00-总纲与诊断框架.md
│   ├── 01-页面布局.md
│   ├── 02-配色方案.md
│   ├── 03-字体与字号规范.md
│   ├── 04-板块与模块设计原则.md
│   ├── 05-常见美化优化策略.md
│   ├── 06-代码输出规范与红线.md
│   ├── INDEX.md
│   ├── 99-知识更新日志.md
│   └── knowledge.json        # 由 knowledge.py 生成
├── scripts/                  # 量化 / 报告 / 色板 / 检索 / demo
├── templates/                # 报告模板、交付模板、tokens、页面骨架
├── examples/                 # 问题页 + 优化后页（同一内容）
├── tools/                    # build_release.py（仅构建用）
└── test-prompts.json         # 触发与边界测试
```

## 评分口径

| 域 | 权重 | 核心指标 |
|---|---|---|
| ① 页面布局 | 20% | viewport/断点、正文 max-width、间距网格、固定宽 |
| ② 配色方案 | 30% | 正文对比度、色相桶、中性骨架、token 覆盖 |
| ③ 字体字号 | 25% | 正文 ≥16px、字号档位、行长、行高 |
| ④ 板块模块 | 15% | 圆角/阴影/按钮一致、BEM、token |
| ⑤ 可维护性 | 10% | title/lang/viewport、!important/行内样式、语义标签 |

总分 = 加权和。红线项（对比度、字号、响应式、a11y）触发即 P0。

**诚实说明**：
- 16px 是工程基线（🟡），WCAG 2.1 不规定最小字号；WCAG 要求 200% 缩放可用（1.4.4）。
- 44px 触控是本技能更严基线；WCAG 2.2 AA 最低是 24×24（2.5.8），44×44 是 AAA（2.5.5）。
- 60-30-10 是经验配比（🟡），不是感知定律。
- 行业配色只作方向参考，必须结合品牌复核。
- 静态解析不含外链 CSS/伪元素/JS 注入样式，报告会标 ⚠️。

## 示例

`examples/before-activity-landing.html` 是一个刻意做坏的活动页：6 个色相、正文 12px `#999` 配 `#f5f5f5`（2.61:1）、固定宽 1200、无 viewport、表单无 label、两套 CTA。

`examples/after-activity-landing.html` 保留全部原文（字符保留率 100%）、同一表单 `action="/signup"` 与字段名，改成：token 化、正文 16px/1.7、40em 行长、3 个断点、语义标签、焦点可见、无 JS 可提交。

## 发布

- SkillHub：上传 `dist/webpage-beautifier-v1.0.0.zip`（平台白名单文件类型，不含 `LICENSE`/`.gitignore`/图片）。
- GitHub：上传 `dist/webpage-beautifier-github-v1.0.0.zip`（保留 `LICENSE`、`.gitignore`、`tools/`）。
- 构建：`python tools/build_release.py`；只校验：`--check`。详见 `PUBLISHING.md`。

## 许可

MIT，见 `LICENSE`。作者：杨汉淳。