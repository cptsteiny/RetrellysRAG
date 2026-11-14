# 04 - Ingestion and storage research (parsers, chunking, vector/lexical/graph stores, jobs, export, process model)

Research date: 2026-11-14. Scope: local, tiered RAG plugin (Python MCP server, Apache-2.0, uv, Windows/macOS/Linux, CPU-only 4-core / 16 GB baseline, up to ~1M chunks per corpus, embedded storage only, many independently exportable corpora, several agent processes on one machine).

## 0. How to read this report

Evidence tags used next to claims:

- **[V]** verified from a primary source (project repo/README, PyPI metadata, official docs, license file, source code of the installed package). The URL is next to the claim.
- **[M]** measured by me on the test machine on 2026-11-14 (details below). No URL; scripts were run from a scratch directory and are not part of the deliverable.
- **[S]** secondary source (blog, news, search-result summary). Treat as a lead, not a fact.
- **[U]** unverified: from general knowledge or an inference. Listed again in section 14.

PyPI metadata was read through the PyPI JSON API (`https://pypi.org/pypi/<package>/json`) on 2026-11-14; "wheels" means the wheel tags in the latest release's file list. Where I say "resolves on Windows py3.12/3.13/3.14" I ran `uv pip install --dry-run --only-binary :all:` into fresh Windows venvs for each Python version [M].

**Test machine [M]:** Intel i7-1065G7 (4 cores / 8 threads), 15.6 GB RAM, Windows 11, CPython 3.14.4 (also 3.13/3.12 venvs), uv 0.12.5, SQLite 3.50.4. This is very close to the stated baseline laptop. **Caveat:** the machine was shared with other jobs while I ran benchmarks (other Python processes were burning CPU), so every latency below is an upper bound and relative comparisons are more trustworthy than absolute values. Benchmark data is synthetic (clustered Gaussian 384-d unit vectors, planted-partition graphs) unless stated; recall numbers on synthetic data do not transfer to real embeddings.

Python-version note that matters for the whole design: `uv` on this machine lists CPython 3.12.14, 3.13.14/15 and 3.14.4 as current, and several libraries below are 3.14-gated (details in sections 2.1 and 12.5).

---

## 1. Executive summary (the decisions this report supports)

1. **Storage: SQLite (WAL) is the system of record, one database file per corpus.** It holds documents, chunks, full provenance, FTS5 lexical index, embeddings (as the source of truth, float16/int8 blobs), job queue, graph edge tables. Vector ANN structures are *derived, rebuildable accelerators* behind an interface, never the only copy of anything. SQLite was the cleanest multi-process option I could demonstrate on Windows without a server (measured: 3 writer + 3 reader processes, 30,000 rows, zero errors; LanceDB also passed with warnings, DuckDB/Qdrant-local failed by design) and it makes export a single consistent-snapshot operation (`VACUUM INTO`). (sections 6, 9, 10, 11)
2. **Vector search default is exact search over a float32 matrix file, not an ANN index.** Measured: 81 ms single-query top-10 at 1M x 384-d from a memory-mapped float32 file (1.5 GB, shared page cache), recall 1.0; ANN accelerators (usearch HNSW, LanceDB IVF_PQ / IVF_HNSW_SQ, all Apache-2.0) are optional and needed only for larger or higher-dimensional corpora or tight RAM. At 1M they needed tuning (recall 0.69-0.85 at my first settings) and took 2.5-8 minutes to build. `sqlite-vec` (stable 0.1.9) is brute-force only, measured 3.4 s at 1M (40x slower than the flat scan), and its ANN features exist only as 0.1.10 alphas; keep it as an optional single-file mode. (section 6)
3. **Process model (storage view): per-agent stdio processes reading the SQLite files directly are safe; all writes should go through a queue table and ONE elected ingestion worker** (file-lock leader election). A resident daemon is only *required* if you choose DuckDB, Qdrant-local, Milvus-Lite, Chroma or zvec-style single-process stores, all of which I either measured or verified to refuse or risk concurrent processes. (sections 6, 11)
4. **Leiden with CPM under a permissive license exists and works:** `graspologic-native` (MIT, Rust, abi3 wheels incl. Windows, Python >=3.9) exposes `leiden(..., use_modularity=False)` which selects CPM; and NetworkX 3.7 (BSD-3) ships a *pure-Python* `leiden_communities(metric="cpm")` (default metric is CPM) that is too slow beyond ~20k nodes. Measured: native CPM 3-8 s at 20k nodes/200k edges, 15-43 s at 100k nodes/1M edges; NetworkX 40-46 s at 20k nodes. (section 8)
5. **Personalized PageRank at 1M nodes on CPU is a non-problem:** scipy sparse power iteration over a CSR with 10M edges: ~0.9 s for 1e-6 tolerance, ~0.55 s at 1e-3, 16-17 iterations; 30M edges: ~1.3-1.5 s; memory 300-800 MB. A pure-Python forward push answers sparse-seed queries in 5-140 ms. rustworkx's `pagerank(personalization=...)` works but was ~1.8x slower than scipy. (section 8)
6. **Parsers:** bundle a light, permissive default (pypdfium2 for PDFs with per-character boxes and outline-derived heading paths; stdlib/bs4/markdown-it-py/python-docx/python-pptx/openpyxl/nbformat for the rest) and offer **Docling (MIT) as the high-fidelity optional extra**. Do not bundle PyMuPDF (AGPL), `ebooklib` (AGPL), `extract-msg` (GPL), Marker/Surya model weights (RAIL-M commercial limits) or MinerU (custom license). (sections 2, 12)
7. **Biggest surprises:** (a) Kuzu is archived; LadybugDB (MIT) is the live successor; (b) PyMuPDF 2.x absorbed pymupdf4llm (still AGPL); (c) `tree-sitter-language-pack` 1.x downloads grammars at first use (an offline trap); (d) `marker-pdf` cannot be installed on Windows Python 3.14 at all (pillow pin), `unstructured` declares `<3.14`, and `mineru`/`unstructured` fall back to old versions in wheel-only environments because `jieba`/`langdetect` are sdist-only; (e) `xberg` (ex-Kreuzberg) 1.3.9 dropped its Windows wheel; (f) `hnswlib` has no wheels at all (Windows needs a compiler); (g) adding to a `view=True` (mmap) usearch index segfaults the process; (h) DuckDB refuses even a *read-only* second process while one process holds the file read-write on Windows.

---

## 2. Document parsers

### 2.1 Summary table

License / platform columns are from PyPI metadata read 2026-11-14 [V] (`https://pypi.org/pypi/<name>/json`) unless stated. "Prov." = provenance exposed.

| Parser | License | Version (2026-11-14) | Formats | Layout fidelity | Provenance exposed | CPU speed / weight | Windows + Py3.12-3.14 |
|---|---|---|---|---|---|---|---|
| **Docling** (`docling`, `docling-slim`, `docling-parse`, `docling-core`) | MIT (code). Models tagged cdla-permissive-2.0 / apache-2.0 on the docling-models HF page [V] https://huggingface.co/docling-project/docling-models; Granite-Docling-258M Apache-2.0 [V] https://huggingface.co/ibm-granite/granite-docling-258M | docling 2.150.1 (uploaded 2026-11-14) https://pypi.org/pypi/docling/json | PDF, DOCX, PPTX, XLSX, HTML, EPUB, Pages/Numbers/Keynote, audio, video, EML/MSG, ICS, images, LaTeX, text, ODF, XBRL [V] https://github.com/docling-project/docling | Best in this list: reading order, heading hierarchy (tree of groups), tables with cell structure (TableFormer), figures, formulas, code | `DoclingDocument` items carry `prov` entries with `page_no`, `bbox` (with coord origin) and `charspan` [V-code-usage] https://raw.githubusercontent.com/docling-project/docling-core/main/docling_core/types/doc/document.py; I confirmed the fields in a run (section 2.3) | 2024 paper: 0.60-1.27 pages/s (4 threads, OCR off) with native parser; 2.4-6.2 GB RSS [V] https://arxiv.org/html/2408.09869; my run on the i7-1065G7 (shared machine): 0.26 pages/s, 4 threads, OCR off [M]; install ~1.2 GB site-packages + ~0.5 GB models [M] | Resolves on Windows 3.12/3.13/3.14 (torch 2.15.0, torchvision 0.29.2, opencv-python-headless 5.0.0.93 chosen on 3.14) [M]; classifiers 3.10-3.14 [V] |
| **MarkItDown** | MIT | 0.1.9 (2026-10-21), py `<3.15,>=3.10` https://pypi.org/pypi/markitdown/json | PDF, PPTX, DOCX, XLSX, images, audio, HTML, CSV/JSON/XML, ZIP, YouTube, EPUB [V] https://github.com/microsoft/markitdown | Markdown only; README says "may not be the best option for high-fidelity document conversions" [V] | **None documented** (Markdown text only, no page/bbox/offset) | PDF path is pdfminer-based: 9-page PDF took 10 s [M, contended] | Pure Python, resolves everywhere [V] |
| **Unstructured** (OSS) | Apache-2.0 | 0.27.37 (2026-11-06), py `>=3.11,<3.14` https://pypi.org/pypi/unstructured/json | Many; system deps libmagic, poppler, tesseract, libreoffice (pandoc via pypandoc-binary) [V] https://github.com/Unstructured-IO/unstructured | Element model (Title, NarrativeText, Table...) | `metadata.coordinates` (points + system), `page_number`, `filename`, `parent_id`, `category_depth`, `text_as_html` for tables, `languages`, `last_modified` [V] https://docs.unstructured.io/open-source/concepts/document-elements. No char offsets | Heavy (torch/onnx for hi_res; system binaries) | PyPI metadata says `<3.14` [V]. With `--only-binary` uv falls back to 0.10.16 on 3.13 and 3.14 because `langdetect` 1.0.9 is sdist-only [M]; allowing sdists, uv's dry-run still planned 0.27.37 on 3.14.4 despite the `<3.14` metadata (unexplained; treat 3.14 as unsupported) [M] |
| **pypdfium2** | BSD-3-Clause + Apache-2.0 (PDFium) | 5.15.2 (2026-11-09) https://pypi.org/pypi/pypdfium2/json | PDF; renders pages to bitmaps | Raw text only, no layout model | Per-character boxes (`get_charbox`), page index, char index ranges, PDF outline (TOC) with levels and destination pages, XMP-less Info dict (CreationDate etc.), image objects [M] | 20 pages/s text, 21 pages/s with rects on a 9-page paper [M, contended]; ~wheel only | `py3-none-<platform>` wheels for Windows/macOS/Linux/Android; no compile [V] |
| **pypdf** | BSD-3-Clause | 7.1.0 (2026-11-13), py>=3.10 https://pypi.org/pypi/pypdf/json | PDF | Plain text | Page index; metadata + XMP (`reader.metadata`, `reader.xmp_metadata`) [V] https://pypdf.readthedocs.io/en/stable/user/metadata.html; no per-char bbox | 4.8 pages/s [M] | Pure Python |
| **pdfminer.six** | MIT | 20260107 | PDF | Layout analysis (LTTextBox, LTChar) | Char/line/box coordinates, page | 2.9 pages/s [M] | Pure Python |
| **pdfplumber** | MIT | 0.11.10 (2026-06-15) | PDF | Table finder (lines/text strategies) | chars/words with x0/top/x1/bottom; table bboxes | 1.8 pages/s text, 1.4 pages/s tables [M] | Pure Python (on pdfminer.six + Pillow) |
| **PyMuPDF** (now incl. pymupdf4llm code) | **AGPL-3.0 or Artifex commercial** ("Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License") | 2.1 (2026-11-02), py>=3.11 https://pypi.org/pypi/pymupdf/json | PDF, XPS, EPUB, images, ... | Good | Rich (bboxes, spans) | Fast | `pymupdf4llm` 2.1 on PyPI is now an empty shim; "the pymupdf-2.x package now contains the 4llm code" https://pypi.org/pypi/pymupdf4llm/json. `pymupdf-layout` 2.1 has an empty license field on PyPI [V]; terms unknown [U] |
| **Marker** | Code Apache-2.0 (PyPI `marker-pdf` 2.2.0 says Apache-2.0); **model weights: modified AI Pubs Open RAIL-M, free for research/personal/startups <$5M funding or revenue** [V] https://github.com/datalab-to/marker | 2.2.0 (2026-11-12) | PDF, images, Office | Good (layout, tables, math) | JSON blocks with 4-corner `polygon`, id encoding page+position (`/page/10/Text/2`), `section_hierarchy` [V] same URL | README: "fast" CPU mode 7-24 pages/s on its benchmarks (publisher's hardware) | **Unsatisfiable on Windows 3.14**: marker-pdf 2.2.0 -> surya-ocr 0.23.0 pins `pillow>=10.2.0,<11`, which has no cp314 wheel [M]; resolves on 3.13 |
| **Surya** (`surya-ocr`) | Code Apache-2.0, weights RAIL-M (same terms) [V] https://github.com/datalab-to/surya | 0.24.0 | OCR/layout/tables | Good | bbox polygons | No CPU numbers; README only gives H100 / Apple numbers [V] | README does not mention Windows |
| **MinerU** | "MinerU Open Source License": Apache-2.0 + extra terms: commercial license required above 100M MAU or USD 20M monthly revenue; mandatory attribution for hosted services; automatic termination [V] https://raw.githubusercontent.com/opendatalab/MinerU/master/LICENSE.md | 4.2.2 (2026-11-13), py `>=3.11,<3.15` | PDF, images, Office (multi-engine) | Good | Page/block locators, bbox ("Content List", "Structured Content") [V] https://github.com/opendatalab/MinerU | Windows CPU supported; models ~0.8-3 GB downloads [V] same URL | Wheel-only resolve picks 2.1.0 (3.14) / 3.4.5 (3.13), not 4.2.2, because `jieba` 0.42.1 is sdist-only [M] |
| **Apache Tika** | Apache-2.0 [U for exact text; ASF project] | 4.2.0 (2026-10-28), needs Java 17 (3.x: Java 11) [V] https://tika.apache.org/ | >1000 types | Weak layout (text + metadata) | Metadata, embedded-doc recursion; no bboxes | JVM server process | Needs a JRE (not a pure `pip install`); Python client `tika` 3.4.0 Apache-2.0 |
| **pdf_oxide** | MIT OR Apache-2.0 [V] https://github.com/yfedoseev/pdf_oxide | 0.3.78 (2026-09-08); abi3 wheels incl. win_amd64/win_arm64 https://pypi.org/pypi/pdf-oxide/json | PDF (+ Office conversion) | Words/lines/spans, tables, Markdown | chars/words/spans with coordinates, page | README claims 0.8 ms/doc mean (self-reported) [V-claim]; I measured 0.96 s for 9 pages [M, contended, with warnings] | Young single-maintainer project (trademark clause in README) |
| **OpenDataLoader-PDF** | Apache-2.0 (v2+; <2.0 was MPL-2.0) [V] https://github.com/opendataloader-project/opendataloader-pdf | 2.5.22 (2026-11-12) | PDF | JSON/Markdown/HTML; hybrid AI backend for complex pages | Every element: `[left,bottom,right,top]` bbox in PDF points + 1-indexed page [V] | 60+ pages/s on M4 per README | **Requires Java 11+** |
| **LiteParse** (LlamaIndex) | Apache-2.0 [V] https://github.com/run-llama/liteparse | 2.19.0 (2026-11-13), wheels incl. win_amd64/win_arm64 | PDF native; Office via LibreOffice; images | Spatial text | JSON with per-item bboxes (72 dpi top-left) [V] | PDFium text ~2-5 ms/page claimed; bundled Tesseract OCR on by default | Windows listed as supported |
| **Xberg (ex-Kreuzberg)** | MIT [V] https://github.com/kreuzberg-dev/kreuzberg | `xberg` 1.3.9 (2026-10-13); `kreuzberg` 4.10.4 (2026-09-21) | 107 formats | Markdown/JSON/Djot | README mentions no page/bbox/offset output [V] | Rust core | **1.3.9 wheels: no win_amd64** (1.3.8 had it) [M from PyPI file lists] |

### 2.2 Office, web, e-book and text formats

| Format | Library | License / version [V from PyPI] | Provenance achievable |
|---|---|---|---|
| DOCX | python-docx 1.2.0 | MIT (2025-06) | Paragraph index, style (Heading N -> heading path), table/row/col; **no page numbers** (page breaks are a rendering concern) [U for page-number limitation; standard knowledge]. `core_properties` for dates/author [U] |
| PPTX | python-pptx 1.0.2 | MIT (last release 2024-08) | Slide number, shape id/name, notes, table cells |
| XLSX | openpyxl 3.1.5 | MIT (last release 2024-06) | Sheet name, cell range (A1:D20), table names |
| HTML | beautifulsoup4 4.15.0 (MIT), lxml 6.1.3 (BSD-3), selectolax 1.0.2 (MIT), trafilatura 2.3.1 (Apache-2.0) | | Heading path, DOM/CSS path; `sourceline`/`sourcepos` for line numbers exist in bs4 for some parsers [U: docs page truncated in my fetch] |
| Markdown | markdown-it-py 4.3.0 (MIT) | | Block tokens carry `map=[start,end]` line ranges [V] https://markdown-it-py.readthedocs.io/en/latest/using.html (half-open reading is an inference); heading path from heading tokens; front matter via python-frontmatter 1.3.0 (MIT) |
| EPUB | stdlib `zipfile` + bs4 | | Spine item + heading path. **Do not use `ebooklib` 0.21: AGPLv3+** [V] https://pypi.org/pypi/ebooklib/json. Docling also reads EPUB |
| RTF | striprtf 0.0.35 (BSD-3) | | Plain text only. Unstructured bundles pandoc via `pypandoc-binary` [V]; **pandoc is "Released under the GPL, version 2 or greater"** [V] https://github.com/jgm/pandoc - a copyleft binary; keep it out of the bundled set |
| Email | stdlib `email`; mail-parser 4.10.0 (Apache-2.0); python-oxmsg 0.0.2 (MIT) for .msg. **`extract-msg` 0.58.2 is GPL** [V] https://pypi.org/pypi/extract-msg/json | | Message-ID, headers, attachment names, MIME part index |
| Jupyter | nbformat 5.11.1 (BSD) | | Cell index + cell type; line range inside cell |
| CSV / JSON / YAML / XML | stdlib csv/json; ruamel.yaml 0.19.1 (MIT, keeps line/col); lxml (`sourceline`) | | Row number / JSON pointer / YAML mark / XML line |
| Plain text, source code | stdlib + charset-normalizer 3.5.2 (MIT) | | Char offsets and line ranges are exact (you own the text) |
| Images (OCR) | RapidOCR 3.10.0 (Apache-2.0), PaddleOCR 3.7.0 (Apache-2.0), EasyOCR 1.7.2 (Apache-2.0; "upwards of 30 s/page on CPU" per Docling report), Tesseract via pytesseract 0.3.13 (Apache-2.0) / tesserocr 2.13.0 (MIT) | | bbox per OCR line |
| Scanned-PDF OCR pipeline | `ocrmypdf` 17.14.1 is **MPL-2.0** (weak copyleft; flag) [V PyPI]; requires Tesseract >=4.1.1 (or RapidOCR) and pypdfium2 or Ghostscript; "Ghostscript is now optional" (needed for some PDF/A conversions) [V] https://ocrmypdf.readthedocs.io/en/latest/installation.html | | |
| File type sniffing | `magika` 1.0.3 (Apache-2.0, used by MarkItDown), `puremagic` 2.2.1 (MIT), `python-magic` 0.4.27 (MIT, needs libmagic) | | |

### 2.3 What Docling actually returned (run on a 9-page, 5.5 MB arXiv PDF) [M]

Docling 2.150.1 on Windows/Python 3.13, `PdfPipelineOptions(do_ocr=False, do_table_structure=True)`:

- Import time cold: 60.6 s (under contention). First conversion including model download and load: 286 s. Models cached under the HF hub cache: `docling-project/docling-layout-heron` 164 MB + `docling-project/docling-models` 342 MB (about 0.5 GB). Virtualenv with docling + torch + opencv + markitdown + pdf libraries: 1,185 MB `site-packages`.
- Speed (warm, OCR off, table structure on, 9 pages): **0.26 pages/s (34.2 s) with `num_threads=4`**, RSS 1.14 GB after conversion; an earlier warm run with default threads while other CPU-heavy jobs were running took 107 s (0.08 pages/s). The machine was shared, so treat 0.26 pages/s as roughly a worst-case-ish figure for this CPU; the 2024 Docling paper reports 0.60 pages/s on a 16-core Xeon E5-2690 with 4 threads [V]. A 1M-chunk corpus of PDFs (say 100k pages) would take days of CPU at this speed: Docling is for curated high-value documents, and the light pypdfium2 path (20 pages/s, [M]) is the bulk default.
- Output found: 734 text items, 3 tables, 5 pictures. Each text item has `prov` = list of `ProvenanceItem(page_no, bbox, charspan)`; e.g. `section_header 'Docling Technical Report' -> page 1, bbox [212.6, 551.2, 399.4, 566.6], coord_origin BOTTOMLEFT, charspan (0, 24)`: **`charspan` is relative to the item's own text (starts at 0), not to the document**, so document-level character offsets must be computed by the pipeline.
- Tables: `TableItem.data.table_cells` entries have `bbox`, `row_span`, `col_span`, `start/end_row_offset_idx`, `start/end_col_offset_idx`, `text`, `column_header`, `row_header`, `row_section`, `fillable`; table `prov` carries page and bbox; `export_to_markdown(doc)` available. Pictures have page+bbox `prov` and a `captions` list (empty for this paper's uncaptioned figure).
- `HybridChunker` (default tokenizer: it downloaded `sentence-transformers/all-MiniLM-L6-v2` from the HF hub on first use - another runtime download): 40 chunks in 1.0 s; chunk `meta` has `schema_name, version, doc_items, headings, captions, origin`; `doc_items[*].prov` gives page + bbox per source item, `headings` gives the heading path (e.g. `['Layout Analysis Model']`). That maps well onto the required provenance fields except line ranges (n/a for PDFs) and document-level char offsets (compute yourself).
- Other observations from the install: the `docling` metapackage default (`docling-slim[standard]`) pulls torch, torchvision, opencv-python-headless, scipy, rtree, rapidocr, docling-ibm-models and more (105 packages planned on Windows 3.14) [M].

### 2.4 Hosted parsing services (brief)

LlamaParse, Reducto, Azure Document Intelligence, Google Document AI, Mistral OCR, and the paid Unstructured API are all remote and not suitable as a default for a local-first plugin. MarkItDown's README documents optional Azure Document Intelligence / Content Understanding integration [V] https://github.com/microsoft/markitdown; Reducto documents HTML-vs-Markdown table output [V] https://docs.reducto.ai/configs/parse/table-output-formats. An optional "remote parser" adapter behind the same interface is enough; I did not evaluate their licenses/terms.

### 2.5 Newer or better candidates found

- **pdf_oxide** (MIT OR Apache-2.0, Rust, Windows wheels) is the most interesting permissive native PDF library after PDFium, with words/chars/spans/tables/markdown APIs (`extract_words`, `extract_chars`, `extract_spans`, `extract_tables`, `to_markdown` exist on `PdfDocument` [M]). Maturity risk: one primary author, version 0.3.x, trademark language in README [V]. Track, don't bundle yet.
- **LiteParse** (Apache-2.0) and **OpenDataLoader-PDF** (Apache-2.0, needs Java) both emit per-element bboxes; neither beats Docling for structure.
- **Granite-Docling-258M** (Apache-2.0 VLM, DocTags output with `<loc_>` tokens, GGUF/MLX builds exist) is the permissive "VLM parser" route; CPU speed is not documented [V] https://huggingface.co/ibm-granite/granite-docling-258M.
- `docling-slim` (new, 40 extras) lets you install Docling without torch by selecting extras (`format-pdf`, `feat-ocr-rapidocr-onnx`, `models-onnxruntime`, ...) [V] https://pypi.org/pypi/docling-slim/json. Whether a torch-free layout pipeline works end-to-end on CPU Windows was not tested [U].

---

## 3. Special objects (tables, figures, charts, formulas, OCR)

### 3.1 Tables

- **Extraction:** Docling TableFormer gives a cell grid (reported TEDS 93.6 on the model card) [V] https://huggingface.co/docling-project/docling-models; pdfplumber's line/text strategies work on ruled tables only and were slow (1.4 pages/s) [M]; pdf_oxide/LiteParse/OpenDataLoader expose table bboxes; Camelot 2.0.0 (MIT) and img2table 2.0.0 (MIT, py<3.15) exist for PDFs/images [V PyPI].
- **Representation for retrieval (what the sources say):** serialization changes embedding location and thus retrieval; a 2026 arXiv paper argues serialization sensitivity is a major variance source [S: abstract only] https://arxiv.org/html/2604.24040v1. Reducto recommends Markdown for simple tables and HTML for complex ones because Markdown/JSON flatten merged cells [V vendor] https://docs.reducto.ai/configs/parse/table-output-formats. Repeating the header row in every table chunk is the common practice, and Docling's `HybridChunker` implements it (`repeat_table_header=True` default, `omit_header_on_overflow`) [V] https://docling-project.github.io/docling/concepts/chunking/. I found no controlled study that isolates these choices [S].
- **Recommended representation (design, [U] as to quality):** store the canonical grid (cells with row/col spans, header flags, bbox) in a `table_cells` structure; index per table (a) one *table summary chunk* (caption + header + first rows + shape), and (b) *row-group chunks* with repeated header, serialized as Markdown for simple tables and as "header: value" lines for wide tables. Keep the HTML/Markdown only as a display artifact. Provenance: table id, page, bbox, row range per chunk.
- **Default:** tables ON (text-layer tables are cheap with Docling or pdfplumber extra; without a layout model, fall back to treating table text as ordinary text with `kind=table-ish` unknown).

### 3.2 Figures, images, charts, formulas

- Figure extraction needs a layout model (Docling picture items with captions and `prov`) or PDFium image objects (pypdfium2 returns image page objects [M]). Without a layout model you can still crop page regions by bbox from a rendered bitmap.
- Describing figures with a VLM: SmolVLM checkpoints are Apache-2.0 on their HF cards [S] https://huggingface.co/HuggingFaceTB/SmolVLM-256M-Instruct; the 2.2B variant is reported to need ~5 GB RAM on CPU [S, unverified third-party estimate]; a fine-tuned derivative was seen under Gemma terms (derivatives need license checks) [S]. Docling README lists picture classification and chart-to-table/description features [V] https://github.com/docling-project/docling. MarkItDown's `markitdown-ocr` plugin needs an external `llm_client` and "OCR is skipped silently" without one [V] https://github.com/microsoft/markitdown.
- Charts: Docling advertises chart understanding for bar/pie/line (chart to table) [V same URL]; quality not tested [U]. Formulas: Docling and Granite-Docling emit LaTeX-style formula items (`<formula>` instruction) [V].
- **Toggle design:** one `special_objects` policy with independent switches: `tables` (default on), `figures_extract` (default off: store crop + bbox + caption text only), `figures_describe` (off; needs a local VLM or remote endpoint), `ocr` (auto: only for pages without a text layer, `has_text_layer`-style check), `formulas` (on if the parser provides them; otherwise raw text).

### 3.3 OCR for scanned pages

- Docling's default OCR path is RapidOCR (ONNX) [V `standard` extra list in https://pypi.org/pypi/docling-slim/json]; EasyOCR is called "fairly slow on CPU (upwards of 30 seconds per page)" in the Docling report [V] https://arxiv.org/html/2408.09869. Tesseract is bundled by LiteParse [V]. All OCR engines here are Apache/MIT. Marker/Surya weights are RAIL-M (restricted).
- **Default:** OCR off unless the page has no extractable text layer; then use RapidOCR/Tesseract as an optional extra. Mark the resulting chunks `source=ocr` with OCR confidence in provenance.

---

## 4. Chunking

### 4.1 Evidence on strategy, size and overlap

- Chroma's chunking evaluation: recall is fairly flat across sizes while precision and IoU rise as chunks shrink (Recursive 800 tokens: 85.4% recall / 1.5 precision; 200 tokens: 88.1% / 7.0); "overlap generally hurts efficiency without a clear recall gain", except in a small-context MiniLM setup where 125-token overlap raised recall from 77.1% to 82.4%; "Recursive at 200 tokens, no overlap" was consistently strong; the OpenAI Assistants default (800 tokens, 400 overlap) had the lowest efficiency; standard deviations are 25-40 points so small gaps are noise [V] https://www.trychroma.com/research/evaluating-chunking.
- Semantic chunking: the NAACL 2025 Findings paper concludes "the computational costs associated with semantic chunking are not justified by consistent performance gains" [V] https://aclanthology.org/2025.findings-naacl.114/. A clinical comparison found no statistically significant difference between strategies [S] https://pmc.ncbi.nlm.nih.gov/articles/PMC12649634/. A 2026 oil-and-gas study found structure-aware chunking beat baselines on top-K retrieval at lower cost [S] https://arxiv.org/pdf/2603.24556.
- Code: cAST (recursive AST splitting + sibling merging under a size budget) reports +4.3 Recall@5 on RepoEval and +2.67 Pass@1 on SWE-bench over line-based chunking [V abstract] https://arxiv.org/abs/2506.15655.
- **Defaults I would ship:** structure-aware first (heading-path sections, table/figure/code atoms kept whole), then recursive split at about 300-400 tokens (embedding-model-aware) with 0-10% overlap, prepending the heading path as context; no semantic chunking by default. Treat all numbers as starting points: they are corpus- and embedder-dependent [V Chroma report says so].

### 4.2 Heading-hierarchy chunking

Docling's `HybridChunker` already does: hierarchical chunking by document items, token-aware split, then merge of undersized peers sharing headings and captions; takes a user tokenizer; table header repetition [V] https://docling-project.github.io/docling/concepts/chunking/. For non-Docling inputs implement the same on a neutral intermediate: `Block(kind, text, heading_path, page, bbox, char_start, char_end, line_start, line_end)`. Markdown via markdown-it-py `map` line ranges; HTML via heading tags; PDFs via pypdfium2 TOC (levels + destination pages [M]) plus font-size heuristics [U].

### 4.3 Sentence segmenters and token counters

| Library | License | Notes |
|---|---|---|
| pysbd 0.3.4 | MIT | rule-based, many languages; last release 2021-02 [V PyPI] (stale but stable) |
| wtpsplit 2.2.2 | MIT | neural (SaT) models, downloads models, heavier [V PyPI] |
| blingfire 0.1.8 | MIT | fast C++ tokenizer/segmenter; last release 2021-09 [V PyPI]; wheel availability on 3.13/3.14 not checked [U] |
| nltk 3.10.4 | Apache-2.0 | punkt data downloaded at runtime [U] |
| spaCy 3.8.18 | MIT | heavy; wheels for Windows (cp310+) [V] |
| tiktoken 0.14.0 | MIT | **downloads BPE files on first use** and caches them (`TIKTOKEN_CACHE_DIR`) [S] https://markaicode.com/errors/tiktoken-connection-refused-fix/ - offline trap |
| tokenizers 0.23.3 | Apache-2.0 | abi3 wheels; needs `tokenizer.json` of the embedding model - the right counter because chunk size must match the embedder |

**Recommendation:** count tokens with the embedding model's own `tokenizers` tokenizer (shipped with the model files, so no extra download); fall back to a char/4 heuristic. Use a small in-house regex sentence splitter by default (abbreviation list) and pysbd as an optional extra.

### 4.4 Syntax-aware code chunking (tree-sitter)

- `tree-sitter` 0.26.1 (MIT) has wheels for Windows/macOS/Linux; per-language grammar packages such as `tree-sitter-python` 0.25.0, `-typescript` 0.23.2, `-rust` 0.24.2, `-go`, `-java`, `-cpp`, `-c-sharp`, `-markdown`, `-sql`, `-bash` are MIT with abi3 wheels including `win_amd64` [V PyPI, e.g. https://pypi.org/pypi/tree-sitter-python/json].
- `tree-sitter-language-pack` 1.25.0 (MIT) is a 5.4 MB wheel; grammars are **downloaded on first use** from a manifest into a cache (my first `get_parser("python")` took 8.2 s and downloaded) [M]; README: "parsers are downloaded on first use and cached locally" and 371 languages [V] https://github.com/Goldziher/tree-sitter-language-pack (page title shows it now lives under the xberg-io org). It also ships chunking/structure APIs (`CodeChunk`, `process`, `StructureItem` symbols exist in the module [M]). `tree-sitter-languages` 1.10.2 is abandoned (last release 2024-02) [V PyPI].
- **Recommendation:** bundle `tree-sitter` + a curated set of individual grammar wheels (about 15 languages, all MIT, a few MB each) so ingestion works offline; offer `tree-sitter-language-pack` as an extra with an explicit `prefetch()` step. Implement cAST in-house (about 150 lines): walk top-level nodes, keep a function/class whole if it fits the token budget, otherwise recurse into children and greedily merge small siblings; output `path`, `line_start/line_end`, `byte_start/byte_end`, symbol path (`Class.method`), imports header. Chunks above budget split at statement boundaries and keep the signature as context.

### 4.5 Chunking libraries: depend or re-implement?

| Library | License / version | Verdict |
|---|---|---|
| Chonkie 1.7.0 | MIT (2026-07-07); wheel 505 KB / 49 MB installed per README [V] https://github.com/chonkie-inc/chonkie; has Token/Sentence/Recursive/Semantic/Late/Code chunkers; README does not document offsets for `CodeChunker` [V: not stated] | Optional extra at most; provenance fidelity (start/end offsets, line ranges) must be checked before relying on it; cloud upsell in README |
| semchunk 4.1.1 | MIT (2026-06) | Small, token-aware recursive splitter; good candidate to vendor-reimplement |
| langchain-text-splitters 1.1.3 | MIT (2026-10) | Splitters are simple; depends on `langchain-core`; re-implement (about 100 lines) |
| llama-index-core 0.14.26 | MIT | Heavy; do not depend |
| docling-core chunkers | MIT | Use only inside the Docling extra |

Re-implementing the recursive splitter and cAST in-house is cheaper than adopting dependencies because every chunk must carry exact offsets/line ranges, which generic splitters often drop or recompute heuristically [U].

---

## 5. Metadata and date extraction

| Source | How | Library (license) |
|---|---|---|
| PDF Info + XMP | `reader.metadata.creation_date/modification_date/title/author`; `reader.xmp_metadata` (may be None) [V] https://pypdf.readthedocs.io/en/stable/user/metadata.html; pypdfium2 returns the Info dict, e.g. `CreationDate: D:20241210022326Z` [M] | pypdf (BSD-3), pypdfium2 |
| Office core properties | created/modified/author/title/last_modified_by | python-docx, python-pptx, openpyxl (MIT) [U for property names] |
| Front matter | YAML header in Markdown | python-frontmatter 1.3.0 (MIT) |
| HTML | `<meta>` tags, JSON-LD, `htmldate` (Apache-2.0 1.11.0 - was GPL in older releases [U]) | trafilatura (Apache-2.0) |
| Body-text dates | `dateparser` 1.5.0 (BSD-3), `python-dateutil` 4.0.0 (BSD-3, requires >=3.11); both are heuristics: store the *string, offset, parsed value and confidence* | |
| Filesystem | `st_mtime` always; creation time via `st_birthtime` on Windows (3.12+) with `st_ctime` deprecated there [S] https://github.com/python/cpython/pull/19125/files | stdlib |
| Git history | first/last commit dates, authors via `git log --follow --format=%aI`; avoids a dependency. If a library is wanted: GitPython 3.2.1 (BSD-3), dulwich 1.2.21 (Apache-2.0 OR GPL-2.0+), **pygit2 1.21.0 is GPLv2 with linking exception** (flag) [V PyPI] | |
| Title / author | PDF Info, Office props, first heading, `<title>`, filename | |
| Language | `py3langid` 0.4.0 (BSD-3, tiny), `lingua-language-detector` 2.2.0 (Apache-2.0; **requires Python >=3.12**), `fast-langdetect` 1.2.0 (MIT wrapper; the fastText `lid.176` model is **CC BY-SA 3.0** and downloaded at first run [S] https://fasttext.cc/docs/en/language-identification), `langdetect` 1.0.9 (Apache-2.0, last release 2021), `pycld3`/`gcld3` stale (2020-21) | |

**Recommended model:** store several dated facts per document with their origin (`date_kind` in {embedded_created, embedded_modified, body_mention, fs_mtime, fs_birth, git_first, git_last}, `value`, `source`, `confidence`) instead of one "document date"; choose at query time. Language per document and per chunk (cheap, via py3langid).

---

## 6. Embedded vector stores

### 6.1 Comparison (documented facts, then my measurements)

| Store | License / current version / wheels (Windows, 3.12-3.14) | ANN & quantization | Filtering / hybrid | Multi-process behavior | Deletes, updates | Notes |
|---|---|---|---|---|---|---|
| **sqlite-vec** | Apache-2.0 OR MIT [V https://github.com/asg017/sqlite-vec]; 0.1.9 stable (2026-03-31); wheels `py3-none` for win_amd64, macOS x86_64/arm64, manylinux x86_64/aarch64 (no win-arm64, no musllinux) [V PyPI] | **Stable: brute-force only** (float32/int8/bit). 0.1.10 alphas add rescore, IVF (experimental, off by default), DiskANN; "DELETEs are now quite expensive" [V] https://github.com/asg017/sqlite-vec/releases. README: "pre-v1, so expect breaking changes" [V] | KNN with metadata / partition-key / auxiliary columns (<=16 metadata, <=4 partition keys); operators =,!=,>,>=,<,<= [V] https://alexgarcia.xyz/sqlite-vec/features/vec0.html | It is SQLite: WAL multi-reader/one-writer [M] | Normal SQL deletes | Extension must be loadable: `enable_load_extension` was available in this Python [M]; not guaranteed on every interpreter build [U] |
| **LanceDB** | Apache-2.0; lancedb 0.41.0 / pylance 14.0.2; abi3 wheels incl. `win_amd64` only (no win-arm64/win32) [V PyPI] | IVF_PQ, IVF_HNSW_SQ/PQ/FLAT, IVF_RQ, IVF_SQ; "build an index once a table passes roughly a million rows; ~100K rows or fewer usually no index" [V] https://docs.lancedb.com/indexing/vector-index.md | `where()` prefilter; native BM25 FTS with ngram/stemming/ascii-folding, boosts [V] https://docs.lancedb.com/search/full-text-search.md; scalar BTREE/BITMAP/LABEL_LIST indexes [S] | Optimistic concurrency over versioned manifests; appends designed not to conflict [S] https://jackye1995.github.io/lance/format/table/transaction/. **Measured on Windows: 3 writer + 2 reader processes, 4,501/4,501 rows, 0 reader errors, but non-fatal "Failed to write version hint file ... Access is denied" warnings** [M] | Versions accumulate (needs cleanup/compaction); rows appended after index build are unindexed until `optimize()` [V] | Directory of files; clone/copy semantics |
| **Chroma** | Apache-2.0; chromadb 1.5.9 (2026-05-05), abi3 `win_amd64` wheel [V PyPI] | HNSW (+ SPANN in distributed) | metadata where, FTS/regex | Docs: "Chroma is not process-safe for concurrent writers sharing the same local persistence path"; thread-safe [V] https://cookbook.chromadb.dev/core/system_constraints/. My 3-writer test on 1.5.9 gave 1,500/1,500 rows, no errors [M] (small test, does not refute the doc) | | No official export (see section 10) |
| **Qdrant local mode** | Apache-2.0; qdrant-client 1.20.0 pure-Python [V PyPI] | **None: brute-force in NumPy**; local code warns "not recommended for collections with more than 20,000 points" [V code: `qdrant_client/local/qdrant_local.py` LARGE_DATA_THRESHOLD=20_000, I read it in the installed package] | payload filters | **Exclusive portalocker lock**: second process gets "Storage folder ... is already accessed by another instance of Qdrant client. If you require concurrent access, use Qdrant server instead." [M and V in same file] | | Not suitable at scale |
| **DuckDB + vss** | MIT; duckdb 2.0.0 (2026-10-21), wheels win_amd64 etc. [V PyPI] | HNSW, experimental; persistence needs `hnsw_enable_experimental_persistence`, "we still recommend that you do not use this feature in production"; index "must be able to fit into RAM" and is not counted in `memory_limit`; deletes only "marked"; "WAL recovery is not yet properly implemented for custom indexes" [V] https://duckdb.org/docs/2.0/core_extensions/vss.html | SQL | One read-write process **or** many read-only; multi-process writing not supported [V] https://duckdb.org/docs/2.0/connect/concurrency.html. **Measured on Windows: while one process held the file read-write, a second process failed to open it even read-only ("The process cannot access the file because it is being used by another process")** [M] | | FTS ext does not auto-update unless `incremental=1` [V] https://duckdb.org/docs/2.0/core_extensions/full_text_search.html |
| **FAISS** | MIT; faiss-cpu 1.16.0 with cp314 win_amd64/arm64 wheels [V PyPI] | Flat, IVF, HNSW, PQ, SQ... (library, not a database) | none built in | You manage files and locking | HNSW has no real delete [U] | Fine as a derived index; no metadata store |
| **hnswlib** | 0.8.0 (2023-12-03), **no wheels** on PyPI (sdist only) [V]; binary-only install fails on 3.12/3.13/3.14 [M] | HNSW | none | | | Windows needs MSVC; effectively unmaintained -> avoid |
| **usearch** | Apache-2.0; 2.26.6 (2026-10-25); wheels cp311-cp314 incl. win_amd64/win_arm64 [V PyPI] | HNSW; f32/f16/bf16/i8/b1 etc. [V] https://github.com/unum-cloud/usearch | Python `search()` has no predicate argument (`search_if` exists in the C++/some bindings) [M for Python signature, V for README] | Single writer by nature; `view=True` mmap loads share page cache. **Python 3.14/Windows: `add()` on a `view=True` index segfaulted the interpreter (exit 139)** [M] | `remove()` works and removed keys stop appearing [M] | Tiny dependency |
| **Milvus Lite** | Apache-2.0; milvus-lite 3.2.2 pure-Python wheel; Windows CI on py3.10 only; "each data_dir supports one process, protected by a file lock" [V] https://github.com/milvus-io/milvus-lite | HNSW, HNSW_SQ, IVF_FLAT, IVF_SQ8, FLAT; **no PQ** | scalar + sparse | Single process per data_dir; for multi-client use the standalone gRPC server | WAL+memtable, Parquet segments, tombstone compaction | Docs say suited to "local development and small-scale workloads" |
| **zvec** (Alibaba) | Apache-2.0; 0.8.1 (2026-11-09); Python 3.10-3.14, Windows incl. arm64 and DiskANN since 0.8.0 [V] https://github.com/alibaba/zvec | HNSW (+RaBitQ), IVF, DiskANN; dense+sparse+FTS+hybrid | structured filters | "Many processes can read the same collection at once, but only one process can write at a time" (README claim) | WAL | Very young (0.x) but backed by a large company; verify before betting on it [U] |
| **LadybugDB** (Kuzu successor) | MIT; `ladybug` 0.22.3 (2026-11-06); win_amd64/arm64 wheels [V PyPI] | vector index + native FTS listed as core features [V] https://github.com/LadybugDB/ladybug | Cypher | Multi-process model not documented on the README [V: absent]; Kuzu-lineage uses a single read-write process lock [S] https://oneuptime.com/blog/post/2026-08-12-kuzu-could-not-set-lock-file-jupyter-cli-explorer/markdown | | Graph DB first; see section 8 |
| **SQLite `vec1`** (official) | in the SQLite tree (`ext/vec1/` exists on trunk [V] https://sqlite.org/src/dir?ci=trunk&name=ext/vec1); described as IVFADC + OPQ ANN [S] https://sqlite.org/vec1/doc/trunk/doc/vec1.md; March 2026 forum: "no vec1 release" yet; "SIMD paths exist on x86 but not yet ARM or WASM; testing woefully inadequate" [V] https://sqlite.org/forum/forumpost/9fea7e0fbb6ddd2f | needs training; static-dataset oriented (July 2026 post says "version 0.7") [S] | | | | Not usable yet; watch it |

### 6.2 Measurements at 100k and 1M vectors (384-d, normalized, clustered; machine shared) [M]

| Engine | 100k | 1M |
|---|---|---|
| numpy BLAS matmul (exact, float32 in RAM) | 9 ms/query (batch of 50) | 177 ms/query (batch of 10), 1.5 GB RAM |
| numpy exact **single query** over a `np.memmap` float32 file (page cache warm) | (not run) | **p50 81 ms** (min 73 ms); 8-query batch 181 ms; 1.5 GB file, shared across processes via the OS page cache |
| numpy exact over float16 memmap, chunked convert to float32 | (not run) | p50 2,789 ms (no BLAS for float16: do not store flat matrices as float16 unless converted once) |
| numpy exact over int8 memmap, chunked convert | (not run) | p50 1,141 ms; 0.38 GB file |
| sqlite-vec float32, cosine | insert 12.5k/s; file 157 MB; **p50 579 ms**, p95 822 ms, recall@10 1.00 | insert 13.3k/s (75 s); file 1,562 MB; **p50 3.36 s**, p95 4.7 s |
| sqlite-vec int8 | file 41 MB; p50 163 ms; recall@10 0.982 | file 408 MB; p50 2.25 s; recall 0.980 |
| sqlite-vec bit (binary) | file 7 MB; p50 14 ms; recall@10 0.47 (no rescoring) | file 72 MB; p50 141 ms; recall 0.21 (synthetic data, no rescoring) |
| usearch HNSW f32 (M=16, ef_add 128, ef_search 64) | build 58 s (1.7k/s, contended); file 168 MB; RSS 441 MB; **p50 0.93 ms**; recall@10 0.998; `view=True` mmap p50 6.4 ms | build **466 s** (2.1k/s, contended); file 1,685 MB; process RSS 3.2 GB (includes the 1.5 GB source matrix); p50 1.25 ms but **recall@10 only 0.69** at `expansion_search=64`, M=16 on this hard synthetic data (needs tuning; a second 1M build with M=32, ef_add=200, f16 storage was abandoned after about 14 minutes of 8-thread CPU time, so I have no tuned 1M recall figure and the higher-quality build clearly costs well over 8 minutes on this CPU); `view=True` mmap cold p50 191 ms |
| usearch HNSW i8 | build 130 s; file 53 MB; p50 2.0 ms; recall 0.90 | not run |
| LanceDB flat (no index) | p50 242 ms, recall 1.0 | create 26 s; **p50 4.44 s** (p95 5.3 s), recall 1.0; dataset 1.5 GB |
| LanceDB IVF_PQ (1024 partitions, 48 sub-vectors, nprobes 20, refine 10) | build 73 s; p50 34 ms; p95 59 ms; recall 0.996 | build 159 s; directory 1,592 MB (includes the raw vectors); p50 46 ms, p95 121 ms; **recall 0.77** (nprobes 20 of 1024, refine 10: under-tuned); process RSS 1.27 GB |
| LanceDB IVF_HNSW_SQ (256 partitions, nprobes 20) | build 20 s; p50 26 ms; p95 64 ms; recall 0.98 | build 151 s; directory 2,163 MB (raw vectors + two index generations); p50 88 ms, p95 176 ms; recall 0.85 (nprobes 20 of 256); process RSS 1.38 GB |

Reading the table:

- **The surprise: plain exact search is the strongest option up to ~1M x 384-d on a 16 GB laptop.** A float32 matrix in a memory-mapped file answered a single-query top-10 in **81 ms at 1M vectors** (recall 1.0 by construction), 40-50x faster than `sqlite-vec` brute force (3.4 s) and faster and exact compared with every ANN configuration I ran at 1M (usearch 1.25 ms but recall 0.69 untuned; LanceDB IVF_PQ 46 ms / 0.77; IVF_HNSW_SQ 88 ms / 0.85). Cost: RAM/page cache of N x dim x 4 bytes (1.5 GB at 1M x 384; about 4 GB at 1M x 1024; scale latency roughly linearly with dim), shared across processes by the OS.
- Do not store the flat matrix as float16 or int8 and convert on the fly: numpy has no BLAS path for float16 (2.8 s) and int8 conversion costs 1.1 s. Store float16/int8 in SQLite for compactness and materialize a float32 matrix file for scanning (or use a quantized-aware engine).
- `sqlite-vec` int8 saves disk (408 MB vs 1,562 MB) but not time (2.3 s vs 3.4 s); its binary mode needs a rescoring pass to be useful (not tested on real embeddings [U]).
- ANN at 1M needs tuning and memory: usearch f32 build took 466 s and ~1.7 GB of index memory (3.2 GB process RSS including my source matrix); its default `expansion_search=64` gave 0.69 recall on this data; LanceDB needed larger `nprobes`. All recall figures are for hard synthetic data and will differ on real embeddings [U].

For filtered search, remember ANN indexes can lose recall under restrictive filters; LanceDB itself advises IVF_RQ/IVF_PQ over HNSW-based indexes for filtered workloads because HNSW-backed variants "can show higher latency variance" [V] https://docs.lancedb.com/indexing/vector-index.md.

### 6.3 Takeaways

- No embedded option gives all of: stable ANN, multi-process safety on Windows, portable single-file export, permissive license, and filters. That is why the recommendation is a derived-index design (section 12): SQLite is authoritative; a float32 flat matrix file is the default searcher; ANN indexes are optional accelerators.
- Kill-list for the bundled default: hnswlib (no wheels), Chroma (single-writer rule + no export), Qdrant local (brute force + exclusive lock), DuckDB-VSS (experimental persistence + exclusive lock), Milvus Lite (single process/data_dir), zvec (promising but 0.x and single writer).

---

## 7. Lexical search

### 7.1 SQLite FTS5 (recommended default) [V] https://www.sqlite.org/fts5.html

- `bm25(table, w1, w2, ...)` takes per-column weights; k1=1.2 and b=0.75 are hard-coded; returns negative scores so `ORDER BY bm25(...)` ascending is best-first.
- Tokenizers: `unicode61` (default; `tokenchars`/`separators` options, `remove_diacritics 0|1|2`), `ascii`, `porter` wrapper, `trigram` (substring matching; `case_sensitive`, `remove_diacritics`; queries <3 chars match nothing; indexed LIKE/GLOB supported; case-sensitive trigram cannot index LIKE). Custom tokenizers require a C extension (xCreateTokenizer_v2) - not practical from pure Python.
- Index-size controls: `detail=full|column|none` (their email test: 743 / 340 / 134 MiB), `prefix=`, external-content and contentless tables (contentless-delete tables available since 3.43.0, recommended for new code).
- BM25 and `snippet()/highlight()` come for free; no stemming except `porter` wrapper.

### 7.2 Source-code identifier search: measured experiment [M]

Corpus: the CPython 3.14 standard library `.py` files: 2,250 files, 37,424 chunks of 30 lines, 40 MB text.

| Variant | Build | Index size | Query |
|---|---|---|---|
| `unicode61 ... tokenchars '_'` (keeps `snake_case` as one token) | 3.2 s | 63 MB | `json_decoder` 0.02 ms; `decoder` (sub-token) 0.12 ms |
| same + a second column `ident` holding pre-split sub-tokens (camelCase/snake_case split in Python), `bm25(t, 1.0, 0.5)` | 3.3 s (+22.8 s Python to split) | 78 MB | `decoder` 0.41 ms; `json decoder` 0.12 ms |
| `trigram` | 13.3 s | 146 MB | `decoder` 2.6 ms; `LIKE '%JSONDecodeError%'` 0.20 ms |
| `trigram detail=none` | 13.6 s | 70 MB | (substring-only) |

Conclusion: keep the original identifiers in the main column (exact matches), add a pre-split `ident` column (weighted lower) so `decoder` finds `JSONDecoder`/`json_decoder`, and optionally a trigram table for substring/regex-ish lookup (10-20% of corpora; costs about 2x the unicode61 size, or ~1x with `detail=none`). The split regex runs in Python at ingest; FTS5 itself cannot split camelCase [V: tokenizers are fixed].

### 7.3 Alternatives

| Engine | Facts | Verdict |
|---|---|---|
| **tantivy-py** 0.27.0 | MIT; abi3 wheels cp311+ incl. win_amd64 (py>=3.11); 717 commits, 6 open issues [V] https://github.com/quickwit-oss/tantivy-py; single-writer lock and reload semantics not confirmed from a primary source (docs.rs page 404'd) [U] | Better ranking features and speed at multi-million docs, but a second index directory to keep consistent and export; extra |
| **LanceDB FTS** | BM25, `simple`/`icu`/`ngram` tokenizers, boosts, `optimize()` needed for new rows; no AND/OR operators in query string [V] https://docs.lancedb.com/search/full-text-search.md | Natural if LanceDB is chosen for vectors; not needed otherwise |
| **bm25s** 0.3.16 | MIT; sparse-matrix index; mmap load reduced 4.36 GB to 0.49 GB on a 2M-doc corpus; no incremental update shown in README [V] https://github.com/xhluca/bm25s | Good for offline/static corpora; not for incremental ingestion |
| **DuckDB FTS** | does not auto-update by default (`incremental=1` triggers), porter stemmer default [V] https://duckdb.org/docs/2.0/core_extensions/full_text_search.html | No |

### 7.4 Hybrid fusion

Not researched in depth here. Reciprocal-rank fusion over FTS5 top-k and vector top-k is the standard cheap method [U]; keep scores per channel in the result for provenance/debugging.

---

## 8. Graph storage and algorithms

### 8.1 Storage

- **SQLite adjacency tables + in-memory projection** is the recommended default: `edge(src, dst, kind, weight, doc_id, chunk_id)` with indexes on (src), (dst); build a CSR (scipy) per corpus on demand or at ingest end, cache with the corpus `change_seq`. Measured CSR build time for 1M nodes/10M edges was 1.0 s and 3.6 s for 30M edges (from NumPy arrays; SQL read time extra) [M].
- **Kuzu is archived** (GitHub repo archived 2025-10-10; last release 0.11.3) [S] https://www.theregister.com/2025/10/14/kuzudb_abandoned/ and PyPI shows `kuzu` 0.11.3 uploaded 2025-10-10 [V] https://pypi.org/pypi/kuzu/json. Successors: **LadybugDB** (MIT, `pip install ladybug`, 0.22.3 on 2026-11-06, Windows wheels, native FTS + vector index) [V https://github.com/LadybugDB/ladybug and PyPI]; **RyuGraph** (Predictable Labs fork, MIT, last PyPI release 25.9.2 on 2025-12-06) [V PyPI https://pypi.org/pypi/ryugraph/json]. Multi-process locking for Ladybug is undocumented in its README; the Kuzu lineage has a single read-write lock [S]. Recommendation: do not make any graph DB a hard dependency; keep an optional `GraphStore` implementation for LadybugDB.
- **DuckDB property graphs:** the `duckpgq` community extension (SQL/PGQ) still exists; since DuckDB 2.0 you must opt in to its grammar; its docs moved to duckpgq.org [S] https://duckdb.org/community_extensions/extensions/duckpgq. It queries ordinary tables; it inherits DuckDB's single-process rule [V, section 6]. Not recommended.

### 8.2 Libraries and licenses

| Library | License | Notes |
|---|---|---|
| NetworkX 3.7 | BSD-3-Clause; py>=3.12, `!=3.14.1` [V PyPI https://pypi.org/pypi/networkx/json] | Pure-Python; `leiden_communities(G, weight, resolution, max_level, seed, metric='cpm', theta=0.01)` - **default metric is CPM**; `constant_potts_model` is in `networkx.algorithms.community.quality` [M, read from installed source; also https://networkx.org/documentation/stable/reference/algorithms/generated/networkx.algorithms.community.leiden.leiden_communities.html] |
| rustworkx 0.18.1 | Apache-2.0; abi3 win_amd64, free-threaded cp314t wheels [V PyPI] | `pagerank` supports `personalization`; fast graph build (5M edges in 3.1 s, 290 MB RSS) [M] |
| python-igraph 1.0.0 | **GPL** [V PyPI] | Flag |
| leidenalg 0.12.0 | **GPL-3.0-or-later** [V PyPI] | Flag; supports CPM but unusable as bundled dependency |
| graph-tool | LGPL/GPL [U] | Flag; conda-oriented install |
| scikit-network 0.33.5 | BSD [V PyPI] | `Leiden(resolution, modularity='dugue'|'newman'|'potts')`; docs do not say whether "potts" is the Constant Potts Model [V docs; U on equivalence] https://scikit-network.readthedocs.io/en/latest/reference/clustering.html |
| graspologic 3.4.4 | MIT; py `>=3.9,<3.13` [V PyPI] | Wrapper package; heavy dependency tree and Python cap; use `graspologic-native` directly |
| **graspologic-native 1.3.1** | **MIT**; abi3 wheels `cp39-abi3-win_amd64`/`win_arm64`, macOS, manylinux/musllinux; py>=3.9 [V PyPI https://pypi.org/pypi/graspologic-native/json; source https://github.com/microsoft/graspologic-native] | Rust. `leiden(*, edges, starting_communities=None, resolution=1.0, randomness=0.001, iterations=1, use_modularity=True, seed=None, trials=1, max_local_moving_iterations=None)`; docstring: "use_modularity ... Whether to use modularity or CPM as the maximization function" [V https://raw.githubusercontent.com/microsoft/graspologic-native/main/packages/pyo3/src/lib.rs]. Repo shows 24 stars, 1 open issue, low-traffic but MIT/Microsoft-owned |
| cdlib 0.4.1 | BSD-2 | Wraps leidenalg/igraph (GPL) for Leiden -> avoid |
| leiden-rs (Rust crate) | repo carries LICENSE-APACHE + LICENSE-MIT; supports Modularity, CPM, RBConfiguration, RBER; no Python bindings [V] https://docs.rs/crate/leiden-rs/latest/source/README.md (licence inferred from file names) | Backup option: wrap with PyO3 ourselves |

### 8.3 (a) Permissive Leiden with CPM: measured behavior

`graspologic-native.leiden(..., use_modularity=False)` on planted-partition graphs (blocks of 200 nodes, 90% intra edges), edges passed as `(str, str, float)` tuples [M]:

| Graph | Mode | Communities | Time | RSS |
|---|---|---|---|---|
| 20k nodes / 199k edges (100 planted) | modularity, res 1.0 | 100 | 2.5 s | 82 MB |
| same | CPM, res 0.05 | 429 | 7.8 s | 83 MB |
| same | CPM, res 0.01 | **100** (matches planted) | 2.8 s | 83 MB |
| 100k nodes / 996k edges (500 planted) | modularity, res 1.0 | 500 | 16.2 s | 253 MB |
| same | CPM, res 0.05 | 2,078 | 42.5 s | 257 MB |
| same | CPM, res 0.01 | 513 | 15.0 s | 256 MB |

NetworkX 3.7 pure-Python CPM on a 20k-node/191k-edge graph: 39.3 s (res 0.01, 100 communities) and 46.5 s (res 0.05) [M] - roughly 10x slower than native, and it scales roughly linearly with edges, so it is not viable at 1M nodes.

Extrapolation (not measured) for 1M nodes/10M edges: native CPM minutes, not seconds [U]. My own 1M-node run was abandoned after ~800 CPU-seconds, mostly in building Python tuples for the edge list, which I did not separate from the algorithm time. Practical advice: run Leiden on a *document-level or entity-level* graph (tens to hundreds of thousands of nodes), not on raw chunks, or run it as a background job with an explicit time budget; choose CPM resolution on the scale of expected edge density (res 0.01 recovered the planted partition here; in CPM, resolution is a density threshold, so it must be tuned per graph, and results are not comparable to modularity values).

### 8.4 (b) Personalized PageRank at ~1M nodes [M]

Power iteration over a column-stochastic CSR (`scipy.sparse`, float32), damping 0.85, dangling mass redistributed to the seed vector:

| Graph | CSR build (from COO arrays) | RSS after build | PPR 1 seed, tol 1e-6 | PPR 5 seeds | tol 1e-3 |
|---|---|---|---|---|---|
| 1M nodes / 10.0M edges | 1.0 s | 300 MB | 840 ms (17 iterations, 49 ms/iter) | 896 ms (16 iter) | 559 ms (11 iter) |
| 1M nodes / 30.0M edges | 3.6 s | 778 MB | 1.49 s (12 iter, 124 ms/iter) | 1.26 s | 928 ms |

- Forward push (Andersen) in *pure Python* on the 10M-edge graph, one seed, alpha 0.15: eps 1e-4 -> 279 pushes, 13 ms; eps 1e-5 -> 3,241 pushes, 136 ms; eps 1e-6 -> 89,180 pushes, 3.3 s [M]. Sparse-seed queries therefore want eps >= 1e-5 (or a native implementation).
- rustworkx `pagerank(g, personalization={0:1.0}, tol=1e-6, max_iter=100)` on 1M nodes/5M edges: 1.59 s (global PageRank 1.62 s); graph build 3.1 s, 290 MB RSS [M] - works, but ~1.8x slower than scipy here and has no persistent projection advantage.
- Memory: scipy CSR with float32 data + int32 indices is about (4+4) bytes per edge + 4 bytes per node pointer, so 10M edges is about 80-100 MB of arrays (RSS 300 MB includes interpreter and temporary COO arrays) [M, arithmetic U]. NetworkX dict-of-dicts would be orders of magnitude larger (not measured) [U].
- Conclusion: keep the graph in SQLite and project to CSR in the worker process that needs it; cache one CSR per corpus keyed by `change_seq`. Interactive PPR costs <1 s at 1M nodes/10M edges on this laptop even under contention.

### 8.5 (c) Memory footprints summary

CSR 1M nodes/10M edges: ~300 MB RSS peak, ~100 MB steady [M/U]; 30M edges: 778 MB RSS [M]. rustworkx PyDiGraph 1M nodes/5M edges: 290 MB [M]. graspologic-native Leiden at 100k nodes/1M edges: 253 MB total process RSS [M] (the Python edge tuples dominate; pass numpy-backed or pre-built lists in chunks).

---

## 9. Metadata store, jobs, change detection

### 9.1 SQLite under multi-process access

- WAL facts [V] https://www.sqlite.org/wal.html: readers do not block the writer and the writer does not block readers; "there can only be one writer at a time"; each reader sees a snapshot; **all processes must be on the same host (no network filesystems)** because of the shared wal-index (an mmapped file next to the database); checkpoints cannot complete while readers always overlap ("checkpoint starvation": WAL grows without bound) - mitigate with reader gaps or explicit `wal_checkpoint(TRUNCATE/RESTART)`; `synchronous=NORMAL` in WAL loses durability on power loss but not consistency [V] https://www.sqlite.org/pragma.html; WAL mode persists in the file; default autocheckpoint at 1000 pages.
- **Measured on Windows [M]:** 3 writer processes (100 transactions x 100 rows each) + 3 reader processes polling `count(*)`, `journal_mode=WAL`, `synchronous=NORMAL`, `timeout=30` s: 30,000/30,000 rows, 0 busy errors, readers 185-190 reads each in 8 s, total 10.5 s.
- Recommended pragmas: `journal_mode=WAL; synchronous=NORMAL; busy_timeout=5000+; wal_autocheckpoint=1000; foreign_keys=ON; application_id=<ours>; user_version=<schema>` [V pragma docs]; write transactions with `BEGIN IMMEDIATE` and short bodies; one scheduled `wal_checkpoint(TRUNCATE)` by the worker.
- Do not put the database on a network drive, OneDrive-synced folder, or a path an antivirus scanner holds open aggressively [V for network; U for sync/AV].

### 9.2 Schema migrations

Use `PRAGMA user_version` (integer at header offset 60) plus an `application_id` (offset 68, intended exactly for application file formats) [V] https://www.sqlite.org/pragma.html, with a small in-house forward-only migration runner (numbered SQL scripts applied in a transaction). Alembic 1.20.1 (MIT) or yoyo-migrations 9.0.0 (Apache-2.0, last release 2024-08) are available but unnecessary weight for embedded files [V PyPI].

### 9.3 Content hashing

Measured throughput on 256 MiB buffer [M]: SHA-256 490 MB/s (hashlib), BLAKE2b 311 MB/s, **BLAKE3 2.4 GB/s single thread and 6.9 GB/s with `max_threads=AUTO`**, xxh3_128 9.0 GB/s. `blake3` 1.0.11 is `CC0-1.0 OR Apache-2.0`, resolves on Windows 3.12-3.14 [V PyPI + M]; README warns threads can hurt on inputs <~1 MB [V] https://github.com/oconnor663/blake3-py. Recommendation: `content_hash = blake3` (hex, recorded with algorithm name) for files; `chunk_hash` over normalized chunk text for dedup; SHA-256 only as an export-time integrity checksum of bundle members (standard tool compatibility). Use the stat fast-path (`mtime_ns`, `size`, plus inode/file-id where available) to skip hashing unchanged files.

### 9.4 Durable, resumable jobs without a server

Pattern (all inside the per-corpus or a global `jobs.db`): `jobs(id, kind, payload_json, state, attempts, lease_owner, lease_expires, scheduled_at, error, progress)`; claim with a single `UPDATE ... SET state='running', lease_owner=?, lease_expires=? WHERE id=(SELECT id FROM jobs WHERE state='queued' ... ORDER BY priority, id LIMIT 1) RETURNING *` (SQLite RETURNING is available in the bundled 3.50.4 [M]); workers heartbeat the lease; expired leases are re-queued; idempotent steps keyed by `(doc_id, content_hash, stage)` so a crash mid-ingest resumes at the last committed stage. Existing libraries: `litequeue` 0.14 (MIT, py>=3.12), `persist-queue` 1.1.0 (BSD), `huey` 3.5.4 (SQLite backend) [V PyPI]; I would write ~150 lines in-house to control leases and stages rather than depend on a 3.12-only package.

**Leader election for the single ingestion worker:** exclusive non-blocking lock on `<store>/worker.lock` using `filelock` 4.2.10 (MIT, py>=3.11) or `portalocker` 4.4.2 (BSD-3, py>=3.10; it is what Qdrant local uses and its exclusive lock demonstrably works across processes on Windows [M]) [V PyPI]. Lock holders die with their process on all three OSes (OS-level locks), so no stale-lock cleanup is needed [U for macOS/Linux semantics; M on Windows via the Qdrant case].

### 9.5 File watching and change detection

- `watchfiles` 1.3.0 (MIT, Rust `notify`, Windows ReadDirectoryChangesW, Linux inotify, macOS FSEvents) and `watchdog` 7.1.0 (Apache-2.0, py>=3.11) [V PyPI]; watchdog docs: inotify default ~8,192 watches per user (one per directory); on Windows renames/moves of directories may not be fully reported and directory deletions may appear as file deletions; polling fallback exists [V] https://python-watchdog.readthedocs.io/en/stable/installation.html. notify's README lists backends only [V] https://github.com/notify-rs/notify.
- **Design rule: watchers are hints, scans are truth.** On every start and periodically, run a reconcile scan: walk roots (respecting ignore rules), compare `(path, size, mtime_ns)` with the `files` table, hash only candidates, tag a `scan_id` on seen rows, and mark unseen rows removed (mark-and-sweep). Rename detection: same content hash + missing old path -> update path, keep `doc_id` (keeps provenance stable). For git working trees, `git ls-files -m -o --exclude-standard` and `git diff --name-status <last_commit>` are cheap accelerators [U].
- Ignore rules: `pathspec` 1.1.1 implements gitignore matching but is **MPL-2.0** (file-level copyleft; acceptable as a dependency but flag it); alternative: call `git check-ignore` when in a repo, or implement a small matcher.

---

## 10. Export and migration

### 10.1 What existing tools do

| Tool | Export/import story |
|---|---|
| Chroma | Copy the persistent directory with the process stopped; or dump `collection.get()` to JSON/JSONL (third-party `chromadb-data-pipes`) [S] https://pypi.org/project/chromadb-data-pipes/0.0.8 and https://wwakabobik.github.io/2025/11/migrating_chroma_db; I did not find an official export command [S] |
| Qdrant | Snapshots are a server feature; local mode is a directory under an exclusive lock (above) |
| LanceDB | Directory of versioned files; community guides copy the directory with the process stopped; Lance has clone primitives (shallow/deep) [S] https://blog-lancedb-iby5na30j-lance-db.vercel.app/blog/dive-deep-clone-primitives |
| Milvus Lite | Parquet segments + manifest; "database files from the original milvus-lite storage format aren't compatible and must be re-imported" [V] https://github.com/milvus-io/milvus-lite - a warning about format churn |
| SQLite | `VACUUM INTO 'file'` writes a transactionally consistent minimal snapshot (purges deleted content); the backup API is cheaper in CPU and incremental [V] https://www.sqlite.org/lang_vacuum.html |

### 10.2 Proposed portable bundle

`<corpus-name>.ragpack` (a zip or tar+zstd; zip is dependency-free) containing:

1. `manifest.json` - `format_version`, `schema_version` (= `user_version`), `corpus_id` (UUID), `created_at`, counts, `chunker` config + version, `parsers` map with versions, `embedding` block (below), `sha256` per member, `app` version, `plugins/extensions` needed.
2. `corpus.db` - produced by `VACUUM INTO` while the corpus is quiesced or at a consistent snapshot; contains documents, chunks, provenance, FTS5 tables, edges, jobs reset to `queued` for unfinished work. FTS5 index contents travel with it (or are rebuilt with `INSERT INTO ft(ft) VALUES('rebuild')` on import) [V FTS5 docs].
3. `vectors/` - the embeddings as the *source of truth* (already inside `corpus.db` as blobs; optionally also exported as Parquet/`.npy` for tooling). ANN index files are **not** exported: they are derived and rebuilt at import (usearch build was 58 s per 100k vectors on this contended laptop [M]; LanceDB IVF_PQ 73 s per 100k [M] - so budget minutes for 1M).
4. `blobs/` - optional original files or extracted figure/table crops when the user asks to bundle sources.

Import = verify checksums, check `application_id`/`user_version`, run migrations forward, register corpus, rebuild derived indexes in the background job queue. Refuse bundles with a `format_version` greater than the installed one.

### 10.3 Embedding-model fingerprint

Store in the manifest *and* in each chunk-vector table row group: `provider`, `model_id`, `revision`/weights hash (SHA-256 of the model file or ONNX), `dimension`, `pooling`, `normalized` flag, `query_prefix`/`doc_prefix` strings, tokenizer hash, `max_seq_len`, quantization (`float32|float16|int8|binary`), distance metric, Matryoshka truncation dim if any, and `chunker_version` (chunk boundaries depend on tokenizer, so a model change that changes tokenizer changes chunking too). Fingerprint = canonical-JSON hash of those fields.

On import with a different local model: (1) text, provenance, FTS5 and graph are fully usable immediately (lexical-only search with a banner "vectors stale"); (2) queue a re-embed job per chunk batch; keep old vectors in a `vector_space_id` partition until the new space completes, then swap; (3) if the old model is available locally (cached), allow querying in the old space; (4) never mix spaces in one ANN index. The `corpus_id` + per-space `space_id` makes this explicit.

---

## 11. Process-model evidence

### 11.1 Measured multi-process behavior on Windows 11 (CPython 3.14) [M]

| Store | Test | Result |
|---|---|---|
| SQLite WAL (stdlib sqlite3) | 3 writer + 3 reader processes | 30,000/30,000 rows, 0 errors, 10.5 s |
| LanceDB 0.41.0 (pylance 14.0.2) | 3 writer processes (15 appends x 100 rows each) + 2 reader processes polling count + search | 4,501/4,501 rows, readers 218 and 217 successful reads / 0 errors; many non-fatal warnings "Failed to write version hint file for version N ... Access is denied (os error 5)" from `latest_version_hint.json` replacement while another process had it open; took 34.7 s |
| DuckDB 2.0.0 | process A opens read-write, then B opens read-only and C read-write | A ok; B and C: "Cannot open file ... The process cannot access the file because it is being used by another process" |
| Qdrant local (qdrant-client 1.20.0) | two processes `QdrantClient(path=...)` | second: "Storage folder ... is already accessed by another instance of Qdrant client" |
| Chroma 1.5.9 PersistentClient | 3 writer processes x 10 batches x 50 vectors | 1,500/1,500 rows, no errors (small test; the docs still say not process-safe) |

### 11.2 Documented rules

SQLite WAL (above); DuckDB "one process can both read and write ... or multiple processes can read, but no process can write"; for multi-process writes, it points to a client-server option [V] https://duckdb.org/docs/2.0/connect/concurrency.html; Chroma "not process-safe for concurrent writers sharing the same local persistence path" [V]; Milvus Lite one process per `data_dir` with a file lock [V]; zvec many readers + one writer (README claim) [V]; LanceDB commits via atomic manifest creation and conflict detection/retry for incompatible operations (appends compatible; Overwrite/Restore conflict) [S] https://jackye1995.github.io/lance/format/table/transaction/.

### 11.3 File locking libraries and Windows pitfalls

- `filelock` 4.2.10 (MIT) and `portalocker` 4.4.2 (BSD-3) both produced working OS-level exclusive locks on Windows (portalocker exercised through Qdrant [M]).
- Windows pitfalls observed or documented: you cannot delete/replace a file another process has open (LanceDB warnings above); SQLite WAL needs `-wal`/`-shm` files beside the database on a local filesystem [V]; `VACUUM INTO` target must not exist [V]; never place stores on network or cloud-sync folders [V for network].
- MCP transports: stdio servers are launched as a subprocess by the client (so one process per agent connection); Streamable HTTP lets one server process handle many clients, must validate `Origin` and should bind 127.0.0.1 [V] https://modelcontextprotocol.io/specification/2025-11-25/basic/transports.

### 11.4 Recommendation from the storage point of view

- **Per-agent stdio processes are storage-safe if and only if** (a) stores are SQLite files in WAL mode (and optionally LanceDB), (b) all mutating work (ingestion, re-embedding, index builds, checkpoints, graph projection) is executed by **one elected worker** per machine (or per store), selected with a lock file, and fed by the jobs table, (c) derived ANN files are written to a temp name and atomically renamed, and readers open them by generation number (`index-<change_seq>.usearch`), never mutating a file that a reader has mmapped (also avoids the usearch view-mode crash I observed [M]). Windows cannot delete or overwrite a file that another process has mapped (the same class of failure as the LanceDB "Access is denied" warnings [M]; general Windows behavior [U]), so old generations are removed lazily with retry after readers move to the new generation.
- **A resident daemon becomes necessary** if the chosen vector backend is single-process (DuckDB, Qdrant local, Milvus Lite, Chroma-as-written, zvec's one-writer rule for non-elected writers), or if you want a shared in-memory HNSW/CSR cache (otherwise each agent process loads its own copy: ~0.5-1.5 GB per 1M x 384 vectors, ~0.3-0.8 GB per 10-30M-edge CSR [M]).
- My storage-side recommendation: ship **stdio + SQLite-direct reads + elected worker** as the default (no resident service to install, supervise or secure), and design the `Retriever` interface so a **local daemon over Streamable HTTP** can host the caches later without changing the stores. The daemon is an optimization, not a correctness requirement, under this design.

---

## 12. Synthesis

### 12.1 Two candidate storage stacks

**Stack A - everything in SQLite.** SQLite (documents, chunks, provenance, jobs, graph edges) + FTS5 + `sqlite-vec` `vec0` for vectors, one file per corpus.

**Stack B - SQLite + dedicated vector store.** SQLite as above (record + FTS5 + graph) with embeddings *also* kept in SQLite as the source of truth, plus a derived vector searcher: an exact float32 flat matrix file by default, and optionally a usearch HNSW sidecar (tiny dependency) or LanceDB (extra) as ANN accelerators.

| Aspect | A (SQLite + sqlite-vec) | B (SQLite + derived index) |
|---|---|---|
| Dependencies | sqlite-vec (0.1.9, pre-v1) only | usearch (+ numpy) or lancedb/pyarrow (heavy) |
| 10k chunks | Trivial; float32 brute force ~58 ms (linear extrapolation of the 100k measurement, [U]) | Exact numpy over a 15 MB matrix: well under 10 ms (extrapolated from 81 ms per 1M, [U]); no index needed |
| 100k chunks | float32 p50 579 ms, int8 163 ms [M]; usable but slow, painful for multi-corpus fan-out | Exact flat scan about 8 ms (extrapolated from 81 ms per 1M, [U]; 9 ms/query batched measured); usearch p50 0.93 ms, recall 0.998 [M] if you want sub-ms |
| 1M chunks | float32 p50 3.4 s, int8 2.3 s [M]; **not interactive** without the alpha ANN | **Exact flat scan 81 ms (1.5 GB page cache)** [M]; ANN is only needed for bigger/higher-dim corpora or tight RAM: usearch needs tuning (recall 0.69 at defaults, 466 s build) and LanceDB IVF_PQ/HNSW_SQ gave 46/88 ms at recall 0.77/0.85 untuned [M] |
| Consistency | One transaction covers metadata+FTS+vectors | Derived index may lag: search = ANN + exact scan of rows newer than the index (`change_seq` delta), rebuilt by the worker |
| Export | One file (`VACUUM INTO`) | Same file; ANN files rebuilt at import (minutes at 1M) |
| Multi-process | Excellent (SQLite) [M] | Excellent for SQLite; index files read-only generations, swapped atomically; LanceDB OK on local FS with Windows warnings [M] |
| Deletes/updates | Plain SQL (but vec0 DELETEs got "quite expensive" in the ANN alphas) [V] | SQL delete + tombstone; usearch `remove()` works [M]; rebuild when tombstones exceed a threshold |
| Filtering | In-SQL (metadata columns, <=16) | Pre-filter by SQL to candidate ids then exact rerank, or over-fetch from ANN and post-filter; LanceDB has native prefilter |
| Risk | Single maintainer pre-v1 extension; ANN unstable; loadable-extension availability varies by interpreter [U] | Two code paths; more moving parts, but each is replaceable behind the interface |

**Recommendation: Stack B in its derived-index form**, with SQLite as the only authoritative store. Concretely:

- `VectorIndex` interface with implementations: `Flat` (default; **float32** matrix in an mmap'd sidecar file written by the worker, scanned with BLAS; 81 ms at 1M x 384 [M]), `Usearch` (bundled optional accelerator; HNSW; for corpora where the matrix no longer fits comfortably in page cache or where sub-10 ms latency matters), `LanceDB` (extra; larger-than-RAM corpora, native prefilter and FTS), `SqliteVec` (optional purist single-file mode), and later server backends (Qdrant/pgvector/Milvus).
- Embeddings are always persisted in SQLite (`chunk_vec` rows with `space_id`, `dtype`, `dim`, `blob`; float16 or int8 on disk for compactness) so any index or the float32 matrix can be rebuilt and a bundle needs no extra vector files. The float32 sidecar is written atomically per generation (`vectors-<change_seq>.f32`) and the delta since that generation is scanned from SQLite (LSM-style) so readers never need the worker to be idle.
- Choose the backend per corpus at runtime from chunk count x dimension x free RAM and record it in the manifest: <=~1M chunks at <=768-d -> Flat; beyond that, or when memory pressure from many hot corpora matters (each hot corpus costs N x dim x 4 bytes of page cache) -> ANN accelerator. Filtered queries: apply SQL/FTS filters first to get candidate ids, then gather rows (exact) - this beats post-filtering ANN when filters are selective.

(Why not LanceDB as the default: Windows wheels exist only for win_amd64 (no arm64/win32) [V PyPI], pyarrow-sized dependency tree [U on exact size], Windows version-hint warnings under contention [M], and an extra directory to export - but it is the best "bigger than RAM" and "filtered ANN" extra.)

### 12.2 Ingestion stack: bundled default vs optional extras

**Bundled (permissive, pure wheels on Windows/macOS/Linux for Python 3.12-3.14, no model downloads):**

| Concern | Choice | License |
|---|---|---|
| File type detection | extension + `puremagic` or `magika` (Apache-2.0; ships a small model) | MIT / Apache-2.0 |
| PDF (text layer) | `pypdfium2` (char boxes, page, outline, Info dict, image objects, page rendering) + `pypdf` for XMP | BSD-3 / Apache-2.0 |
| DOCX / PPTX / XLSX | python-docx, python-pptx, openpyxl | MIT |
| HTML | bs4 + lxml (+ `trafilatura` optional for boilerplate removal) | MIT / BSD-3 / Apache-2.0 |
| Markdown, front matter | markdown-it-py, python-frontmatter | MIT |
| EML / MSG | stdlib email, python-oxmsg | MIT |
| Notebooks | nbformat | BSD |
| CSV/JSON/YAML/XML/TXT | stdlib, ruamel.yaml, lxml | MIT/BSD |
| RTF | striprtf | BSD-3 |
| EPUB | zipfile + bs4 (not ebooklib) | - |
| Code | `tree-sitter` + individual MIT grammar wheels; in-house cAST | MIT |
| Tokens | `tokenizers` + the embedder's tokenizer file | Apache-2.0 |
| Hashing | `blake3` | CC0/Apache-2.0 |
| Lexical | SQLite FTS5 (unicode61 + ident column; optional trigram) | public domain |
| Vectors | numpy flat float32 matrix (exact); usearch as optional accelerator | BSD / Apache-2.0 |
| Graph | scipy CSR + `graspologic-native` (Leiden/CPM) | BSD / MIT |
| Jobs / locks / watch | SQLite queue, `filelock`, `watchfiles` | MIT |
| Language | `py3langid` | BSD-3 |
| Dates | `dateparser` (optional), `python-dateutil` | BSD-3 |

Check list before bundling: `lingua` needs Python >=3.12; `networkx` 3.7 needs >=3.12 and excludes 3.14.1 [V PyPI]; `tantivy` needs >=3.11; `pdf_oxide` and `liteparse` are interesting but young.

**Optional extras (user installs):**

| Extra | Contents | Why optional |
|---|---|---|
| `[docling]` | Docling (+ torch, ~1.2 GB site-packages, ~0.5 GB models [M]), MIT | Heavy; downloads models; best structure/tables/figures |
| `[ocr]` | RapidOCR or Tesseract | Models/binaries; Apache-2.0 / MIT |
| `[vlm]` | Granite-Docling/SmolVLM through a local runtime (Ollama/llama.cpp) | Weights; slow on CPU |
| `[lancedb]` | LanceDB | Heavy; win_amd64 only |
| `[tantivy]` | tantivy-py | Second index |
| `[sentences]` | pysbd or wtpsplit | Models |
| `[codepack]` | tree-sitter-language-pack (downloads grammars) | Runtime downloads |
| `[graphdb]` | LadybugDB | Young successor project |
| `[pdf-fast]` | pdf_oxide | Young |
| `[lang]` | lingua | py>=3.12 only |
| **Never bundled (flag in docs):** PyMuPDF/pymupdf4llm/pymupdf-layout (AGPL/commercial), ebooklib (AGPL), extract-msg (GPL), leidenalg/python-igraph/cdlib (GPL), pygit2 (GPLv2+exception), Marker/Surya weights (RAIL-M), MinerU (custom terms), pandoc (GPL-2.0+ [V]), fasttext lid.176 weights (CC BY-SA) | License traps |

### 12.3 Format support matrix

| Format | Bundled parser | Provenance available (bundled) | With Docling extra |
|---|---|---|---|
| PDF (born-digital) | pypdfium2 | file path+hash, page index, page label, char offsets within page text, per-char/line bbox, heading path via PDF outline (if present), images with bbox | + layout model: reading order, real heading hierarchy, table cell grid + bbox, figure bbox + captions, formulas |
| PDF (scanned) | none by default (OCR extra) | page index; OCR line bboxes if OCR extra on | + OCR (RapidOCR) bboxes |
| DOCX | python-docx | paragraph index, heading path from styles, table/row/col; no page number (not stored in DOCX) [U] | page numbers possible only via rendering [U] |
| PPTX | python-pptx | slide number, shape id, notes, table cell | similar |
| XLSX | openpyxl | sheet, cell range, named tables | similar |
| HTML | bs4/lxml | URL/path, heading path, DOM path, element line (some parsers) | |
| Markdown | markdown-it-py | line ranges, heading path, char offsets (computed from line map), front-matter | |
| EPUB | zipfile + bs4 | spine item, heading path | Docling reads EPUB [V] |
| RTF | striprtf | char offsets only | |
| EML / MSG | email / oxmsg | Message-ID, part index, attachment name, header dates | Docling reads EML/MSG [V] |
| Jupyter | nbformat | cell index, cell type, line range in cell | |
| CSV | csv | row range, column names | |
| JSON / YAML / XML | json/ruamel/lxml | JSON pointer / YAML mark / XML line | |
| Plain text | stdlib | char offsets, line ranges | |
| Source code | tree-sitter + cAST | path, repo-relative path, line range, byte range, symbol path, language, git commit | |
| Images | none by default | file hash | OCR + figure captions |

### 12.4 Process model recommendation (storage view)

See section 11.4: default stdio-per-agent with direct read-only SQLite access plus a single elected ingestion worker; add an optional local Streamable-HTTP daemon later for shared caches. If the project later wants a single owner process for everything, the same schema and interfaces work unchanged.

### 12.5 Risk register

| # | Risk | Likelihood / impact | Mitigation |
|---|---|---|---|
| 1 | **sqlite-vec** pre-v1, single maintainer; ANN only in alphas; official `vec1` unreleased | Medium / Medium | Do not make it the only vector path; derived-index design |
| 2 | **Kuzu archived (2025-10-10)**; LadybugDB (0.22.x) and RyuGraph are forks | High already realized / Low (graph in SQLite) | Graph DB optional, behind interface |
| 3 | **License traps**: PyMuPDF AGPL (and 2.x absorbed pymupdf4llm), ebooklib AGPL, extract-msg GPL, leidenalg/igraph GPL, cdlib wraps GPL, pygit2 GPL+exception, pathspec/pikepdf/ocrmypdf MPL-2.0, Marker/Surya RAIL-M weights, MinerU custom terms, lid.176 CC BY-SA | High / High | CI license scan (pip-licenses allowlist) with explicit denylist |
| 4 | **Platform gaps**: xberg 1.3.9 no Windows wheel; marker-pdf not installable on 3.14, unstructured declares `<3.14`; hnswlib no wheels; LanceDB/chromadb only win_amd64; sqlite-vec no win-arm64; networkx needs >=3.12 | High / Medium | Wheel-matrix CI on Windows 3.12/3.13/3.14 (win-arm64 if desired); pin supported Python to 3.12-3.14 |
| 5 | **Docling weight and churn**: ~1.2 GB env + ~0.5 GB models, minutes to first conversion, rapid releases (2.150 on 2026-11-14, docling-core 2.107) | High / Medium | Extra only; pin tested version; keep neutral intermediate model |
| 6 | **Runtime downloads**: tree-sitter-language-pack grammars, tiktoken BPE, fastText models, Docling/HF models, NLTK data | High / Medium (offline machines) | Prefer bundled wheels (individual grammars, `tokenizers` with model files); explicit `prefetch` command; env var for cache dirs |
| 7 | **usearch view-mode segfault** (add to mmapped index) and Windows file-replace semantics | Medium / High | Generation-numbered immutable index files; never mutate a mapped file |
| 8 | **LanceDB on Windows**: version-hint "Access is denied" warnings under contention; version bloat; breaking changes at 0.x cadence | Medium / Medium | Keep as extra; periodic cleanup; test on Windows CI |
| 9 | **SQLite WAL growth** with always-active readers (checkpoint starvation); network/cloud-sync folders | Medium / Medium | Worker checkpoints; documentation; refuse known-bad paths |
| 10 | **Leiden at scale** (pure-Python NetworkX unusable; native 100k nodes took 15-43 s) | Medium / Low | Operate on entity/document graph; time-budgeted background job; keep `leiden-rs` as fallback to wrap |
| 11 | **Young permissive PDF libs** (pdf_oxide 0.3.x, LiteParse, zvec 0.x) | Medium / Low | Track, don't bundle |
| 12 | **Abandonment signals**: pysbd (2021), blingfire (2021), langdetect (2021), pycld3/gcld3 (2020-21), tree-sitter-languages (2024), python-pptx (2024-08), openpyxl (2024-06), yoyo-migrations (2024-08) | Medium / Low | Prefer maintained alternatives; isolate behind small adapters |
| 13 | **Chunk-size/overlap defaults** are corpus-dependent (Chroma report SDs 25-40 points) | High / Medium | Ship an eval harness; store chunker config per corpus; allow re-chunk jobs |
| 14 | **Embedding-model drift** across machines | High / Medium | Fingerprint + vector spaces (section 10.3) |

---

## 13. Candidate interface boundaries (so backends can change)

- `DocumentParser.parse(path|bytes, options) -> list[Block]` where `Block` carries all provenance fields; parsers are discovered by entry points and report capabilities (`has_bbox`, `has_page`, `has_char_offsets`, `has_tables`).
- `Chunker.chunk(blocks, policy) -> list[Chunk]` (structure, recursive, code).
- `MetadataStore` (SQLite), `LexicalIndex` (FTS5, optional tantivy/LanceDB), `VectorIndex` (flat/usearch/lancedb/sqlite-vec/server), `GraphStore` (SQLite edges + projections; optional LadybugDB), `JobQueue` (SQLite), `BundleExporter/Importer`.
- Every chunk row carries: `doc_id`, `source_uri`, `content_hash(algo)`, `doc_version`, `page_start/page_end`, `heading_path[]`, `char_start/char_end` (in the extracted block text) and `byte_start/byte_end` (in the source when applicable), `line_start/line_end`, `bbox[] (page, x0,y0,x1,y1, origin)`, `table_id/row_range`, `figure_id`, `parser+version`, `ocr_flag`, `chunker+version`, `space_id` for vectors.

---

## 14. Claims I could not verify from a primary source (read these before relying on the report)

1. The `ProvenanceItem`/`TableCell` class definitions themselves (docs page and source excerpt did not show them); the field names and `charspan` behavior come from my own Docling run (section 2.3) on one 9-page document, not from documentation.
2. PyMuPDF-Layout license terms (PyPI license field is empty) and pymupdf4llm status beyond the PyPI shim text.
3. LadybugDB and RyuGraph multi-process locking; Kuzu "acquired by Apple" (single secondhand comment in a forum thread); LadybugDB version numbers differ between sources (0.17.1 / 0.19.1 claimed vs PyPI 0.22.3).
4. SQLite `vec1` internals (IVFADC + OPQ) come from a search-result summary of sqlite.org docs; my direct fetch of the docs page failed. License of vec1 is not stated in what I read.
5. tantivy writer locking semantics and Python API for custom tokenizers (docs.rs page returned 404).
6. FAISS delete behavior, blingfire/nltk Python 3.13-3.14 wheel and data-download behavior, `lingua` accuracy claims, Apache Tika's license text (ASF project, assumed Apache-2.0), DOCX lacking page numbers, bs4 `sourceline` coverage.
7. Chroma multi-process safety on 1.5.9 (my small test passed; documentation says unsafe).
8. All "tables as Markdown vs HTML vs row-wise" retrieval-quality claims (only vendor docs and an abstract-level paper were read); SmolVLM CPU RAM numbers; Docling chart-understanding quality.
9. Why uv's dry-run planned `unstructured` 0.27.37 on Python 3.14.4 even though PyPI says `<3.14` (unexplained).
10. Leiden runtime at 1M nodes (my 1M run was abandoned; only 20k and 100k measured) and the `use_modularity=False` quality value semantics (CPM objective returned as `quality` was not independently validated beyond recovering planted partitions at the right resolution).
11. Binary-quantized sqlite-vec recall on real embeddings (synthetic data only), and all sqlite-vec/usearch/LanceDB numbers on real text embeddings.
12. The NAACL "69% vs 54%" Vectara numbers seen in a blog summary were not used; only the paper abstract's conclusion was cited.
14. Tuned ANN recall/latency at 1M vectors (usearch with higher M/ef, LanceDB with higher nprobes): only the first, untuned settings were measured; the usearch tuned build did not finish. Also all benchmarks ran on a shared machine on synthetic data.
13. Whether `sqlite3.enable_load_extension` is available on every Python distribution users will run (available on the python.org/uv builds I used).

---

## 15. Source index (primary)

- PyPI JSON API per package: `https://pypi.org/pypi/<package>/json` (docling, docling-slim, docling-core, docling-parse, markitdown, unstructured, pypdfium2, pypdf, pdfplumber, pdfminer.six, pymupdf, pymupdf4llm, pymupdf-layout, marker-pdf, surya-ocr, mineru, xberg, kreuzberg, pdf-oxide, opendataloader-pdf, liteparse, sqlite-vec, lancedb, pylance, chromadb, qdrant-client, duckdb, faiss-cpu, hnswlib, usearch, milvus-lite, zvec, tantivy, bm25s, networkx, rustworkx, scikit-network, graspologic, graspologic-native, leidenalg, igraph, cdlib, ladybug, ryugraph, kuzu, tree-sitter(+grammars), tree-sitter-language-pack, chonkie, semchunk, langchain-text-splitters, llama-index-core, tiktoken, tokenizers, blake3, xxhash, filelock, portalocker, watchfiles, watchdog, and the other packages named above), read 2026-11-14.
- Repos / docs: https://github.com/docling-project/docling , https://docling-project.github.io/docling/concepts/chunking/ , https://arxiv.org/html/2408.09869 , https://github.com/microsoft/markitdown , https://github.com/Unstructured-IO/unstructured , https://docs.unstructured.io/open-source/concepts/document-elements , https://github.com/datalab-to/marker , https://github.com/datalab-to/surya , https://github.com/opendatalab/MinerU , https://raw.githubusercontent.com/opendatalab/MinerU/master/LICENSE.md , https://tika.apache.org/ , https://github.com/yfedoseev/pdf_oxide , https://github.com/opendataloader-project/opendataloader-pdf , https://github.com/run-llama/liteparse , https://github.com/kreuzberg-dev/kreuzberg , https://github.com/asg017/sqlite-vec (+ /releases), https://alexgarcia.xyz/sqlite-vec/features/vec0.html , https://sqlite.org/forum/forumpost/9fea7e0fbb6ddd2f , https://docs.lancedb.com/indexing/vector-index.md , https://docs.lancedb.com/search/full-text-search.md , https://cookbook.chromadb.dev/core/system_constraints/ , https://duckdb.org/docs/2.0/core_extensions/vss.html , https://duckdb.org/docs/2.0/connect/concurrency.html , https://duckdb.org/docs/2.0/core_extensions/full_text_search.html , https://github.com/milvus-io/milvus-lite , https://github.com/alibaba/zvec , https://github.com/unum-cloud/usearch , https://www.sqlite.org/wal.html , https://www.sqlite.org/fts5.html , https://www.sqlite.org/pragma.html , https://www.sqlite.org/lang_vacuum.html , https://github.com/microsoft/graspologic-native , https://raw.githubusercontent.com/microsoft/graspologic-native/main/packages/pyo3/src/lib.rs , https://networkx.org/documentation/stable/reference/algorithms/generated/networkx.algorithms.community.leiden.leiden_communities.html , https://docs.rs/crate/leiden-rs/latest/source/README.md , https://github.com/LadybugDB/ladybug , https://www.theregister.com/2025/10/14/kuzudb_abandoned/ , https://www.trychroma.com/research/evaluating-chunking , https://aclanthology.org/2025.findings-naacl.114/ , https://arxiv.org/abs/2506.15655 , https://github.com/chonkie-inc/chonkie , https://github.com/Goldziher/tree-sitter-language-pack , https://modelcontextprotocol.io/specification/2025-11-25/basic/transports , https://python-watchdog.readthedocs.io/en/stable/installation.html , https://github.com/oconnor663/blake3-py , https://pypdf.readthedocs.io/en/stable/user/metadata.html , https://github.com/xhluca/bm25s , https://github.com/quickwit-oss/tantivy-py .
