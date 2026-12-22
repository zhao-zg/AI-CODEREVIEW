"""中文合规检查：错别字、繁体字、英文/日文残留脏字符。

不依赖第三方库。检查对象是变更内容里出现的文本行（diff 的 +/- 行等），
结果以结构化 issue 列表返回，供审查上下文构建与报告注入使用。
"""
import re
from typing import Any, Dict, List, Optional, Sequence

# 常见错别字 -> 建议写法（保守收录，避免把行业术语/专有名词误判）
COMMON_TYPOS: Dict[str, str] = {
    "按装": "安装",
    "以经": "已经",
    "己经": "已经",
    "在次": "再次",
    "那怕": "哪怕",
    "迫不急待": "迫不及待",
    "明副其实": "名副其实",
    "一如继往": "一如既往",
    "再接再励": "再接再厉",
    "变本加利": "变本加厉",
    "不径而走": "不胫而走",
    "默守成规": "墨守成规",
    "穿流不息": "川流不息",
    "竭泽而鱼": "竭泽而渔",
    "谈笑风声": "谈笑风生",
    "金榜提名": "金榜题名",
    "饮鸠止渴": "饮鸩止渴",
    "坐阵": "坐镇",
    "松驰": "松弛",
    "精减": "精简",
    "签定": "签订",
    "修练": "修炼",
    "帐号": "账号",
    "帐户": "账户",
    "装璜": "装潢",
    " Outstanding ": " Outstanding ",  # 占位，占位不生效
}
# 去掉占位键
COMMON_TYPOS.pop(" Outstanding ", None)

# 常见繁体字 -> 简体字（用于“应为简体”提示）
TRADITIONAL_TO_SIMPLIFIED: Dict[str, str] = {
    "這": "这", "個": "个", "們": "们", "說": "说", "為": "为", "與": "与", "來": "来",
    "時": "时", "會": "会", "後": "后", "發": "发", "現": "现", "實": "实", "應": "应",
    "開": "开", "關": "关", "過": "过", "讓": "让", "從": "从", "對": "对", "無": "无",
    "線": "线", "點": "点", "電": "电", "話": "话", "國": "国", "語": "语", "學": "学",
    "寫": "写", "讀": "读", "聽": "听", "見": "见", "買": "买", "賣": "卖", "錢": "钱",
    "車": "车", "門": "门", "間": "间", "場": "场", "業": "业", "務": "务", "動": "动",
    "進": "进", "還": "还", "嗎": "吗", "麼": "么", "樣": "样", "請": "请", "謝": "谢",
    "歡": "欢", "迎": "迎", "華": "华", "麗": "丽", "龍": "龙", "鳳": "凤", "龜": "龟",
    "後": "后", "裏": "里", "裡": "里", "麼": "么", "於": "于", "餘": "余", "係": "系",
    "響": "响", "應": "应", "當": "当", "經": "经", "樣": "样", "種": "种", "類": "类",
    "戰": "战", "爭": "争", "軍": "军", "隊": "队", "圖": "图", "畫": "画", "傳": "传",
    "統": "统", "勢": "势", "寶": "宝", "貝": "贝", "銀": "银", "價": "价", "購": "购",
    "獲": "获", "獎": "奖", "勵": "励", "進": "进", "級": "级", "裝": "装", "備": "备",
    "資源": "资源", "產": "产", "創": "创", "紀": "纪", "歷": "历", "選": "选", "擇": "择",
    "陣": "阵", "營": "营", "敵": "敌", "擊": "击", "傷": "伤", "補": "补", "給": "给",
    "訓": "训", "練": "练", "刪": "删", "除": "除", "擊": "击", "敗": "败", "蠻": "蛮",
    "偵": "侦", "探": "探", "誤": "误", "計": "计", "策": "策", "產": "产", "賦": "赋",
    "夢": "梦", "締": "缔", "遺": "遗", "贈": "赠", "隨": "随", "機": "机", "鎖": "锁",
    "鑰": "钥", "匙": "匙", "鑽": "钻", "會": "会", "員": "员", "禮": "礼", "體": "体",
    "驗": "验", "數": "数", "據": "据", "顯": "显", "示": "示", "閉": "闭", "啟": "启",
    "動": "动", "態": "态", "調": "调", "整": "整", "試": "试", "錯": "错", "對": "对",
    "進": "进", "階": "阶", "權": "权", "限": "限", "賬": "账", "號": "号", "戶": "户",
    "網": "网", "頁": "页", "單": "单", "雙": "双", "邊": "边", "頭": "头", "臉": "脸",
    "領": "领", "導": "导", "師": "师", "練": "练", "習": "习", "學": "学", "習": "习",
    "報": "报", "紙": "纸", "塊": "块", "麵": "面", "飯": "饭", "餓": "饿", "藥": "药",
    "樹": "树", "葉": "叶", "種": "种", "穀": "谷", "農": "农", "漁": "渔", "獵": "猎",
}
# 去掉重复键以保持干净（字典字面量本身已覆盖）
_final_trad: Dict[str, str] = {}
for _k, _v in TRADITIONAL_TO_SIMPLIFIED.items():
    if len(_k) == 1 and len(_v) == 1 and _k != _v and _k not in _final_trad:
        _final_trad[_k] = _v
TRADITIONAL_TO_SIMPLIFIED = _final_trad

# 日文假名（平假名/片假名）与常见脏字符
_JAPANESE_KANA_RE = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")
_DIRTY_CHAR_MAP = {
    "\ufffd": "乱码替换符(U+FFFD)",
    "\u200b": "零宽空格(U+200B)",
    "\ufeff": "BOM/零宽不换行空格(U+FEFF)",
    "\u200e": "零宽方向标记(U+200E)",
    "\u200f": "零宽方向标记(U+200F)",
    "\u2028": "行分隔符(U+2028)",
    "\u2029": "段分隔符(U+2029)",
    "\u00a0": "不换行空格(U+00A0)",
}

_CHECK_ALIASES = {
    "typo": "typo", "typos": "typo", "错别字": "typo",
    "traditional": "traditional", "繁体": "traditional", "繁体字": "traditional",
    "dirty": "dirty_char", "dirty_char": "dirty_char", "dirty_chars": "dirty_char",
    "日文": "dirty_char", "japanese": "dirty_char", "garbled": "dirty_char",
}
_ALL_CHECKS = ("typo", "traditional", "dirty_char")


def normalize_compliance_config(config: Any) -> Dict[str, Any]:
    """把各种形式的合规配置归一化为 `{'enabled': bool, 'checks': [..], 'typos': {..}}`。

    兼容：None/False/"0"、True/"1"/"on"、字符串（逗号分隔的检查项）、
    字典 `{enabled, checks, typos}`（也接受直接给 `{typo: true}` 之类的开关）。
    """
    result: Dict[str, Any] = {
        "enabled": False,
        "checks": list(_ALL_CHECKS),
        "typos": dict(COMMON_TYPOS),
    }
    if config is None:
        return result
    if isinstance(config, bool) or isinstance(config, (int, float)):
        result["enabled"] = bool(config)
        return result
    if isinstance(config, str):
        lowered = config.strip().lower()
        if lowered in ("", "0", "false", "no", "off", "none"):
            return result
        if lowered in ("1", "true", "yes", "on", "all"):
            result["enabled"] = True
            return result
        checks = []
        for part in re.split(r"[,;\s]+", config):
            key = _CHECK_ALIASES.get(part.strip().lower()) or _CHECK_ALIASES.get(part.strip())
            if key and key not in checks:
                checks.append(key)
        if checks:
            result["enabled"] = True
            result["checks"] = checks
        return result
    if isinstance(config, dict):
        enabled = config.get("enabled")
        if enabled is None:
            # 未显式给 enabled 但给了 checks/typo 开关时，视为启用
            enabled = bool(config.get("checks") or any(
                str(config.get(k, "")).lower() in ("1", "true", "yes", "on")
                for k in ("typo", "traditional", "dirty_char", "dirty_chars", "dirty")
            )) or bool(config)
        result["enabled"] = bool(enabled) if not isinstance(enabled, str) else \
            enabled.strip().lower() in ("1", "true", "yes", "on", "all")
        checks_src = config.get("checks")
        if isinstance(checks_src, str):
            checks_src = [c for c in re.split(r"[,;\s]+", checks_src) if c]
        checks: List[str] = []
        if isinstance(checks_src, (list, tuple, set)):
            for item in checks_src:
                key = _CHECK_ALIASES.get(str(item).strip().lower()) or _CHECK_ALIASES.get(str(item).strip())
                if key and key not in checks:
                    checks.append(key)
        # 也支持把检查项作为一级布尔开关
        for name in ("typo", "traditional", "dirty_char", "dirty_chars", "dirty"):
            if name in config:
                val = config[name]
                on = val if isinstance(val, bool) else str(val).strip().lower() in ("1", "true", "yes", "on")
                key = _CHECK_ALIASES[name]
                if on and key not in checks:
                    checks.append(key)
                if not on and key in checks:
                    checks.remove(key)
        # 若字典给了 checks 为空列表且没有一级开关，则保留默认全部
        if checks_src is not None and not checks and not any(
            k in config for k in ("typo", "traditional", "dirty_char", "dirty_chars", "dirty")
        ):
            checks = []
        if checks_src is None and not any(
            k in config for k in ("typo", "traditional", "dirty_char", "dirty_chars", "dirty")
        ):
            checks = list(_ALL_CHECKS)
        result["checks"] = checks
        typos = config.get("typos")
        if isinstance(typos, dict):
            merged = dict(COMMON_TYPOS)
            for k, v in typos.items():
                k_str, v_str = str(k).strip(), str(v).strip()
                if k_str and v_str:
                    merged[k_str] = v_str
            result["typos"] = merged
        return result
    return result


def check_chinese_compliance(text: str, config: Any = True,
                             max_issues: int = 100) -> List[Dict[str, Any]]:
    """检查文本的中文合规问题，返回结构化 issue 列表。

    :param text: 待检查文本（可以是 diff、提交说明或新增注释/文案）
    :param config: 合规配置（True/列表/字典），见 normalize_compliance_config
    :param max_issues: 最多返回的问题数
    """
    cfg = normalize_compliance_config(config)
    if not text or not cfg["enabled"] or not cfg["checks"]:
        return []
    typos: Dict[str, str] = cfg.get("typos") or COMMON_TYPOS
    checks = set(cfg["checks"])
    issues: List[Dict[str, Any]] = []

    for line_no, line in enumerate(str(text).splitlines(), start=1):
        if len(issues) >= max_issues:
            break
        if not line.strip():
            continue
        # 1) 错别字
        if "typo" in checks:
            for wrong, right in typos.items():
                if wrong and wrong in line:
                    issues.append({
                        "type": "typo",
                        "line": line_no,
                        "found": wrong,
                        "suggested": right,
                        "message": f"疑似错别字「{wrong}」，应为「{right}」",
                        "context": line.strip()[:240],
                    })
                    if len(issues) >= max_issues:
                        break
        # 2) 繁体字
        if "traditional" in checks and len(issues) < max_issues:
            found_trad = []
            for ch in line:
                if ch in TRADITIONAL_TO_SIMPLIFIED:
                    found_trad.append(ch)
            if found_trad:
                seen = []
                for ch in found_trad:
                    if ch not in seen:
                        seen.append(ch)
                pairs = "、".join(f"{c}→{TRADITIONAL_TO_SIMPLIFIED[c]}" for c in seen[:10])
                issues.append({
                    "type": "traditional",
                    "line": line_no,
                    "found": "".join(seen),
                    "suggested": "".join(TRADITIONAL_TO_SIMPLIFIED[c] for c in seen),
                    "message": f"检测到繁体字，建议统一为简体：{pairs}",
                    "context": line.strip()[:240],
                })
        # 3) 脏字符 / 日文残留
        if "dirty_char" in checks and len(issues) < max_issues:
            for ch, desc in _DIRTY_CHAR_MAP.items():
                if ch in line:
                    issues.append({
                        "type": "dirty_char",
                        "line": line_no,
                        "found": ch,
                        "message": f"检测到脏字符：{desc}",
                        "context": line.strip()[:240],
                    })
                    break
            kana = _JAPANESE_KANA_RE.findall(line)
            if kana:
                # 常见误留的日文假名（如“の”“た）”等）
                sample = "".join(kana[:10])
                issues.append({
                    "type": "dirty_char",
                    "line": line_no,
                    "found": sample,
                    "message": f"检测到日文假名残留：{sample}",
                    "context": line.strip()[:240],
                })

    return issues
