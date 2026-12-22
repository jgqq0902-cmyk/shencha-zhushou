#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""换电脑第一件事：环境与数据自检，把「这台机器能跑到哪一步」摆明白。

用法：python3 tools/doctor.py [--json] [--docs-root <法规依据目录>]

退出码 0=可正常审查；1=有阻断项（缺数据/规则坏引用/无 PDF 后端）。
"""
import os, sys, re, shutil, platform, argparse, json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

OK, WARN, BAD, INFO = "OK", "WARN", "BAD", "--"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--docs-root")
    a = ap.parse_args()

    rows, bad, warn = [], [], []

    def add(level, name, msg):
        rows.append((level, name, msg))
        if level == BAD:
            bad.append(name)
        elif level == WARN:
            warn.append(name)

    # 1 运行时
    v = sys.version_info
    add(OK if v >= (3, 8) else WARN, "python", "%d.%d.%d (%s)" % (v[0], v[1], v[2], sys.executable))
    add(INFO, "platform", "%s %s" % (platform.system(), platform.release()))
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        add(OK, "stdout", "utf-8 输出可用")
    except Exception as e:
        add(WARN, "stdout", "无法置 utf-8：%s" % e)

    # 2 外部命令
    for cmd, lvl, use in (("pdftotext", BAD, "抽取 PDF 文本"), ("pdfinfo", WARN, "取页数/页面尺寸"),
                          ("pdftoppm", WARN, "扫描页转图（读图核对用）")):
        p = shutil.which(cmd)
        if p:
            add(OK, cmd, p)
        else:
            fb = "（将尝试 Python 兜底后端）" if cmd != "pdftoppm" else "（无兜底：扫描页不能转图，只能人工看图）"
            add(lvl, cmd, "未找到，%s不可用 %s" % (use, fb))

    # 3 Python 可选库
    for mod, use in (("fitz", "PyMuPDF：PDF 文本/转图兜底"), ("pypdf", "pypdf：PDF 文本兜底"),
                     ("olefile", "旧版 .doc 读取（辅助）"), ("PIL", "图像处理（可选）")):
        try:
            __import__(mod)
            add(OK, "py:" + mod, "已装（%s）" % use)
        except Exception:
            add(INFO, "py:" + mod, "未装（%s）" % use)

    # 4 技能数据文件
    need = ["SKILL.md", "sources/guides.json", "sources/manifest.json", "sources/条文摘录/index.json",
            "extract/extract.py", "templates/审查意见表.md", "templates/补正告知书.md"]
    for r in need:
        p = C.skill_file(*r.split("/"))
        add(OK if os.path.isfile(p) else BAD, "file", r)
    rfs = C.load_rule_files()
    for fn in C.RULE_FILES:
        if fn not in [x["file"] for x in rfs]:
            add(BAD, "rules", "缺失或无法解析：%s" % fn)

    # 5 数据完整性
    items = C.guide_items()
    codes = [it.get("code") for it in items]
    dup = {c for c in codes if codes.count(c) > 1}
    add(BAD if dup else OK, "guides", "%d 个事项%s" % (len(codes), "，重复：%s" % dup if dup else ""))
    m = C.load_manifest()
    mids = {d.get("id") for d in m.get("docs", [])}
    add(OK if mids else BAD, "manifest", "%d 份依据，as_of=%s" % (len(mids), m.get("as_of")))

    seen, bad_ref, bad_sev, bad_app = {}, [], [], []
    for rf, r in C.all_rules():
        rid = r.get("id")
        if rid in seen:
            bad_ref.append("%s 重复（%s 与 %s）" % (rid, seen[rid], rf["file"]))
        seen[rid] = rf["file"]
        for k in ("title", "type", "method", "severity", "applies", "basis"):
            if not r.get(k):
                bad_ref.append("%s 缺字段 %s" % (rid, k))
        if r.get("severity") not in C.SEVERITIES:
            bad_sev.append("%s=%r" % (rid, r.get("severity")))
        for ap in r.get("applies", []):
            if ap == "*":
                continue
            if ap.startswith("#"):
                if ap not in ("#变更", "#换证", "#初次", "#注销", "#备案"):
                    bad_app.append("%s:%s 未知标签" % (rid, ap))
            elif ap not in codes:
                bad_app.append("%s:%s 不在 guides" % (rid, ap))
        for b in r.get("basis", []):
            src = b.get("src") if isinstance(b, dict) else None
            if src and src not in ("guides.json", "manifest.json") and src not in mids:
                bad_ref.append("%s basis.src=%s 不在 manifest" % (rid, src))
    add(BAD if bad_ref else OK, "rules.ref", "；".join(bad_ref[:6]) if bad_ref else "%d 条规则，引用均可解析" % len(seen))
    add(BAD if bad_sev else OK, "rules.sev", "；".join(bad_sev) if bad_sev else "severity 均在枚举内")
    add(BAD if bad_app else OK, "rules.applies", "；".join(bad_app) if bad_app else "applies 代码均可解析")

    uncovered = [c for c in codes if not c.startswith("OUT-") and not C.applicable_rules(c)]
    add(BAD if uncovered else OK, "coverage", "未覆盖在办事项：%s" % uncovered if uncovered else
        "26 个在办事项均有适用规则")

    # 6 原件目录（仅重建 sources 时需要，运行不依赖）
    root = C.docs_root(a.docs_root)
    if root:
        miss = [d["file"] for d in m.get("docs", []) if d.get("file") and not os.path.isfile(os.path.join(root, d["file"]))]
        add(OK if not miss else WARN, "docs_root", "%s（%d 份依据中缺原件 %d 份%s）" % (
            root, len(m.get("docs", [])), len(miss), "：" + "、".join(miss[:2]) if miss else ""))
    else:
        add(WARN, "docs_root", "未找到法规依据原件目录（运行审查不受影响；重建 sources 时需 --docs-root 或设 %s）" % C.DOCS_ENV)

    # 7 规则/指南版本
    add(INFO, "rules_ver", C.rules_ver())

    if a.json:
        print(json.dumps({"rows": [{"level": l, "name": n, "msg": s} for l, n, s in rows],
                          "blocking": bad, "warnings": warn,
                          "verdict": "BLOCKED" if bad else "READY"}, ensure_ascii=False, indent=1))
    else:
        for l, n, s in rows:
            print("[%s] %-14s %s" % (l, n, s))
        print("-" * 60)
        print("自检结果：%s（阻断 %d，提醒 %d）" % ("不可用，先修阻断项" if bad else "可运行审查", len(bad), len(warn)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
