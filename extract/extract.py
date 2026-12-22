#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把办件材料转成「带页码的文本 + 扫描页清单」，供审查助手逐条比对。

用法：
  python3 extract/extract.py <材料目录或文件...> [-o 输出目录] [--images] [--dpi 110]

输出（默认 <材料目录>/_extract/）：
  index.json            每份材料的页数、字符数、无文字层页码（扫描页）、页面尺寸、抽取后端
  text/<文件名>.txt      按 ===== p.N ===== 分页的文本（doc/docx/xlsx/ofd 为整文，无页码）
  img/<文件名>/p-NNN.png  仅 --images 时生成：把扫描页转图，供读图核对

跨机约定：PDF 后端优先 poppler(pdftotext/pdfinfo/pdftoppm)，缺则用 PyMuPDF(fitz)，再缺用 pypdf
（仅文本）。全部输出强制 UTF-8，Windows 控制台亦可。后端与版本记在 index.json 的 meta 里。
"""
import os, re, sys, json, zipfile, shutil, platform, argparse, subprocess

HEAD_PAGE = "===== p.%d =====\n"
VERSION = "2.0"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def _which(x):
    return shutil.which(x)


def _run(cmd, binary=False):
    try:
        if binary:
            return subprocess.run(cmd, capture_output=True)
        return subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return None


def _backend():
    if _which("pdftotext") and _which("pdfinfo"):
        return "poppler"
    try:
        import fitz  # noqa
        return "pymupdf"
    except Exception:
        pass
    try:
        import pypdf  # noqa
        return "pypdf"
    except Exception:
        pass
    return None


def _pdf_read(path):
    """返回 (pages, chunks[list[str]], sizes{int:[w,h]}, backend)。"""
    be = _backend()
    if be == "poppler":
        info = _run(["pdfinfo", path]).stdout or ""
        m = re.search(r"Pages:\s+(\d+)", info)
        pages = int(m.group(1)) if m else 0
        raw = _run(["pdftotext", "-layout", path, "-"]).stdout or ""
        chunks = raw.split("\f")
        sizes = {}
        box = _run(["pdfinfo", "-box", path]).stdout or ""
        for mm in re.finditer(r"Page\s+(\d+)\s+size:\s+([\d.]+)\s+x\s+([\d.]+)", box):
            n = int(mm.group(1))
            if n <= 30:
                sizes[n] = [round(float(mm.group(2)), 1), round(float(mm.group(3)), 1)]
        return pages, chunks, sizes, be
    if be == "pymupdf":
        import fitz
        doc = fitz.open(path)
        pages = len(doc)
        chunks = [doc[i].get_text("text") for i in range(pages)]
        sizes = {i + 1: [round(doc[i].rect.width, 1), round(doc[i].rect.height, 1)]
                 for i in range(min(30, pages))}
        doc.close()
        return pages, chunks, sizes, be
    if be == "pypdf":
        from pypdf import PdfReader
        r = PdfReader(path)
        chunks = [(p.extract_text() or "") for p in r.pages]
        return len(chunks), chunks, {}, be
    raise RuntimeError("无可用 PDF 后端：请安装 poppler-utils，或 pip install pymupdf / pypdf")


def pdf_extract(path, outdir, images=False, dpi=110):
    pages, chunks, sizes, be = _pdf_read(path)
    name = os.path.splitext(os.path.basename(path))[0]
    scanned, buf = [], []
    for i in range(pages):
        t = chunks[i] if i < len(chunks) else ""
        t = re.sub(r"[ \t\u3000]+", " ", t)
        t = "\n".join(l.rstrip() for l in t.splitlines())
        buf.append(HEAD_PAGE % (i + 1) + t.strip() + "\n")
        if len(re.sub(r"\s", "", t)) < 15:
            scanned.append(i + 1)
    with open(os.path.join(outdir, "text", name + ".txt"), "w", encoding="utf-8") as f:
        f.write("".join(buf))
    img_err = ""
    if images and scanned:
        imgdir = os.path.join(outdir, "img", name)
        os.makedirs(imgdir, exist_ok=True)
        for p in scanned[:40]:
            if not _render(path, p, imgdir, dpi):
                img_err = "无转图后端（pdftoppm/PyMuPDF），扫描页未转图"
                break
    rec = {"file": path, "kind": "pdf", "pages": pages, "scanned_pages": scanned,
           "page_sizes_pt": sizes, "backend": be}
    if img_err:
        rec["images_error"] = img_err
    return rec


def _render(path, p, imgdir, dpi=110):
    """单页转 PNG，文件名严格为 p-NNN.png。"""
    base = os.path.join(imgdir, "p-%03d" % p)
    png = base + ".png"
    if _which("pdftoppm"):
        _run(["pdftoppm", "-r", str(dpi), "-f", str(p), "-l", str(p), "-png", "-singlefile", path, base])
        if os.path.isfile(png):
            return True
    try:
        import fitz
        doc = fitz.open(path)
        z = dpi / 72.0
        pix = doc[p - 1].get_pixmap(matrix=fitz.Matrix(z, z))
        pix.save(png)
        doc.close()
        return os.path.isfile(png)
    except Exception:
        return False


def docx_text(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf8", "ignore")
    xml = xml.replace("</w:p>", "\n").replace("</w:tr>", "\n")
    t = re.sub(r"<[^>]+>", "", xml)
    return "\n".join(l.strip() for l in t.splitlines() if l.strip())


def doc_text(path):
    """旧版 .doc（OLE 复合文档）没有纯标准库解法；能判则判，不能判返回 None，不塞假文本。"""
    b = open(path, "rb").read()
    if b[:2] == b"PK":
        try:
            return docx_text(path)
        except Exception:
            return None
    t = b.decode("utf8", "ignore")
    if "<w:t" in t:
        t = t.replace("</w:p>", "\n").replace("</w:tr>", "\n")
        t = re.sub(r"<[^>]+>", "", t)
        return "\n".join(l.strip() for l in t.splitlines() if l.strip())
    try:
        import olefile
        if olefile.isOleFile(path):
            ole = olefile.OleFileIO(path)
            if ole.exists("WordDocument"):
                raw = ole.openstream("WordDocument").read()
                try:
                    txt = raw.decode("utf-16-le", "ignore")
                except Exception:
                    txt = ""
                # 只取连续可读中文/标点片段，宁缺毋滥
                segs = re.findall(r"[\u4e00-\u9fff，。、；：（）〔〕0-9A-Za-z《》%\-\s]{6,}", txt)
                segs = [re.sub(r"\s+", " ", s).strip() for s in segs]
                segs = [s for s in segs if len(re.sub(r"[^\u4e00-\u9fff]", "", s)) >= 4]
                if len("".join(segs)) >= 80:
                    return "\n".join(segs)
    except Exception:
        pass
    return None


def xlsx_text(path):
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    out = []
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            sx = z.read("xl/sharedStrings.xml").decode("utf8", "ignore")
            shared = [re.sub(r"<[^>]+>", "", si) for si in re.findall(r"<si>(.*?)</si>", sx, re.S)]
        for n in sorted(x for x in z.namelist() if x.startswith("xl/worksheets/sheet")):
            out.append("--- %s ---" % n)
            sx = z.read(n).decode("utf8", "ignore")
            for row in re.findall(r"<row[^>]*>(.*?)</row>", sx, re.S):
                cells = []
                for c in re.findall(r"<c ([^>]*)>(.*?)</c>", row, re.S):
                    attrs, body = c
                    v = re.search(r"<v>(.*?)</v>", body, re.S)
                    val = ""
                    if v:
                        val = v.group(1)
                        if 't="s"' in attrs and val.isdigit() and int(val) < len(shared):
                            val = shared[int(val)]
                    else:
                        val = "".join(re.findall(r"<t[^>]*>(.*?)</t>", body, re.S))
                    cells.append(val.replace("\n", " "))
                if any(x.strip() for x in cells):
                    out.append(" | ".join(cells))
    return "\n".join(out)


def ofd_text(path):
    """OFD（电子证照/公文常用）：zip 包内 Doc_*/Pages/*/Content.xml 的 TextCode 文本。"""
    out = []
    with zipfile.ZipFile(path) as z:
        pages = sorted(n for n in z.namelist() if re.search(r"Pages/[^/]+/Content\.xml$", n))
        for i, n in enumerate(pages, 1):
            xml = z.read(n).decode("utf8", "ignore")
            texts = re.findall(r"<(?:ofd:)?TextCode[^>]*>(.*?)</(?:ofd:)?TextCode>", xml, re.S)
            t = "\n".join(re.sub(r"<[^>]+>", "", x).strip() for x in texts if x.strip())
            out.append(HEAD_PAGE % i + t + "\n")
    return "".join(out) if out else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--images", action="store_true")
    ap.add_argument("--dpi", type=int, default=110)
    a = ap.parse_args()
    files = []
    for p in a.inputs:
        if os.path.isdir(p):
            for dp, dns, fs in os.walk(p):
                dns[:] = [d for d in dns if not d.startswith((".", "_"))]
                for f in sorted(fs):
                    if f.startswith((".", "~$")) or not f.lower().endswith((".pdf", ".doc", ".docx", ".xlsx", ".xls", ".ofd")):
                        continue
                    files.append(os.path.join(dp, f))
        elif os.path.isfile(p):
            files.append(p)
        else:
            print("不存在的输入：%s" % p, file=sys.stderr)
    if not files:
        print("未找到可抽取文件（.pdf/.doc/.docx/.xlsx/.xls/.ofd）。若材料只有图片，请转成 PDF 后再抽。", file=sys.stderr)
        sys.exit(2)
    base = os.path.dirname(os.path.abspath(files[0])) if len(files) == 1 else os.path.abspath(a.inputs[0])
    out = a.out or os.path.join(base, "_extract")
    os.makedirs(os.path.join(out, "text"), exist_ok=True)
    index = []
    for f in files:
        low = f.lower()
        name = os.path.splitext(os.path.basename(f))[0]
        tp = os.path.join(out, "text", name + ".txt")
        try:
            if low.endswith(".pdf"):
                rec = pdf_extract(f, out, a.images, a.dpi)
            elif low.endswith(".docx"):
                t = docx_text(f)
                with open(tp, "w", encoding="utf-8") as fh:
                    fh.write(t)
                rec = {"file": f, "kind": "docx", "pages": None, "chars": len(t), "scanned_pages": []}
            elif low.endswith(".doc"):
                t = doc_text(f)
                if t is None:
                    with open(tp, "w", encoding="utf-8") as fh:
                        fh.write("[未能解析二进制 .doc：请另存为 .docx 或 PDF 后重抽，或安装 olefile]")
                    rec = {"file": f, "kind": "doc", "pages": None, "chars": 0, "scanned_pages": [],
                           "unreadable": True, "note": "二进制 .doc 无文字层，需转格式或人工阅读"}
                else:
                    with open(tp, "w", encoding="utf-8") as fh:
                        fh.write(t)
                    rec = {"file": f, "kind": "doc", "pages": None, "chars": len(t), "scanned_pages": []}
            elif low.endswith(".xlsx"):
                t = xlsx_text(f)
                with open(tp, "w", encoding="utf-8") as fh:
                    fh.write(t)
                rec = {"file": f, "kind": "xlsx", "pages": None, "chars": len(t), "scanned_pages": []}
            elif low.endswith(".ofd"):
                t = ofd_text(f)
                with open(tp, "w", encoding="utf-8") as fh:
                    fh.write(t)
                rec = {"file": f, "kind": "ofd", "pages": None, "chars": len(t), "scanned_pages": []}
            else:
                rec = {"file": f, "kind": "xls", "pages": None, "scanned_pages": [], "error": ".xls 暂不支持，请另存为 .xlsx"}
        except Exception as e:
            rec = {"file": f, "kind": "error", "error": str(e)}
        index.append(rec)
    meta = {"extractor": "extract.py", "version": VERSION, "python": platform.python_version(),
            "platform": platform.system(), "pdf_backend": _backend(),
            "has_pdftoppm": bool(_which("pdftoppm")), "dpi": a.dpi}
    with open(os.path.join(out, "index.json"), "w", encoding="utf-8") as fh:
        json.dump({"meta": meta, "out": out, "files": index}, fh, ensure_ascii=False, indent=1)
    print(json.dumps({"out": out, "count": len(index),
                      "unreadable": [os.path.basename(r["file"]) for r in index if r.get("unreadable")],
                      "errors": {os.path.basename(r["file"]): r.get("error") for r in index if r.get("error")},
                      "scanned": {os.path.basename(r["file"]): r.get("scanned_pages") for r in index
                                  if r.get("scanned_pages")}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
