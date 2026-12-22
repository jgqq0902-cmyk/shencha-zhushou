#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交付前闸门：校验 report.json 是否守「输出契约」和硬约束。任何模型都要跑这一关。

用法：
  python3 tools/validate.py <report.json> [--prep prep.json] [--text-dir <_extract/text>]
                            [--evidence] [--json] [--strict]

退出码：0=无 error；1=有 error（不得交付）；--strict 时 warning 也算失败。
--text-dir 默认自动找 report.json 同级的 _extract/text；--evidence 才做引号片段定位（默认关）。

检查项（码）：
  E01 解析/顶层结构    E02 缺顶层键        E03 item.code 不存在
  E04 finding 结构/枚举 E05 rule 重复       E06 自增规则（不在应判集合）
  E07 漏判（应判规则无 finding）            E08 fail 缺页码
  E09 fail 缺证据      E10 uncertain 缺问题/证据  E11 na 缺理由
  E12 结论与 severity 推导不一致            E13 uncertain_count 不一致
  W01 rules_ver 与规则库不符   W02 未锁定送审版本   W03 材料核对项数与指南不符
  W04 引号片段在抽取文本中定位不到（仅 --evidence；扫描页证据会误报，人工复核）
  W05 prep.json 与当前规则库不一致（规则已升版，需重跑 prep）
"""
import os, sys, re, argparse, json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C


def _page_ok(p):
    if isinstance(p, bool):
        return False
    if isinstance(p, int):
        return p > 0
    if isinstance(p, str):
        return bool(re.search(r"\d", p))
    return False


def _find_text_dir(report_path):
    base = os.path.dirname(os.path.abspath(report_path))
    for cand in (os.path.join(base, "_extract", "text"), os.path.join(base, "text"),
                 os.path.join(base, "..", "_extract", "text")):
        if os.path.isdir(cand):
            return cand
    return None


def _load_texts(text_dir):
    """返回 {文件名(去后缀): 规整后全文} 与 全文拼接。"""
    files, allt = {}, []
    for fn in sorted(os.listdir(text_dir)):
        if not fn.lower().endswith(".txt"):
            continue
        try:
            with open(os.path.join(text_dir, fn), "r", encoding="utf-8", errors="replace") as f:
                t = C.squash(f.read())
        except Exception:
            continue
        files[os.path.splitext(fn)[0]] = t
        allt.append(t)
    return files, "".join(allt)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("report")
    ap.add_argument("--prep")
    ap.add_argument("--text-dir")
    ap.add_argument("--evidence", action="store_true", help="做引号片段定位（默认关）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()

    errors, warns = [], []

    def E(code, msg):
        errors.append({"code": code, "msg": msg})

    def W(code, msg):
        warns.append({"code": code, "msg": msg})

    rep = C.jload(a.report)
    if not isinstance(rep, dict):
        E("E01", "无法解析为 JSON 对象：%s" % a.report)
        _emit(errors, warns, a.json, a.report, a.strict)
        return 1

    for k in ("schema", "item", "conclusion", "findings", "rules_ver"):
        if k not in rep:
            E("E02", "缺顶层键：%s" % k)
    if rep.get("schema") != "shencha-report/1":
        W("W06", "schema 非 shencha-report/1：%r" % rep.get("schema"))

    items = {it["code"]: it for it in C.guide_items()}
    item = rep.get("item") if isinstance(rep.get("item"), dict) else {}
    code = item.get("code", "")
    if not code or code not in items:
        E("E03", "item.code 缺失或不在 guides.json：%r" % code)

    findings = rep.get("findings")
    if not isinstance(findings, list):
        findings = []
        E("E04", "findings 不是列表")
    findings = [f for f in findings if isinstance(f, dict)]

    # 规则库
    pool = {}
    for rf, r in C.all_rules():
        pool[r.get("id")] = r
    expected = []
    if code in items:
        expected = [r["rule"] for r in C.applicable_rules(code, items[code].get("name", ""))]

    seen, dup = set(), []
    for i, f in enumerate(findings):
        rid, res = f.get("rule"), f.get("result")
        if not rid or not isinstance(rid, str):
            E("E04", "findings[%d] 缺 rule" % i)
            continue
        if rid in seen:
            dup.append(rid)
        seen.add(rid)
        if res not in C.RESULTS:
            E("E04", "%s 的 result 非法：%r（须为 pass/fail/na/uncertain）" % (rid, res))
        if rid not in pool:
            E("E06", "%s 不在规则库（自增规则须进 rule_candidates）" % rid)
        elif expected and rid not in expected:
            E("E06", "%s 不属于本事项应判集合（applies 不匹配 %s）" % (rid, code))
        if res == "fail":
            locs = f.get("locations") if isinstance(f.get("locations"), list) else []
            if not _page_ok(f.get("page")) and not any(_page_ok(l.get("page")) for l in locs if isinstance(l, dict)):
                E("E08", "%s fail 缺有效页码" % rid)
            if not str(f.get("evidence") or f.get("note") or "").strip():
                E("E09", "%s fail 缺 evidence/note" % rid)
        elif res == "uncertain":
            if not str(f.get("evidence") or f.get("question") or f.get("note") or "").strip():
                E("E10", "%s uncertain 缺 evidence/question" % rid)
        elif res == "na":
            if not str(f.get("reason") or f.get("note") or f.get("evidence") or "").strip():
                E("E11", "%s na 缺理由" % rid)
    if dup:
        E("E05", "规则重复出现：%s" % "、".join(sorted(set(dup))))
    if expected:
        missing = [r for r in expected if r not in seen]
        if missing:
            E("E07", "漏判 %d 条（应判 %d 条）：%s" % (len(missing), len(expected), "、".join(missing)))

    # 结论一致性
    uncertain = [f for f in findings if f.get("result") == "uncertain"]
    fails = [f for f in findings if f.get("result") == "fail"]

    def sev_of(f):
        s = f.get("severity") or (pool.get(f.get("rule"), {}) or {}).get("severity") or "补正"
        return s if s in C.SEVERITIES else "补正"

    if fails:
        rank = {"补正": 1, "退回": 2, "不予受理": 3}
        exp = max((sev_of(f) for f in fails), key=lambda s: rank.get(s, 1))
    else:
        exp = "通过（待确认 %d 项）" % len(uncertain) if uncertain else "通过"
    concl = str(rep.get("conclusion") or "").strip().replace(" ", "")
    expn = exp.replace(" ", "")
    ok = (concl == expn) or (expn == "通过" and concl.startswith("通过"))
    if not ok:
        E("E12", "conclusion=%r，按 fail 最重 severity 推导应为 %r" % (rep.get("conclusion"), exp))

    if "uncertain_count" in rep and rep.get("uncertain_count") != len(uncertain):
        E("E13", "uncertain_count=%r，实际 uncertain=%d" % (rep.get("uncertain_count"), len(uncertain)))

    # 版本
    cur_ver = C.rules_ver()
    if not str(rep.get("rules_ver") or "").strip():
        W("W01", "rules_ver 为空")
    elif rep.get("rules_ver") != cur_ver and not str(rep.get("rules_ver")).startswith("mixed"):
        W("W01", "rules_ver=%s，规则库当前为 %s（若规则已升级需复跑）" % (rep.get("rules_ver"), cur_ver))

    # files 版本锁定
    files = rep.get("files") if isinstance(rep.get("files"), list) else []
    if files:
        locked = [f for f in files if isinstance(f, dict) and f.get("locked") is True]
        if not locked:
            W("W02", "files 中无 locked=true，未锁定送审版本（无法区分送审版与历史版）")
        for f in files:
            if not isinstance(f, dict) or not f.get("name"):
                W("W02", "files[] 条目缺 name")

    # 材料核对
    mc = rep.get("material_check")
    if isinstance(mc, list) and code in items:
        mats = items[code].get("materials", [])
        if mc and len(mc) != len(mats):
            W("W03", "material_check 有 %d 项，指南材料清单 %d 项" % (len(mc), len(mats)))
        for x in mc:
            if isinstance(x, dict) and not isinstance(x.get("submitted"), bool):
                W("W03", "material_check 第 %r 项缺 submitted(bool)" % x.get("no"))

    # prep 一致性
    if a.prep:
        prep = C.jload(a.prep) or {}
        if prep.get("rules_ver") and prep.get("rules_ver") != cur_ver:
            W("W05", "prep.json 版本 %s 与当前规则库 %s 不一致，建议重跑 prep.py" % (prep.get("rules_ver"), cur_ver))
        pr = set(prep.get("rule_ids") or [])
        if pr and expected and pr != set(expected):
            W("W05", "prep.rule_ids 与当前应判集合不一致（差 %d 条）" % len(pr.symmetric_difference(set(expected))))

    # 证据引号片段定位（--evidence 才跑；只用于抓凭空引号）
    text_dir = a.text_dir or _find_text_dir(a.report)
    if a.evidence and text_dir and os.path.isdir(text_dir):
        texts, allt = _load_texts(text_dir)
        if allt:
            q = re.compile(r"[“「\"]([^”」\"]{4,40})[”」\"]")
            for f in fails + uncertain:
                ev = str(f.get("evidence") or "")
                segs = []
                for s in q.findall(ev):
                    segs += [x for x in re.split(r"[…\.]{2,}", s) if len(C.squash(x)) >= 4]
                if not segs:
                    continue
                miss = [s for s in segs if C.squash(s) not in allt]
                if len(miss) * 2 > len(segs):
                    W("W04", "%s 有 %d/%d 段引号文字未在抽取文本中定位（可能为图像证据或转述，人工复核）：%s"
                      % (f.get("rule"), len(miss), len(segs), "、".join(miss[:2])))

    _emit(errors, warns, a.json, a.report, a.strict)
    if errors:
        return 1
    if a.strict and warns:
        return 1
    return 0


def _emit(errors, warns, as_json, path, strict):
    if as_json:
        print(json.dumps({"report": path, "errors": errors, "warnings": warns,
                          "ok": not errors}, ensure_ascii=False, indent=1))
        return
    print("validate %s：ERROR %d，WARN %d" % (os.path.basename(path), len(errors), len(warns)))
    for e in errors:
        print("  ERROR %s %s" % (e["code"], e["msg"]))
    for w in warns:
        print("  warn  %s %s" % (w["code"], w["msg"]))
    print("  结论：%s" % ("通过闸门，可交付" if not errors else "未通过，不得交付；按上述 ERROR 改 report.json 后重跑"))


if __name__ == "__main__":
    sys.exit(main())
