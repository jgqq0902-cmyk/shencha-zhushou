#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""技能内部公共工具（仅标准库）：路径解析、规则/指南装载、事项匹配。

被 prep.py / validate.py / doctor.py / build_sources.py 共用，避免各脚本各写一套口径。
"""
import os, sys, json, unicodedata

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(SKILL, "sources")
RULES = os.path.join(SKILL, "rules")

RULE_FILES = ["通用.json", "A-施工图.json", "B-航评.json", "C-行为许可.json", "E-登记备案.json"]
SEVERITIES = ["补正", "退回", "不予受理"]
CONCLUSIONS = ["通过", "补正", "退回", "不予受理"]
RESULTS = ["pass", "fail", "na", "uncertain"]

DOCS_ENV = "SHENCHA_DOCS_ROOT"
DEFAULT_DOCS_CANDIDATES = [
    "~/Nutstore Files/我的坚果云/航务海事/法规依据",
]


def _stdout_utf8():
    """Windows 控制台默认 GBK，输出中文 JSON／报错会炸，统一改 UTF-8。"""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


_stdout_utf8()


def jload(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def jdump(obj, path):
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def skill_file(*parts):
    return os.path.join(SKILL, *parts)


def docs_root(cli=None):
    """法规依据原件根目录：--docs-root > 环境变量 > sources/config.json > 默认候选。找不到返回 None。"""
    if cli:
        return os.path.expanduser(cli) if os.path.isdir(os.path.expanduser(cli)) else None
    cfg = jload(os.path.join(SRC, "config.json"), {}) or {}
    order = [os.environ.get(DOCS_ENV), cfg.get("docs_root")]
    order += cfg.get("docs_root_candidates", []) + DEFAULT_DOCS_CANDIDATES
    for p in order:
        if p:
            p = os.path.expanduser(p)
            if os.path.isdir(p):
                return p
    return None


def norm(s):
    """统一全半角、大小写、空白，用于名称/证据比对。"""
    s = unicodedata.normalize("NFKC", s or "").lower()
    return "".join(s.split())


def squash(s):
    """去掉全部标点与空白，仅留文字数字，用于证据子串检索。"""
    s = unicodedata.normalize("NFKC", s or "").lower()
    out = []
    for ch in s:
        if ch.isalnum():
            out.append(ch)
    return "".join(out)


def load_guides():
    g = jload(os.path.join(SRC, "guides.json"), {}) or {}
    return g


def guide_items():
    g = load_guides()
    return g.get("items", []) if isinstance(g, dict) else g


def load_manifest():
    return jload(os.path.join(SRC, "manifest.json"), {}) or {}


def load_rule_files():
    """返回 [{'file','title','version','applies_items','rules':[...]}]，按 RULE_FILES 顺序。"""
    out = []
    for fn in RULE_FILES:
        d = jload(os.path.join(RULES, fn))
        if not isinstance(d, dict):
            continue
        rec = dict(d)
        rec["file"] = fn
        out.append(rec)
    return out


def item_name(item_code, items=None):
    for it in (items or guide_items()):
        if it.get("code") == item_code:
            return it.get("name", "")
    return ""


def _tag_match(tag, name):
    """applies 里的 #标签 口径（与 SKILL.md §3 一致）。"""
    if tag == "#变更":
        return "变更" in name
    if tag == "#换证":
        return "换证" in name
    if tag == "#初次":
        return ("初次" in name or "新办" in name or "新设" in name or
                not any(k in name for k in ("变更", "换证", "注销", "备案")))
    if tag == "#注销":
        return "注销" in name
    if tag == "#备案":
        return "备案" in name
    return False


def rule_applies(rule, code, name=""):
    for a in rule.get("applies", []):
        if a == "*":
            return True
        if a == code:
            return True
        if isinstance(a, str) and a.startswith("#") and _tag_match(a, name):
            return True
    return False


def file_applies(rf, code):
    """规则文件级 applies_items 闸门（'*' 或含该事项代码）。"""
    ai = rf.get("applies_items") or ["*"]
    return "*" in ai or code in ai


def applicable_rules(code, name=None):
    """按事项筛出应判规则，保持 通用 → A/B/C/E 文件顺序、文件内 id 顺序。
    先过文件级 applies_items，再看规则 applies（'*'/代码/#标签）。"""
    if name is None:
        name = item_name(code)
    if code.startswith("OUT-"):
        return []          # 未覆盖事项：按 SKILL.md 直接说明并停止，不硬审
    out = []
    for rf in load_rule_files():
        if not file_applies(rf, code):
            continue
        for r in rf.get("rules", []):
            if rule_applies(r, code, name):
                out.append({"rule": r.get("id"), "file": rf["file"], "title": r.get("title", ""),
                            "type": r.get("type", ""), "severity": r.get("severity", ""),
                            "applies": r.get("applies", []), "method": r.get("method", ""),
                            "basis": r.get("basis", [])})
    return out


def all_rules():
    out = []
    for rf in load_rule_files():
        for r in rf.get("rules", []):
            out.append((rf, r))
    return out


def ruleset_versions(rule_files=None):
    return {rf["file"]: rf.get("version", "") for rf in (rule_files or load_rule_files())}


def rules_ver(rule_files=None):
    """各文件版本一致则取该值，否则 'mixed:文件@版本,…'。"""
    vs = ruleset_versions(rule_files)
    uniq = {v for v in vs.values() if v}
    if len(uniq) == 1:
        return uniq.pop()
    return "mixed:" + ",".join("%s@%s" % (k.replace(".json", ""), v) for k, v in vs.items())
