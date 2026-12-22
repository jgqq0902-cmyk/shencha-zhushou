#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""定事项 + 装任务包：把「该判哪些规则、每条规则要查什么、该事项要哪些材料」一次算好。

用法：
  python3 tools/prep.py --item C-GKJY-01 -o <输出目录>/prep.json
  python3 tools/prep.py --name "东博港口经营许可" --hint-dir <办件目录> -o <输出>/prep.json

--name 只给候选（字符二元组重合度），不替模型下结论；候选不明确时退出码 2，
由模型读 guides.json 的 name/scope 语义定码后带 --item 重跑。

输出 prep.json（schema shencha-prep/1）：
  item / materials（指南材料清单）/ applicable_rules（已按事项筛好，含 method、basis）
  rule_ids（findings 必须逐条覆盖的集合）/ rules_ver / sources（as_of、废止替代表、缺库）
  candidates（候选事项与分数）/ covered（是否属规则覆盖范围）
"""
import os, sys, re, argparse, json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

EXTS = (".pdf", ".doc", ".docx", ".xlsx", ".xls")


def bigrams(s):
    s = C.norm(s)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def rank_items(hint, items):
    hb = bigrams(hint)
    if not hb:
        return []
    rows = []
    for it in items:
        nb = bigrams(it.get("name", ""))
        if not nb:
            continue
        inter = len(hb & nb)
        cover = inter / len(nb)          # 事项名称被办件线索覆盖的比例
        dice = 2.0 * inter / (len(hb) + len(nb))
        rows.append({"code": it["code"], "name": it["name"],
                     "score": round(cover * 0.7 + dice * 0.3, 3), "cover": round(cover, 3)})
    rows.sort(key=lambda r: (-r["score"], r["code"]))
    return rows[:3]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--item", help="事项代码，如 C-GKJY-01")
    ap.add_argument("--name", help="事项名称线索（未定码时用于给候选）")
    ap.add_argument("--hint-dir", help="办件目录，用文件名补充线索")
    ap.add_argument("-o", "--out", default=None, help="prep.json 输出路径，默认打印到 stdout")
    a = ap.parse_args()

    g = C.load_guides()
    items = C.guide_items()
    by_code = {it["code"]: it for it in items}
    candidates = []
    hint = a.name or ""
    if a.hint_dir and os.path.isdir(a.hint_dir):
        try:
            hint += " " + " ".join(f for f in sorted(os.listdir(a.hint_dir)) if f.lower().endswith(EXTS))
        except Exception:
            pass
    if hint.strip():
        candidates = rank_items(hint, items)

    code = a.item
    if not code:
        if not candidates or candidates[0]["score"] < 0.25:
            print(json.dumps({"error": "无法自动定码，请读 guides.json 后带 --item 指定", "candidates": candidates},
                             ensure_ascii=False, indent=1))
            sys.exit(2)
        if len(candidates) > 1 and candidates[0]["score"] - candidates[1]["score"] < 0.1:
            print(json.dumps({"error": "候选接近，需语义判定后带 --item 指定", "candidates": candidates},
                             ensure_ascii=False, indent=1))
            sys.exit(2)
        code = candidates[0]["code"]

    if code not in by_code:
        print(json.dumps({"error": "事项代码不存在：%s" % code,
                          "codes": sorted(by_code)}, ensure_ascii=False))
        sys.exit(2)

    it = by_code[code]
    rfs = C.load_rule_files()
    rules = C.applicable_rules(code, it.get("name", ""))
    m = C.load_manifest()
    covered = not code.startswith("OUT-") and bool(rules)
    out = {
        "schema": "shencha-prep/1",
        "generated_by": "prep.py",
        "item": {k: it.get(k, "") for k in ("code", "class", "name", "scope", "conditions")},
        "materials": [{"no": x.get("no"), "name": x.get("name", ""), "req": x.get("req", ""),
                       "note": x.get("note", "")} for x in it.get("materials", [])],
        "rules_ver": C.rules_ver(rfs),
        "versions": C.ruleset_versions(rfs),
        "applicable_rules": rules,
        "rule_ids": [r["rule"] for r in rules],
        "rule_count": len(rules),
        "covered": covered,
        "sources": {
            "as_of": m.get("as_of"),
            "obsolete_citations": m.get("obsolete_citations", []),
            "missing": m.get("missing", []),
        },
        "candidates": candidates,
        "note": "本文件由 prep.py 生成；findings 必须逐条覆盖 rule_ids，不多不少（新问题进 rule_candidates）。",
    }
    if a.out:
        C.jdump(out, a.out)
        print(json.dumps({"out": a.out, "item": code, "rule_count": len(rules),
                          "covered": covered, "rules_ver": out["rules_ver"]}, ensure_ascii=False))
    else:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    if not covered:
        print(json.dumps({"warning": "该事项不在规则覆盖范围（OUT-*），按 SKILL.md 直接说明并停止", "item": code},
                         ensure_ascii=False), file=sys.stderr)
        sys.exit(3)


if __name__ == "__main__":
    main()
