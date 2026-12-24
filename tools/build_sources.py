#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从本地「法规依据」目录与办事指南重新生成 sources/ 下的三份数据：
   sources/guides.json        事项索引与材料清单（26 个在办事项 + 7 个暂未纳入）
   sources/manifest.json      依据台账（法规、标准、工作规程；含现行状态与替代关系）
   sources/条文摘录/*.md       有文字层的法规按条切分，带 PDF 页码
用法：python3 tools/build_sources.py [法规依据根目录]
"""
import os, re, sys, json, glob, subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = C.docs_root(sys.argv[1] if len(sys.argv) > 1 else None)
if not ROOT:
    print("未找到法规依据原件目录：传参 <目录>、设环境变量 SHENCHA_DOCS_ROOT，或在 sources/config.json 填 docs_root。", file=sys.stderr)
    sys.exit(2)
AS_OF = "2026-12-24"

# ---------------------------------------------------------------- guides.json
# (code, class, 指南所在文件夹, 文件名关键字)
ITEMS = [
    ("A-SG-PORT-01", "A", "港口工程", "港口工程建设项目施工图设计审批（设区的市级权限）（初次审批）"),
    ("A-SG-PORT-02", "A", "港口工程", "港口工程建设项目施工图设计审批（设区的市级权限）（变更审批）"),
    ("A-SG-HD-01", "A", "航道工程", "施工图设计审批（设区的市级）（初次审批）"),
    ("A-SG-HD-02", "A", "航道工程", "施工图设计审批（设区的市级）（变更审批）"),
    ("B-HP-01", "B", "航道工程", "航道通航条件影响评价（审核）"),
    ("B-HP-02", "B", "航道工程", "航道通航条件影响评价（变更）"),
    ("C-AB-01", "C", "航道工程", "长江干线以外内河专用航标设置"),
    ("C-SG-01", "C", "航道工程", "内河通航水域、岸线施工作业许可（设区的市级权限）（新设）"),
    ("C-SG-02", "C", "航道工程", "内河通航水域、岸线施工作业许可（设区的市级权限）（变更）"),
    ("C-AX-01", "C", "港口工程", "建设港口设施使用非深水岸线审批（设区的市级权限）（新设）"),
    ("C-AX-02", "C", "港口工程", "建设港口设施使用非深水岸线审批（设区的市级权限）（变更）"),
    ("C-GKJY-01", "C", "港口工程", "港口经营许可（设区的市级权限）（新设）"),
    ("C-SYJY-01", "C", "水路运输", "省际普通货船运输、省内水路运输经营许可（设区的市级权限）（新办）"),
    ("C-SYJY-02", "C", "水路运输", "省际普通货船运输、省内水路运输经营许可（设区的市级权限）（到期换证）"),
    ("C-YL-01", "C", "水路运输", "新增省内客船、危险品船运力审批"),
    ("C-YYZ-01", "C", "水路运输", "省内水路运输船舶营业运输证配发（新办）"),
    ("C-YYZ-02", "C", "水路运输", "省内水路运输船舶营业运输证配发（到期换证）"),
    ("E-CB-SY-01", "E", "船舶登记", "船舶所有权登记"),
    ("E-CB-DY-01", "E", "船舶登记", "船舶抵押权登记"),
    ("E-CB-GZ-01", "E", "船舶登记", "光船租赁登记"),
    ("E-CB-BG-01", "E", "船舶登记", "船舶变更登记"),
    ("E-CB-ZX-01", "E", "船舶登记", "船舶注销登记"),
    ("E-BA-01", "E", "水路运输", "水路运输业务变化事项的备案(法定代表人"),
    ("E-BA-02", "E", "水路运输", "水路运输业务变化事项的备案(主要股东"),
    ("E-BA-03", "E", "水路运输", "从事船舶代理、水路旅客代理、水路货物运输代理业务的备案"),
    ("E-BA-04", "E", "水路运输", "水路旅客班轮运输业务经营者对班轮运输航线停止经营的备案"),
    # 以下 7 项暂未纳入规则覆盖
    ("OUT-CH-01", "OUT", "航道工程", "初步设计审批（设区的市级）（初次审批）"),
    ("OUT-CH-02", "OUT", "航道工程", "初步设计审批（设区的市级）（变更审批）"),
    ("OUT-PORT-01", "OUT", "港口工程", "港口工程建设项目初步设计审批（设区的市级权限）（初次审批）"),
    ("OUT-PORT-02", "OUT", "港口工程", "港口工程建设项目初步设计审批（设区的市级权限）（变更审批）"),
    ("OUT-YS-01", "OUT", "港口工程", "政府投资的港口工程建设项目竣工验收"),
    ("OUT-YS-02", "OUT", "航道工程", "航道工程建设项目竣工验收"),
    ("OUT-AQ-01", "OUT", "港口工程", "危险货物港口建设项目安全设施设计审查"),
]


def clean(t):
    t = re.sub(r"[ \t\u3000]+", " ", t)
    return "\n".join(l.strip() for l in t.splitlines() if l.strip())


def read_guide(path):
    if path.endswith(".docx"):
        import zipfile
        with zipfile.ZipFile(path) as z:
            x = z.read("word/document.xml").decode("utf8", "ignore")
        x = x.replace("</w:p>", "\n")
        t = re.sub(r"<[^>]+>", "", x)
    else:
        b = open(path, "rb").read()
        if b[:2] == b"PK":
            import zipfile
            with zipfile.ZipFile(path) as z:
                x = z.read("word/document.xml").decode("utf8", "ignore")
            x = x.replace("</w:p>", "\n")
            t = re.sub(r"<[^>]+>", "", x)
        else:
            t = b.decode("utf8", "ignore").replace("</w:p>", "\n")
            t = re.sub(r"<[^>]+>", "", t)
    return clean(t)


def section(t, start_kw, end_kws):
    a = t.find(start_kw)
    if a < 0:
        return ""
    b = len(t)
    for k in end_kws:
        i = t.find(k, a + len(start_kw))
        if i > 0:
            b = min(b, i)
    return t[a + len(start_kw):b].strip()


def parse_materials(sec):
    """sec 从「申请材料」标题之后开始，到下一节标题为止；表头 6 列后按序号切段。"""
    lines = sec.splitlines()
    head = ["序号", "申请材料名称", "申请材料要求", "样本", "申请材料出具部门", "备注"]
    while lines and lines[0] in head:
        lines.pop(0)
    items, cur = [], None
    for ln in lines:
        if re.fullmatch(r"\d{1,2}", ln):
            if cur is not None:
                items.append(cur)
            cur = {"no": int(ln), "fields": []}
        elif cur is not None:
            cur["fields"].append(ln)
        if cur and len(cur["fields"]) > 12:
            break
    if cur is not None:
        items.append(cur)
    out = []
    for it in items:
        f = it["fields"]
        name = f[0] if f else ""
        note = f[-1] if len(f) > 1 else ""
        if note in ("无", "无。"):
            note = ""
        req = f[1] if len(f) > 1 else ""
        if req in ("无", "详见:", "无。"):
            req = ""
        out.append({"no": it["no"], "name": name, "req": req, "note": note})
    return out


def build_guides():
    base = os.path.join(ROOT, "03 办事指南")
    items, dup = [], []
    for code, cls, folder, kw in ITEMS:
        cand = glob.glob(os.path.join(base, folder, "*%s*" % kw))
        cand = [c for c in cand if c.endswith((".doc", ".docx"))]
        if not cand:
            print("!! 未找到指南", code, kw)
            continue
        cand.sort(key=lambda p: (not p.endswith(".doc"), len(os.path.basename(p))))
        p = cand[0]
        for d in cand[1:]:
            dup.append({"item": code, "dup_file": os.path.relpath(d, base)})
        t = read_guide(p)
        scope = section(t, "适用范围", ["二、", "三、", "四、", "五、", "六、", "二、事项"]) or "无"
        cond_kw = "申请条件"
        cond = section(t, cond_kw, ["申请材料", "四、", "七、", "八、"]) or ""
        m0 = re.search(r"(?m)^(?:[一二三四五六七八九十]+、)?申请材料\s*$", t)
        mat_sec = ""
        if m0:
            rest = t[m0.end():]
            cut = len(rest)
            for k in ["\n八、", "\n九、", "\n十、", "\n五、", "\n审查工作细则", "\n十一、", "\n注意事项"]:
                i = rest.find(k)
                if i >= 0:
                    cut = min(cut, i)
            mat_sec = rest[:cut].strip()
        # docx 格式以「七、申请材料」出现，section 取标题后的表头
        mats = parse_materials(mat_sec)
        items.append({
            "code": code, "class": cls, "name": os.path.basename(p).split("办事指南")[0],
            "guide_file": os.path.relpath(p, base),
            "scope": re.sub(r"\n", " ", scope)[:600],
            "conditions": re.sub(r"\n", " ", cond)[:1200],
            "materials": mats, "parsed_ok": bool(mats),
        })
    data = {"as_of": AS_OF, "note": "由 tools/build_sources.py 从 03 办事指南 解析生成；materials 为指南「申请材料」表逐项名称与备注。",
            "items": items, "duplicates": dup}
    outp = os.path.join(SKILL, "sources", "guides.json")
    with open(outp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    print("guides.json:", len(items), "项；材料清单为空:", [i["code"] for i in items if not i["materials"]])
    return data


# -------------------------------------------------------------- manifest.json
DOC_IDS = [
    ("港口法", "FL-PORT", "法律"), ("航道法", "FL-CHANNEL", "法律"), ("安全生产法", "FL-SAFE", "法律"),
    ("内河交通安全管理条例", "REG-INLAND", "行政法规"), ("航道管理条例", "REG-CHANNEL", "行政法规"),
    ("航标条例", "REG-ATON", "行政法规"), ("国内水路运输管理条例", "REG-WT", "行政法规"),
    ("港口危险货物安全管理规定", "REG-DGR", "部门规章"), ("港口经营管理规定", "REG-PORT-OP", "部门规章"),
    ("航道工程建设管理规定", "REG-HDGC", "部门规章"), ("通航建筑物运行管理办法", "REG-LOCK", "部门规章"),
    ("港口工程建设管理规定", "REG-PORT-ENGC", "部门规章"),
    ("航道通航条件影响评价审核管理办法", "REG-HP-REVIEW", "部门规章"),
    ("船舶登记条例", "REG-SHIPREG", "行政法规"), ("船舶登记办法", "REG-SHIPREG-RULE", "部门规章"),
    ("公路水运工程安全生产监督管理办法", "REG-SAFE-CONSTR", "部门规章"),
    ("国内水路运输管理规定", "REG-WT-RULE", "部门规章"), ("国内水路运输辅助业管理规定", "REG-WT-AGENT", "部门规章"),
    ("四川省港口管理条例", "FL-SC-PORT", "地方性法规"), ("四川省航道条例", "FL-SC-CHANNEL", "地方性法规"),
    ("四川省水路交通管理条例", "FL-SC-WATER", "地方性法规"),
]
GUIDE_IDS = [
    ("船舶登记工作规程", "GUIDE-SHIPREG", "工作规程"), ("船舶登记工作指导手册", "GUIDE-SHIPREG-MANUAL", "工作手册"),
    ("海事政务服务指南（2024年）", "GUIDE-MSA-2024", "工作手册"),
    ("海事政务服务审核工作指南（第一批）", "GUIDE-MSA-REVIEW-1", "工作手册"),
    ("海务、机务管理人员最低配额表", "GUIDE-WT-QUOTA", "工作手册"),
    ("航运企业落实安全生产主体责任指南", "GUIDE-SHIP-SAFE", "规范性文件"),
    ("通航安全保障方案编制与技术评审办法", "GUIDE-NAV-SAFE", "规范性文件"),
    ("成都市通航水域", "GUIDE-CD-WATERS", "工作手册"),
    ("成都港批复稿", "GUIDE-CD-PORT", "工作手册"),
]
TITLE_OVERRIDES = {
    "GUIDE-NAV-SAFE": "水上水下作业和活动通航安全保障方案编制与技术评审管理办法（海通航〔2025〕44号）",
    "GUIDE-CD-WATERS": "成都市交通运输局关于成都市通航水域复核认定结果的公告（附认定汇总表）",
    "GUIDE-CD-PORT": "成都港总体规划（2020年9月印发稿）",
}
NOTE_OVERRIDES = {
    "GUIDE-NAV-SAFE": "海事局规范性文件：通航安全保障方案（保障措施、应急预案、责任制度）的编制内容、技术评审程序与要求",
    "GUIDE-CD-WATERS": "通航水域（航道、通航河道、通航湖泊）复核认定结果公告及汇总表：名称、起讫点、里程、备注规划等级",
    "GUIDE-CD-PORT": "成都市交通运输局2020年9月印发的成都港总体规划：港口现状、吞吐量预测、性质功能、岸线利用与港区布置规划",
}
OBSOLETE = [
    {"cited": "JTJ 300-2000", "status": "已废止", "successor": "JTS 154-2018（库内已收）", "verified": True},
    {"cited": "JTS 150-2007", "status": "已废止", "successor": "JTS/T 150-2022（库内已收）", "verified": True},
    {"cited": "JTJ 206-96", "status": "已废止", "successor": "JTS/T 142-1-2019（库内已收）", "verified": True},
    {"cited": "JTJ 311-97", "status": "已废止", "successor": "JTS 180-3-2018（库内已收）", "verified": True},
    {"cited": "JTS 180-4-2015", "status": "已被替代", "successor": "JTS 180-4-2020（库内已收）", "verified": True},
    {"cited": "交通部令2007年第1号", "status": "已废止", "successor": "交通运输部令2017年第25号《公路水运工程安全生产监督管理办法》（库内已收）", "verified": True},
]
MISSING = [
    {"id": "REG-WT-AGENT", "title": "国内水路运输辅助业管理规定（可读 PDF 版）",
     "why": "库内仅有 .doc，无文字层不可解析；E-BA-03 只能转引指南与备案要求"},
]


def norm_code(fn):
    m = re.search(r"(JTS(?:-T)?\s*\d+(?:-\d+)?-\d{4}|GB\s*\d+(?:\.\d+)?-\d{4})", fn)
    if not m:
        return None
    return m.group(1).replace(" ", "")


def build_manifest():
    docs, seen = [], set()
    for folder in ["01 法律法规规章", "06 工作手册与参考资料"]:
        for dirpath, _, files in os.walk(os.path.join(ROOT, folder)):
            for fn in sorted(files):
                if not fn.lower().endswith((".pdf", ".doc", ".docx")):
                    continue
                if "船员" in fn or "汇编" in fn:
                    continue
                rel = os.path.relpath(os.path.join(dirpath, fn), ROOT)
                for kw, did, cat in DOC_IDS + GUIDE_IDS:
                    if kw in fn:
                        if any(d["id"] == did for d in docs):
                            break
                        docs.append({"id": did, "title": os.path.splitext(fn)[0], "category": cat,
                                     "file": rel, "status": "现行", "text_layer": None, "note": ""})
                        break
    for d in docs:
        if d["id"] in TITLE_OVERRIDES:
            d["title"] = TITLE_OVERRIDES[d["id"]]
        if d["id"] in NOTE_OVERRIDES:
            d["note"] = NOTE_OVERRIDES[d["id"]]
    # 02 标准
    for dirpath, _, files in os.walk(os.path.join(ROOT, "02 标准规范")):
        for fn in sorted(files):
            if not fn.lower().endswith(".pdf"):
                continue
            code = norm_code(fn)
            if not code:
                continue
            if "局部修订" in fn:
                docs.append({"id": "GB50139-2014-REV2026", "title": fn[:-4], "category": "国家标准（局部修订）",
                             "file": os.path.relpath(os.path.join(dirpath, fn), ROOT),
                             "status": "2027-01-01 起施行", "text_layer": None,
                             "note": "GB 50139-2014 局部修订条文（住建部公告 2026 年第 151 号）"})
                continue
            if code in seen:
                continue
            seen.add(code)
            cat = "国家标准" if code.startswith("GB") else "行业标准"
            docs.append({"id": code, "title": os.path.splitext(fn)[0], "category": cat,
                         "file": os.path.relpath(os.path.join(dirpath, fn), ROOT),
                         "status": "现行", "text_layer": None, "note": ""})
    # 文字层检测（读前 2 页）
    for d in docs:
        p = os.path.join(ROOT, d["file"])
        try:
            if p.lower().endswith(".pdf"):
                r = subprocess.run(["pdftotext", "-l", "4", p, "-"], capture_output=True,
                                   encoding="utf-8", errors="replace")
                d["text_layer"] = len(r.stdout.strip()) > 40
            else:
                d["text_layer"] = d["id"] != "REG-WT-AGENT"
        except Exception:
            d["text_layer"] = False
    data = {"as_of": AS_OF, "note": "id 为规则 basis.src 的取值；text_layer=false 的文件为扫描件/不可解析，条文须读图核对。",
            "docs": docs, "obsolete_citations": OBSOLETE, "missing": MISSING}
    with open(os.path.join(SKILL, "sources", "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    print("manifest.json:", len(docs), "份；扫描件:", [d["id"] for d in docs if d["text_layer"] is False][:12])
    return data


# --------------------------------------------------------------- 条文摘录
CN_NUM = "一二三四五六七八九十百零"
CLAUSE_RE = re.compile(r"(?m)^\s*(第[%s]{1,6}条)\s*" % CN_NUM)

# 需要自动摘录的法规（有文字层）
EXCERPT_IDS = ["FL-PORT", "FL-CHANNEL", "FL-SAFE", "REG-INLAND", "REG-CHANNEL", "REG-ATON",
               "REG-WT", "REG-DGR", "REG-PORT-OP", "REG-HDGC", "REG-LOCK", "REG-WT-RULE",
               "FL-SC-PORT", "FL-SC-CHANNEL", "FL-SC-WATER", "GUIDE-SHIPREG",
               "REG-PORT-ENGC", "REG-HP-REVIEW", "REG-SHIPREG", "REG-SHIPREG-RULE", "REG-SAFE-CONSTR",
               "GUIDE-NAV-SAFE"]
# 按自身「1.1 / 2.3.1 / 3.1.1.1」编号分条（不是「第X条」体例）的规范性文件/指南
NUM_EXCERPT_IDS = ["GUIDE-SHIP-SAFE"]
# 版式 PDF 在字间插空格、条号被拆开（第 十 三条），摘录前需先收紧字间空格
SPACED_EXCERPT_IDS = ["GUIDE-NAV-SAFE"]
# 文字层缺字/版面串行的手工校正（仅针对摘录正文，原件不动）
EXCERPT_BODY_FIX = {
    "GUIDE-NAV-SAFE": [
        ("为规范水上水下作业和活动通航安全保障方案编制与技术评审管理工作，维护通航秩序，保障通航安全，根据《中 （交通运华人民共和国水上水下作业和活动通航安全管理规定》输部令2021年第24号），制定本办法。",
         "为规范水上水下作业和活动通航安全保障方案编制与技术评审管理工作，维护通航秩序，保障通航安全，根据《中华人民共和国水上水下作业和活动通航安全管理规定》（交通运输部令2021年第24号），制定本办法。"),
        ("技术评审专家人数不少于人，且总数为单数。", "技术评审专家人数不少于3人，且总数为单数。"),
        ("本办法自年月日起施行。《涉水工程 （海通航施工通航安全保障方案编制与技术评审管理办法》〔〕号）同时废止。",
         "本办法自2025年3月20日起施行。《涉水工程施工通航安全保障方案编制与技术评审管理办法》（海通航〔2019〕147号）同时废止。"),
    ],
}

CJK = r"\u4e00-\u9fff，。、；：？！（）《》“”‘’〔〕％%"
NUM_CLAUSE_RE = re.compile(r"^(\d+(?:\.\d+){2,3})\s*(\S.*)$")
NUM_HEAD_RE = re.compile(r"^(\d{1,2}(?:\.\d+)?)([^\d.\s].*)$")


def cjk_join(t):
    """去掉 PDF 为对齐在汉字/全角标点之间插入的空格；再把「1. 4. 1」并成「1.4.1」。"""
    t = re.sub(r"(?<=[%s])[ \t]+(?=[%s])" % (CJK, CJK), "", t)
    t = re.sub(r"(?<=[\u4e00-\u9fff])[ \t]+(?=[0-9A-Za-z])|(?<=[0-9A-Za-z])[ \t]+(?=[\u4e00-\u9fff])", "", t)
    return re.sub(r"(\d)\.[ \t]+(?=\d)", r"\1.", t)


def numeric_excerpt(d):
    """逐页清洗后按编号切条，返回 (md 文本, {编号: 页码})。"""
    p = os.path.join(ROOT, d["file"])
    raw = subprocess.run(["pdftotext", "-layout", p, "-"], capture_output=True,
                         encoding="utf-8", errors="replace").stdout
    clauses, seen = [], set()
    cur = None  # [no, page, [body lines]]

    def flush():
        if cur is not None and cur[0] not in seen:
            seen.add(cur[0])
            clauses.append((cur[0], cur[1], cur[0] + " " + "".join(cur[2])))

    for pgno, pg in enumerate(raw.split("\f"), 1):
        if len(re.findall(r"\.{5,}", pg)) >= 3:      # 目录页
            continue
        pg = re.sub(r"—\s*\d+\s*[—-]", "", pg)
        pg = cjk_join(pg)
        lines = [re.sub(r"[ \t\u3000]+", " ", l).strip() for l in pg.splitlines()]
        lines = [l for l in lines if l]
        for l in lines:
            m = NUM_CLAUSE_RE.match(l)
            if m and len(m.group(1)) <= 9 and not re.match(r"^\d+\.\d+\.\d+\.\d+\.\d+", l):
                flush()
                cur = [m.group(1), pgno, [m.group(2)]]
                continue
            h = NUM_HEAD_RE.match(l)
            if h and len(l) <= 30 and not re.search(r"[，。；：、]", l):
                flush()          # 章/节标题：结束上一条
                cur = None
                continue
            if cur is not None:
                cur[2].append(l)
    flush()
    lines = ["# %s" % d["title"], "",
             "- id: %s" % d["id"], "- 文件: %s" % d["file"], "- 状态: %s" % d["status"],
             "- 来源: 由 PDF 文字层自动摘录（tools/build_sources.py），页码为 PDF 物理页；"
             "按文件自身编号（如 2.3.1、3.1.1.1）分条，条文比对以原文为准", ""]
    idx = {}
    for no, pg, body in clauses:
        lines.append("## %s（p.%d）" % (no, pg))
        lines.append(body)
        lines.append("")
        idx[no] = pg
    return "\n".join(lines), idx


def build_excerpts(manifest):
    outdir = os.path.join(SKILL, "sources", "条文摘录")
    os.makedirs(outdir, exist_ok=True)
    index = {}
    for d in manifest["docs"]:
        if d["id"] in NUM_EXCERPT_IDS and d["text_layer"]:
            md, idx = numeric_excerpt(d)
            with open(os.path.join(outdir, "%s.md" % d["id"]), "w", encoding="utf-8") as fh:
                fh.write(md)
            index[d["id"]] = idx
            continue
        if d["id"] not in EXCERPT_IDS or not d["text_layer"]:
            continue
        p = os.path.join(ROOT, d["file"])
        raw = subprocess.run(["pdftotext", "-layout", p, "-"], capture_output=True,
                             encoding="utf-8", errors="replace").stdout
        pages = raw.split("\f")
        # 重新拼成带页码标记的文本
        buf, marks = [], []
        for i, pg in enumerate(pages, 1):
            if d["id"] in SPACED_EXCERPT_IDS:
                pg = cjk_join(pg)
            pg = re.sub(r"[ \t\u3000]+", " ", pg)
            pg = re.sub(r"\n\s*\n+", "\n", pg)
            marks.append((len("".join(buf)), i))
            buf.append(pg + "\n")

        text = "".join(buf)

        def page_of(pos):
            pg = 1
            for off, n in marks:
                if off <= pos:
                    pg = n
                else:
                    break
            return pg

        # 先合并被 PDF 折行的条号（如「第 二 十 五 条」）
        hits = [(m.start(), re.sub(r"\s+", "", m.group(1))) for m in CLAUSE_RE.finditer(text)]
        # 去重：同一编号连续出现时取首个
        clauses, seen_no = [], set()
        for i, (pos, no) in enumerate(hits):
            end = hits[i + 1][0] if i + 1 < len(hits) else len(text)
            body = re.sub(r"[ \t]+", " ", text[pos:end]).strip()
            body = re.sub(r"\n(?![（(])", "", body)
            body = re.sub(r"—\s*\d+\s*—", "", body)
            if no in seen_no:
                continue
            seen_no.add(no)
            clauses.append((no, page_of(pos), body))
        lines = ["# %s" % d["title"], "",
                 "- id: %s" % d["id"], "- 文件: %s" % d["file"], "- 状态: %s" % d["status"],
                 "- 来源: 由 PDF 文字层自动摘录（tools/build_sources.py），页码为 PDF 物理页；条文比对以原文为准", ""]
        index[d["id"]] = {}
        for no, pg, body in clauses:
            for a, b in EXCERPT_BODY_FIX.get(d["id"], []):
                body = body.replace(a, b)
            body = re.sub(r"\s*抄送：.*$", "", body, flags=re.S).rstrip()
            lines.append("## %s（p.%d）" % (no, pg))
            lines.append(body)
            lines.append("")
            index[d["id"]][no] = pg
        with open(os.path.join(outdir, "%s.md" % d["id"]), "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
    with open(os.path.join(outdir, "index.json"), "w", encoding="utf-8") as fh:
        json.dump(index, fh, ensure_ascii=False, indent=1)
    print("条文摘录:", len(index), "份")


if __name__ == "__main__":
    g = build_guides()
    m = build_manifest()
    build_excerpts(m)
