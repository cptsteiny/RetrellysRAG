import time, os
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions, AcceleratorOptions
pdf = r"docs_in/docling_report.pdf"
for nt in (4,):
    opts = PdfPipelineOptions(); opts.do_ocr = False; opts.do_table_structure = True
    opts.accelerator_options = AcceleratorOptions(num_threads=nt, device="cpu")
    conv = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
    t=time.time(); r=conv.convert(pdf); print(f"threads={nt} cold-ish {time.time()-t:.1f}s",flush=True)
    t=time.time(); r=conv.convert(pdf); dt=time.time()-t; n=len(r.document.pages); print(f"threads={nt} warm {dt:.1f}s => {n/dt:.2f} pages/s",flush=True)
    import psutil; print("rss MB", psutil.Process().memory_info().rss/1e6, flush=True)
