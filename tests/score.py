#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""基准件回归：对比 期望发现项 与 审查助手输出 report.json。

用法：python3 tests/score.py tests/简阳航标-2026/expected.json <report.json>
输出：命中／部分／漏报／误报，以及 fail 条目是否带页码与证据。
"""
import json, sys


def main():
    exp = json.load(open(sys.argv[1]))
    act = json.load(open(sys.argv[2]))
    findings = act.get("findings", [])
    fails = [f for f in findings if f.get("result") == "fail"]
    by_rule = {}
    for f in fails:
        by_rule.setdefault(f.get("rule"), []).append(f)

    hit = partial = miss = 0
    lines = []
    for e in exp["expected_findings"]:
        fs = by_rule.get(e["rule"], [])
        if not fs:
            miss += 1
            lines.append("MISS   %-8s %s" % (e["rule"], e.get("note", "")))
            continue
        text = " ".join(str(f.get(k, "")) for f in fs
                        for k in ("evidence", "note", "question", "reason", "desc"))
        kws = e.get("must_mention", [])
        lacking = [k for k in kws if k not in text]
        if lacking:
            partial += 1
            lines.append("PART   %-8s 缺关键词 %s" % (e["rule"], "、".join(lacking)))
        else:
            hit += 1
            lines.append("HIT    %-8s" % e["rule"])

    exp_ids = {e["rule"] for e in exp["expected_findings"]}
    extra = [f for f in fails if f.get("rule") not in exp_ids]
    no_ev = [f for f in fails if not f.get("page") or not (f.get("evidence") or f.get("note"))]

    n = len(exp["expected_findings"])
    print("\n".join(lines))
    print("-" * 52)
    print("期望 %d 项：命中 %d，部分 %d，漏报 %d" % (n, hit, partial, miss))
    print("误报（期望外 fail）：%d %s" % (len(extra), [f.get("rule") for f in extra]))
    print("无页码/无证据的 fail：%d %s" % (len(no_ev), [f.get("rule") for f in no_ev]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
