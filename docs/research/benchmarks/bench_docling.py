import time, os, sys, json
t0 = time.time()
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions

print(f"import docling: {time.time()-t0:.1f}s", flush=True)
pdf = r"docs_in/docling_report.pdf"
opts = PdfPipelineOptions()
opts.do_ocr = False
opts.do_table_structure = True
conv = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
t = time.time()
res = conv.convert(pdf)
t1 = time.time() - t
doc = res.document
npages = len(doc.pages)
print(f"first convert (incl. model download/load): {t1:.1f}s pages={npages}", flush=True)
t = time.time()
res = conv.convert(pdf)
t2 = time.time() - t
print(f"second convert (warm): {t2:.1f}s => {npages/t2:.2f} pages/s", flush=True)
doc = res.document
print("texts", len(doc.texts), "tables", len(doc.tables), "pictures", len(doc.pictures), flush=True)
# provenance sample
for it in doc.texts[:3] + doc.texts[40:42]:
    print(it.label, repr(it.text[:50]), [(p.page_no, [round(x, 1) for x in p.bbox.as_tuple()], p.bbox.coord_origin.value, p.charspan) for p in it.prov], flush=True)
if doc.tables:
    tb = doc.tables[0]
    print("table prov", [(p.page_no, p.bbox.as_tuple(), p.charspan) for p in tb.prov], "cells", len(tb.data.table_cells), "rows", tb.data.num_rows, "cols", tb.data.num_cols, flush=True)
    c = tb.data.table_cells[0]
    print("cell fields", [k for k in c.model_dump().keys()], flush=True)
    print(tb.export_to_markdown(doc)[:300], flush=True)
if doc.pictures:
    pi = doc.pictures[0]
    print("picture prov", [(p.page_no, p.bbox.as_tuple()) for p in pi.prov], "captions", [c.cref for c in pi.captions], flush=True)
# chunking
from docling.chunking import HybridChunker

ch = HybridChunker()
t = time.time()
chunks = list(ch.chunk(doc))
print(f"HybridChunker: {len(chunks)} chunks in {time.time()-t:.1f}s", flush=True)
c = chunks[10]
print("chunk meta keys", list(c.meta.model_dump().keys()), flush=True)
print("headings", c.meta.headings, "n doc_items", len(c.meta.doc_items), "prov", [(p.page_no, p.bbox.as_tuple()) for di in c.meta.doc_items for p in di.prov][:3], flush=True)
