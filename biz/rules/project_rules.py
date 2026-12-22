"""项目审查规则加载与自动发现。

规则来源（按优先级从低到高合并）：
1. 全局配置文件 `conf/project_rules.yml`（或规则目录 `_all.yml` / `default.yml`）中的 `defaults`；
2. 全局配置中 `projects.<project>` 的项目覆盖；
3. 规则目录下按项目名发现的 `<project>.yml` / `<project>.yaml` / `<project>.json`；
4. 规则目录下按项目名发现的术语表 `<project>.xlsx` / `<project>.xls` / `<project>.csv`
   以及配置中 `term_glossary` 指定的 xlsx 术语表。

只依赖标准库；仅当环境装有 PyYAML 时支持 YAML 规则文件。
"""
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .chinese_compliance import check_chinese_compliance, normalize_compliance_config
from .term_rules import (
    TermRule,
    check_term_rules,
    load_terms_from_xlsx,
    parse_simple_term_rules,
)

try:  # 可选依赖
    import yaml as _yaml  # type: ignore
except Exception:  # pragma: no cover - 环境可能没有安装 PyYAML
    _yaml = None

RULE_CONFIG_FILENAME = "project_rules.yml"
RULE_CONFIG_ALT_FILENAMES = ("project_rules.yaml", "project_rules.json")
DEFAULT_RULES_DIRNAME = "project_rules"
_TERM_GLOSSARY_EXTS = (".xlsx", ".xls", ".csv")
_PROJECT_FILE_EXTS = (".yml", ".yaml", ".json")


class ProjectRulesError(Exception):
    """项目规则配置或加载出错。"""


@dataclass
class ProjectRules:
    """某个项目最终生效的审查规则（合并结果）。"""

    project_name: str
    enabled: bool = True
    chinese_compliance: Dict[str, Any] = field(default_factory=lambda: normalize_compliance_config(False))
    terms: List[TermRule] = field(default_factory=list)
    extra_prompt: str = ""
    config: Dict[str, Any] = field(default_factory=dict)
    sources: List[str] = field(default_factory=list)

    @property
    def has_terms(self) -> bool:
        return bool(self.terms)

    @property
    def has_chinese_compliance(self) -> bool:
        return bool(self.chinese_compliance.get("enabled"))

    @property
    def is_empty(self) -> bool:
        return not self.has_terms and not self.has_chinese_compliance and not self.extra_prompt

    def summary(self) -> Dict[str, Any]:
        return {
            "project": self.project_name,
            "enabled": self.enabled and not self.is_empty,
            "term_rules": len(self.terms),
            "term_wrong_names": sum(len(t.wrong_names) for t in self.terms),
            "chinese_compliance": bool(self.chinese_compliance.get("enabled")),
            "chinese_checks": list(self.chinese_compliance.get("checks") or []),
            "extra_prompt": bool(self.extra_prompt),
            "sources": list(self.sources),
        }

    def to_dict(self) -> Dict[str, Any]:
        data = self.summary()
        data["terms"] = [t.to_dict() for t in self.terms]
        data["extra_prompt_text"] = self.extra_prompt
        return data


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def default_rules_dir() -> Path:
    """默认项目规则目录：`<仓库根>/conf/project_rules`。"""
    return _repo_root() / "conf" / DEFAULT_RULES_DIRNAME


def _conf_dir() -> Path:
    return _repo_root() / "conf"


def _slugify_project(name: str) -> str:
    """把项目名规范成可用于文件名的 slug 或直接返回原名。"""
    raw = str(name or "").strip()
    if not raw:
        return ""
    # 只处理路径分隔符与空白，保留中文/英文原名
    slug = raw.split("/")[-1].split("\\")[-1]
    slug = re.sub(r"\s+", "-", slug).strip(".-")
    return slug


def _project_name_variants(project_name: str) -> List[str]:
    """生成用于匹配规则文件的项目名候选（原样、末段、去空白等）。"""
    raw = str(project_name or "").strip()
    variants: List[str] = []
    if not raw:
        return variants
    candidates = [raw, raw.split("/")[-1], raw.split("\\")[-1]]
    for candidate in candidates:
        candidate = candidate.strip()
        if candidate and candidate not in variants:
            variants.append(candidate)
        slug = _slugify_project(candidate)
        if slug and slug not in variants:
            variants.append(slug)
        lower = candidate.lower()
        if lower and lower not in variants:
            variants.append(lower)
    return variants


def _read_structured_file(path: Path) -> Dict[str, Any]:
    """读取 yml/yaml/json 规则文件为 dict。"""
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8-sig")
    if not text.strip():
        return {}
    suffix = path.suffix.lower()
    try:
        if suffix == ".json":
            data = json.loads(text)
        else:
            if _yaml is None:
                raise ProjectRulesError(
                    f"读取 {path} 需要 PyYAML；请安装 pyyaml，或改用 .json 规则文件"
                )
            data = _yaml.safe_load(text)
    except ProjectRulesError:
        raise
    except Exception as e:
        raise ProjectRulesError(f"解析规则文件失败: {path}: {e}") from e
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ProjectRulesError(f"规则文件顶层必须是键值字典: {path}")
    return data


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on", "enabled", "enable")
    return default


def _flatten_terms(value: Any, source: str = "") -> List[TermRule]:
    """把配置里的 term_rules 解析为 TermRule 列表。

    支持：
    - 字符串列表：`错误叫法 => 正确叫法`
    - 多行字符串
    - 字典：`{wrong: '计策点', correct: '文化值'}` / `{wrong: [...], correct: ...}`
    - 字典映射：`{'计策点': '文化值', ...}`
    """
    if not value:
        return []
    rules: List[TermRule] = []
    if isinstance(value, str):
        rules.extend(parse_simple_term_rules(value, source=source))
        return rules
    if isinstance(value, dict):
        # 单个规则字典或 错误->正确 映射
        if any(k in value for k in ("wrong", "wrong_names", "old", "old_names", "from", "error")):
            wrong_raw = value.get("wrong", value.get("wrong_names", value.get("old",
                        value.get("old_names", value.get("from", value.get("error"))))))
            correct_raw = value.get("correct", value.get("correct_names",
                           value.get("right", value.get("new", value.get("to", value.get("concept"))))))
            if isinstance(wrong_raw, str):
                wrong_names = [p.strip() for p in re.split(r"[/、,，]", wrong_raw) if p.strip()]
            elif isinstance(wrong_raw, (list, tuple, set)):
                wrong_names = [str(p).strip() for p in wrong_raw if str(p).strip()]
            else:
                wrong_names = []
            if isinstance(correct_raw, str):
                correct_names = [p.strip() for p in correct_raw.split("/") if p.strip()]
            elif isinstance(correct_raw, (list, tuple, set)):
                correct_names = [str(p).strip() for p in correct_raw if str(p).strip()]
            else:
                correct_names = []
            if wrong_names and correct_names:
                rules.append(TermRule(
                    concept=correct_names[0],
                    correct_names=correct_names,
                    wrong_names=[w for w in wrong_names if w not in correct_names],
                    meaning=str(value.get("meaning", value.get("note", "")) or ""),
                    source=source,
                ))
            return rules
        # 映射 {wrong: correct}
        for wrong, correct in value.items():
            wrong_names = [p.strip() for p in re.split(r"[/、,，]", str(wrong)) if p.strip()]
            correct_names = [p.strip() for p in str(correct).split("/") if p.strip()]
            if wrong_names and correct_names:
                rules.append(TermRule(
                    concept=correct_names[0],
                    correct_names=correct_names,
                    wrong_names=[w for w in wrong_names if w not in correct_names],
                    source=source,
                ))
        return rules
    if isinstance(value, (list, tuple)):
        for item in value:
            rules.extend(_flatten_terms(item, source=source))
        return rules
    return rules


def _resolve_path(raw: Any, base_dirs: Sequence[Path]) -> Optional[Path]:
    """把配置里的路径解析到实际存在的文件（相对路径按 base_dirs 依次尝试）。"""
    if not raw:
        return None
    text = str(raw).strip()
    if not text:
        return None
    p = Path(text)
    if p.is_absolute():
        return p if p.is_file() else None
    for base in base_dirs:
        candidate = base / p
        if candidate.is_file():
            return candidate
    # 最后尝试仓库根目录
    candidate = _repo_root() / p
    return candidate if candidate.is_file() else None


def _load_glossary_file(path: Path) -> List[TermRule]:
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        return load_terms_from_xlsx(str(path))
    if suffix == ".xls":
        return _load_terms_from_xls(str(path))
    if suffix == ".csv":
        return _load_terms_from_csv(path)
    return []


def _load_terms_from_xls(file_path: str) -> List[TermRule]:
    try:
        import xlrd  # type: ignore
    except ImportError as e:
        raise ProjectRulesError("读取 .xls 术语表需要安装 xlrd") from e
    book = xlrd.open_workbook(file_path)
    sheet = book.sheet_by_index(0)
    rules: List[TermRule] = []
    for row_idx in range(sheet.nrows):
        row = [sheet.cell_value(row_idx, c) for c in range(min(2, sheet.ncols))]
        if len(row) < 2:
            continue
        concept = text_or_empty = str(row[0] or "").strip()
        meaning = str(row[1] or "").strip()
        if not concept or not meaning:
            continue
        if concept == "概念" or meaning.startswith("含义"):
            continue
        if concept.startswith("以下只提及") or concept.startswith("对部分概念"):
            continue
        from .term_rules import _split_correct_names, extract_wrong_names_from_meaning, _clean_name
        correct_names = _split_correct_names(_clean_name(concept))
        if not correct_names:
            continue
        wrong_names = [w for w in extract_wrong_names_from_meaning(_clean_name(meaning))
                       if w not in correct_names]
        rules.append(TermRule(
            concept=correct_names[0],
            correct_names=correct_names,
            wrong_names=wrong_names,
            meaning=_clean_name(meaning),
            source=f"{Path(file_path).name}:{sheet.name}",
        ))
    return rules


def _load_terms_from_csv(path: Path) -> List[TermRule]:
    import csv
    rules: List[TermRule] = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        for row in reader:
            cells = [str(c or "").strip() for c in row]
            if not any(cells) or cells[0].startswith("#"):
                continue
            # 兼容单列简单规则 `错误叫法 => 正确叫法 | 备注`
            if len(cells) == 1 or (len(cells) >= 2 and not cells[1]):
                for op in ("=>", "->", "→", "="):
                    if op in cells[0]:
                        rules.extend(parse_simple_term_rules([cells[0]], source=path.name))
                        break
                continue
            if len(cells) < 2:
                continue
            wrong_name = cells[0]
            correct_name = cells[1]
            if not wrong_name or not correct_name:
                continue
            if wrong_name.lower() in ("wrong", "错误叫法", "旧称"):
                continue
            correct_names = [p.strip() for p in correct_name.split("/") if p.strip()]
            wrong_names = [p.strip() for p in re.split(r"[/、,，]", wrong_name) if p.strip()]
            if correct_names and wrong_names:
                rules.append(TermRule(
                    concept=correct_names[0],
                    correct_names=correct_names,
                    wrong_names=[w for w in wrong_names if w not in correct_names],
                    source=path.name,
                ))
    return rules


def _discover_project_files(rules_dir: Path, project_name: str) -> List[Path]:
    if not rules_dir or not rules_dir.is_dir():
        return []
    found: List[Path] = []
    for variant in _project_name_variants(project_name):
        for ext in _PROJECT_FILE_EXTS:
            candidate = rules_dir / f"{variant}{ext}"
            if candidate.is_file() and candidate not in found:
                found.append(candidate)
        # 大小写不敏感的匹配（Windows/Linux 行为统一）
        try:
            lower_variant = variant.lower()
            for child in rules_dir.iterdir():
                if not child.is_file():
                    continue
                if child.stem.lower() == lower_variant and child.suffix.lower() in _PROJECT_FILE_EXTS:
                    if child not in found:
                        found.append(child)
        except OSError:
            pass
    return found


def _discover_glossary_files(rules_dir: Path, project_name: str) -> List[Path]:
    if not rules_dir or not rules_dir.is_dir():
        return []
    found: List[Path] = []
    for variant in _project_name_variants(project_name):
        for ext in _TERM_GLOSSARY_EXTS:
            candidate = rules_dir / f"{variant}{ext}"
            if candidate.is_file() and candidate not in found:
                found.append(candidate)
    # 兼容常见命名：<project>_terms.xlsx / 术语表_<project>.xlsx
    for child in rules_dir.iterdir():
        if not child.is_file() or child.suffix.lower() not in _TERM_GLOSSARY_EXTS:
            continue
        stem = child.stem.lower()
        for variant in _project_name_variants(project_name):
            lv = variant.lower()
            if lv and (stem == f"{lv}_terms" or stem == f"{lv}_glossary" or stem.endswith(f"_{lv}")):
                if child not in found:
                    found.append(child)
    return found


def _merge_config(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """浅合并项目配置：默认配置被项目配置覆盖；term_rules 列表取覆盖值（不追加）。"""
    merged = dict(base or {})
    for key, value in (override or {}).items():
        if key in ("term_rules", "term_glossary", "term_glossaries") and value:
            merged[key] = value
        elif key == "chinese_compliance" and isinstance(value, dict) and isinstance(merged.get(key), dict):
            sub = dict(merged[key])
            sub.update(value)
            merged[key] = sub
        else:
            merged[key] = value
    return merged


def load_project_rules(project_name: str, rules_dir: Optional[Path] = None,
                       global_config: Optional[Dict[str, Any]] = None,
                       conf_dir: Optional[Path] = None) -> ProjectRules:
    """加载并合并某项目的规则；找不到任何规则时返回 empty（enabled=False）对象。"""
    name = str(project_name or "").strip()
    rules_path = Path(rules_dir) if rules_dir else default_rules_dir()
    conf_path = Path(conf_dir) if conf_dir else _conf_dir()
    sources: List[str] = []

    # 全局配置
    global_cfg: Dict[str, Any] = {}
    if global_config is not None:
        global_cfg = dict(global_config)
    else:
        for filename in (RULE_CONFIG_FILENAME,) + RULE_CONFIG_ALT_FILENAMES:
            candidate = conf_path / filename
            if candidate.is_file():
                global_cfg = _read_structured_file(candidate)
                sources.append(str(candidate))
                break
    if global_cfg and global_cfg.get("rules_dir"):
        configured_dir = _resolve_path(global_cfg.get("rules_dir"), [conf_path, _repo_root()])
        if configured_dir and configured_dir.is_dir():
            rules_path = configured_dir

    defaults_cfg = global_cfg.get("defaults") or {}
    if not isinstance(defaults_cfg, dict):
        defaults_cfg = {}
    merged_cfg = dict(defaults_cfg)

    # 全局 defaults 里可能包含默认术语表/规则文件
    projects_map = global_cfg.get("projects") or global_cfg.get("project_rules") or {}
    if isinstance(projects_map, dict) and name:
        for key in _project_name_variants(name):
            proj_cfg = projects_map.get(key)
            if isinstance(proj_cfg, dict):
                merged_cfg = _merge_config(merged_cfg, proj_cfg)
                sources.append(f"{RULE_CONFIG_FILENAME}:{key}")
                break

    # 项目独立规则文件
    for file_path in _discover_project_files(rules_path, name):
        file_cfg = _read_structured_file(file_path)
        if file_cfg:
            merged_cfg = _merge_config(merged_cfg, file_cfg)
            sources.append(str(file_path))

    enabled = _as_bool(merged_cfg.get("enabled"), True)
    chinese_cfg = normalize_compliance_config(merged_cfg.get("chinese_compliance", False))
    extra_prompt = str(merged_cfg.get("extra_prompt", "") or "").strip()

    terms: List[TermRule] = []
    seen_keys: set = set()

    def add_terms(new_terms: Iterable[TermRule]) -> None:
        for rule in new_terms:
            key = (rule.concept, tuple(rule.correct_names), tuple(rule.wrong_names))
            if rule.wrong_names and key not in seen_keys:
                seen_keys.add(key)
                terms.append(rule)

    add_terms(_flatten_terms(merged_cfg.get("term_rules"), source=name))

    # 术语表：显式配置 + 自动发现
    glossary_paths: List[Path] = []
    glossaries_cfg = merged_cfg.get("term_glossary") or merged_cfg.get("term_glossaries")
    if isinstance(glossaries_cfg, str):
        glossaries_cfg = [glossaries_cfg]
    if isinstance(glossaries_cfg, (list, tuple)):
        for raw in glossaries_cfg:
            resolved = _resolve_path(raw, [rules_path, conf_path, _repo_root()])
            if resolved and resolved not in glossary_paths:
                glossary_paths.append(resolved)
    for discovered in _discover_glossary_files(rules_path, name):
        if discovered not in glossary_paths:
            glossary_paths.append(discovered)
    for glossary in glossary_paths:
        add_terms(_load_glossary_file(glossary))
        sources.append(str(glossary))

    return ProjectRules(
        project_name=name,
        enabled=enabled,
        chinese_compliance=chinese_cfg,
        terms=terms,
        extra_prompt=extra_prompt,
        config=merged_cfg,
        sources=sources,
    )


def find_project_rules(project_name: str, rules_dir: Optional[Path] = None,
                       conf_dir: Optional[Path] = None) -> Optional[ProjectRules]:
    """查找项目规则；没有为该项目的配置返回 None。

    如果存在规则但全部关闭或为空，仍返回 ProjectRules（enabled 反映配置）。
    """
    rules = load_project_rules(project_name, rules_dir=rules_dir, conf_dir=conf_dir)
    if not rules.sources and rules.is_empty:
        return None
    if not rules.sources:
        # 只有默认配置但没启用任何规则，视为未配置
        if not rules.enabled or rules.is_empty:
            return None
    return rules


def available_projects_with_rules(rules_dir: Optional[Path] = None,
                                  conf_dir: Optional[Path] = None) -> List[str]:
    """列出当前有规则配置的项目名（来自规则目录中的项目文件与全局项目映射）。"""
    names: List[str] = []
    path = Path(rules_dir) if rules_dir else default_rules_dir()
    conf_path = Path(conf_dir) if conf_dir else _conf_dir()
    if path.is_dir():
        for child in sorted(path.iterdir()):
            if not child.is_file():
                continue
            suffix = child.suffix.lower()
            if suffix in _PROJECT_FILE_EXTS or suffix in _TERM_GLOSSARY_EXTS:
                stem = child.stem
                if suffix in _TERM_GLOSSARY_EXTS:
                    for cut in ("_terms", "_glossary"):
                        if stem.lower().endswith(cut):
                            stem = stem[:-len(cut)]
                if stem and not stem.startswith("_") and stem not in names:
                    names.append(stem)
    for filename in (RULE_CONFIG_FILENAME,) + RULE_CONFIG_ALT_FILENAMES:
        candidate = conf_path / filename
        if candidate.is_file():
            try:
                cfg = _read_structured_file(candidate)
            except ProjectRulesError:
                continue
            projects_map = cfg.get("projects") or cfg.get("project_rules") or {}
            if isinstance(projects_map, dict):
                for key in projects_map:
                    if key not in names:
                        names.append(str(key))
            break
    return names


def build_project_rules_context(
    project_name: str,
    changes_text: str = "",
    commits_text: str = "",
    rules_dir: Optional[Path] = None,
    conf_dir: Optional[Path] = None,
    include_issues: bool = True,
) -> Dict[str, Any]:
    """加载项目规则、检查变更文本，并生成供 Reviewer 注入的上下文。

    返回值：
    - project_name / enabled / rules（ProjectRules 或 None）
    - term_issues / compliance_issues（结构化 issue 列表）
    - system_snippet（拼进 system prompt 的文本）
    - tool_schema / tool_prompt（给 Agentic Reviewer 的规则工具）
    - issues_text（问题摘要文本，可直接放进用户提示）
    - summary（规则摘要 dict）
    """
    rules = load_project_rules(project_name, rules_dir=rules_dir, conf_dir=conf_dir)
    active = bool(rules.enabled and not rules.is_empty)
    term_issues: List[Dict[str, Any]] = []
    compliance_issues: List[Dict[str, Any]] = []
    if active and include_issues:
        if rules.has_terms:
            term_issues = check_term_rules(changes_text or "", rules.terms)
        if rules.has_chinese_compliance:
            compliance_issues = check_chinese_compliance(
                changes_text or "", rules.chinese_compliance
            )
        # 提交说明也做中文合规检查（错别字/脏字符），术语检查只针对代码文案
        if rules.has_chinese_compliance and commits_text:
            commit_issues = check_chinese_compliance(commits_text, rules.chinese_compliance)
            for issue in commit_issues:
                issue = dict(issue)
                issue["source"] = "commit"
                compliance_issues.append(issue)
    system_snippet = render_rules_system_snippet(rules, term_issues if include_issues else [],
                                                 compliance_issues if include_issues else [])
    context = {
        "project_name": project_name,
        "enabled": active,
        "rules": rules,
        "term_issues": term_issues,
        "compliance_issues": compliance_issues,
        "system_snippet": system_snippet,
        "issues_text": render_issues_text(term_issues, compliance_issues),
        "summary": rules.summary(),
    }
    return context


def render_rules_system_snippet(rules: ProjectRules,
                                term_issues: Optional[Sequence[Dict[str, Any]]] = None,
                                compliance_issues: Optional[Sequence[Dict[str, Any]]] = None) -> str:
    """生成可直接拼进 system prompt 的项目规则说明。"""
    if not rules.enabled or rules.is_empty:
        return ""
    lines: List[str] = []
    lines.append("## 本项目审查规则（由项目规则配置提供，必须遵守）")
    if rules.extra_prompt:
        lines.append(rules.extra_prompt)
    if rules.terms:
        lines.append("")
        lines.append("### 术语用词规则")
        lines.append("以下概念统一使用给定叫法；如果代码/文案/注释中出现列出的错误叫法或旧叫法，必须指出并给出正确叫法：")
        for rule in rules.terms:
            if not rule.wrong_names:
                continue
            meaning = f"（{rule.meaning}）" if rule.meaning else ""
            lines.append(f"- 正确：{rule.correct_display} ← 错误/旧叫法：{rule.wrong_display}{meaning}")
    if rules.has_chinese_compliance:
        checks = rules.chinese_compliance.get("checks") or []
        lines.append("")
        lines.append("### 中文合规")
        labels = {
            "typo": "错别字",
            "traditional": "繁体字（应统一为简体）",
            "dirty_char": "脏字符 / 日文假名残留 / 乱码",
        }
        desc = "、".join(labels.get(c, c) for c in checks)
        lines.append(f"检查新增或修改的中文文案、注释、提交说明是否存在：{desc}。发现问题需要指出具体位置并给出修改建议。")
    if term_issues:
        lines.append("")
        lines.append("### 已自动扫描到的术语问题（请复核并在审查结论中体现）")
        for issue in term_issues[:50]:
            lines.append(
                f"- 第{issue.get('line')}行：「{issue.get('wrong')}」→ 应为「{issue.get('correct')}」"
                f"（上下文：{issue.get('context', '')[:120]}）"
            )
    if compliance_issues:
        lines.append("")
        lines.append("### 已自动扫描到的中文合规问题（请复核并在审查结论中体现）")
        for issue in compliance_issues[:50]:
            lines.append(f"- 第{issue.get('line')}行：{issue.get('message', '')}")
    return "\n".join(lines).strip()


def render_issues_text(term_issues: Sequence[Dict[str, Any]],
                       compliance_issues: Sequence[Dict[str, Any]]) -> str:
    """把自动扫描到的问题渲染为简短文本（用于 user prompt 注入）。"""
    if not term_issues and not compliance_issues:
        return ""
    lines: List[str] = []
    if term_issues:
        lines.append("【术语用词问题（自动扫描）】")
        for issue in term_issues[:50]:
            lines.append(
                f"- 第{issue.get('line')}行：「{issue.get('wrong')}」应统一为「{issue.get('correct')}」（{issue.get('concept')}）"
            )
    if compliance_issues:
        lines.append("【中文合规问题（自动扫描）】")
        for issue in compliance_issues[:50]:
            lines.append(f"- 第{issue.get('line')}行：{issue.get('message', '')}")
    return "\n".join(lines)


def rules_summary(project_name: Optional[str] = None,
                  rules_dir: Optional[Path] = None,
                  conf_dir: Optional[Path] = None) -> Dict[str, Any]:
    """返回规则概况：指定项目时为其 summary，未指定时列出所有已配置项目摘要。"""
    if project_name:
        rules = load_project_rules(project_name, rules_dir=rules_dir, conf_dir=conf_dir)
        summary = rules.summary()
        summary["registered"] = bool(rules.sources)
        return summary
    projects = {}
    for name in available_projects_with_rules(rules_dir=rules_dir, conf_dir=conf_dir):
        rules = load_project_rules(name, rules_dir=rules_dir, conf_dir=conf_dir)
        projects[name] = rules.summary()
    return {"projects": projects, "count": len(projects)}
