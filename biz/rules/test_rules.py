#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
按项目配置的审查规则（概念包装 / 术语用词校验、中文合规）单元测试。

覆盖：
1. 术语表 Excel / 简单文本规则解析与错误叫法提取
2. 中文合规检查（错别字 / 繁体字 / 脏字符）
3. 项目规则加载合并（全局 project_rules.yml、独立项目文件、术语表）
4. build_project_rules_context 自动扫描与提示词生成
5. check_project_rules 工具调用
6. Reviewer 提示词注入（BaseReviewer._inject_project_rules）
"""
import os
import shutil
import tempfile
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch, MagicMock

from biz.rules import (
    RULE_TOOL_NAME,
    TermRule,
    build_project_rules_context,
    build_rules_tool_context,
    check_chinese_compliance,
    check_term_rules,
    execute_rules_tool,
    load_project_rules,
    parse_simple_term_rules,
    rules_summary,
)

try:
    import yaml  # noqa: F401
    HAS_YAML = True
except Exception:
    HAS_YAML = False


class TestTermRules(TestCase):
    def test_parse_simple_term_rules(self):
        rules = parse_simple_term_rules("计策点 => 文化值 | 旧称\n文明树/文明特征 -> 文明天赋\n# 注释\n无效行")
        self.assertEqual(len(rules), 2)
        self.assertEqual(rules[0].correct_names, ["文化值"])
        self.assertEqual(rules[0].wrong_names, ["计策点"])
        self.assertEqual(rules[0].meaning, "旧称")
        self.assertEqual(rules[1].correct_names, ["文明天赋"])
        self.assertEqual(rules[1].wrong_names, ["文明树", "文明特征"])

    def test_check_term_rules_reports_wrong_names(self):
        rules = [TermRule(concept="文化值", correct_names=["文化值"], wrong_names=["计策点", "策略点"])]
        issues = check_term_rules("这里增加了计策点，策略点也要改。\n第二行计策点", rules)
        self.assertTrue(issues)
        self.assertTrue(all(i["correct"] == "文化值" for i in issues))
        self.assertEqual({i["wrong"] for i in issues}, {"计策点", "策略点"})
        self.assertEqual(issues[0]["line"], 1)

    def test_load_xlsx_glossary(self):
        try:
            import openpyxl
        except ImportError:
            self.skipTest("openpyxl 不可用")
        tmp_dir = tempfile.mkdtemp(prefix="rules_xlsx_test_")
        self.addCleanup(shutil.rmtree, tmp_dir, ignore_errors=True)
        path = os.path.join(tmp_dir, "terms.xlsx")
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["概念", "含义"])
        ws.append(["文化值", "旧称呼为“计策点”，经常被错误称为“策略点”"])
        wb.save(path)
        from biz.rules import load_terms_from_xlsx
        rules = load_terms_from_xlsx(path)
        self.assertEqual(len(rules), 1)
        self.assertEqual(rules[0].correct_names, ["文化值"])
        self.assertIn("计策点", rules[0].wrong_names)
        self.assertIn("策略点", rules[0].wrong_names)


class TestChineseCompliance(TestCase):
    def test_typo_traditional_and_dirty_char(self):
        issues = check_chinese_compliance("按装完成\n這是繁體\nnoise の here", True)
        types = {i["type"] for i in issues}
        self.assertIn("typo", types)
        self.assertIn("traditional", types)
        self.assertIn("dirty_char", types)

    def test_disabled_returns_empty(self):
        self.assertEqual(check_chinese_compliance("按装", False), [])
        self.assertEqual(check_chinese_compliance("按装", {"enabled": False}), [])

    def test_select_checks(self):
        issues = check_chinese_compliance("按装 這是", {"enabled": True, "checks": ["typo"]})
        self.assertTrue(all(i["type"] == "typo" for i in issues))


class TestProjectRules(TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="project_rules_test_")
        self.addCleanup(shutil.rmtree, self.tmp_dir, ignore_errors=True)
        self.conf_dir = Path(self.tmp_dir) / "conf"
        self.rules_dir = self.conf_dir / "project_rules"
        self.rules_dir.mkdir(parents=True)

    def _write(self, path: Path, text: str):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_load_from_project_file(self):
        if not HAS_YAML:
            self.skipTest("PyYAML 不可用")
        self._write(
            self.rules_dir / "demo.yml",
            "enabled: true\n"
            "chinese_compliance:\n  enabled: true\n"
            "term_rules:\n  - '计策点 => 文化值'\n"
            "extra_prompt: '保持统一叫法'\n",
        )
        rules = load_project_rules("demo", rules_dir=self.rules_dir, conf_dir=self.conf_dir)
        self.assertTrue(rules.enabled)
        self.assertTrue(rules.has_chinese_compliance)
        self.assertEqual(len(rules.terms), 1)
        self.assertEqual(rules.terms[0].correct_names, ["文化值"])
        self.assertEqual(rules.extra_prompt, "保持统一叫法")

    def test_load_from_global_config_and_merge(self):
        if not HAS_YAML:
            self.skipTest("PyYAML 不可用")
        self._write(
            self.conf_dir / "project_rules.yml",
            "defaults:\n  chinese_compliance:\n    enabled: true\n"
            "projects:\n  demo:\n    term_rules:\n      - '策略点 => 文化值'\n",
        )
        self._write(
            self.rules_dir / "demo.yml",
            "term_rules:\n  - '计策点 => 文化值'\n",
        )
        rules = load_project_rules("demo", rules_dir=self.rules_dir, conf_dir=self.conf_dir)
        self.assertTrue(rules.has_chinese_compliance)
        wrong_names = {w for t in rules.terms for w in t.wrong_names}
        # 独立项目文件的 term_rules 覆盖全局项目配置
        self.assertEqual(wrong_names, {"计策点"})

    def test_build_context_scans_changes(self):
        if not HAS_YAML:
            self.skipTest("PyYAML 不可用")
        self._write(
            self.rules_dir / "demo.yml",
            "enabled: true\nchinese_compliance:\n  enabled: true\n"
            "term_rules:\n  - '计策点 => 文化值'\n",
        )
        ctx = build_project_rules_context(
            "demo",
            changes_text="+ 这里增加了计策点，并且按装完成",
            rules_dir=self.rules_dir,
            conf_dir=self.conf_dir,
        )
        self.assertTrue(ctx["enabled"])
        self.assertTrue(ctx["term_issues"])
        self.assertTrue(ctx["compliance_issues"])
        self.assertIn("计策点", ctx["system_snippet"])
        self.assertIn("文化值", ctx["system_snippet"])
        self.assertIn("术语用词问题", ctx["issues_text"])

    def test_execute_rules_tool(self):
        if not HAS_YAML:
            self.skipTest("PyYAML 不可用")
        self._write(
            self.rules_dir / "demo.yml",
            "enabled: true\nterm_rules:\n  - '计策点 => 文化值'\n",
        )
        result = execute_rules_tool(
            "demo",
            {"text": "出现了计策点", "query": "计策点"},
            rules_dir=self.rules_dir,
            conf_dir=self.conf_dir,
        )
        self.assertIn("计策点", result)
        self.assertIn("文化值", result)
        tool_ctx = build_rules_tool_context("demo", rules_dir=self.rules_dir, conf_dir=self.conf_dir)
        self.assertIn(RULE_TOOL_NAME, tool_ctx)
        self.assertIn("文化值", tool_ctx[RULE_TOOL_NAME]({"query": "计策点"}))
        self.assertEqual(build_rules_tool_context("unknown", rules_dir=self.rules_dir, conf_dir=self.conf_dir), {})

    def test_rules_summary_and_available(self):
        if not HAS_YAML:
            self.skipTest("PyYAML 不可用")
        self._write(
            self.rules_dir / "demo.yml",
            "enabled: true\nterm_rules:\n  - '计策点 => 文化值'\n",
        )
        summary = rules_summary(rules_dir=self.rules_dir, conf_dir=self.conf_dir)
        self.assertIn("demo", summary["projects"])
        self.assertEqual(summary["projects"]["demo"]["term_rules"], 1)

    def test_csv_glossary_simple_and_two_column(self):
        import csv
        path = self.rules_dir / "demo.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["错误叫法", "正确叫法"])
            writer.writerow(["计策点/策略点", "文化值"])
        rules = load_project_rules("demo", rules_dir=self.rules_dir, conf_dir=self.conf_dir)
        wrong = {w for t in rules.terms for w in t.wrong_names}
        self.assertEqual(wrong, {"计策点", "策略点"})
        # 单列简单规则
        path2 = self.rules_dir / "demo2.csv"
        path2.write_text("# 注释\n文明树 => 文明天赋 | 旧称\n", encoding="utf-8-sig")
        rules2 = load_project_rules("demo2", rules_dir=self.rules_dir, conf_dir=self.conf_dir)
        self.assertEqual(len(rules2.terms), 1)
        self.assertEqual(rules2.terms[0].wrong_names, ["文明树"])

    def test_ignore_wrong_names_skips_ambiguous_terms(self):
        if not HAS_YAML:
            self.skipTest("PyYAML 不可用")
        self._write(
            self.rules_dir / "demo.yml",
            "enabled: true\n"
            "term_rules:\n  - '单位 => 士兵'\n  - '计策点 => 文化值'\n"
            "ignore_wrong_names: ['单位']\n",
        )
        rules = load_project_rules("demo", rules_dir=self.rules_dir, conf_dir=self.conf_dir)
        self.assertEqual(rules.ignore_wrong_names, ["单位"])
        issues = check_term_rules(
            "单位时间与计策点", rules.terms, ignore_names=rules.ignore_wrong_names
        )
        self.assertEqual([i["wrong"] for i in issues], ["计策点"])
        ctx = build_project_rules_context(
            "demo", changes_text="单位时间与计策点", rules_dir=self.rules_dir, conf_dir=self.conf_dir
        )
        self.assertNotIn("← 错误/旧叫法：单位", ctx["system_snippet"])
        self.assertIn("计策点", ctx["system_snippet"])

    def test_concepts_without_wrong_names_are_retained(self):
        try:
            import openpyxl
        except ImportError:
            self.skipTest("openpyxl 不可用")
        if not HAS_YAML:
            self.skipTest("PyYAML 不可用")
        self._write(self.rules_dir / "demo.yml", "enabled: true\n")
        path = self.rules_dir / "demo.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["概念", "含义"])
        ws.append(["形象/领袖形象", "玩家头像"])
        wb.save(path)
        rules = load_project_rules("demo", rules_dir=self.rules_dir, conf_dir=self.conf_dir)
        self.assertEqual(len(rules.terms), 1)
        self.assertEqual(rules.terms[0].correct_names, ["形象", "领袖形象"])
        ctx = build_project_rules_context(
            "demo", changes_text="", rules_dir=self.rules_dir, conf_dir=self.conf_dir
        )
        self.assertIn("形象", ctx["system_snippet"])
        self.assertIn("玩家头像", ctx["system_snippet"])
        tool_output = execute_rules_tool(
            "demo", {"query": "形象"}, rules_dir=self.rules_dir, conf_dir=self.conf_dir
        )
        self.assertIn("形象", tool_output)

    def test_structured_changes_scan_only_added_lines_with_real_locations(self):
        if not HAS_YAML:
            self.skipTest("PyYAML 不可用")
        import json
        self._write(
            self.rules_dir / "demo.yml",
            "enabled: true\n"
            "chinese_compliance:\n  enabled: true\n  checks: [typo]\n"
            "term_rules:\n  - '计策点 => 文化值'\n",
        )
        changes = [{
            "new_path": "game/ui.py",
            "diff": (
                "@@ -10,2 +10,3 @@\n"
                " context 计策点\n"
                "+这里使用计策点且按装完成\n"
                " 其他\n"
            ),
        }]
        ctx = build_project_rules_context(
            "demo",
            changes_text=json.dumps(changes, ensure_ascii=False),
            rules_dir=self.rules_dir,
            conf_dir=self.conf_dir,
        )
        self.assertEqual(len(ctx["term_issues"]), 1)
        self.assertEqual(ctx["term_issues"][0]["file"], "game/ui.py")
        self.assertEqual(ctx["term_issues"][0]["line"], 11)
        self.assertTrue(ctx["compliance_issues"])
        self.assertEqual(ctx["compliance_issues"][0]["file"], "game/ui.py")
        self.assertEqual(ctx["compliance_issues"][0]["line"], 11)
        self.assertIn("game/ui.py:11", ctx["issues_text"])

    def test_rules_cache_reloads_on_file_change(self):
        if not HAS_YAML:
            self.skipTest("PyYAML 不可用")
        project_file = self.rules_dir / "demo.yml"
        self._write(project_file, "enabled: true\nterm_rules:\n  - '计策点 => 文化值'\n")
        rules = load_project_rules("demo", rules_dir=self.rules_dir, conf_dir=self.conf_dir)
        self.assertEqual(rules.terms[0].wrong_names, ["计策点"])
        self._write(project_file, "enabled: true\nterm_rules:\n  - '策略点 => 文化值'\n")
        stat = project_file.stat()
        os.utime(project_file, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
        rules2 = load_project_rules("demo", rules_dir=self.rules_dir, conf_dir=self.conf_dir)
        self.assertEqual(rules2.terms[0].wrong_names, ["策略点"])


class TestReviewerRulesInjection(TestCase):
    def test_inject_project_rules_into_system_message(self):
        from biz.utils.code_reviewer import BaseReviewer
        messages = [
            {"role": "system", "content": "你是审查专家"},
            {"role": "user", "content": "请审查"},
        ]
        out = BaseReviewer._inject_project_rules(messages, {"system_snippet": "## 项目规则\n计策点=>文化值"})
        self.assertIn("项目规则", out[0]["content"])
        self.assertIn("计策点=>文化值", out[0]["content"])
        self.assertEqual(out[1]["content"], "请审查")
        # 原 messages 不被修改
        self.assertNotIn("项目规则", messages[0]["content"])
        self.assertIs(BaseReviewer._inject_project_rules(messages, None), messages)

    def test_append_rule_section(self):
        from biz.utils.code_reviewer import BaseReviewer
        report = "AI 审查报告：这是一段足够长的正常审查结论，用于验证规则章节追加逻辑。" * 2
        out = BaseReviewer._append_rule_section(
            report, {"issues_text": "【术语用词问题（自动扫描）】\n- a.py:1"}
        )
        self.assertIn("## 📏 项目规则检查（自动扫描）", out)
        self.assertIn("a.py:1", out)
        self.assertEqual(BaseReviewer._append_rule_section("", {"issues_text": "x"}), "")
        self.assertEqual(BaseReviewer._append_rule_section(report, {"issues_text": ""}), report)
        self.assertEqual(BaseReviewer._append_rule_section(report, None), report)
        self.assertEqual(
            BaseReviewer._append_rule_section(out, {"issues_text": "x"}),
            out,
        )


if __name__ == "__main__":
    main()
