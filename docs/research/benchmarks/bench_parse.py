import time, os, sys
pdf = r"docs_in/docling_report.pdf"
import pypdfium2 as pdfium
n = len(pdfium.PdfDocument(pdf))
print("pages", n, "size MB", os.path.getsize(pdf) / 1e6, flush=True)


def timeit(name, f, reps=3):
    ts = []
    r = None
    for _ in range(reps):
        t = time.time()
        r = f()
        ts.append(time.time() - t)
    print(f"{name}: best {min(ts):.2f}s => {n/min(ts):.1f} pages/s; chars={len(r) if r else 0}", flush=True)


def f_pdfium():
    d = pdfium.PdfDocument(pdf)
    return "".join(d[i].get_textpage().get_text_range() for i in range(len(d)))


timeit("pypdfium2 text", f_pdfium)


def f_pdfium_boxes():
    d = pdfium.PdfDocument(pdf)
    out = []
    for i in range(len(d)):
        tp = d[i].get_textpage()
        for j in range(tp.count_rects()):
            out.append(tp.get_rect(j))
    return out


timeit("pypdfium2 text rects", f_pdfium_boxes)
import pdfplumber


def f_plumber():
    with pdfplumber.open(pdf) as p:
        return "".join((pg.extract_text() or "") for pg in p.pages)


timeit("pdfplumber extract_text", f_plumber, 1)


def f_plumber_t():
    with pdfplumber.open(pdf) as p:
        return str([pg.extract_tables() for pg in p.pages])


timeit("pdfplumber extract_tables", f_plumber_t, 1)
from pdfminer.high_level import extract_text

timeit("pdfminer.six extract_text", lambda: extract_text(pdf), 1)
import pypdf

timeit("pypdf extract_text", lambda: "".join(p.extract_text() for p in pypdf.PdfReader(pdf).pages), 1)
try:
    import pdf_oxide
    print("pdf_oxide attrs:", [x for x in dir(pdf_oxide) if not x.startswith("_")][:40], flush=True)
    d = pdf_oxide.PdfDocument(pdf)
    print([x for x in dir(d) if not x.startswith("_")], flush=True)
    t = time.time()
    txt = "".join(d.extract_text(i) for i in range(d.page_count()))
    print(f"pdf_oxide extract_text: {time.time()-t:.2f}s chars={len(txt)}", flush=True)
except Exception as e:
    print("pdf_oxide err", repr(e), flush=True)
from markitdown import MarkItDown

md = MarkItDown()
t = time.time()
r = md.convert(pdf)
print(f"markitdown pdf: {time.time()-t:.2f}s chars={len(r.text_content)}", flush=True)
