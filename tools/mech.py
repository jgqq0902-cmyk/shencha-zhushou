#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""机检层：把「不靠判断、只靠规则」的检查先跑掉，输出候选信号供模型复核。

用法：python3 tools/mech.py <_extract> [-o <_extract>/mech.json]

只做三件确定性的活：
  证号：身份证号 / 统一社会信用代码 的长度与校验位（对应 G-06）
  日期：正文中日期的时间线（对应 G-05 申请表日期、G-09 版本日期）
输出 mech.json：signals（疑点，带 rule_hint）+ dates（时间线）。均为提示，不构成结论。
"""
import os, sys, re, argparse, json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

HEAD = re.compile(r"^=====\s*p\.(\d+)\s*=====\s*$", re.M)
USCC_CS = "0123456789ABCDEFGHJKLMNPQRTUWXY"
USCC_W = [1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28]


def id_ok(s):
    if len(s) != 18 or not re.match(r"^\d{17}[\dXx]$", s):
        return False
    w = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
    cs = "10X98765432"
    return cs[sum(int(s[i]) * w[i] for i in range(17)) % 11] == s[17].upper()


def uscc_ok(s):
    s = s.upper()
    if len(s) != 18 or any(ch not in USCC_CS for ch in s):
        return False
    total = sum(USCC_CS.index(s[i]) * USCC_W[i] for i in range(17))
    r = 31 - total % 31
    return USCC_CS[0 if r == 31 else r] == s[17]


def load_pages(path):
    txt = open(path, "r", encoding="utf-8", errors="replace").read()
    parts, last, pg = [], 0, None
    for m in HEAD.finditer(txt):
        if last == 0 and txt[:m.start()].strip():
            parts.append((None, txt[:m.start()]))
        if m.start() > last:
            parts.append((pg, txt[last:m.start()]))
        pg, last = int(m.group(1)), m.end()
    parts.append((pg, txt[last:]))
    return parts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("extract_dir", help="extract.py 的输出目录（含 text/ 与 index.json）")
    ap.add_argument("-o", "--out", default=None)
    a = ap.parse_args()
    tdir = os.path.join(a.extract_dir, "text")
    if not os.path.isdir(tdir):
        tdir = a.extract_dir
    signals, dates = [], []
    for fn in sorted(os.listdir(tdir)):
        if not fn.lower().endswith(".txt"):
            continue
        name = fn[:-4]
        for pg, body in load_pages(os.path.join(tdir, fn)):
            if not body.strip():
                continue
            flat = re.sub(r"[ \t\u3000]+", " ", body)

            for m in re.finditer(r"(?:身份证|身份号码|证件号码|证件号|证号)[^\dA-Za-z]{0,12}(\d{14,20}[Xx]?)", flat):
                v = m.group(1)
                if id_ok(v) or uscc_ok(v):
                    continue
                if len(v) != 18:
                    signals.append({"kind": "id_len", "rule_hint": "G-06", "file": name, "page": pg,
                                    "value": v, "detail": "疑似身份证号仅 %d 位（应为 18 位）" % len(v)})
                else:
                    signals.append({"kind": "id_checksum", "rule_hint": "G-06", "file": name, "page": pg,
                                    "value": v, "detail": "18 位身份证号校验位不通过，疑误"})

            for m in re.finditer(r"(?:统一社会信用代码|信用代码)[^\dA-Za-z]{0,10}([0-9A-Za-z]{15,20})", flat):
                v = m.group(1)
                if uscc_ok(v):
                    continue
                if len(v) != 18:
                    signals.append({"kind": "uscc_len", "rule_hint": "G-06", "file": name, "page": pg,
                                    "value": v, "detail": "统一社会信用代码仅 %d 位（应为 18 位）" % len(v)})
                else:
                    signals.append({"kind": "uscc_checksum", "rule_hint": "G-06", "file": name, "page": pg,
                                    "value": v, "detail": "统一社会信用代码校验位不通过，疑误"})

            for m in re.finditer(r"(20\d{2})\s*[年\-/.]\s*(\d{1,2})\s*[月\-/.]\s*(\d{1,2})\s*日?", flat):
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
                if 1 <= mo <= 12 and 1 <= d <= 31:
                    dates.append({"file": name, "page": pg, "date": "%04d-%02d-%02d" % (y, mo, d)})

    out = {"schema": "shencha-mech/1", "generated_by": "mech.py", "signals": signals,
           "dates": dates[:400], "dates_total": len(dates),
           "note": "机检信号与日期时间线仅为提示，不构成审查结论；结论一律写入 report.json 并带页码证据。"}
    dst = a.out or os.path.join(a.extract_dir, "mech.json")
    C.jdump(out, dst)
    print(json.dumps({"out": dst, "signals": len(signals), "dates": len(dates),
                      "hint": [s["detail"] for s in signals[:5]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
