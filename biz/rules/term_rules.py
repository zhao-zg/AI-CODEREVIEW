"""概念包装 / 术语用词规则。

术语表来源：
- Excel 术语表（如 D4-概念包装名称.xlsx）：A 列“概念”（可能以 `/` 分隔多个正确叫法），
  B 列“含义/备注”，备注中会总结常见的**错误叫法 / 旧叫法 / 误写**，例如：
  `旧称呼为“贸易”`、`常错误称呼为文明树、文明特征、文明天赋`、
  `经常被错误称为“单位”。以前也称为“兵种”，现统一为士兵`。
- 简单文本规则：每行 `错误叫法 => 正确叫法`（也支持 `->`、`→`、`=`、`|` 附加说明）。

本模块只依赖标准库，读取 xlsx 时才按需 import openpyxl。
"""
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


@dataclass
class TermRule:
    """一条术语规则：概念的正确叫法与需要拦截的错误叫法/旧叫法。"""

    concept: str
    correct_names: List[str] = field(default_factory=list)
    wrong_names: List[str] = field(default_factory=list)
    meaning: str = ""
    source: str = ""

    @property
    def correct_display(self) -> str:
        return " / ".join(self.correct_names) if self.correct_names else self.concept

    @property
    def wrong_display(self) -> str:
        return "、".join(self.wrong_names)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "concept": self.concept,
            "correct_names": list(self.correct_names),
            "wrong_names": list(self.wrong_names),
            "meaning": self.meaning,
            "source": self.source,
        }


# 备注中总结错误叫法/旧叫法时常见的引导语
_WRONG_MARKER_PATTERNS = [
    r"(?:经常|常|总是)?被?(?:错误|误)(?:地)?(?:称呼为|称为|称作|叫作|叫成|写成|写作|写为|误写为|误写作)",
    r"常?误(?:写为|写作|写成)",
    r"旧(?:称呼|称|叫法)(?:为|是)?",
    r"错误(?:称呼|叫法)(?:为|是)?",
    r"(?:以前|之前)(?:也)?(?:称为|称作|叫作|叫)",
    r"(?:之前|以前)(?:还)?有",
]
_WRONG_MARKER_RE = re.compile("|".join(f"(?:{p})" for p in _WRONG_MARKER_PATTERNS))
_QUOTE_RE = re.compile(r"[“\"「『‘]([^”\"」』’]+)[”\"」』’]")
_CLAUSE_END_CHARS = "。；;！!\n"


def _clean_name(value: Any) -> str:
    text = str(value or "").strip()
    # 只去掉成对包裹的外层引号，避免把备注末尾引号（如 “…”“计策点”“策略点” ）误删
    pairs = [("“", "”"), ("\"", "\""), ("「", "」"), ("『", "』"), ("‘", "’")]
    changed = True
    while changed and len(text) >= 2:
        changed = False
        for left, right in pairs:
            if text.startswith(left) and text.endswith(right):
                text = text[len(left):len(text) - len(right)].strip()
                changed = True
    text = re.sub(r"\s+", " ", text)
    return text


def _split_quoted_or_listed(clause: str) -> List[str]:
    """从一段从句中提取错误叫法：优先取引号内的词，否则按顿号/逗号拆开。"""
    clause = clause.strip()
    # 截断到句末标点；注意右括号也可能结束从句
    clause = re.split(f"[{_CLAUSE_END_CHARS}]", clause, maxsplit=1)[0]
    quoted = [_clean_name(q) for q in _QUOTE_RE.findall(clause)]
    if quoted:
        return [q for q in quoted if q]
    # 去掉括号内容与尾部说明词
    clause = re.sub(r"[）)]+.*$", "", clause)
    clause = clause.strip(" ，,、")
    candidates = []
    for part in re.split(r"[、,，/]", clause):
        name = _clean_name(part)
        name = re.sub(r"^(?:为|是|的|之)", "", name)
        name = re.sub(r"(?:等|的说法|说法)$", "", name)
        name = name.strip("（）() ")
        if name:
            candidates.append(name)
    return candidates


def extract_wrong_names_from_meaning(meaning: str) -> List[str]:
    """从“含义/备注”中提取被标注为错误叫法 / 旧叫法 / 误写的词。"""
    if not meaning:
        return []
    names: List[str] = []
    for match in _WRONG_MARKER_RE.finditer(meaning):
        start = match.end()
        rest = meaning[start:]
        # 捕获到下一个句末标点或换行，避免吞掉后面的正常描述
        tail = re.split(f"[{_CLAUSE_END_CHARS}]", rest, maxsplit=1)[0]
        # 像“以前也称为“兵种”，现统一为士兵”这种带逗号的从句，要在逗号处截断，
        # 否则会把“现统一为士兵”一并当作错误叫法。
        if not _QUOTE_RE.search(tail):
            tail = re.split(r"[，,]", tail, maxsplit=1)[0]
        # “替换现在产量达到XX的说法”这类表述：去掉“现在…的说法”外壳
        if "替换" in match.group(0):
            tail = re.sub(r"^\s*(?:现在|如今)?", "", tail)
            tail = re.sub(r"(?:XX|xx|ＸＸ)?(?:的说法|说法)$", "", tail)
        for candidate in _split_quoted_or_listed(tail):
            # “产量达到XX的说法” 去掉占位符 XX，保留可匹配的固定表述
            candidate = re.sub(r"(?:XX|xx|ＸＸ)$", "", candidate).strip()
            candidate = re.sub(r"^(?:现在|旧的?|以前的?)", "", candidate).strip()
            if len(candidate) < 2 or len(candidate) > 20:
                continue
            if candidate in ("说法", "叫法", "称呼", "错误", "旧称"):
                continue
            if candidate not in names:
                names.append(candidate)
    return names


def _split_correct_names(concept: str) -> List[str]:
    return [_clean_name(part) for part in str(concept or "").split("/") if _clean_name(part)]


def load_terms_from_xlsx(file_path: str, sheet_name: Optional[str] = None) -> List[TermRule]:
    """从 Excel 术语表加载术语规则。

    表格约定：A 列为概念（`/` 分隔多个正确叫法），B 列为含义/备注；
    无 B 列的行视为分节标题或说明行，跳过。
    """
    try:
        import openpyxl  # 延迟导入，避免非 Excel 项目强制依赖
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("读取 Excel 术语表需要安装 openpyxl") from e

    path = Path(file_path)
    wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
    try:
        if sheet_name and sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
        else:
            ws = wb.worksheets[0]
        rules: List[TermRule] = []
        seen: set = set()
        for row in ws.iter_rows(min_col=1, max_col=2, values_only=True):
            raw_concept = row[0] if len(row) > 0 else None
            raw_meaning = row[1] if len(row) > 1 else None
            concept = _clean_name(raw_concept)
            meaning = _clean_name(raw_meaning)
            if not concept or not meaning:
                continue
            if concept == "概念" or meaning.startswith("含义"):
                continue
            if concept.startswith("以下只提及") or concept.startswith("对部分概念"):
                continue
            correct_names = _split_correct_names(concept)
            if not correct_names:
                continue
            wrong_names = [
                w for w in extract_wrong_names_from_meaning(meaning)
                if w not in correct_names
            ]
            # 去重并合并同概念的规则
            key = (tuple(correct_names), tuple(wrong_names))
            if key in seen:
                continue
            seen.add(key)
            rules.append(TermRule(
                concept=correct_names[0],
                correct_names=correct_names,
                wrong_names=wrong_names,
                meaning=meaning,
                source=f"{path.name}:{sheet_name or ws.title}",
            ))
        return rules
    finally:
        wb.close()


def parse_simple_term_rules(text_or_lines: Any, source: str = "") -> List[TermRule]:
    """解析简单文本术语规则，每行 `错误叫法 => 正确叫法`（也支持 `->` `→` `=`）。

    - `#` 开头为注释；空行忽略；
    - 右侧可用 `|` 追加概念说明/备注，用 `/` 分隔多个正确叫法。
    """
    if isinstance(text_or_lines, str):
        lines = text_or_lines.splitlines()
    else:
        lines = list(text_or_lines or [])
    rules: List[TermRule] = []
    for raw_line in lines:
        line = str(raw_line or "").strip()
        if not line or line.startswith("#"):
            continue
        op = None
        for candidate in ("=>", "->", "→", "="):
            if candidate in line:
                op = candidate
                break
        if op is None:
            continue
        left, right = line.split(op, 1)
        wrong_names = [
            _clean_name(p) for p in re.split(r"[/、,，]", left) if _clean_name(p)
        ]
        note = ""
        if "|" in right:
            right, note = right.split("|", 1)
            note = note.strip()
        correct_names = _split_correct_names(right)
        if not wrong_names or not correct_names:
            continue
        rules.append(TermRule(
            concept=correct_names[0],
            correct_names=correct_names,
            wrong_names=[w for w in wrong_names if w not in correct_names],
            meaning=note,
            source=source,
        ))
    return rules


def check_term_rules(text: str, rules: Sequence[TermRule],
                     max_issues: int = 100,
                     ignore_names: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    """在文本中查找错误叫法/旧叫法，返回可读的问题列表。

    匹配采用字面匹配，优先匹配较长的错误叫法，同一位置只报一次。
    ignore_names 中的错误叫法会被跳过（用于“单位”“贸易”等歧义常用词的误报控制）。
    """
    if not text or not rules:
        return []
    ignored = {str(name).strip() for name in (ignore_names or ()) if str(name).strip()}
    # 先把所有错误叫法按长度降序排序，避免“策略点”被更短的“策略”抢先匹配之类的问题
    candidates: List[Tuple[str, TermRule]] = []
    for rule in rules:
        for wrong in rule.wrong_names:
            if wrong and wrong not in ignored:
                candidates.append((wrong, rule))
    candidates.sort(key=lambda item: len(item[0]), reverse=True)

    issues: List[Dict[str, Any]] = []
    reported: set = set()
    for line_no, line in enumerate(str(text).splitlines(), start=1):
        # 记录该行已经被占用的位置区间，防止重复报同一片段
        occupied: List[Tuple[int, int]] = []
        for wrong, rule in candidates:
            if len(issues) >= max_issues:
                return issues
            start = 0
            while True:
                idx = line.find(wrong, start)
                if idx < 0:
                    break
                end = idx + len(wrong)
                start = idx + len(wrong)
                if any(not (end <= s or idx >= e) for s, e in occupied):
                    continue
                # 字面匹配无法判断语境（如“单位”在“单位时间”里并非“士兵/部队”），
                # 误报控制请使用项目配置中的 ignore_wrong_names。
                occupied.append((idx, end))
                key = (line_no, wrong, rule.concept)
                if key in reported:
                    continue
                reported.add(key)
                issues.append({
                    "type": "term",
                    "line": line_no,
                    "wrong": wrong,
                    "correct": rule.correct_display,
                    "concept": rule.concept,
                    "meaning": rule.meaning,
                    "context": line.strip()[:240],
                })
    return issues
