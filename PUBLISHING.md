# 发布指南（SkillHub / GitHub）

本文件说明如何把「网页美化专家」发布到 SkillHub.cn 与 GitHub。发布前先跑构建脚本，它会校验结构、文件类型并生成两套包。

## 1. 发布前检查

```bash
python scripts/knowledge.py validate
python scripts/demo.py
python tools/build_release.py --check
python tools/build_release.py
```

确认：

- [ ] `SKILL.md` 的 `name` 与目录名一致（`webpage-beautifier`）
- [ ] `description` ≤1024 字符，含中文触发词与「不用于」边界
- [ ] `metadata.version` 为 SemVer（当前 `1.0.0`）
- [ ] `references/` 9 篇齐全，`knowledge.json` 已重建
- [ ] `templates/` 4 个、`examples/` 2 个、`scripts/` 5 个齐全
- [ ] `demo.py` 返回 0（R1–R7 全绿）
- [ ] 上传包内**没有无扩展名文件**（`LICENSE`、`.gitignore`）**和图片**
- [ ] 上传包目录层级 ≤ 两级，zip ≤ 3 MB，单文件 ≤ 1 MB，文件数 ≤ 100
- [ ] 无真实机构数据、个人信息、密钥、本机绝对路径
- [ ] `README.md` 中的 GitHub 地址已替换为实际仓库
- [ ] `LICENSE` 版权人确认

构建产物：

```text
dist/
├── skillhub/webpage-beautifier/                     # 平台文件类型合规，可直接发布
├── webpage-beautifier-v1.0.0.zip                    # 上传 SkillHub（顶层目录 webpage-beautifier/）
├── webpage-beautifier-github-v1.0.0.zip             # GitHub 仓库包（保留 LICENSE / .gitignore / tools）
└── SHA256SUMS.txt
```

## 2. SkillHub.cn

### 2.0 文件类型规则（最容易踩的坑）

平台只接受白名单扩展名，无扩展名文件和图片一律拒收。

| 会被拒收 | 报错 | 处理 |
|---|---|---|
| `LICENSE`、`.gitignore`、`.nojekyll` | `400 不允许的文件类型: LICENSE` | 移出包外，或改名 `LICENSE.md` |
| `png / jpg / jpeg / gif / svg / webp / ico` | 同上 | 包内不放图；图标在网页端单独上传 |
| `zip` / `.skill` / 打包产物 | 同上 | 打包产物放在技能目录之外 |
| 自定义后缀（`.lock`、`.xlsx`、`.docx`） | 同上 | 改为 `.csv` / `.md` / `.json`；成品由脚本运行时生成 |
| 无扩展名隐藏文件、`__pycache__`、`.DS_Store` | 同上或解析失败 | 构建前清掉 |

白名单（实测可过）：`.md` `.txt` `.json` `.yaml` `.yml` `.csv` `.py` `.sh` `.html` `.css`。

> 本技能**不在包内放图片/XLSX/DOCX**。示例页的插画用内联 SVG，报告与审计结果由脚本运行时生成。

此外：网页上传 zip ≤ 3 MB；单文件 ≤ 1 MB；文件数 ≤ 100；目录层级不超过两级（`根/SKILL.md` 与 `根/子目录/文件`）。

> `skillhub publish --dry-run` 只校验 frontmatter，**不校验文件类型**；dry-run 通过不代表能发成功。

### 2.1 为什么需要单独构建

Agent Skills 标准只允许 `name`、`description`、`license`、`compatibility`、`metadata`、`allowed-tools` 六个字段；claude.ai 上传遇到其它字段会报错。SkillHub 则要求 `slug`、`version`、`displayName`、`description_zh`、`description_en`、`author`、`tags`。

**WorkBuddy 开放平台与 SkillHub.cn 的展示名字段不同**：WorkBuddy 要求 `display_name`（中文）和 `display_name_en`（英文），均为下划线命名；SkillHub.cn 要求驼峰 `displayName`，且其文档明确提示写成 `display_name` 会报错。两者是不同平台，字段不能互相替换，因此构建脚本**三者并列注入**，同一个包可同时投两个平台。

因此仓库里的 `SKILL.md` 保持标准字段，`tools/build_release.py` 在构建时把平台字段注入 `dist/skillhub/webpage-beautifier/SKILL.md`。**不要手改 dist 里的文件**，改源文件后重新构建。

> 构建环境：`tools/build_release.py` 依赖 PyYAML（`import yaml`）。若报 `ModuleNotFoundError: No module named 'yaml'`，换用已安装该包的解释器，或先执行 `pip install pyyaml`。

### 2.2 平台必填字段

| 字段 | 值 |
|---|---|
| `name` | `webpage-beautifier` |
| `slug` | `webpage-beautifier` |
| `displayName` | `网页美化专家`（SkillHub.cn） |
| `display_name` | `网页美化专家`（WorkBuddy 开放平台） |
| `display_name_en` | `Webpage Beautifier`（WorkBuddy 开放平台） |
| `version` | `1.0.0` |
| `description` | 见 SKILL.md（≤1024 字符） |
| `description_zh` | 单网页视觉美化与代码交付（构建脚本内置） |
| `description_en` | Single-page visual redesign with quantified audits（构建脚本内置） |
| `author` | `杨汉淳` |
| `tags` | 行内数组：网页美化、UI设计、配色方案、WCAG、可访问性、响应式、前端、设计系统 |

> **投 WorkBuddy 开放平台**：同样上传 `dist/webpage-beautifier-v1.0.0.zip`。包的 frontmatter 已同时含 `displayName`（SkillHub.cn）与 `display_name` / `display_name_en`（WorkBuddy），无需另做一版。若仍提示缺字段，先核对产物：`unzip -p dist/webpage-beautifier-v1.0.0.zip webpage-beautifier/SKILL.md | head -15`。

### 2.3 路径 A：网页上传（推荐，最稳）

1. 打开 [skillhub.cn](https://skillhub.cn)，登录后点「发布 Skill」。
2. 上传 `dist/webpage-beautifier-v1.0.0.zip`（**不要传 GitHub 包**，含 `LICENSE`/`.gitignore` 会被拒）。
3. 逐项填写表单（用 `description_zh`，不要把给 AI 看的 `description` 当市场简介）：

| 平台字段 | 取值 |
|---|---|
| Slug | `webpage-beautifier` |
| 显示名称 | `网页美化专家` |
| 图标 | 平台预设图标任选（建议蓝/靛色系） |
| 描述 | 单网页五域量化诊断、可复制 hex 配色与 WCAG 对比度校验，确认后交付可直接替换的优化代码 |
| 版本号 | `1.0.0` |
| 变更说明 | 首次发布：五域 0/50/100 诊断、配色 hex+前后对比度、P0–P2、R1–R7 交付自检、量化脚本与示例 |

4. 提交后等审核（通常 1–3 个工作日）。
5. 审核通过后去「技能列表」手动点「上架」，否则搜不到。

### 2.4 路径 B：官方 CLI（可选）

```bash
skillhub --help   # 输出中应包含 publish

skillhub login --key "$SKILLHUB_KEY" --host "https://api.skillhub.cn"
skillhub auth whoami

skillhub publish dist/skillhub/webpage-beautifier --dry-run
```

看到 `✓ Dry-run passed` 再正式发布：

```bash
skillhub publish dist/skillhub/webpage-beautifier \
  --changelog "首次发布：网页美化专家 v1.0.0"
```

发布成功后：记录 `skillId` 与版本；审核通过后手动上架；检查标签是否生效；用
`skillhub install webpage-beautifier --dir <临时目录>` 验证安装。

> 不要把 API Key 写进仓库或截图。

### 2.5 版本迭代

1. 修改源文件，更新 `CHANGELOG.md`。
2. 升 `SKILL.md` 的 `metadata.version`（patch/minor/major）。
3. 重新构建、`--dry-run`。
4. 同一 slug 发布，写清 changelog；不要重复发布同一版本。

### 2.6 知识库更新流程

1. 修改 `references/*.md`，在 `99-知识更新日志.md` 追加来源/日期/置信度。
2. 运行 `python scripts/knowledge.py index` 重建 `knowledge.json`。
3. 运行 `python scripts/knowledge.py validate`。
4. `python scripts/demo.py` + `python tools/build_release.py` 重新构建。

## 3. GitHub

### 3.1 创建仓库

```bash
git init
git add .
git commit -m "feat: webpage-beautifier v1.0.0"
git branch -M main
git remote add origin https://github.com/你的用户名/webpage-beautifier.git
git push -u origin main
```

建议设置：

- About：一句话简介 + topics：`agent-skills`、`claude-skills`、`web-design`、`ui-design`、`wcag`、`accessibility`、`css`、`design-tokens`。
- Releases：tag `v1.0.0`，上传两个 zip 与 `SHA256SUMS.txt`。
- LICENSE：MIT（已在仓库）。
- 不提交 `dist/`、`demo-out/`（已在 `.gitignore`），发布包放 Release 附件。

### 3.2 仓库结构约定

- 仓库根目录就是技能目录：`SKILL.md` 在根，`references/`、`templates/`、`scripts/`、`examples/` 平级。
- `tools/` 只用于构建，不属于运行时依赖。
- 引用保持一层：`SKILL.md` → `references/` / `templates/`，最多两级目录。
- 不提交 `__pycache__`、`.venv`、本机路径、真实机构数据。

## 4. 版本与变更

语义化版本：

- **patch**：措辞、错别字、模板小修。
- **minor**：新增参考/脚本/模板、阈值或口径更新。
- **major**：调整任务路由、改变评分口径、删除模板。

`CHANGELOG.md` 按版本记录：新增、变更、修复、移除。

## 5. 发布前实测

```bash
python scripts/knowledge.py validate
python scripts/demo.py
python tools/build_release.py
```

预期：

- 知识库 9 文件 / 100+ 章节，校验通过；
- demo 输出问题页 29 → 优化后 97，R1–R7 全绿；
- 构建脚本输出文件清单，无阻断项，zip ≤3 MB；
- `dist/skillhub/` 下无 `LICENSE`/`.gitignore`/图片/无后缀文件。

## 6. 发布后核对

- [ ] SkillHub 详情页标题、简介、标签、版本正确
- [ ] 安装后能被触发（说「这个页面太花了，帮我美化」「正文对比度不够」）
- [ ] 模板路径可读，脚本可执行（`python scripts/demo.py`）
- [ ] GitHub Release 附件可下载，SHA256 一致
- [ ] README 中的链接、命令可直接复制运行
- [ ] 没有泄露个人信息、机构内部数据或密钥

## 7. 常见问题

| 问题 | 原因 | 处理 |
|---|---|---|
| `SKILL_MD_FRONTMATTER_MISSING` | 缺 `description_zh`/`description_en`/`author`/`version` | 用构建产物，不手写 |
| SkillHub.cn 报 `缺少 displayName` | 未注入驼峰字段 | 用构建产物，脚本已注入 `displayName` |
| WorkBuddy 报 `缺少 display_name` / `display_name_en` | 只有驼峰 `displayName`，缺下划线字段 | 用 v1.0.0+ 构建脚本重建，三方展示名并列注入 |
| slug 冲突 | 已被占用 | 换 slug 并同步所有引用 |
| 标签为空 | `tags` 写成块列表 | 用行内数组，发布后核对 |
| 400 不允许的文件类型 | 包内含 xlsx/docx/LICENSE/图片 | 只放 md/json/py/html/css |
| claude.ai 报未知字段 | 把 SkillHub 字段写进源 `SKILL.md` | 源文件只保留标准字段 |
| 版本 409 | 版本未递增 | 升 `metadata.version` 后重建 |
| 脚本找不到文件 | 未在仓库根目录运行 | `cd webpage-beautifier` 后执行 |
| 报告对比度与工具不一致 | 四舍五入/阈值不同 | 用 `colors.py` 复算，按 WCAG 不四舍五入 |