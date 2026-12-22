# Changelog

All notable changes to this skill are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/) and SemVer.

## [1.0.0] - 2026-12-12

### Added

- **五域诊断框架**：布局（L1–L6）、配色（C1–C6）、字号（F1–F6）、模块（M1–M6）、策略（S1–S3），逐项 0/50/100，域得分加权，总分 = 布局 20% + 配色 30% + 字号 25% + 模块 15% + 策略 10%。
- **结构化报告**：总览、五域分项、前后量化对比表、P0/P1/P2 矩阵、待确认、复现口径。
- **强制配色建议**：每个角色给出可复制 `hex`、用量、替换对象、调整前/后对比度、WCAG 等级；附 `:root` token 块与 60-30-10 落点。
- **改码交付**：单文件 HTML / 框架 diff 两种形态；R1–R7 红线；改动摘要、替换步骤、回退方法、待人工复核项。
- **量化脚本**（Python 标准库）：
  - `quantify.py`：CSS/HTML 静态解析，颜色、对比度对、字号档位、间距网格、断点、固定宽、alt/label/lang、token 覆盖率、五域评分、P0–P2。
  - `report.py`：由审计 JSON 生成 Markdown 报告。
  - `colors.py`：颜色解析、WCAG 对比度、语义色板生成（自动压暗至 4.5:1 / 3:1）。
  - `knowledge.py`：知识库索引、检索、追加、校验。
  - `demo.py`：问题页 → 报告 → 优化后页 → R1–R7 对比。
- **知识库 9 篇**：总纲、布局、配色、字号、模块、策略、代码规范、INDEX、更新日志；107 个检索章节。
- **模板 4 个**：诊断报告、改码交付、tokens.css、优化后页面骨架。
- **示例 2 个**：同一内容的问题页与优化后页；优化后字符保留率 100%，R1–R7 全绿。
- **发布工具**：`tools/build_release.py` 构建 SkillHub 包（白名单、≤2 级、≤3MB）与 GitHub 包（保留 LICENSE/.gitignore/tools）。

### Changed

- 附件初稿中的「中文行长 40–60 字」按 W3C clreq 校正为 **24–40 字、上限 48 字**；「45–75」保留给西文（Bringhurst）。
- 「最小正文 ≥16px」明确为**本技能工程基线（🟡）**，不冒充 WCAG 规定；WCAG 只要求 200% 缩放可用（1.4.4）。
- 「触控 ≥44px」注明 WCAG 2.2 AA 为 24×24（2.5.8），44×44 为 AAA（2.5.5）/ GB/T 37668 三级；本技能取更严的 44。
- 「60-30-10」注明为室内设计经验配比，非实验定律（🟡）。
- 配色示例中的对比度按公式复算：`#1f2933`/白 = **14.76:1**（非 15.3），`#5b6b7b`/白 = 5.48:1；报告改用 `#5a6573`/白 = 5.93:1。
- 对比度公式注明 0.04045 勘误；8bit 结果与 0.03928 一致。

### Fixed

- 发布包 frontmatter 展示名：WorkBuddy 开放平台要求的 `display_name` / `display_name_en` 现与 SkillHub.cn 的 `displayName` 并列注入，修复上传到 WorkBuddy 开放平台时报「缺少 Skill 中文/英文展示名」的解析失败。
- 量化脚本对 CSS 变量、`clamp()`、祖先背景的解析；避免把 `var(--text-3xl)` 误读为 `-3px`。
- `!important` 统计排除 `prefers-reduced-motion` 降级块，避免把无障碍写法误判为样式混乱。
- 焦点环（`0 0 0 3px`）不计入阴影种类；按钮 hover 态不计入按钮底色种类。

### Known limits

- 只解析单文件内联 CSS；外链 CSS、伪元素、JS 注入样式不纳入，报告标 ⚠️。
- 对比度按「规则自身背景 > 祖先选择器 > body」近似；渐变/图片背景无法准确复算。
- 行长为 `max-width ÷ 字号` 估算，未计字距与标点挤压。
- 行业配色、品牌合规、法律声明需人工复核（🟡/🔴）。