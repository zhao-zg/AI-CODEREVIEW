"""按项目配置的审查规则工具

模块职责：
- `term_rules`             概念包装 / 术语用词规则（旧称、错称 → 当前统一叫法）
- `chinese_compliance`    中文合规检查（错别字、繁体字、英文/日文残留脏字符）
- `project_rules`         项目规则配置加载与自动发现（conf/project_rules.yml、
                          每项目 yml、xlsx 术语表、内联配置）
- `rule_context`          规则查找与审查上下文构建（供各 Reviewer 注入提示词与工具）

本包只依赖标准库，不引入 yaml 硬依赖：环境装有 PyYAML 时支持 YAML 规则文件，
否则可使用 xlsx 或 JSON 规则。
"""

from .chinese_compliance import check_chinese_compliance, normalize_compliance_config
from .project_rules import (
    ProjectRules,
    ProjectRulesError,
    build_project_rules_context,
    available_projects_with_rules,
    default_rules_dir,
    load_project_rules,
    rules_summary,
)
from .rule_context import (
    RULE_TOOL_NAME,
    build_rules_context,
    build_rules_tool_context,
    execute_rules_tool,
    find_project_rules,
    get_rules_tool_schema,
    rules_issues_text,
    rules_system_snippet,
    rules_tool_prompt,
    rules_tool_protocol_instructions,
)
from .term_rules import (
    TermRule,
    check_term_rules,
    load_terms_from_xlsx,
    parse_simple_term_rules,
)

__all__ = [
    "RULE_TOOL_NAME",
    "TermRule",
    "ProjectRules",
    "ProjectRulesError",
    "available_projects_with_rules",
    "build_project_rules_context",
    "build_rules_context",
    "build_rules_tool_context",
    "check_chinese_compliance",
    "check_term_rules",
    "default_rules_dir",
    "execute_rules_tool",
    "find_project_rules",
    "get_rules_tool_schema",
    "load_project_rules",
    "load_terms_from_xlsx",
    "normalize_compliance_config",
    "parse_simple_term_rules",
    "rules_issues_text",
    "rules_summary",
    "rules_system_snippet",
    "rules_tool_prompt",
    "rules_tool_protocol_instructions",
]
