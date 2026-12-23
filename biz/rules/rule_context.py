"""规则查找与审查上下文构建。

为各 Reviewer 提供两种使用方式：
1. 提示词注入：把按项目配置的规则（术语用词、中文合规、额外提示）与自动扫描
   结果拼进 system/user prompt，任何模型都能受益；
2. 工具调用（Agentic 模式）：注册 `check_project_rules` 工具，让 AI 在审查
   过程中主动查询某个概念的正确叫法，或对一段文本执行术语/中文合规检查。

本模块只依赖标准库（xlsx 解析由 term_rules 按需导入 openpyxl）。
"""
from typing import Any, Dict, List, Optional, Sequence, Union

from .chinese_compliance import check_chinese_compliance
from .project_rules import (
    ProjectRules,
    build_project_rules_context,
    find_project_rules,
    load_project_rules,
    render_issues_text,
    render_rules_system_snippet,
)
from .term_rules import check_term_rules

# 供 Agentic Reviewer 注册的规则工具名（与 tool_context 的 key 对应）
RULE_TOOL_NAME = "check_project_rules"


def get_rules_tool_schema(tool_name: str = RULE_TOOL_NAME) -> Dict[str, Any]:
    """返回 OpenAI function calling 格式的规则工具 schema。"""
    return {
        "type": "function",
        "function": {
            "name": tool_name,
            "description": (
                "查询当前项目配置的审查规则：概念包装/术语用词规则（错误叫法→正确叫法）"
                "与中文合规检查（错别字/繁体字/脏字符）。可用 query 查询某个概念/错误叫法，"
                "或传入 text 对一段代码文案、注释、提交说明执行术语与中文合规扫描。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "可选：要查询的概念、正确叫法或错误/旧叫法关键词（子串匹配）",
                    },
                    "text": {
                        "type": "string",
                        "description": "可选：要检查的文本（如新增/修改的文案、注释、提交说明）",
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "最多返回的匹配/问题条数，默认 30，最多 100",
                    },
                },
                "required": [],
            },
        },
    }


def rules_tool_prompt(tool_name: str = RULE_TOOL_NAME) -> str:
    """纯文本协议（不支持原生 function calling）下追加给 system prompt 的工具说明。"""
    return (
        f"- {tool_name}：{{\"query\": \"概念/错误叫法关键词(可选)\", "
        f"\"text\": \"要检查的文本(可选)\", \"max_results\": 30}}\n"
        "  用途：查询本项目概念包装/术语用词规则、检查文本是否出现错误叫法或中文合规问题。"
    )


def rules_tool_protocol_instructions(tool_name: str = RULE_TOOL_NAME) -> str:
    """纯文本协议下完整的工具调用格式说明（含规则工具一行）。"""
    return (
        "\n\n### 工具调用格式（纯文本协议，当前模型不支持原生 function calling，请严格遵守）\n"
        "如果需要调用工具获取更多信息，请只输出一行严格的 JSON，不要包含任何其他文字、解释或 markdown 代码块，格式如下：\n"
        "{\"tool_call\": {\"name\": \"工具名\", \"arguments\": {\"参数名\": \"参数值\"}}}\n\n"
        "可用工具与参数：\n"
        + rules_tool_prompt(tool_name)
        + "\n"
        "我会把工具执行结果发给你，你可以继续调用工具（最多若干轮），或者在获得足够信息后直接输出最终审查报告\n"
        "（此时不能输出 tool_call JSON，必须是完整的 Markdown 审查报告）。\n"
    )


def rules_system_snippet(
    project_name: Union[str, ProjectRules, None],
    changes_text: str = "",
    commits_text: str = "",
    rules_dir=None,
    conf_dir=None,
) -> str:
    """返回可直接拼进 system prompt 的项目规则说明（未配置规则时返回空串）。

    兼容两种入参：
    - 项目名（str）：加载规则、扫描 changes_text/commits_text 后生成完整说明；
    - ProjectRules 对象：仅渲染规则定义本身（不自动扫描）。
    """
    if isinstance(project_name, ProjectRules):
        return render_rules_system_snippet(project_name)
    if not project_name:
        return ""
    try:
        context = build_project_rules_context(
            project_name,
            changes_text=changes_text or "",
            commits_text=commits_text or "",
            rules_dir=rules_dir,
            conf_dir=conf_dir,
        )
    except Exception:
        return ""
    return context.get("system_snippet") or ""


def rules_issues_text(
    project_name: str,
    changes_text: str = "",
    commits_text: str = "",
    rules_dir=None,
    conf_dir=None,
) -> str:
    """返回项目规则自动扫描到的术语/中文合规问题文本（无问题时返回空串）。"""
    if not project_name:
        return ""
    try:
        context = build_project_rules_context(
            project_name,
            changes_text=changes_text or "",
            commits_text=commits_text or "",
            rules_dir=rules_dir,
            conf_dir=conf_dir,
        )
    except Exception:
        return ""
    return context.get("issues_text") or ""


def _match_term_rules(rules: ProjectRules, query: str, max_results: int) -> List[Dict[str, Any]]:
    """按关键词匹配术语规则（概念、正确叫法、错误/旧叫法、含义任意包含即命中）。"""
    keyword = str(query or "").strip().lower()
    if not keyword:
        return []
    matched: List[Dict[str, Any]] = []
    for rule in rules.terms:
        haystack = " ".join(
            [rule.concept, " ".join(rule.correct_names), " ".join(rule.wrong_names), rule.meaning]
        ).lower()
        if keyword in haystack:
            matched.append(rule.to_dict())
            if len(matched) >= max_results:
                break
    return matched


def execute_rules_tool(
    project_name: str,
    arguments: Optional[Dict[str, Any]] = None,
    rules_dir=None,
    conf_dir=None,
    default_text: str = "",
) -> str:
    """执行 `check_project_rules` 工具调用，返回可读文本结果（不抛异常）。"""
    args = arguments if isinstance(arguments, dict) else {}
    try:
        max_results = int(args.get("max_results") or 30)
    except (TypeError, ValueError):
        max_results = 30
    max_results = max(1, min(max_results, 100))
    query = str(args.get("query") or "").strip()
    text = str(args.get("text") or "")
    if not text and not query:
        text = default_text or ""

    try:
        rules = load_project_rules(project_name or "", rules_dir=rules_dir, conf_dir=conf_dir)
    except Exception as e:
        return f"错误: 加载项目「{project_name}」规则失败: {e}"

    if not rules.enabled or rules.is_empty:
        return f"项目「{project_name or '未知项目'}」当前未配置审查规则（术语用词 / 中文合规）。"

    lines: List[str] = [
        f"项目「{rules.project_name or project_name}」审查规则概览：",
        "## 规则定义（必须遵守）",
        render_rules_system_snippet(rules),
    ]

    term_issues: List[Dict[str, Any]] = []
    compliance_issues: List[Dict[str, Any]] = []
    if text:
        if rules.has_terms:
            term_issues = check_term_rules(
                text, rules.terms, max_issues=max_results,
                ignore_names=rules.ignore_wrong_names,
            )
        if rules.has_chinese_compliance:
            compliance_issues = check_chinese_compliance(
                text, rules.chinese_compliance, max_issues=max_results
            )
        issues_text = render_issues_text(term_issues, compliance_issues)
        if issues_text:
            lines.append("## 文本扫描结果")
            lines.append(issues_text)
        else:
            lines.append("## 文本扫描结果\n未发现术语用词或中文合规问题。")

    if query:
        matched = _match_term_rules(rules, query, max_results)
        lines.append(f"## 关键词「{query}」匹配到的术语规则")
        if matched:
            for item in matched:
                meaning = f"（{item.get('meaning')}）" if item.get("meaning") else ""
                wrong_names = [
                    name for name in (item.get("wrong_names") or [])
                    if name not in set(rules.ignore_wrong_names)
                ]
                warning = f" ← 错误/旧叫法：{'、'.join(wrong_names)}" if wrong_names else ""
                lines.append(
                    f"- 正确：{' / '.join(item.get('correct_names') or [item.get('concept', '')])}"
                    f"{warning}{meaning}"
                )
        else:
            lines.append("未找到匹配的术语规则。")

    return "\n".join(lines).strip()


def build_rules_tool_context(
    project_name: str,
    rules_dir=None,
    conf_dir=None,
    default_text: str = "",
) -> Dict[str, Any]:
    """为 Agentic Reviewer 构造规则工具上下文。

    返回 `{RULE_TOOL_NAME: handler}`；未配置任何规则时返回空字典（不注册工具）。
    """
    if not project_name:
        return {}
    try:
        rules = load_project_rules(project_name, rules_dir=rules_dir, conf_dir=conf_dir)
    except Exception:
        return {}
    if not rules.enabled or rules.is_empty:
        return {}

    def _handler(arguments: Optional[Dict[str, Any]] = None) -> str:
        return execute_rules_tool(
            project_name,
            arguments,
            rules_dir=rules_dir,
            conf_dir=conf_dir,
            default_text=default_text,
        )

    return {RULE_TOOL_NAME: _handler}


def build_rules_context(
    project_name: str,
    changes_text: str = "",
    commits_text: str = "",
    rules_dir=None,
    conf_dir=None,
) -> Dict[str, Any]:
    """汇总规则上下文：在 build_project_rules_context 基础上补充工具 schema/提示词。"""
    try:
        context = build_project_rules_context(
            project_name,
            changes_text=changes_text or "",
            commits_text=commits_text or "",
            rules_dir=rules_dir,
            conf_dir=conf_dir,
        )
    except Exception as e:
        return {
            "project_name": project_name,
            "enabled": False,
            "rules": None,
            "term_issues": [],
            "compliance_issues": [],
            "system_snippet": "",
            "issues_text": "",
            "summary": {},
            "error": str(e),
        }
    if context.get("enabled"):
        context["tool_schema"] = get_rules_tool_schema()
        context["tool_prompt"] = rules_tool_prompt()
    return context
