#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键自检：换电脑/换模型/改规则后先跑这个，确认技能在这台机器上是好的。

用法：python3 tests/selftest.py

做五件事：
  1 doctor.py 无阻断项
  2 26 个在办事项逐个 prep，规则集非空；7 个 OUT 事项规则集为空
  3 tests/*/report.json 逐份过 validate（含应判覆盖、结论推导）
  4 tests/*/expected.json 与 report.json 做基准回归（命中全数、零漏报）
  5 mech.py 证号校验位与长度检测：坏号必报、好号不报
"""
import os, sys, json, glob, io, tempfile, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SKILL, "tools"))
import common as C  # noqa

PY = sys.executable
fails = []


def run(args, **kw):
    return subprocess.run([PY] + args, capture_output=True, encoding="utf-8", errors="replace", **kw)


def check(name, ok, detail=""):
    print("[%s] %s %s" % ("OK" if ok else "FAIL", name, detail))
    if not ok:
        fails.append(name)


def main():
    tmp = tempfile.mkdtemp(prefix="shencha_selftest_")

    # 1 环境/数据
    r = run([os.path.join(SKILL, "tools", "doctor.py")])
    check("doctor", r.returncode == 0, r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr.strip())

    # 2 全事项规则覆盖
    bad = []
    for it in C.guide_items():
        code = it["code"]
        rules = C.applicable_rules(code)
        n = len([x for x in rules if not x["rule"].startswith("G-")])
        if code.startswith("OUT-"):
            if rules:
                bad.append("%s 应有 0 条" % code)
        elif n == 0:
            bad.append("%s 无类内规则" % code)
    check("prep_all_items", not bad, "；".join(bad[:4]))

    # 3/4 基准夹具
    for case in sorted(glob.glob(os.path.join(HERE, "*"))):
        if not os.path.isdir(case):
            continue
        rep = os.path.join(case, "report.json")
        exp = os.path.join(case, "expected.json")
        name = os.path.basename(case)
        if os.path.isfile(rep):
            code = (C.jload(rep) or {}).get("item", {}).get("code", "")
            prep = os.path.join(tmp, "prep_%s.json" % code)
            run([os.path.join(SKILL, "tools", "prep.py"), "--item", code, "-o", prep])
            r = run([os.path.join(SKILL, "tools", "validate.py"), rep, "--prep", prep])
            check("validate " + name, r.returncode == 0,
                  r.stdout.strip().splitlines()[0] if r.stdout.strip() else r.stderr.strip())
        if os.path.isfile(rep) and os.path.isfile(exp):
            r = run([os.path.join(HERE, "score.py"), exp, rep])
            last = [l for l in r.stdout.splitlines() if l.startswith("期望")]
            check("regress " + name, bool(last) and "漏报 0" in last[0],
                  last[0] if last else r.stdout.strip()[-120:])

    # 5 mech 校验位
    import mech
    good_id, bad_id = "11010519491231002X", "110105194912310021"
    good_uscc = "91350100M000100Y43"
    check("mech_id", mech.id_ok(good_id) and not mech.id_ok(bad_id) and not mech.id_ok("5139021998098164X"))
    check("mech_uscc", mech.uscc_ok(good_uscc))

    print("-" * 56)
    if fails:
        print("自检未通过：%s" % "、".join(fails))
        return 1
    print("自检通过：这台机器可运行本技能")
    return 0


if __name__ == "__main__":
    sys.exit(main())
