import pypdfium2 as pdfium, pypdfium2.raw as raw
pdf=pdfium.PdfDocument("docs_in/docling_report.pdf")
print("version",pdfium.PYPDFIUM_INFO)
toc=list(pdf.get_toc()); print("toc entries",len(toc), [(t.get_title()[:30],t.level,t.get_dest().get_index() if t.get_dest() else None) for t in toc[:5]])
pg=pdf[0]; tp=pg.get_textpage(); n=tp.count_chars(); print("chars p0",n)
print("charbox[0..2]",[tp.get_charbox(i) for i in range(3)], "text:",tp.get_text_range(0,20))
print("page label", pdf.get_page_label(0) if hasattr(pdf,'get_page_label') else None, "meta", pdf.get_metadata_dict())
print("page size",pg.get_size())
print("objects types", {o.type for o in pg.get_objects()} if hasattr(pg,'get_objects') else None)
imgs=[o for o in pg.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE])]; print("p0 images",len(imgs), [o.get_pos() for o in imgs][:2])
import pdf_oxide
d=pdf_oxide.PdfDocument("docs_in/docling_report.pdf")
w=d.extract_words(0); print("oxide words p0",len(w), w[0] if w else None)
tb=d.extract_tables(2); print("oxide tables p2",len(tb), str(tb[0])[:200] if tb else None)
