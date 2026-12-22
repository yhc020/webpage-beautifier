#!/usr/bin/env python3
"""构建发布包：SkillHub 技能包 + GitHub 仓库包。

用法：
    python tools/build_release.py            # 校验并构建
    python tools/build_release.py --check    # 只校验

产物：
    dist/skillhub/webpage-beautifier/                  SkillHub 上传目录（平台字段 + 文件类型合规）
    dist/webpage-beautifier-v1.0.0.zip                 SkillHub / Loomy 安装包（顶层目录 webpage-beautifier/）
    dist/webpage-beautifier-github-v1.0.0.zip          GitHub 仓库包（保留 LICENSE / .gitignore / tools）
    dist/SHA256SUMS.txt

平台规则（2026-12 实测）：
  - 无扩展名文件（LICENSE、.gitignore 等）→ 400 不允许的文件类型
  - 图片（png/jpg/svg…）→ 400 不允许的文件类型，图标在网页端单独上传
  - XLSX/DOCX 不在白名单 → 成品由脚本运行时生成，包内只放 md/json/py/html/css
  - 白名单：md / txt / json / yaml / yml / csv / py / sh / html / css
  - 网页上传 zip 需 ≤3MB；单包文件数 ≤100，单文件 ≤1MB；目录层级 ≤2
  - 展示名双平台并存：SkillHub.cn 用 displayName（驼峰），WorkBuddy 开放平台用
    display_name + display_name_en（下划线）；构建时同时注入，勿手改 dist
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"

SKILLHUB_META = {
    "slug": "webpage-beautifier",
    # 展示名双写：displayName 供 SkillHub.cn（驼峰约定），
    # display_name / display_name_en 供 WorkBuddy 开放平台（下划线约定）。
    # 两个平台的必填字段并列注入，互不覆盖。
    "displayName": "网页美化专家",
    "display_name": "网页美化专家",
    "display_name_en": "Webpage Beautifier",
    "description_zh": (
        "面向单个网页的视觉美化与代码交付：五域量化诊断（布局/配色/字号/板块/策略），"
        "输出可复制 hex 配色、前后对比度与 WCAG 2.1 AA 校验、P0–P2 优先级矩阵，"
        "确认后生成可直接替换原页的完整代码（CSS 变量化、a11y 基线、响应式、不破坏功能）。"
    ),
    "description_en": (
        "Single-page visual redesign with a dual designer/engineer lens: five-domain quantified "
        "audit (layout, color, typography, components, strategy), copy-ready hex palettes with "
        "before/after WCAG 2.1 contrast checks and a P0-P2 priority matrix, then a drop-in "
        "optimized page that preserves content, forms and behavior."
    ),
    "author": "杨汉淳",
    "tags": [
        "网页美化",
        "UI设计",
        "配色方案",
        "WCAG",
        "可访问性",
        "响应式",
        "前端",
        "设计系统",
    ],
}

ALLOWED_EXTS = {".md", ".txt", ".json", ".yaml", ".yml", ".csv", ".py", ".sh", ".html", ".css"}
BLOCKED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".bmp"}
JUNK_NAMES = {".DS_Store", "Thumbs.db", ".gitignore", ".gitkeep", "desktop.ini"}

MAX_FILES = 100
MAX_FILE_SIZE = 1024 * 1024
MAX_TOTAL_SIZE = 10 * 1024 * 1024
MAX_ZIP_SIZE = 3 * 1024 * 1024
MAX_DEPTH = 2

REQUIRED_SKILL_FILES = [
    "SKILL.md",
    "README.md",
    "PUBLISHING.md",
    "CHANGELOG.md",
    "RESEARCH.md",
    "LICENSE",
    "references/00-总纲与诊断框架.md",
    "references/01-页面布局.md",
    "references/02-配色方案.md",
    "references/03-字体与字号规范.md",
    "references/04-板块与模块设计原则.md",
    "references/05-常见美化优化策略.md",
    "references/06-代码输出规范与红线.md",
    "references/INDEX.md",
    "references/99-知识更新日志.md",
    "references/knowledge.json",
    "templates/诊断报告模板.md",
    "templates/改码交付模板.md",
    "templates/tokens.css",
    "templates/优化后页面骨架.html",
    "scripts/quantify.py",
    "scripts/report.py",
    "scripts/colors.py",
    "scripts/knowledge.py",
    "scripts/demo.py",
    "examples/before-activity-landing.html",
    "examples/after-activity-landing.html",
    "test-prompts.json",
]

PACKAGE_DIRS = ["references", "templates", "examples", "scripts"]
PACKAGE_FILES = ["README.md", "PUBLISHING.md", "CHANGELOG.md", "RESEARCH.md", "test-prompts.json"]
EXCLUDE = {"dist", ".git", "__pycache__", ".venv", ".idea", ".vscode", ".loomy", "demo-out", "out"}


def fail(message: str) -> None:
    print(f"❌ {message}")
    sys.exit(1)


def split_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        fail("SKILL.md 缺少 YAML frontmatter")
    parts = text.split("---", 2)
    if len(parts) < 3:
        fail("SKILL.md frontmatter 未闭合")
    meta = yaml.safe_load(parts[1]) or {}
    body = parts[2].lstrip("\n")
    return meta, body


def yaml_scalar(value: object) -> str:
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def build_skillhub_frontmatter(meta: dict) -> str:
    name = meta.get("name")
    description = re.sub(r"\s+", " ", meta.get("description", "").strip())
    description = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", description)
    description = re.sub(r"\s+(?=[，。；：、！？])", "", description)
    description = re.sub(r"(?<=[，。；：、！？])\s+", "", description)
    version = meta.get("metadata", {}).get("version", "1.0.0")
    lines = [
        "---",
        f"name: {yaml_scalar(name)}",
        f"slug: {yaml_scalar(SKILLHUB_META['slug'])}",
        f"displayName: {yaml_scalar(SKILLHUB_META['displayName'])}",
        f"display_name: {yaml_scalar(SKILLHUB_META['display_name'])}",
        f"display_name_en: {yaml_scalar(SKILLHUB_META['display_name_en'])}",
        f"version: {yaml_scalar(version)}",
        f"description: {yaml_scalar(description)}",
        f"description_zh: {yaml_scalar(SKILLHUB_META['description_zh'])}",
        f"description_en: {yaml_scalar(SKILLHUB_META['description_en'])}",
        f"author: {yaml_scalar(SKILLHUB_META['author'])}",
        f"tags: [{', '.join(json.dumps(t, ensure_ascii=False) for t in SKILLHUB_META['tags'])}]",
        f"license: {yaml_scalar(meta.get('license', 'MIT'))}",
        "---",
    ]
    return "\n".join(lines) + "\n"


def validate(meta: dict, body: str) -> list[str]:
    problems: list[str] = []
    name = meta.get("name", "")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name or ""):
        problems.append(f"name 不符合 kebab-case：{name!r}")
    if len(name) > 64:
        problems.append("name 超过 64 字符")
    description = meta.get("description", "")
    if not description or len(description) > 1024:
        problems.append(f"description 缺失或超过 1024 字符（当前 {len(description)}）")
    if "slug" in meta or "displayName" in meta:
        problems.append("SKILL.md 不应包含 SkillHub 专有字段，构建时会自动注入")
    version = str(meta.get("metadata", {}).get("version", ""))
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        problems.append(f"metadata.version 不是 SemVer：{version!r}")
    if len(body) > 20000:
        problems.append(f"正文过长（{len(body)} 字符），建议拆分到 references/")
    for rel in REQUIRED_SKILL_FILES:
        if not (ROOT / rel).exists():
            problems.append(f"缺少文件：{rel}")
    if "<!--" in body:
        problems.append("SKILL.md 残留 HTML 注释")

    # 知识库：9 篇、索引可解析、章节数足够
    try:
        kb = json.loads((ROOT / "references" / "knowledge.json").read_text(encoding="utf-8"))
        if len(kb.get("files", {})) < 9:
            problems.append(f"knowledge.json 文件数不足：{len(kb.get('files', {}))}")
        if len(kb.get("entries", [])) < 90:
            problems.append(f"knowledge.json 章节数偏少：{len(kb.get('entries', []))}")
        for name_, meta_ in kb.get("files", {}).items():
            if not (ROOT / "references" / name_).exists():
                problems.append(f"索引引用了不存在的文件：{name_}")
    except (OSError, json.JSONDecodeError) as exc:
        problems.append(f"knowledge.json 无法解析：{exc}")

    # 测试用例 JSON
    try:
        tests = json.loads((ROOT / "test-prompts.json").read_text(encoding="utf-8"))
        if len(tests.get("prompts", [])) < 10:
            problems.append("test-prompts.json 用例少于 10 条")
    except (OSError, json.JSONDecodeError) as exc:
        problems.append(f"test-prompts.json 无法解析：{exc}")

    # 脚本必须可解析
    for path in sorted((ROOT / "scripts").glob("*.py")):
        try:
            ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            problems.append(f"脚本语法错误：{path.name} 第 {exc.lineno} 行 {exc.msg}")

    # 禁止本机绝对路径泄露
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".md", ".py", ".json", ".txt", ".html", ".css"}:
            continue
        if any(part in EXCLUDE for part in path.parts):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"[A-Za-z]:\\Users\\|/home/[a-z]", text):
            problems.append(f"疑似本机绝对路径：{path.relative_to(ROOT).as_posix()}")
    return problems


def check_skillhub_files(root: Path) -> tuple[list[str], list[Path]]:
    problems: list[str] = []
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if path.is_dir():
            if path.name == "__pycache__":
                problems.append(f"包内含缓存目录：{path.relative_to(root).as_posix()}")
            continue
        rel = path.relative_to(root).as_posix()
        if "__pycache__" in path.parts or path.suffix.lower() in {".pyc", ".pyo"}:
            problems.append(f"包内含 Python 缓存：{rel}")
            continue
        if path.name in JUNK_NAMES or path.name.startswith("."):
            problems.append(f"包内含隐藏/系统文件：{rel}（会被拒收）")
            continue
        files.append(path)
        depth = len(rel.split("/"))
        if depth > MAX_DEPTH:
            problems.append(f"目录层级超过两级：{rel}")
        suffix = path.suffix.lower()
        if not suffix:
            problems.append(f"无扩展名文件会被平台拒收：{rel}")
        elif suffix in BLOCKED_IMAGE_EXTS:
            problems.append(f"图片会被平台拒收：{rel}")
        elif suffix not in ALLOWED_EXTS:
            problems.append(f"扩展名不在白名单：{rel}（允许：{' '.join(sorted(ALLOWED_EXTS))}）")
        size = path.stat().st_size
        if size > MAX_FILE_SIZE:
            problems.append(f"单文件超过 1 MB：{rel}（{size / 1024:.0f} KB）")
    if len(files) > MAX_FILES:
        problems.append(f"文件数超过 {MAX_FILES}：{len(files)}")
    total = sum(p.stat().st_size for p in files)
    if total > MAX_TOTAL_SIZE:
        problems.append(f"包总体积超过 10 MB：{total / 1024 / 1024:.2f} MB")
    return problems, files


def purge(path: Path) -> None:
    if not path.exists():
        return
    for child in sorted(path.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        try:
            child.rmdir() if child.is_dir() and not any(child.iterdir()) else child.unlink()
        except OSError:
            pass
    try:
        path.rmdir()
    except OSError:
        pass


def copy_tree(dst: Path) -> None:
    for name in PACKAGE_DIRS:
        src = ROOT / name
        if not src.exists():
            fail(f"缺少目录：{name}")
        shutil.copytree(src, dst / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
    for name in PACKAGE_FILES:
        src = ROOT / name
        if src.exists():
            shutil.copy2(src, dst / name)

    license_src = ROOT / "LICENSE"
    if not license_src.exists():
        fail("缺少 LICENSE")
    text = license_src.read_text(encoding="utf-8").strip()
    (dst / "LICENSE.md").write_text(
        "# 许可协议\n\n本技能以 MIT 许可证发布，可自由使用、修改与再分发，请保留版权声明。\n\n"
        "```text\n" + text + "\n```\n",
        encoding="utf-8",
    )


def write_zip(source: Path, target: Path, arc_root: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(source.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                arc = Path(arc_root) / path.relative_to(source)
                zf.write(path, arc.as_posix())


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build() -> None:
    text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    meta, body = split_frontmatter(text)
    problems = validate(meta, body)
    if problems:
        for item in problems:
            print(f"❌ {item}")
        sys.exit(1)
    print("✅ SKILL.md 与脚本校验通过")

    purge(DIST)
    skillhub_dir = DIST / "skillhub" / "webpage-beautifier"
    skillhub_dir.mkdir(parents=True, exist_ok=True)

    frontmatter = build_skillhub_frontmatter(meta)
    (skillhub_dir / "SKILL.md").write_text(frontmatter + body, encoding="utf-8")
    copy_tree(skillhub_dir)

    injected, _ = split_frontmatter((skillhub_dir / "SKILL.md").read_text(encoding="utf-8"))
    for key in ("slug", "version", "displayName", "display_name", "display_name_en",
                "description", "description_zh", "description_en", "author", "tags", "license"):
        if not injected.get(key):
            fail(f"注入后缺少平台必填字段：{key}")

    file_problems, files = check_skillhub_files(skillhub_dir)
    if file_problems:
        for item in file_problems:
            print(f"❌ {item}")
        sys.exit(1)
    print(f"✅ 文件类型校验通过（{len(files)} 个文件，均为平台白名单后缀）")

    version = str(meta.get("metadata", {}).get("version", "1.0.0"))
    common_zip = DIST / f"webpage-beautifier-v{version}.zip"
    write_zip(skillhub_dir, common_zip, "webpage-beautifier")

    zip_size = common_zip.stat().st_size
    if zip_size > MAX_ZIP_SIZE:
        fail(f"SkillHub 上传包超过 3 MB：{zip_size / 1024 / 1024:.2f} MB")

    github_dir = DIST / "github" / "webpage-beautifier"
    github_dir.mkdir(parents=True)
    for item in ROOT.iterdir():
        if item.name in EXCLUDE:
            continue
        if item.is_dir():
            shutil.copytree(item, github_dir / item.name,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(item, github_dir / item.name)
    github_zip = DIST / f"webpage-beautifier-github-v{version}.zip"
    write_zip(github_dir, github_zip, "webpage-beautifier")

    sums = DIST / "SHA256SUMS.txt"
    lines = [f"{sha256(p)}  {p.name}" for p in (common_zip, github_zip)]
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("\nSkillHub 包内文件：")
    for path in files:
        print(f"  {path.relative_to(skillhub_dir).as_posix():<52} {path.stat().st_size / 1024:>6.1f} KB")

    print("\n产物：")
    for path in (skillhub_dir, common_zip, github_zip, sums):
        size = path.stat().st_size if path.is_file() else sum(
            f.stat().st_size for f in path.rglob("*") if f.is_file())
        print(f"  {path.relative_to(ROOT)}  ({size / 1024:.1f} KB)")
    print(f"\nSkillHub 包：{len(files)} 个文件，zip {zip_size / 1024:.1f} KB（上限 3 MB）")


def main() -> int:
    parser = argparse.ArgumentParser(description="构建 SkillHub / GitHub 发布包")
    parser.add_argument("--check", action="store_true", help="只校验，不生成 dist")
    args = parser.parse_args()
    if args.check:
        meta, body = split_frontmatter((ROOT / "SKILL.md").read_text(encoding="utf-8"))
        problems = validate(meta, body)
        if problems:
            for item in problems:
                print(f"❌ {item}")
            return 1
        print("✅ 校验通过")
        return 0
    build()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())