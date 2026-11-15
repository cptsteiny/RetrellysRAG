# 03 - Ingestion

| | |
|---|---|
| Status | draft |
| Last changed | 2026-11-14 |
| Implements decisions | D-006, D-030, D-037; ingestion parts of D-016, D-017, D-020, D-032 |
| Requirement prefix | `ING` |
| Depends on | `00-master-spec.md`, `01-data-model-and-provenance.md`; interfaces to 02 (storage), 04 (tiers), 08 (authority, dates), 15 (secret rules) |

## 1. Purpose

Ingestion turns files into searchable, attributed chunks. It finds what a corpus should contain (sources), decides by content hash what needs work (sync), copies the original and records where it came from (acquisition), masks secrets, parses every format into one neutral block model, handles tables, figures, scanned pages and formulas as per-corpus toggles, extracts metadata and every date candidate, cuts the text into chunks, and hands the chunks to indexing. It also keeps a corpus current after the first run. It produces the entities of spec 01 and honors their rules. It never builds an index itself (spec 04).

Research basis: research 04, sections 2 to 5, 9.3 to 9.5, 12.2, 12.3, 12.5. New term: a **source root** is one declared place a corpus ingests from (a folder, file, URL or git working tree). Not to be confused with a **source** (master glossary), which is one document.

## 2. Pipeline

Nine steps (D-037), run as background jobs (MST-035), per document.

| # | Step | Does | Output |
|---|---|---|---|
| 1 | discover | Enumerate source roots, apply ignore rules and limits, classify by hash (section 4) | classification list |
| 2 | acquire | Read bytes once, hash, copy the original, write the origin record (section 5) | version row, original, origin record |
| 3 | scan | Find secrets and mask them (section 7) | masked text, findings |
| 4 | parse | Parser for the format emits neutral blocks (section 8) | blocks, document metadata |
| 5 | special objects | Tables, figures, OCR text, formulas per toggles (section 9) | grids, figure crops, table summaries |
| 6 | metadata | Dates, title, author, language, authority, scope hints, tags (section 10) | metadata rows |
| 7 | chunk | Structure first, then size (sections 11, 12) | chunks, placements |
| 8 | index | Keyword rows in the same transaction; embeddings and higher tiers queued (section 13) | index rows, queued jobs |
| 9 | record | Ledger event, run report, dead-letter entries | ledger, report |

| ID | Requirement |
|---|---|
| ING-001 | Step names and set are those above. Step 3 needs text, so it runs on the parser's output: steps 3 and 4 execute as one unit in the order parse, scan. They report separate timings and telemetry events. |
| ING-002 | Each document has a recorded state `discovered`, `acquired`, `processed` (steps 3 to 7 committed), `indexed`, `recorded`, or `failed`. After a crash the job resumes each document at the first state it has not reached (MST-092). |
| ING-003 | Steps 3 to 7 commit in one transaction per document together with the keyword rows of step 8 (DAT-160). A reader never sees chunks without their keyword rows, or a version `current` without chunks. |
| ING-004 | Expensive step outputs that cost model calls (figure descriptions, OCR text) are cached keyed by input hash and parser fingerprint, so a resumed or repeated document does not pay twice. |
| ING-005 | Ingestion into a corpus reads and writes only that corpus's database and directory (D-032). The same file in two corpora is ingested twice, independently, with its own `source_id` (corpus_uid is in the hash) and its own originals (DAT-051). |
| ING-006 | Each corpus pins the tokenizer used to count chunk size (`ingest.chunk.tokenizer`), set to the tokenizer of the corpus's embedding model when the corpus is created. Switching the embedding model later does not change chunk boundaries; a notice is raised when the new model's maximum input length is below `ingest.chunk.max_tokens`. |

## 3. Sources

### 3.1 Source roots

Source roots are declared in the corpus configuration (`ingest.sources`) or by the `ingest` tool, which declares and then syncs.

| Kind | Declaration | Meaning |
|---|---|---|
| `folder` | `path`, `include`, `exclude`, `recursive` (default true), `follow_symlinks` (default false), `tags` | Every supported file under the folder that passes the filters. |
| `file` | `path`, `tags` | One file. Explicit: bypasses ignore rules, never the size limit or the format check. |
| `url` | `url`, `tags` | One fetched page or file (section 6.1). No crawling: links are never followed. |
| `git` | `path` (working tree), `name` (slug, required), `include`, `exclude`, `include_untracked` (default false), `tags` | Tracked files of a git working tree (section 6.2). |

| ID | Requirement |
|---|---|
| ING-010 | `include` and `exclude` are lists of gitignore-style patterns relative to the root. `include` defaults to everything; `exclude` is applied after it. |
| ING-011 | The canonical URI (spec 01) is: `file` and `folder` files, the resolved absolute path as a `file:` URI with forward slashes (case-folded on Windows); `url`, the requested URL normalized (lowercase scheme and host, default port and fragment removed, user-info removed, query kept), so a redirect does not change identity; `git`, `git:<name>:<posix relative path>`, so moving the working tree does not change identity. |
| ING-012 | A file reachable through two roots is one source. Tags from both roots are merged. |
| ING-013 | A root that cannot be read (path missing, drive unmounted, permission denied) is reported as `unavailable`. Its sources are neither changed nor removed by that run. |
| ING-014 | Symbolic links and Windows junctions are not followed unless `follow_symlinks` is true. Skipped links are counted in the run report. |

### 3.2 Ignore rules

| ID | Requirement |
|---|---|
| ING-015 | A folder inside a git working tree honors the repository's `.gitignore` files and `.git/info/exclude`. When `git` is on `PATH`, enumeration uses `git ls-files --cached --others --exclude-standard -z` limited to the root, so global excludes apply too. Without `git`, the in-house matcher reads the `.gitignore` files from the work tree top down. A folder outside a work tree does not read `.gitignore`. |
| ING-016 | A `.retrellysignore` file (gitignore syntax) in a folder root or any subfolder applies to that folder and below. It is honored in every folder and git source. |
| ING-017 | Default excludes (`ingest.ignore.default_excludes`): `.git/`, `node_modules/`, `.venv/`, `venv/`, `__pycache__/`, `.DS_Store`, `Thumbs.db`, `~$*`, `.env`, `.env.*`, `*.pem`, `*.key`, `*.p12`, `id_rsa*`. The last six name files that usually hold secrets (research 05, section 5.5). An explicit `file` root overrides them. |
| ING-018 | Gitignore matching is implemented in-house and does not use the `pathspec` package, which is MPL-2.0 (research 04, section 9.5) and so outside the bundled set (MST-022). It supports comments, blank lines, `!` negation, leading `/` anchoring, trailing `/` for directories, `*`, `?`, `[...]`, and `**`, and does not re-include a file whose parent directory is excluded. A test suite built from the gitignore documentation's examples must pass. |
| ING-019 | Excluded directories are not descended into. |

### 3.3 Limits, binary and unsupported files

| ID | Requirement |
|---|---|
| ING-020 | A file larger than `ingest.limits.max_file_bytes` (100 MiB `[CAL]`) is skipped with reason `too_large`. |
| ING-021 | The format is chosen by extension, then confirmed by content (`puremagic`, MIT; archive-based Office and EPUB files by their member names). Content decides when extension and content disagree. |
| ING-022 | A file with no parser is skipped, never failed. The run report lists it with reason `unsupported_format` and its extension. Skip reasons also include `legacy_office` (.doc, .xls, .ppt), `encrypted` (password-protected PDF or Office), `archive` (zip and similar are not expanded), `needs_ocr_extra` (image files without the OCR extra), `binary` and `too_large`. The report lists at most 1,000 skipped files `[CAL]` and counts the rest. |
| ING-023 | A file with an unknown extension whose first 8 KiB `[CAL]` contain no NUL byte and decode as text is ingested as plain text when `ingest.unknown_text_as_plaintext` is true (default). Otherwise it is skipped as `binary`. |
| ING-024 | An explicit `file` root or `ingest` path with an unsupported or oversize file returns `ING_UNSUPPORTED_FORMAT` or `ING_FILE_TOO_LARGE`, not a silent skip. |

## 4. Sync

Sync compares the source roots with the ledger and classifies each file. It is the only way content enters or leaves a corpus.

| Class | Meaning |
|---|---|
| `added` | A source the corpus has never seen, or one that was removed (not by the user) and reappeared. |
| `changed` | An active source whose content hash differs from its current version. |
| `unchanged` | An active source whose content hash equals its current version. |
| `removed` | An active source whose file is gone from an available root. |

Algorithm. Inputs: corpus, roots (default all), `dry_run`, `reprocess`, `retry_failed`, `allow_mass_removal`.

1. Enumerate each root (section 3). Per file collect URI, path, size and `mtime_ns`. Mark unreadable roots `unavailable` (ING-013).
2. Load the ledger view: for each source its status, current version's `size_bytes`, `source_mtime_ns`, `content_sha256`, processing fingerprint and whether it was removed by the user.
3. For each file with no source, or a source removed not by the user: classify `added` and hash it. A source removed by the user is skipped and counted `excluded_by_user` (ING-044).
4. For each file with an active source: size and `mtime_ns` both equal the record: `unchanged`, no read. Otherwise hash the file: equal hash is `unchanged` (touched file); different is `changed`.
5. Sweep: each active `file`, `folder` or `git` source in an available root that step 1 did not see is `removed`. URL sources are never swept (ING-043).
6. Pair moves: match each `removed` source to one `added` file with the same hash (ING-040).
7. Apply the mass-removal guard (ING-041).
8. Count `stale_processing`: unchanged sources whose recorded parser, toggle or chunker fingerprint differs from the current one (ING-045).
9. If `dry_run`, return the report and stop. Otherwise enqueue per-document work for `added`, `changed`, `removed` (and `stale_processing` when `reprocess`).

| ID | Requirement |
|---|---|
| ING-030 | Classification is by content hash (SHA-256, MST-060), never by modified time alone. Size and `mtime_ns` only decide whether the file must be read. |
| ING-031 | An unchanged file costs a stat call, and a hash only when size or mtime differs. A sync of an unchanged corpus makes no LLM calls, no embedding calls, no parse, and writes nothing except refreshed mtimes (ING-033). |
| ING-032 | A **dry run** reads only file metadata and file bytes for hashing. It makes no parse, no model call, no network request other than the conditional URL requests of ING-076, and no write to the corpus database, the originals store or the job table. It returns, per class, the counts, the paths (paged), the bytes to be read, the skipped files with reasons, the moved pairs, and `stale_processing`. When the corpus has a previous run report, it adds a time estimate from the observed bytes per second of that run. It is returned inline if finished within 5 s `[CAL]`, otherwise as an in-memory job read through `job_status`. |
| ING-033 | For a touched file (hash equal), a real sync updates the recorded `source_mtime_ns` and does nothing else. If `store_originals` was switched on since, it stores the original (DAT-053). |
| ING-034 | Hashing is streamed. The same pass that hashes a file to be ingested also writes the original copy (section 5), so a file is read once. |
| ING-035 | Sync of an unchanged 10,000-file corpus on the reference laptop completes its classification in under 10 s `[CAL]`. |
| ING-040 | **Moves.** A removed source and an added file with identical hash form a move. Identity depends on the URI (MST section 5), so the move is a removal of the old source and an addition of a new one, recorded with `moved_to` and `moved_from` in the ledger details. Pairs are one to one; ties prefer the same file name, then the same parent folder name, then path order. A move reuses the old version's stored extracted text and date candidates when the parser fingerprint is unchanged, so it makes no parse and no LLM call. Re-chunking and keyword indexing run; vectors are reused through the hand-off (ING-252). |
| ING-041 | **Mass-removal guard.** If a sync would remove more than `ingest.sync.max_removed_fraction` (0.5 `[CAL]`) of a root's active sources, and at least 20 `[CAL]`, it removes none of that root's sources, reports `ING_MASS_REMOVAL_BLOCKED` and continues with the rest. `allow_mass_removal` overrides it. |
| ING-042 | With `ingest.sync.on_removed = report`, `removed` files are listed and nothing is removed. Default `remove`. |
| ING-043 | URL sources are never classified `removed` by sync. A 404 or 410 is reported as `unreachable`; the user removes the source with `document_remove`. |
| ING-044 | A source removed by `document_remove` is not re-added by later syncs while its file stays in a root, even if the file changes. Reported as `excluded_by_user`. `ingest` of that file or URL by name re-adds it. |
| ING-045 | **Processing fingerprint.** Each current version records the fingerprint of what produced it: parser name and version, the special-object toggles that applied to its format, and the chunker version (ING-207). A difference is reported as `stale_processing` and is acted on only when `reprocess` is set or an eager re-chunk is requested. Reprocessing re-runs steps 3 to 8 from the stored original, or from the live file when its hash equals the version's; with neither, the document is reported `reprocess_unavailable` and keeps its chunks. Installing the OCR or layout extra, or enabling a toggle, therefore changes `stale_processing` for the documents it would improve (for example PDFs with no text layer). |
| ING-046 | A file that failed earlier is skipped with reason `previously_failed` when its hash and the processing fingerprint are unchanged, unless `retry_failed` is set. |

What each class triggers:

| Class | Triggers |
|---|---|
| `added` | New source and source version; steps 2 to 9. |
| `changed` | New version; steps 2 to 9; supersession and change propagation (spec 01, DAT-070, section 9). |
| `unchanged` | Nothing (ING-031, ING-033). |
| `removed` | Removal as in `document_remove` (DAT-081): version and source `removed`, chunks leave the indexes, propagation runs, ledger event. |

## 5. Acquisition

| ID | Requirement |
|---|---|
| ING-060 | Acquisition reads the file once, computing SHA-256 while writing a temporary copy in the corpus directory (when `store_originals`). On success the copy is renamed to its content-addressed name before the version becomes `current` (DAT-050). Identical bytes already stored are not copied again (DAT-051). |
| ING-061 | An origin record is written for every acquired version, whether or not the original is stored (DAT-030). Fields by source kind: `file` and `folder`, filesystem path, relative path to the root, birth time, and the download metadata of this platform only (DAT-032, DAT-033); `url`, the fetch fields (ING-072); `git`, the version-control fields (ING-082). A field that cannot be read stays null, is counted in the run report and never fails the document (DAT-031). |
| ING-062 | A failed copy sets `original_state = not_stored`, warns in the run report and continues (DAT-054). |
| ING-063 | The recorded `source_mtime_ns` is the value read before hashing. If the file's size or mtime changed while it was read, the document is re-queued once and then failed with `ING_FILE_UNSTABLE`. |

## 6. URL and git sources

### 6.1 URLs

| ID | Requirement |
|---|---|
| ING-070 | Only `http` and `https` are fetched. A fetch happens only during an `ingest` or `sync` job for a declared URL source, never during a query or verification (DAT-212). |
| ING-071 | Limits: at most `ingest.url.max_redirects` (5 `[CAL]`) redirects; response size at most `ingest.url.max_bytes` (50 MiB `[CAL]`), enforced while streaming; connect timeout 10 s and read timeout 30 s `[CAL]`. Loopback, private and link-local addresses are refused, including as redirect targets, unless `ingest.url.allow_private` is true. |
| ING-072 | The origin record keeps the requested URL, final URL, retrieval time, HTTP status, content type, ETag and Last-Modified, with user-info removed (DAT-034, DAT-036). The version's `source_modified_at` is Last-Modified when present. |
| ING-073 | The format comes from the content type, then the URL extension, then content sniffing. `application/octet-stream` and unknown types are sniffed. A type that still has no parser fails the fetch with `ING_URL_CONTENT_TYPE`. |
| ING-074 | HTML is stored as fetched and parsed by the HTML parser. No script runs and no sub-resource (image, stylesheet, frame) is fetched. |
| ING-075 | No credentials, cookies or custom headers are sent. Pages that need a login are not supported. The user agent is `ingest.url.user_agent`. |
| ING-076 | Sync sends a conditional request with the stored ETag and Last-Modified. A 304 classifies the source `unchanged` with no body download. Without validators the body is downloaded and hashed, so an unchanged URL costs one fetch. A URL fetched in the last `ingest.url.min_refetch_minutes` (60 `[CAL]`) is not re-fetched unless the caller forces it. |
| ING-077 | A fetch error (timeout, 5xx, TLS failure) leaves the source unchanged, is reported as `ING_URL_FETCH_FAILED` (retryable) and never removes anything. |
| ING-078 | When the network policy (spec 15) denies network use, URL sources fail with `ING_NETWORK_DENIED` and nothing is fetched. |

### 6.2 Git working trees

| ID | Requirement |
|---|---|
| ING-080 | A git root lists files with `git ls-files -z`: tracked files only by default; untracked, non-ignored files are added when `include_untracked` is true. Submodule contents are not read. Content is read from the working tree file, not from a git object. |
| ING-081 | Only read-only git commands are run (`ls-files`, `rev-parse`, `log`, `status`, `config --get`, `describe`), with `GIT_TERMINAL_PROMPT=0` and `--no-optional-locks`. The plugin never runs fetch, pull, checkout, or any command that writes. |
| ING-082 | The origin record holds the remote URL, `HEAD` commit, branch, repository-relative path and `vcs_dirty` (DAT-035). A run records one `HEAD` commit for the whole run. |
| ING-083 | `vcs_dirty` is true for files that `git status --porcelain -z` lists as modified. |
| ING-084 | Without `git` on `PATH`, a git root fails with `ING_GIT_UNAVAILABLE`. A plain folder still works (ING-015). |
| ING-085 | File dates come from one `git log --name-only` pass over at most `ingest.git.max_history_commits` (20,000 `[CAL]`) commits, not one call per file. Renames are not followed. |

## 7. Secret scan

Detection rules belong to spec 15. This spec calls `security.scan(text) -> findings (start, end, rule_id)` and applies the result (MST-124, MST-125).

| Mode (`ingest.secrets.mode`) | Effect |
|---|---|
| `off` | No scan. |
| `report` | Scan. Findings are reported (rule, document, line, never the value). Text is stored as read. The original is flagged. |
| `mask` (default) | As `report`, and each finding is replaced in the stored text. |
| `skip` | A file with any finding is not ingested: no version, no chunks, no stored original. The report lists the rules and lines. |

| ID | Requirement |
|---|---|
| ING-090 | The scan covers every stored text derived from the document: block text, table cells, figure captions, date `raw_text` and the title. It runs in memory before anything is persisted, so no unmasked text reaches the database. |
| ING-091 | Masking replaces each character of a finding with `*`, keeping `\n` in place, so text length, offsets and line numbers are unchanged (MST-124, DAT-100). |
| ING-092 | In `report`, `mask` and `skip` the version's `original_has_secret` is set when any finding exists. The original is stored byte for byte (MST-125, DAT-059). |
| ING-093 | In `skip` mode, if the file was a current source, the previous version stays current and the document goes to the report as `skipped_secret`. |
| ING-094 | The run report counts findings per rule and per document. A scan failure (rule error) fails that document into the dead-letter list rather than storing unscanned text. |
| ING-095 | Hidden content is dropped at parse and counted: HTML `script`, `style`, comments, and elements with the `hidden` attribute or inline `display:none` or `visibility:hidden`; Word runs marked hidden. Chunks whose block lost hidden content carry `native.flags = ["hidden_text_dropped"]`. Instruction-like pattern detection is spec 15's; where it returns a finding, the chunk gets `native.flags` containing `injection_suspected`. Plain-text formats are never altered (DAT-126). |

## 8. Parsing

### 8.1 Registry

| ID | Requirement |
|---|---|
| ING-100 | A parser registry maps a `format_id` (`pdf`, `docx`, `pptx`, `xlsx`, `html`, `markdown`, `epub`, `rtf`, `eml`, `msg`, `ipynb`, `csv`, `json`, `yaml`, `xml`, `text`, `code:<language>`, `image`) to a parser. Each entry declares extensions, sniff rule, parser name and version, capabilities (`has_page`, `has_regions`, `has_char_offsets`, `has_tables`, `has_headings`) and the extra that provides it. |
| ING-101 | Parsers implement one `Protocol`: `parse(bytes, options) -> ParseResult`. `ParseResult` holds `blocks`, optional `text`, document metadata (title, author, raw date candidates, page count), capabilities used and warnings. Extras register through Python entry points. Callers never see a third-party type (MST-041). |
| ING-102 | When an extra provides a parser for a format and its corpus switch is on (for example `ingest.layout.enabled` for `pdf`), that parser replaces the base parser for the format. A corpus can pin a parser per format (`ingest.parsers.<format_id>`). |
| ING-103 | Parsers run in a pool of child processes (`ingest.parse_workers`, 0 = cores minus one, at most 4 `[CAL]`) with a per-file limit `ingest.limits.parse_timeout_s` (300 `[CAL]`). A parser crash, timeout or memory failure fails that document (`ING_PARSE_FAILED`, `ING_PARSE_TIMEOUT`) and never the job. |
| ING-104 | Text decoding uses the byte-order mark, then UTF-8, then `charset-normalizer`. Undecodable bytes become U+FFFD and are counted in the report. A BOM is dropped. |
| ING-105 | Extraction is deterministic: the same bytes and parser version give the same extracted text and blocks. |

### 8.2 Neutral block model

Every parser emits an ordered list of blocks. Fields not available for a format are null.

| Field | Meaning |
|---|---|
| `kind` | `heading`, `paragraph`, `list_item`, `code`, `table`, `figure`, `caption`, `formula`. |
| `text` | Block text. For a table, its rows serialized (section 9.2). |
| `level`, `heading_path` | Heading level (headings only). Path of enclosing heading texts. Set by the parser where the format states structure; otherwise derived from heading blocks. |
| `page_start`, `page_end`, `page_label` | Physical pages (1-based) and printed label. |
| `regions` | List of box (`page`, `x0`, `y0`, `x1`, `y1`), `coord_origin`, `unit`, page size, and the character range of the block text it covers. |
| `char_start`, `char_end` | Offsets into the extracted text, set by parsers that supply `ParseResult.text`; otherwise assigned by the assembler. |
| `line_start`, `line_end` | Always assigned by the assembler. |
| `table_id`, `table` | `t<n>` and the cell grid: rows, columns, header row count, caption, and per cell: row, column, spans, text, `is_header`, box. |
| `figure_id`, `figure` | `f<n>`, caption, alt text, page, box, image reference. |
| `symbol_path`, `byte_start`, `byte_end`, `code_language` | Code only. |
| `native` | Format-specific address (spec 01, 7.2 and 7.4). |
| `source_kind`, `ocr_confidence` | `text_layer`, `ocr`, `layout`, `native_structure`; OCR confidence 0 to 1. |

| ID | Requirement |
|---|---|
| ING-110 | When a parser supplies `text`, blocks carry offsets into it. Otherwise the assembler builds the extracted text by joining blocks with a blank line, except consecutive list items and the rows of one table, which are joined with `\n`. All line breaks are `\n` (DAT-101). |
| ING-111 | For plain text, Markdown, code, CSV, JSON, YAML and XML the parser supplies `text`: the decoded file text with `\r\n` and `\r` turned into `\n` and secrets masked (DAT-126). Their line numbers are the file's. |
| ING-112 | `table_id` and `figure_id` are numbered in reading order from 1 within a version (spec 01, section 7.4). Region coordinates are stored with their origin and unit, never converted (spec 01, section 2.3). |
| ING-113 | Code byte offsets are computed against the original bytes, allowing for BOM, line-ending normalization and encoding (DAT-103). |

### 8.3 Base-install parsers

Bundled, permissively licensed, no model downloads (research 04, sections 2.2, 12.2, 12.3). Provenance is what spec 01, section 7.2 lists; the table adds the parser and how structure is found.

| Format | Parser (license) | How blocks and provenance are produced |
|---|---|---|
| PDF, text layer | `pypdfium2` (BSD-3 / Apache-2.0); `pypdf` (BSD-3) for XMP | Text per page, line boxes as regions, page index and label, outline levels for headings, Info and XMP for metadata. Rules in ING-114. |
| Word `.docx` | `python-docx` (MIT) | Paragraphs by style (`Heading N` gives headings), lists, tables with cell grid, core properties. No page numbers. |
| PowerPoint `.pptx` | `python-pptx` (MIT) | Slide title as heading, shape text, speaker notes (`native.notes`), tables; `native` slide and shape id. |
| Excel `.xlsx`, `.xlsm` | `openpyxl` (MIT) | Sheet name as heading; each named table, or the used range, is a table; cached cell values; `native` sheet and cell range. |
| HTML | `beautifulsoup4` (MIT) + `lxml` (BSD-3) | Headings, paragraphs, lists, tables, code; `native` DOM path; boilerplate elements (`nav`, `header`, `footer`, `aside`) dropped. |
| Markdown | `markdown-it-py` (MIT) + `python-frontmatter` (MIT) | Block tokens with line maps give offsets; fenced code is a `code` block; pipe tables are tables; front matter is a block flagged `native.front_matter`. |
| EPUB | `zipfile` + `beautifulsoup4` (never `ebooklib`) | Spine items in order through the HTML parser; `native.spine_item`. |
| RTF | `striprtf` (BSD-3) | Plain text, paragraphs split at blank lines; offsets only. |
| Email `.eml`, `.msg` | stdlib `email`; `python-oxmsg` (MIT) | Header block (From, To, Cc, Subject, Date), plain-text body (HTML body through the HTML parser when no plain part), attachments one level deep through their parsers with `native.attachment_name`; `native.message_id`, part index. |
| Jupyter | `nbformat` (BSD) | Markdown cells through the Markdown parser, code cells as `code`; outputs are skipped unless `ingest.notebook.include_outputs`; `native` cell index and type. |
| CSV, TSV | stdlib `csv` | One table; blocks are records; `native` row range and column names. |
| JSON, YAML, XML | stdlib `json`, `ruamel.yaml` (MIT), `lxml` | One block per top-level key, array element or root child, with the key as `heading_path`; `native` JSON pointer, YAML mark or XML line. |
| Plain text, logs | stdlib | Blocks are paragraphs split at blank lines; offsets and lines exact. |
| Source code | `tree-sitter` (MIT) + grammar wheels (section 12) | Syntax-tree units (section 12). |

| ID | Requirement |
|---|---|
| ING-114 | **PDF text layer.** (1) Pages are read in order; lines are joined into paragraphs when the vertical gap is below 1.5 times the line height `[CAL]`. (2) A line ending in a hyphen followed by a lowercase letter is joined without the hyphen. (3) Text repeated in the top or bottom 8 % `[CAL]` of at least 60 % `[CAL]` of pages (minimum 5 pages) is dropped as a running header or footer (`ingest.pdf.strip_running_headers`). (4) Heading path comes from the PDF outline: each text block takes the last outline entry at or before its page, and its position when the destination gives one. (5) With no outline, lines whose largest font size is at least `ingest.pdf.heading_size_ratio` (1.15 `[CAL]`) times the body size (the size carrying most characters), that are 120 characters or fewer and do not end in a full stop, are headings; levels follow distinct sizes, at most four `[CAL]`. (6) Heuristic paths are marked `heading_path_source = heuristic` (DAT-123). (7) Multi-column layouts are read in content order and may interleave; this is a known limit (ING-330). |
| ING-115 | A PDF page with fewer than `ingest.ocr.min_chars_per_page` (20 `[CAL]`) characters and at least one image object has no text layer (section 9.3). |
| ING-116 | Legacy binary Office files, encrypted files and archives are not parsed (ING-022). |
| ING-117 | Markdown, HTML and Office tables become `table` blocks under the `tables` toggle (section 9.2). |

### 8.4 Optional extras

An extra is installed by the user and switched on per corpus. A missing or unconfigured extra degrades to the base behavior and says so in `notices` (MST-102). No extra downloads models on its own: weights are fetched by an explicit prefetch step the user approves (D-038, spec 09).

| Extra | Adds | Install weight | CPU speed | Source |
|---|---|---|---|---|
| Layout analysis (`[docling]`, Docling, MIT; models cdla-permissive / Apache-2.0) | Reading order, true heading hierarchy, table cell grids, figure boxes and captions, formulas as LaTeX, scanned-page OCR | about 1.2 GB packages plus about 0.5 GB models; first conversion including model download took 286 s | 0.26 pages/s with 4 threads and OCR off on the reference laptop (shared machine); about 75 times slower than the base PDF path | `[LIT]` research 04, section 2.3 |
| OCR (`[ocr]`) | Text for pages with no text layer; default engine RapidOCR (ONNX, Apache-2.0, no torch); alternative Tesseract (Apache-2.0, separate system binary) | not measured here; smaller than layout because it has no torch | about 0.2 s for an 800x600 image on an Apple-M CPU (secondary source, not measured on the reference laptop); EasyOCR is over 30 s a page and is not offered | `[LIT]` research 03, section 8.3; research 04, section 3.3 |
| Figure descriptions (`[vlm]`, a vision model through a local runtime or the `vision` role) | A written description of each figure | local weights by model; hosted Haiku 5.5 about $0.13 per 1,000 images of 1000x1000 pixels | CPU speed of small local vision models is undocumented | `[LIT]` research 03, sections 8.1, 8.2 |
| More code languages (`[codepack]`, `tree-sitter-language-pack`, MIT) | Grammars for about 370 further languages | 5.4 MB wheel; grammars download at first use (first call took 8.2 s) | parse speed as bundled grammars | `[LIT]` research 04, section 4.4 |
| Better sentences (`[sentences]`, `pysbd`, MIT) | Rule-based sentence splitter for many languages | small | fast | `[LIT]` research 04, section 4.3 |

| ID | Requirement |
|---|---|
| ING-120 | The base install contains no dependency larger than needed for section 8.3 and downloads nothing when parsing. |
| ING-121 | Every bundled or extra dependency is MIT, BSD, Apache-2.0 or CC0 (MST-022). A continuous-integration license scan enforces an allowlist and the deny list below. |
| ING-122 | **Never bundled:** PyMuPDF, pymupdf4llm and pymupdf-layout (AGPL or commercial); `ebooklib` (AGPL); `extract-msg` (GPL); `pandoc` (GPL); `pygit2` (GPLv2 with exception); `pathspec`, `ocrmypdf` and `pikepdf` (MPL-2.0, copyleft at file level); Marker and Surya weights (RAIL-M use limits); MinerU (custom license terms); fastText `lid.176` weights (CC BY-SA); `leidenalg` and `python-igraph` (GPL). They must not be imported by the base install; a user may use them outside the plugin (research 04, sections 12.2, 12.5 risk 3). |
| ING-123 | The layout extra pins a tested Docling version range and converts Docling's output into neutral blocks. Docling's `charspan` is relative to each item's own text (research 04, section 2.3), so the adapter computes extracted-text offsets itself. |
| ING-124 | `ingest.layout.max_pages_per_file` (300 `[CAL]`) bounds layout analysis: a longer PDF uses the base parser and the report says so. `ingest.layout.formats` (default `["pdf"]`) selects the formats routed to the layout parser. |

## 9. Special objects

### 9.1 Toggles (D-037)

Per corpus, under `ingest.special`. Each toggle, its default, and what it needs:

| Toggle | Values | Default | Needs |
|---|---|---|---|
| `tables` | `auto`, `on`, `off` | `auto` | Formats with native table structure (Office, HTML, Markdown, CSV) need nothing. PDF tables need the layout extra enabled. |
| `figures_extract` | bool | false | Layout extra (figure boxes and captions) or PDFium image objects; stores the crop, box and caption. |
| `figures_describe` | bool | false | A `vision` role model (spec 09) and, for a cloud provider, a recorded `allow` for the corpus (MST-021). Requires `figures_extract`. |
| `ocr` | `auto`, `off`, `force` | `auto` | The OCR extra. `auto` reads only pages with no text layer; `force` reads every page. |
| `formulas` | `auto`, `on`, `off` | `auto` | A parser that provides formulas (the layout extra). `auto` is on when it does. |

| ID | Requirement |
|---|---|
| ING-130 | Toggles are read per corpus and recorded in the processing fingerprint (ING-045). Changing one changes nothing by itself; `stale_processing` shows what would change. |
| ING-131 | `tables = auto` means on wherever the format's parser reports table structure: always for Office, HTML, Markdown, EPUB and CSV, and for PDF only when the layout extra is enabled for the corpus. `on` is the same and adds a notice when a PDF is read without a layout parser. `off` serializes table text as ordinary paragraphs. |
| ING-132 | A toggle that needs a missing extra or model has no effect, adds a `notices` entry and counts the affected documents in the run report (MST-102). |
| ING-133 | `figures_describe` never runs inline. It enqueues a separate job after the document is indexed. Its cost class is `paid` or `delegated` for those providers and `free` for a local model, and the usual consent rules apply (D-010). |

### 9.2 Tables

| ID | Requirement |
|---|---|
| ING-140 | The table's **cell grid** is kept as structure (spec 02 stores it): per cell, row, column, spans, text, header flag and box. It is the canonical form. Markdown and HTML renderings are never stored as source text. |
| ING-141 | The table is serialized into the extracted text one row per line: pipe-separated cells (`\| a \| b \|`) for tables of at most `ingest.tables.wide_columns` (12 `[CAL]`) columns, and `column: value; column: value` for wider tables. Merged cells repeat their text in each spanned position. CSV keeps its own text (DAT-126). |
| ING-142 | **Row-group chunks.** Consecutive rows are packed into one chunk up to `ingest.chunk.target_tokens`, never splitting a row. The chunk's `text` is the contiguous rows it covers. The first chunk of a table starts at the header rows, so they are part of its text. Every later chunk carries the header rows as its **index header**: they appear in its index text only, never in `text` (MST-064). Placement records `table_id` and `cell_range`. |
| ING-143 | A single row larger than `ingest.chunk.max_tokens` is split by the oversize rule (section 11, step 6) and flagged `native.flags = ["row_split"]`. |
| ING-144 | **Table summary.** Each table gets one derived artifact of kind `table_summary` (spec 01, 8.1), generator kind `algorithm`: the caption, the header, the shape (rows and columns) and the first `ingest.tables.summary_rows` (3 `[CAL]`) body rows. It has a `support` link to every row-group chunk of the table (DAT-148). Its text is never placed in a chunk's `text`. |
| ING-145 | Hand-off to spec 04 includes the summary so it is keyword-indexed and embedded as a derived item. It is returned only as `derived` with grounding (DAT-144). |
| ING-146 | Without a layout parser, a PDF's table text is read as ordinary paragraphs: no grid, no `table_id`, no row-group chunks, no summary. The block `kind` is `paragraph`. |
| ING-147 | A spreadsheet sheet without a named table is one table covering its used range. Sheets are headings; the sheet name is the first heading-path entry. |

### 9.3 Figures, OCR, formulas

| ID | Requirement |
|---|---|
| ING-150 | With `figures_extract` on, each figure stores its crop (from the layout box or the PDFium image object; spec 02 holds the file), its page and box, and its caption. A figure with a caption produces a chunk of block type `figure` whose text is the caption text already in the extracted text. A figure without text produces no chunk. |
| ING-151 | A figure description is a derived artifact of kind `figure_description`, generator kind `llm` or `local_model`, with a `support` link to the figure's caption chunk or, with none, to the nearest preceding chunk in the same section, and a `context` link for the surrounding section. It is returned only as `derived`. |
| ING-152 | **OCR.** A page with no text layer (ING-115) is rendered and read by the OCR engine when `ocr` is `auto` or `force` and the extra is installed. OCR lines become blocks with `source_kind = ocr`, `ocr_confidence`, line boxes as regions, and chunk placements carry `native.ocr = true` and `native.ocr_confidence` (the mean over the chunk). Lines below `ingest.ocr.min_confidence` (0.5 `[CAL]`) are kept and flagged `native.flags = ["low_ocr_confidence"]`. |
| ING-153 | Without the OCR extra, a PDF with no text layer yields no extracted text and no chunks. It is recorded as a version with an empty text and `parse_status = no_text`, the run report names it and says the OCR extra would read it (DAT-122), and it appears in `stale_processing` once the extra is installed. Image files are skipped (`needs_ocr_extra`). |
| ING-154 | A formula block keeps its LaTeX in `text`, is never split inside, and has `kind = formula`. Without a formula-providing parser the formula is whatever text the base parser read. |

## 10. Metadata

### 10.1 Date candidates

Every date found is stored (DAT-090); spec 08 chooses. Confidence is set by the extractor on a 0 to 1 scale, all values `[CAL]`. Spec 08 treats at least 0.7 as usable for recency.

| Kind | Where found | Confidence |
|---|---|---|
| `frontmatter` | Markdown front matter `date`, `created`, `updated`, `modified` | 0.95 |
| `header_date` | Email `Date` header | 0.95 |
| `embedded_created`, `embedded_modified` | PDF Info and XMP; Office core properties; EPUB `dc:date`; HTML `<meta>` (`article:published_time`, `date`) and JSON-LD `datePublished`, `dateModified`; notebook metadata | 0.8 |
| `body_mention` | `dateparser` over the first `ingest.dates.body_scan_chars` (20,000 `[CAL]`) characters: labeled ("last updated", "effective", "revised", "as of", "date", "version ... dated") 0.7; bare date in the first 2,000 characters 0.4; other 0.2; ambiguous day-month order minus 0.2 | 0.2 to 0.7 |
| `git_first`, `git_last` | The one `git log` pass (ING-085); clean tracked file 0.7; `git_last` of a `vcs_dirty` file 0.3; `git_first` when history was cut at the commit limit 0.3 | 0.3 to 0.7 |
| `http_last_modified` | Response header; 0.6, or 0.3 if within 60 s of the fetch time | 0.3 to 0.6 |
| `fs_mtime`, `fs_birth` | `stat`; birth time through `st_birthtime` where the platform has it | 0.4, 0.3 |

| ID | Requirement |
|---|---|
| ING-160 | Each candidate stores `kind`, `value`, `precision`, `found_in`, `raw_text`, offsets (body mentions), `confidence` and `extractor` with its version (spec 01, section 3). At most `ingest.dates.body_max_candidates` (10 `[CAL]`) body mentions are kept per version, highest confidence first. |
| ING-161 | A date earlier than 1980 or later than one day after ingestion, and known default values (1970-01-01, 1601-01-01, 1980-01-01), are stored with confidence 0.1. |
| ING-162 | Date-only values carry no time zone. Date-times are stored in UTC. |
| ING-163 | Re-extraction under a new parser version adds candidates and never edits old ones (DAT-092). |

### 10.2 Title, author, language

| ID | Requirement |
|---|---|
| ING-170 | Title is the first usable of: PDF Info title, Office core title, front-matter `title`, HTML `<title>` or `og:title`, email Subject, the first level-1 heading, the first non-empty line of up to 120 characters, the file name without extension. A value that looks like a file name or a tool string (for example "Microsoft Word - ...") is not usable. |
| ING-171 | Author is the first of: Info author, core creator, front-matter `author`, email From. It is null when none exists. |
| ING-172 | Language is detected with `py3langid` (BSD-3) on the first 5,000 characters of extracted prose and stored as an ISO 639-1 code when the normalized probability is at least 0.5 `[CAL]` and the text has at least 200 characters; otherwise null. Source code and structured data have null language; a code file's programming language is in `native.language`. The code is passed to the sentence splitter. `ingest.language.detect` switches it off. |

### 10.3 Authority, scope, tags

| ID | Requirement |
|---|---|
| ING-180 | The metadata step calls spec 08's authority-rule evaluator (CFL-111) with the source address, relative path, file type and document metadata (front matter, Office and PDF properties), and stores the class on the source (DAT 2.1). A reclassification pass is spec 08's (CFL-113); it needs no re-parse. |
| ING-181 | **Scope hints** (MST-202) are stored on the source version as a map from key to value and origin. Keys are `conflicts.scope_keys` plus user labels. Sources, strongest first: (1) document metadata: front-matter or document-property keys named in `ingest.scope.metadata_keys` or equal to a scope key (origin `metadata`); (2) path rules, `ingest.scope.path_rules`, each a glob or regular expression over the relative path with a key and a value that may use captures, for example `docs/v(?P<version>[0-9.]+)/` giving `version` (origin `path`); (3) the exact git tag at `HEAD` as `version` when `ingest.scope.use_git_tag` is true (origin `vcs`); (4) `ingest.scope.defaults`, facts true of the whole corpus (origin `corpus`). A higher source wins per key. |
| ING-182 | Scope hint extraction is a pure function of its inputs (CFL-019) and makes no model call. |
| ING-183 | **Tags** come from the `ingest` call's `tags`, the root's `tags`, `ingest.tags.path_rules` (glob to tags), and front-matter `tags` or `keywords`. Tags are lowercased, trimmed, at most 64 characters and at most 50 per source. Manual tags (call and root) persist across versions; rule and metadata tags are recomputed for each version. |
| ING-184 | Author and the full document-property map are stored with the version as `doc_metadata` (see Open points). |

## 11. Chunking

Evidence: recall is flat across sizes while precision rises as chunks shrink; overlap rarely helps; semantic chunking is not worth its cost; structure-aware chunking is competitive (research 04, section 4.1). Defaults follow that report.

| Setting | Default | Source |
|---|---|---|
| Target size `ingest.chunk.target_tokens` | 350 tokens | `[LIT]` research 04, section 4.1 (300 to 400) |
| Hard maximum `ingest.chunk.max_tokens` | 512 tokens | `[CAL]` |
| Minimum `ingest.chunk.min_tokens` | 60 tokens | `[CAL]` |
| Overlap `ingest.chunk.overlap_tokens` | 0 | `[LIT]` research 04, section 4.1 |
| Overlap ceiling | 10 % of target | `[LIT]` research 04, section 4.1 |

Algorithm (input: the ordered, masked blocks of one version).

1. **Count.** Token counts use the pinned tokenizer's `tokenizers` file (shipped with the model, so nothing is downloaded). Without it, characters divided by 4 are used and the chunker version records `chars4`.
2. **Sections.** Group blocks into sections: a heading block starts a section that ends at the next heading of equal or higher level. Section 0 holds blocks before the first heading.
3. **Units.** Within a section, form units: each `table` block is a table unit, each `code` block a code unit, each `figure` block with caption a figure unit, each `formula` block an indivisible unit; remaining blocks are text atoms (a paragraph, or a whole list when it fits the target, otherwise one list item).
4. **Heading line.** A section's heading block joins the first text atom of the section. If the section's first unit is a table, code, figure or formula, or the section has no text, the heading becomes its own chunk (block type `heading`).
5. **Pack text.** Walk the text atoms in order. Add an atom to the open chunk while the total stays at or below the target; otherwise close the chunk and open a new one. A chunk never spans two sections and never contains a special unit. Packing restarts at each section boundary.
6. **Oversize atoms.** An atom above the hard maximum is split, in this order of preference: sentence boundaries (built-in rule-based splitter with an abbreviation list; `pysbd` when the extra is installed; CJK terminators `。！？` for CJK text), then whitespace, then characters. Pieces are packed to the target. With `overlap_tokens` above 0, whole sentences up to that many tokens are repeated at the start of the next piece, inside oversize splits only.
7. **Small tails.** A final chunk below the minimum merges backward into the previous chunk of the same section if the result stays at or below the hard maximum.
8. **Special units.** Tables become row-group chunks (ING-142) and a summary (ING-144); code units follow section 12; figure and formula units become one chunk each when at or below the hard maximum, otherwise split by step 6.
9. **Whole units.** A table, code or figure unit that fits the hard maximum is one chunk, even above the target.
10. **Emit.** For each chunk set `text` as the exact extracted-text span from the first block's start to the last block's end (so `text` equals `extracted_text[char_start:char_end]`, DAT-010), `heading_path`, `block_type`, the placement fields (offsets, lines, pages, regions, `table_id`, `figure_id`, `cell_range`, `symbol_path`, byte range, `native`), `occurrence` (the count of earlier chunks in the source with the same text and heading path) and `index_header` (ING-142, ING-241). Link chunks: `prev` and `next` in document order; `parent_chunk_id` is the first chunk of the chunk's innermost section (null on that chunk), and for a row-group chunk the table's first row-group chunk.
11. **Identity.** Compute `chunk_id` (master section 5). Chunks whose id already exists keep their row and receive a new placement (MST-062).

| ID | Requirement |
|---|---|
| ING-200 | Chunking follows the 11 steps above and is deterministic: the same blocks and settings give the same chunks (ING-105). |
| ING-201 | Chunk boundaries depend only on the content of a section, not on its position in the document. Editing one section changes the identifiers of chunks in that section only. |
| ING-202 | No chunk exceeds `ingest.chunk.max_tokens` as counted by the pinned tokenizer, except a table, code or figure unit that cannot be split (a single formula or token run), which is flagged `native.flags = ["oversize"]`. |
| ING-203 | The heading path is not part of `text`. It is delivered as the chunk's `heading_path`; spec 04 prepends it to index text (MST-064). A heading line inside a section's first chunk stays in `text` (step 4). |
| ING-204 | Chunk size is measured on `text` only, so the heading path and index header are extra tokens in the embedded text. The chunker does not subtract them. |
| ING-205 | Sentence splitting runs only inside step 6. It is never used to cut chunks that fit. |
| ING-206 | Chunks are produced for every tier, including T0, since chunks are the one universe (MST-011). |
| ING-207 | **Chunker version.** `chunker_name` is `structure`; `chunker_version` is `<major>.<minor>+<8 hex>` where the hex is a hash of the effective chunk settings (target, maximum, minimum, overlap, tokenizer id, splitter, code settings). Any change to the algorithm in this section raises the major or minor number. The version is part of `chunk_id`. |
| ING-208 | A changed chunker version marks the corpus's chunks stale (MST-121); nothing is re-chunked until the user runs a sync with `reprocess`, which follows ING-045. Re-chunking applies spec 01 section 9 with the version as both old and new: chunks with unchanged ids keep their rows, vectors and artifacts; lost chunks are removed from indexes and their dependents staled. |

## 12. Code chunking (D-006)

Syntax-aware chunking of source files by syntax tree, with file and line attribution. No symbol table, no call graph, no import graph; identifiers are ordinary text.

**Bundled grammars** (about 15, individual MIT wheels, offline): Python, JavaScript, TypeScript, TSX, Java, C, C++, C#, Go, Rust, Ruby, PHP, Bash, SQL, Kotlin. The all-in-one grammar pack (`tree-sitter-language-pack`) is only the `[codepack]` extra because it downloads grammars at first use, which fails offline and surprises users (research 04, section 4.4, risk 6).

Algorithm per code file.

1. Parse the bytes with the grammar for the file's language. If error nodes cover more than `ingest.code.max_error_fraction` (0.3 `[CAL]`) of the bytes, or no grammar exists, use the fallback (ING-243).
2. Take the root's children as units in order. Comments and decorators directly above a definition are part of it. Imports and top-level statements before the first definition form a **prelude** unit.
3. A definition (function, method, class, interface, struct, impl, module-level statement group) whose token count is at most the hard maximum is one chunk.
4. A larger definition is split: recurse into its children (methods of a class; statements of a function body). A class whose methods are each small becomes one chunk per method or merged groups; its header (signature through the opening of the body) is not part of the chunks' `text` but is carried as context (ING-241).
5. Merge small consecutive sibling units while the merged total stays at or below the target. Never merge across a definition that is larger than the target.
6. A single statement above the hard maximum is split at line boundaries, then by step 6 of section 11.
7. Record per chunk `symbol_path` (for example `Class.method`), line range, byte range, language.

| ID | Requirement |
|---|---|
| ING-240 | A function or class that fits the hard maximum is never split. Two unrelated definitions are merged into one chunk only when both are small (steps 3 and 5). |
| ING-241 | **Signature as context.** When a definition is split, every piece but the first gets an index header holding the enclosing signature or signatures and the symbol path. The header is index text only and is never quoted (MST-064). |
| ING-242 | Each code chunk records: file path (the source's canonical path), repository-relative path (from the origin record, when in a work tree), line range, byte range, `symbol_path`, language (`native.language`) and, for git files, the commit (origin record). Line and byte ranges satisfy DAT-010 and DAT-103. |
| ING-243 | **Fallback** for unsupported languages, parse failures and files in the error case: the text is packed at blank-line boundaries into chunks at the target size using section 11 steps 5 to 7. Chunks have `symbol_path` null. |
| ING-244 | The chunk `heading_path` of a code chunk is empty. Its retrieval context is the index header: relative path, symbol path and enclosing signature. |
| ING-245 | Generated and minified files are skipped when a single line exceeds 10,000 characters `[CAL]`, reason `generated`. |
| ING-246 | The code chunker never downloads a grammar. A missing grammar uses the fallback and adds a `notices` entry naming the language and the extra. |

## 13. Hand-off to indexing

| ID | Requirement |
|---|---|
| ING-250 | In the step 8 transaction ingestion calls spec 04's `index_chunks(corpus, added_chunk_ids, removed_chunk_ids)`, which writes the keyword rows for the corpus's enabled switches (`index.lexical`). A document is keyword-searchable when its transaction commits. |
| ING-251 | After commit ingestion enqueues jobs, never running them inline: `embed` for chunks with no vector (cost class `free`, or `cpu-heavy` when the estimate exceeds 5 minutes `[CAL]`, MST section 6.3); `figure_describe` (ING-133); and, only when the corpus's switches are `eager`, the higher-tier jobs spec 04 names, subject to consent. Lazy switches enqueue nothing. |
| ING-252 | The hand-off record per chunk is `chunk_id`, `index_header` (table header or code signature, null otherwise), and `reuse_hint` (the `chunk_id` of the same text in a moved source, ING-040). The hand-off also lists new `table_summary` and `figure_description` artifacts to index. Spec 04 builds index text from heading path, `index_header`, any context prefix and `text`. |
| ING-253 | Coverage is reported to `corpus_info` and `status` as chunks with and without vectors, so a half-embedded corpus is visible (D-022). |
| ING-254 | Chunks that existed in the previous version keep their vectors and derived artifacts (DAT-162). Only new chunk ids are queued. |

## 14. Updates and deletions

| ID | Requirement |
|---|---|
| ING-270 | A `changed` file creates a new source version, runs steps 2 to 9, and in the commit transaction: writes chunks (existing ids get only a new placement), makes the new version `current` and the old `superseded`, removes chunks absent from every searchable version from all indexes, runs spec 01 change propagation (section 9), writes the ledger event and raises the index epoch (MST-123). |
| ING-271 | If steps 2 to 7 fail for a changed file, the old version stays `current`, the failure goes to the dead-letter list, and verification reports the live file as `stale` (DAT section 11). |
| ING-272 | A `removed` file sets the version and source `removed`, removes its chunks from the indexes that no other searchable version needs, and propagates (DAT-081). The stored original is not deleted until the version expires (DAT-077); `originals_purge` (spec 13) frees space sooner. |
| ING-273 | When `history_searchable` is true for the corpus, a superseded version's chunks stay in the indexes and the version stays `searchable` (DAT-074). Ingestion sets nothing else. |
| ING-274 | At the end of each run the record step evaluates expiry (DAT-076) for every source the run touched, and for every source once per day `[CAL]`. |
| ING-275 | An unchanged file produces no ledger event, no new version and no new chunk ids (DAT-257). |

## 15. Job behaviour and the run report

| ID | Requirement |
|---|---|
| ING-290 | `ingest` and `sync` return a job ID at once (MST-035). Their cost class is `free`, or `cpu-heavy` when the estimate exceeds 5 minutes `[CAL]`, in which case the result states the estimate and the caller may start the job `deferred` (state `paused`) or cancel it. |
| ING-291 | The unit of work and checkpoint is one document (MST-092). Killing the job loses at most the documents in progress. The worker lease rules of MST-032 apply. |
| ING-292 | A document that fails is retried up to `ingest.retries` (2 `[CAL]`) times for transient causes (file locked, I/O error, fetch error) and not at all for deterministic ones (parse failure, unsupported content). It then enters the dead-letter list with document address, step, error code, message, attempts and time. The run continues with the next document (MST-042). |
| ING-293 | A failed document never changes its source's current version (ING-271) and never leaves partial chunks (ING-003). |
| ING-294 | The **run report** (MST-093) holds: counts per class and per skip reason; per step counts, bytes and timings; documents parsed per parser and version; tables, figures, OCR pages and formulas handled; secrets found per rule; chunks created, reused and removed; chunks queued for embedding; origin lookups that failed; PDFs with no text layer; dead-letter list; effective toggles; tokens and cost (zero for the base pipeline). |
| ING-295 | Every step emits one telemetry event per document batch (MST-110) with stage names `discover`, `acquire`, `scan`, `parse`, `special`, `metadata`, `chunk`, `index`, `record`. |
| ING-296 | Logging: skips and dead-letters log at warning with path and reason; each run logs at info its counts and duration; origin lookup failures log at debug (DAT-280). A log line never contains a secret value or document text. |
| ING-297 | Each committed document raises the index epoch (MST-123) in its own transaction, so a query during a long run sees a consistent corpus that grows document by document. |

## 16. Keeping a corpus current

| ID | Requirement |
|---|---|
| ING-310 | Sync is on demand: the `sync` tool and the CLI. No background process syncs a corpus unless the user enabled watching or scheduled refresh. |
| ING-311 | **Session-start staleness check.** `staleness_check(corpus)` compares size and `mtime_ns` of every active file source with the ledger and walks each folder root for files it does not know, with a time budget `ingest.refresh.startup_check_budget_ms` (1,500 `[CAL]`). It returns counts: `changed_probably`, `missing`, `new`, `unchecked` (budget reached, partial), `unavailable_roots`; and for git roots whether `HEAD` moved. It hashes nothing, parses nothing, fetches nothing, writes nothing and never starts a sync. Spec 11's hook and spec 13's `status` call it and show the counts. |
| ING-312 | **Folder watching** (`ingest.watch.enabled`, default false per corpus) uses `watchfiles` (MIT). It runs only in the process that holds the corpus's worker lease. Events are debounced (`ingest.watch.debounce_ms`, 2000 `[CAL]`) and trigger a sync limited to the touched paths. Watching is a hint; the reconcile scan is truth (research 04, section 9.5): a full sync of the roots runs at lease start and every `ingest.watch.reconcile_minutes` (60 `[CAL]`). |
| ING-313 | When the watch limit is hit (the Linux inotify default is about 8,192 watches `[LIT]` research 04, section 9.5) or the OS reports unreliable events, watching falls back to polling every `ingest.watch.poll_seconds` (30 `[CAL]`) and says so in `status`. |
| ING-314 | **Scheduled refresh** (`ingest.schedule.interval_minutes`, 0 = off) enqueues a sync job when the interval has passed, evaluated by the process that holds the lease at start and once a minute. Because there is no daemon (MST-020), changes made while no process runs are found by the session-start check or the next sync, not at the scheduled time. `retrellys worker` keeps scheduling running without an agent. |
| ING-315 | Watching and scheduled refresh are delivered in milestone M7. Both use the same sync algorithm and write the same run reports as a manual sync. |

## 17. Known limits

| ID | Requirement |
|---|---|
| ING-330 | Word files have no page numbers (DAT-120). PowerPoint, Excel, EPUB and HTML have no pages either (DAT-121). PDF multi-column pages in the base parser may read across columns. |
| ING-331 | A PDF with no outline gets its heading path from font-size heuristics unless the layout extra is enabled (DAT-123). |
| ING-332 | The base install cannot read scanned pages or image files (DAT-122, ING-153). |
| ING-333 | Legacy `.doc`, `.xls` and `.ppt`, password-protected files and archives are skipped. Footnotes, text boxes and comments in Office files are read only if the base parser exposes them (see Open points). |
| ING-334 | Table detection in PDF needs the layout extra (ING-146). Charts are not interpreted. |
| ING-335 | URL sources need no login; one URL is one document; no crawling (ING-075). |
| ING-336 | Notebook outputs, images in documents, audio and video are not ingested in the base install. |
| ING-337 | Each limit that applies to a document is reported to the user in the run report and `document_list` (`warnings`), not hidden. |

## 18. Tools

Spec 10 turns these into exact schemas. All four are in the `admin` toolset (MST-130) and return job IDs where work can exceed a few seconds.

**`ingest`** declares source roots and syncs them. Inputs: `corpus`; `sources` (list of roots as in section 3.1: `kind`, path or URL, `name` for git, `include`, `exclude`, `recursive`, `tags`); `remember` (default true: store the roots in `ingest.sources`; false ingests once without keeping the roots, so later syncs do not see them); `dry_run`; `defer`. Output: `job_id`, or for a dry run the report of ING-032. Errors: `ING_SOURCE_NOT_FOUND` (path absent), `ING_SOURCE_INVALID` (bad pattern, URL scheme, git name), `ING_UNSUPPORTED_FORMAT`, `ING_FILE_TOO_LARGE`, `ING_NETWORK_DENIED`, `ING_GIT_UNAVAILABLE`, and spec 07's access errors for a read-only corpus.

**`sync`** compares the declared roots with the ledger and processes the difference. Inputs: `corpus`; `roots` (subset by name or path; default all); `dry_run`; `reprocess`; `retry_failed`; `allow_mass_removal`; `force_refetch` (URLs); `defer`. Output: `job_id` or the dry-run report. Errors: `ING_NO_SOURCES` (nothing declared), `ING_MASS_REMOVAL_BLOCKED` (reported per root, not fatal).

**`document_list`** returns the manifest of a corpus. It is read-only, reads no document text, and is stable under change between pages.

| Input | Meaning |
|---|---|
| `corpus` | Required. |
| `status` | `active` (default), `removed`, `failed` (current dead-letter entries), or `all`. |
| `path_glob`, `uri_prefix`, `title_contains` | Filters on the canonical URI and title. |
| `format`, `mimetype`, `language`, `tag`, `authority_class` | Filters. |
| `size_min`, `size_max`, `ingested_after`, `ingested_before`, `modified_after`, `modified_before` | Range filters. |
| `has_secret`, `original_state`, `parse_status` (`ok`, `no_text`, `partial`, `failed`), `has_warnings` | Problem filters. |
| `sort` | `uri` (default), `ingested_at`, `size`, `title`, `modified_at`; ascending or descending. |
| `limit`, `cursor` | Page size (default 100, at most 1,000 `[CAL]`) and an opaque cursor. |

Each row holds: `source_id`, `address` (with version pin), `uri`, `uri_kind`, `title`, `mimetype`, `size_bytes`, content hash (first 16 hex), `status`, version count, `ingested_at`, `source_modified_at`, `page_count`, chunk count, `tags`, `authority_class`, `language`, `original_state`, `original_has_secret`, `parse_status`, `warnings`, `scope_hints`. A `failed` row has the dead-letter fields instead. The result also carries `total_matching`, counts by status and `next_cursor`. Errors: `ING_FILTER_INVALID`.

**`document_remove`** removes sources from search. Needs approval each call (MST-131). Inputs: `corpus`; a selector: `source_ids`, or `uri_prefix`, `path_glob` or `tag` (exactly one form); `dry_run`; `purge_original` is not offered (use `originals_purge`). Output: count and list of affected sources (paged) and, when not a dry run, a `job_id` for propagation. Behavior: DAT-081; sources are marked removed by the user (ING-044). Errors: `ING_NO_MATCH`, `ING_SELECTOR_INVALID`.

| ID | Requirement |
|---|---|
| ING-350 | `document_list` pages with a keyset cursor over (sort key, `source_id`), so adding or removing documents between calls neither repeats nor skips a row that exists throughout. |
| ING-351 | `document_list` with no filters on a corpus of 100,000 documents returns its first page in under 1 s `[CAL]`. |
| ING-352 | Error codes: `ING_SOURCE_NOT_FOUND` (not retryable), `ING_SOURCE_INVALID`, `ING_NO_SOURCES`, `ING_UNSUPPORTED_FORMAT`, `ING_FILE_TOO_LARGE`, `ING_FILE_UNSTABLE` (retryable), `ING_PARSE_FAILED`, `ING_PARSE_TIMEOUT`, `ING_URL_CONTENT_TYPE`, `ING_URL_FETCH_FAILED` (retryable), `ING_NETWORK_DENIED`, `ING_GIT_UNAVAILABLE`, `ING_MASS_REMOVAL_BLOCKED`, `ING_NO_MATCH`, `ING_SELECTOR_INVALID`, `ING_FILTER_INVALID`. Each carries `message`, `retryable` and `hint` (MST-100). |
| ING-353 | `document_remove` run twice with the same selector removes nothing the second time and reports `ING_NO_MATCH`. |

## 19. Performance expectations

All `[LIT]` from research 04 unless stated. Machine: i7-1065G7, 4 cores, shared during measurement, so figures are conservative.

| Operation | Figure | Source |
|---|---|---|
| SHA-256 of a file | 490 MB/s | `[LIT]` research 04, section 9.3 |
| PDF text, `pypdfium2` | 20 pages/s (21 with boxes), 9-page paper | `[LIT]` research 04, section 2.1 |
| PDF text, `pypdf` | 4.8 pages/s | `[LIT]` research 04, section 2.1 |
| PDF layout, Docling, OCR off, 4 threads | 0.26 pages/s; 1.14 GB resident | `[LIT]` research 04, section 2.3 |
| Implication | 100,000 PDF pages: about 83 minutes on the base path, days with layout analysis | `[LIT]` derived from the two rows above |
| First layout conversion | 286 s including model download | `[LIT]` research 04, section 2.3 |
| Embedding after ingestion | static about 1,000 chunks/s; small transformer 8 to 18 chunks/s | `[LIT]` D-033, research 03 |

Keyword search is available when a document's transaction commits (ING-250); embedding speed sets when vectors catch up (ING-253). Targets `[CAL]`: unchanged-corpus classification (ING-035), first `document_list` page (ING-351).

## 20. Configuration keys

Roots follow master section 10 (`ingest`). Keys already defined in spec 01 (`ingest.originals.*`, `ingest.origin.*`, `ingest.history.*`, `ingest.locator.*`) are not repeated. Spec 12 compiles this table.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `ingest.sources` | list of tables | empty | Source roots (section 3.1). |
| `ingest.ignore.default_excludes` | list | see ING-017 | Patterns excluded in every root. |
| `ingest.unknown_text_as_plaintext` | bool | true | Ingest unknown-extension text files. |
| `ingest.limits.max_file_bytes` | int | 100 MiB `[CAL]` | Larger files are skipped. |
| `ingest.limits.parse_timeout_s` | int | 300 `[CAL]` | Per-file parser limit. |
| `ingest.parse_workers` | int | 0 (auto) | Parser child processes. |
| `ingest.retries` | int | 2 `[CAL]` | Retries for transient failures. |
| `ingest.sync.on_removed` | `remove`, `report` | `remove` | Action for removed files. |
| `ingest.sync.max_removed_fraction` | float | 0.5 `[CAL]` | Mass-removal guard. |
| `ingest.url.max_bytes` | int | 50 MiB `[CAL]` | Largest fetched body. |
| `ingest.url.max_redirects` | int | 5 `[CAL]` | Redirect limit. |
| `ingest.url.allow_private` | bool | false | Allow private and loopback hosts. |
| `ingest.url.min_refetch_minutes` | int | 60 `[CAL]` | Minimum gap between fetches of one URL. |
| `ingest.url.user_agent` | text | `RetrellysRAG/<version>` | Fetch user agent. |
| `ingest.git.max_history_commits` | int | 20000 `[CAL]` | Commits read for file dates. |
| `ingest.secrets.mode` | `off`, `report`, `mask`, `skip` | `mask` | Secret scan mode. |
| `ingest.special.tables` | `auto`, `on`, `off` | `auto` | Table handling. |
| `ingest.special.figures_extract` | bool | false | Store figure crops. |
| `ingest.special.figures_describe` | bool | false | Describe figures with the `vision` role. |
| `ingest.special.ocr` | `auto`, `off`, `force` | `auto` | OCR policy. |
| `ingest.special.formulas` | `auto`, `on`, `off` | `auto` | Formula handling. |
| `ingest.layout.enabled` | bool | false | Use the layout parser for this corpus. |
| `ingest.layout.formats` | list | `["pdf"]` | Formats routed to it. |
| `ingest.layout.max_pages_per_file` | int | 300 `[CAL]` | Longer PDFs use the base parser. |
| `ingest.ocr.engine` | `rapidocr`, `tesseract` | `rapidocr` | OCR engine. |
| `ingest.ocr.min_chars_per_page` | int | 20 `[CAL]` | Below this, a page has no text layer. |
| `ingest.ocr.min_confidence` | float | 0.5 `[CAL]` | Below this, OCR lines are flagged. |
| `ingest.tables.wide_columns` | int | 12 `[CAL]` | Columns above which rows use `name: value`. |
| `ingest.tables.summary_rows` | int | 3 `[CAL]` | Body rows in a table summary. |
| `ingest.pdf.strip_running_headers` | bool | true | Drop repeated headers and footers. |
| `ingest.pdf.heading_size_ratio` | float | 1.15 `[CAL]` | Heading font-size ratio. |
| `ingest.notebook.include_outputs` | bool | false | Index notebook outputs. |
| `ingest.dates.body_scan_chars` | int | 20000 `[CAL]` | Characters scanned for body dates. |
| `ingest.dates.body_max_candidates` | int | 10 `[CAL]` | Body mentions kept. |
| `ingest.language.detect` | bool | true | Detect the language. |
| `ingest.scope.defaults` | table | empty | Corpus-wide scope hints. |
| `ingest.scope.path_rules` | list | empty | Path to scope hint rules. |
| `ingest.scope.metadata_keys` | list | empty | Extra metadata keys read as hints. |
| `ingest.scope.use_git_tag` | bool | true | Exact tag at `HEAD` gives `version`. |
| `ingest.tags.path_rules` | list | empty | Glob to tags rules. |
| `ingest.chunk.tokenizer` | text | embedder's tokenizer at creation | Tokenizer that counts chunk size. |
| `ingest.chunk.target_tokens` | int | 350 `[LIT]` | Target chunk size. |
| `ingest.chunk.max_tokens` | int | 512 `[CAL]` | Hard maximum. |
| `ingest.chunk.min_tokens` | int | 60 `[CAL]` | Minimum before a tail merges. |
| `ingest.chunk.overlap_tokens` | int | 0 `[LIT]` | Overlap inside oversize splits. |
| `ingest.chunk.sentence_splitter` | `builtin`, `pysbd` | `builtin` | Sentence splitter. |
| `ingest.code.max_error_fraction` | float | 0.3 `[CAL]` | Syntax-error share that triggers the fallback. |
| `ingest.refresh.startup_check_budget_ms` | int | 1500 `[CAL]` | Time limit of the session-start check. |
| `ingest.watch.enabled` | bool | false | Folder watching (M7). |
| `ingest.watch.debounce_ms` | int | 2000 `[CAL]` | Event debounce. |
| `ingest.watch.reconcile_minutes` | int | 60 `[CAL]` | Full reconcile interval. |
| `ingest.watch.poll_seconds` | int | 30 `[CAL]` | Polling fallback interval. |
| `ingest.schedule.interval_minutes` | int | 0 (off) | Scheduled refresh (M7). |

## 21. Milestones

| Milestone (D-041) | Delivers |
|---|---|
| M1 | The pipeline; sync and dry run; `ingest`, `sync`, `document_list`, `document_remove`; folder and file sources with ignore rules; all base formats (section 8.3) including tables in native-structure formats; bundled code grammars; secret scan; date, title, language, authority, scope hint and tag extraction; chunking; hand-off; session-start check; run reports. |
| M7 | Layout analysis, OCR, figure extraction and description, formulas; `[codepack]` and `[sentences]` extras; URL and git connectors (and the version-control origin fields and git date candidates they need); folder watching; scheduled refresh. |

## Open points

1. **Scan step order.** D-037 lists scan before parse. Scan needs text, so ING-001 runs parse then scan as one unit. Confirm this reading.
2. **`tables` default.** D-037 says tables are "on when a layout parser is installed". ING-131 applies that to PDF and treats formats with native table structure as on, and `ingest.layout.enabled` defaults to false per corpus (D-030 says "switched on per corpus"). Confirm both readings.
3. **Spec 01 changes needed.** (a) A `figure_description` artifact kind (DAT-091). (b) A place for author and document properties (`doc_metadata`; ING-184). (c) DAT-071 and the ledger event kinds must allow reprocessing the same bytes under a new parser (a `reprocessed` event and mutable `parser_name`, `parser_version`, `extracted_text_sha256`, `page_count`, `language`, plus `parse_status`). (d) Re-chunking one version (ING-208) needs spec 01 section 9 to allow old and new to be the same version.
4. **Spec 04 needs.** `index_chunks` as in ING-250; an `index_header` slot in index text (generalizing the repeated table header of MST-064); indexing of `table_summary` and `figure_description` artifacts; vector reuse from `reuse_hint`; building section spans from `parent_chunk_id`.
5. **Spec 02 needs.** Storage of the cell grid, figure crops, the dead-letter list across runs, processing fingerprints, and `parse_status` per version.
6. **Embedding switch and chunking.** ING-006 pins the chunking tokenizer so an embedding switch (D-028, D-033) does not re-chunk. This is my reading of "counted with the embedding model's tokenizer"; the alternative re-chunks on every embedder change.
7. **Network policy.** D-038 limits network use to configured providers and approved downloads; URL sources (D-037) fetch pages. ING-070 and ING-078 limit fetches to declared URL sources during ingestion; spec 15 must list this use.
8. **Not verified in research.** `httpx` (BSD-3) as the fetch client is not in the research; wheel availability of the Ruby, PHP and Kotlin grammars (research verified Python, TypeScript, Rust, Go, Java, C++, C#, SQL, Bash only); Office footnote, text-box and comment coverage of the base parsers; trafilatura boilerplate removal is left out of the base HTML path. These need a check before M1.
9. **Hash algorithm.** Research 04, section 9.3 recommends BLAKE3 for speed; master spec MST-060 requires SHA-256, which this spec follows. At 490 MB/s the cost is acceptable on the reference laptop.
10. **Uncaptioned figures.** ING-151 grounds a description of an uncaptioned figure in the nearest preceding chunk, since DAT-252 needs a source-text grounding. Whether that is acceptable grounding is for spec 01's owner.
11. **LLM-written table summaries.** Only the algorithmic summary is specified (ING-144).
12. **Mask character.** ING-091 uses `*`; spec 15 may define another and the spec follows it.
