# 03 - Ingestion

| | |
|---|---|
| Status | approved |
| Last changed | 2026-12-18 (CH-129) |
| Implements decisions | D-006, D-010, D-030, D-037, D-038, D-041, D-045; ingestion parts of D-016, D-017, D-020, D-022, D-032, D-033; D-075 to D-077; D-092 for the end-of-run `embed` job and the consent of a `cpu-heavy` run (ING-290); D-101 and D-103 for the processing fingerprint's bytes; D-108; D-114 |
| Requirement prefix | `ING` |
| Depends on | `00-master-spec.md`, `01-data-model-and-provenance.md`; interfaces to 02, 04, 07, 08, 09, 13, 15 (section 22) |

## 1. Purpose

Ingestion turns files into searchable, attributed chunks and keeps a corpus current. It finds what a corpus contains (source roots), decides by content hash what needs work (sync), copies the original and records its origin, parses every format into one neutral block model, masks secrets, handles tables, figures, scanned pages and formulas as per-corpus toggles, extracts metadata and every date candidate, cuts the text into chunks, and hands them to indexing. It produces the entities of spec 01 and never builds an index itself (spec 04). Research basis: research 04, sections 2 to 5, 9.3 to 9.5, 12.2, 12.3, 12.5.

## 2. Pipeline

Nine steps (D-037) run per document as background jobs (MST-035): 1 discover (section 4), 2 acquire (5), 3 scan (7), 4 parse (8), 5 special objects (9), 6 metadata (10), 7 chunk (11, 12), 8 index (13: keyword rows in the same transaction, embeddings and higher tiers queued), 9 record (ledger event, run report, dead-letter entries).

| ID | Requirement |
|---|---|
| ING-001 | The scan needs text, so it runs after parsing: in every document's telemetry events `parse` ends before `scan` starts, and nothing is stored or indexed before `scan` ends. The step numbers keep D-037's order (D-076). The two steps keep separate timings and events. |
| ING-002 | Each document has a recorded state: `discovered`, `acquired` (step 2 done), `indexed` (steps 3 to 7 and the keyword rows of step 8 committed in the one transaction of ING-003), `recorded` (step 9 done) or `failed`. After a crash the job resumes each document at the first state it has not reached (MST-092). |
| ING-003 | Steps 3 to 7 commit in one transaction per document together with the keyword rows of step 8 (DAT-160). A reader never sees chunks without keyword rows, or a `current` version without chunks. |
| ING-004 | Outputs that cost model calls (figure descriptions, OCR text) are cached keyed by input hash and processing fingerprint, so a resumed or repeated document does not pay twice. |
| ING-005 | Ingestion reads and writes only its own corpus (D-032). The same file in two corpora is ingested twice, independently, with its own `source_id` and its own originals (DAT-051). |
| ING-006 | Chunk size is counted with the corpus's fixed sizing tokenizer (MST-127, `ingest.chunk.tokenizer`), set when the corpus is created (MOD-075). The embedder is picked by spec 09's `pick_embedder` once the first ingestion has sized the corpus, after the discover step (MOD-070). A later embedding switch does not change chunk boundaries; the notice `MOD_EMBED_TRUNCATION` is raised when the share of truncated chunks passes `models.embed.truncation_warn_pct` (MOD-154). |

## 3. Sources

### 3.1 Source roots

Roots are declared in `ingest.sources` or by the `ingest` tool, which declares and then syncs.

| Kind | Declaration | Meaning |
|---|---|---|
| `folder` | `path`, `name` (slug; defaults to the default name below, with no suffix, ING-014; CH-089), `include`, `exclude`, `recursive` (true), `follow_symlinks` (false), `tags` | Every supported file under the folder that passes the filters. |
| `file` | `path`, `name` (slug; defaults to the default name below, with no suffix, ING-014; CH-089), `tags` | One file. Explicit: bypasses ignore rules, never the size limit or format check. |
| `url` | `url`, `tags` | One fetched page or file (6.1). Links are never followed. |
| `git` | `path` (working tree), `name` (slug, required), `include`, `exclude`, `include_untracked` (false), `tags` | Tracked files of a git working tree (6.2). |

**Default name.** A `folder` or `file` root declared without a `name` gets the slug of its base name. The base name is the last component of its `path` made absolute and normalized without following links, so a `path` of `.` or `..` names the folder it stands for (CH-091). The slug is computed in these steps (CH-091):

1. Normalize the base name to Unicode NFKD and drop every character that is not ASCII, so accents fall away (`Café` gives `Cafe`).
2. Lowercase it, and replace each run of characters other than `a` to `z` and `0` to `9` with one `-`.
3. Remove leading and trailing `-`, cut the result to the 48 characters of the slug form, and remove a trailing `-` again.
4. If nothing is left, the name is `root`.

The result has the slug form of master section 5 (spec 10's `Slug`, `[a-z0-9][a-z0-9-]{0,47}`). Different base names can share one slug: `My Notes` and `my-notes` both give `my-notes`, and two names written only in a script with no ASCII letters, such as `日本語` and `中文`, both give `root`. Such roots need explicit names in one corpus (ING-014; CH-091).

| ID | Requirement |
|---|---|
| ING-010 | `include` and `exclude` are gitignore-style patterns relative to the root. `include` defaults to everything; `exclude` is applied after it. Excluded directories are not descended into. |
| ING-011 | Canonical URI (spec 01): for `folder`, `folder:<name>:<posix relative path>`, with each segment of the relative path normalized to Unicode NFC and, when the root's case rule says its file system ignores case, then case-folded with Python's `str.casefold` (Unicode full case folding) and normalized to NFC again, so every segment of an identifier is NFC under either rule (ING-019, D-077; CH-089), and for `file`, `file:<name>`, so that moving the folder or file, or importing the corpus on a machine where it sits at another path, does not change identity. The live file is found by joining the root's current `path` with the relative path; the absolute path seen at ingestion is kept in the origin record (spec 01, section 4), never in the identity. For `url`, the requested URL normalized (lowercase scheme and host, default port, fragment and user-info removed, query kept) so a redirect does not change identity; for `git`, `git:<name>:<posix relative path>`, NFC-normalized and never case-folded, so moving the working tree does not change identity (D-075). A relative path that is not valid Unicode (it does not encode as UTF-8: bytes that do not decode, which Python lists as lone surrogates, or an unpaired surrogate on Windows) has no identifier; ING-013 says how discovery skips it (CH-089, CH-091). Test: under a `fold` root, a name holding each code point whose case folding decomposes (U+01F0, U+0390, U+1FB6 among them) gives an NFC identifier; a relative path holding a lone surrogate gets no identifier (CH-091). |
| ING-012 | A file reachable through two roots is one source, owned by the root declared first; tags from both roots merge. The overlap is found at discovery by file identity, as ING-017 compares paths: after resolution, two paths are one file when their device and file number (`st_dev`, `st_ino`) are equal, so one folder named with other letter case on a case-folding file system, or reached through a link, still overlaps (CH-056). Where the file system reports `st_ino` as 0 (some network and FAT volumes on Windows), the resolved absolute paths are compared instead (CH-057). A file one root reaches by two or more paths (a hard link, or a followed link inside the root) is one source, at the first of those paths in sorted order of the raw relative paths, each written in its `/`-joined form and compared as a whole string by code point (CH-093, CH-100). The other paths are not counted and give no warning. When a later sync finds another first path (a new hard link whose path sorts first, or the first path deleted), the source at the old path is `removed` and the file is `added` at the new one, which ING-040 pairs as a move (CH-100). Ownership is evaluated again at every sync: when the owning root is removed or the order of roots changes, the source under the old root is `removed` and the file is `added` under the new owner, which ING-040 pairs as a move with no parse and no model call. Test: two roots naming one folder (with explicit, distinct names, ING-014; CH-091), once with other letter case on a case-folding file system and once through a symbolic link, give one source per file, owned by the first root; with `st_ino` reported as 0 the resolved paths decide; one root reaching one file by a hard link and by a followed symbolic link gives one source, at the first path in sorted order, whatever the walk's order, with nothing counted or warned for the other path; `a-b/x` and `a/b` as two paths to one file give the source at `a-b/x` (CH-100). |
| ING-014 | **Rebasing a root.** Changing a root's `path` (the folder moved, or the corpus was imported on another machine, spec 13) keeps its `name`, so every source keeps its identifier and the next sync classifies files by hash against the same sources. A root's `name` cannot change once it has sources (`ING_ROOT_NAME_FIXED`). **Root names.** A name is unique within the corpus, across root kinds, since `sync` selects roots by name and the case-rule record of ING-019 is keyed by name (CH-091). A `folder` or `file` root declared without one gets its default name (section 3.1), with no suffix, so a root's name never depends on the other roots or their order (D-075; CH-089). An unnamed entry of `ingest.sources` takes its name from its current base name: renaming the folder or file changes the name, so its sources are removed and added again; a `name` keeps identity across a rename (CH-091). A list of roots in which two would share one name (two defaults, a default and an explicit name, or two explicit names) is refused with `ING_SOURCE_INVALID`; the error's `detail` names the refused entry and the reason, and the code's one hint (MST-101) asks for an explicit `name` where two roots would share one (CH-089, CH-091). **Names in an `ingest` call** (CH-091). The call's roots are checked against each other and against the roots in `ingest.sources`; two paths are the same when they are one file after resolution (ING-012). A call's root whose name is that of a remembered root of the same kind: (1) at the same path, declares that root again; (2) at another path, with the `name` given explicitly, is a rebase of that root: the remembered entry takes the call's `path` and every identifier is kept; (3) at another path, with the name its default, is refused with `ING_SOURCE_INVALID` asking for a `name`. A call's root with a remembered root's name and another kind is refused with `ING_SOURCE_INVALID`. With `remember` false, case (2) is refused with `ING_SOURCE_INVALID`, since the next sync of the remembered root would undo a rebase made for one run (CH-091). With `remember` true, each root's entry in `ingest.sources` holds its name, explicit or default, and in cases (1) and (2) the call's declaration replaces the remembered entry (CH-091). Test: for every subset and every order of a list of unnamed roots whose base names have distinct slugs, each root gets the same name; two unnamed roots with one base name, or with base names that share one slug (`My Notes`, `my-notes`), are refused with `ING_SOURCE_INVALID`, and so are two roots with one explicit name; an `ingest` call with an unnamed root whose default name is a remembered root's name at another path is refused with `ING_SOURCE_INVALID`, and the same call with that name given explicitly replaces the remembered entry's `path` and keeps every identifier (CH-091). |
| ING-019 | **Case rule of a root** (D-077). When a `folder` root is declared with a name that has no record, the plugin probes whether its file system ignores case. For the probe, a letter is a character whose case swap (Python's `str.swapcase`) is one other character whose own swap is the first again, so `ß` and `İ` (whose swap is two characters) and `ı`, `ſ`, `ς` and the Kelvin sign (whose swap does not swap back) are not letters; a name is swapped by swapping only its ASCII letters when it has one, and every letter otherwise (CH-091). (1) The probe takes the root's first entry whose name has a letter, in sorted order of the raw names, passing over symbolic links and Windows junctions, and looks the swapped name up in the root; the rule is `fold` when the swapped name is the same file as the entry and `exact` otherwise (CH-089). The two are compared by file identity without following a link (`lstat`: same device and inode, or file ID on Windows); where the file system reports `st_ino` as 0, the resolved absolute paths are compared instead, as ING-012 does (CH-057). If the root's listing also holds the probed entry's swapped name as a separate entry, the rule is `exact`, whatever their file identity (a hard link at the swapped name; CH-094); no other entry of the listing is checked (CH-100). A symbolic link or junction at the swapped name is never the same file as the entry, under either comparison; a swapped name that does not exist, or whose path passes through something that is not a folder, is not the same file (CH-091). (2) With no such entry, it does the same with the root directory's own name, looked up in the root's parent and compared by file identity alone: the parent's listing is not checked for the swapped name, since a folder has no second hard link on the supported file systems, so a separate entry there is never the same file (CH-100), but only when the root is on the same device as its parent (`st_dev`), since that lookup tests the parent's file system; a root at the top of another volume or of the file system, or whose parent cannot be read, skips this step (CH-089, CH-091). (3) With neither, the rule is the system's usual default (`fold` on Windows and macOS, `exact` on Linux) and is recorded as `assumed` (`probed` = 0). A root that cannot be resolved, read or listed is reported `unavailable` (ING-013) and nothing is recorded for it, so it is probed once it can be read (CH-091). Test: a root that reports a device other than its parent's, whose parent finds the root's swapped name and which holds a lettered entry whose swapped name is not found, probes `exact`; a root with no lettered entry, on a device other than its parent's, whose parent finds its swapped name, gets the default with `probed` = 0, and the same root on its parent's device probes (`probed` = 1); a link at an entry's swapped name, on a file system that keeps both names, gives `exact`, and so does a link there when `st_ino` is reported as 0; on a case-folding file system a root whose first lettered entry is `kısa` (swapped to `KıSA`) probes `fold` (CH-089, CH-091); an empty root on a device other than its parent's records `assumed`, and after a lettered file is added on a case-sensitive file system the next `sync` records `exact` with `probed` = 1 before its first source is recorded; once the root has a source, a further change is not probed, and that holds after every source is removed; a hard link at the probed entry's swapped name gives `exact` (CH-100). The rule is stored in the corpus table `root_identities` (`name`, `case_rule`, `probed`, `created_at`; spec 02), which export, snapshot and import keep, since it is part of identity and not machine-local (OPS-104 does not list it). A root reached again with a recorded name uses the record and is not probed, except that a rule recorded as `assumed` is probed again each time discovery reaches the root (a `sync` or an `ingest` call), before any source of that run is recorded, as long as no source has ever been recorded under the root. A probe that reaches step (1) or (2) replaces the record (`probed` = 1); one that reaches step (3) again, or finds the root unavailable, leaves it. Once a source has been recorded under the root the record is final, even if every source is later removed (a source in state `removed` still counts) (CH-093, CH-100). If two names under one root map to one identifier, by case folding under a `fold` root (possible after a move to a case-sensitive file system, or where full case folding joins names the file system keeps apart, such as `ß` and `ss`) or by NFC alone under either rule (a composed and a decomposed form of one name, so also under an `exact` root), the first in sorted order of the raw names keeps it and the other is skipped with warning `ING_CASE_COLLISION` in the run report. A test moves a fixture corpus with mixed-case and decomposed-accent names between a folding and an exact root and checks that no identifier changes. |
| ING-013 | A root that cannot be read (missing, unmounted, permission denied) is reported `unavailable`. Its sources are neither changed nor removed by that run. A `file` root whose file no longer exists is `unavailable` in the same way, so sync never removes its source; the run report says so, and the user removes it with `document_remove`. Symbolic links and Windows junctions are not followed unless `follow_symlinks` is true; skipped links are counted. **Names that are not valid Unicode.** An entry under a root whose name is not valid Unicode (ING-011) is skipped: a file is not ingested and a folder is not descended into, so nothing under it is discovered or counted, and the rest of the root is discovered (CH-089). Each skipped entry is counted under skip reason `undecodable_name` (ING-294) and gives one run-report warning `ING_NAME_UNDECODABLE`, which carries the root's name and the entry's path relative to the root, segments joined by `/`, with each lone surrogate written as Python's `backslashreplace` escape (`\udce9` for the undecodable byte `0xE9`) and every other character as itself, so the warning encodes as UTF-8 and tells the user which entry to rename (CH-091). A root's own `path` comes from configuration text or a tool call: a `path` that is not valid Unicode (possible from a JSON `\ud800` escape or a command-line argument holding undecodable bytes) is refused with `ING_SOURCE_INVALID`, so the absolute path of ING-061 always encodes (CH-091). Test: a file named with undecodable bytes, where the file system allows one, is skipped with the warning and counted under `undecodable_name` while its siblings get identifiers; a folder with such a name gives one warning and nothing under it is discovered; a root whose `path` holds a lone surrogate is refused with `ING_SOURCE_INVALID` (CH-091). |

### 3.2 Ignore rules, limits, binary and unsupported files

| ID | Requirement |
|---|---|
| ING-015 | A folder inside a git working tree honors `.gitignore` files, `.git/info/exclude` and the user's global excludes (`core.excludesFile`, or git's default file under `XDG_CONFIG_HOME` or `HOME` when it is unset). On macOS and Linux, with `git` on `PATH`, enumeration uses `git ls-files --cached --others --exclude-standard -z` limited to the root, which applies all three: git reads its global configuration, and SEC-093 states which environment variables it gets. A nested repository is listed by its own call. On Windows git's listing is never used, so that no file depends on git warning for a folder its permissions deny, which Windows CI could not establish (CH-109, CH-110). There, and on the other systems when git's listing is not used, the in-house matcher reads the repository (the `.gitignore` files from the work-tree top down, `.git/info/exclude`, and the global excludes file whose path `git config --get --type=path core.excludesFile` gives, or git's default file), and the files git tracks (`git ls-files --cached -z`) are added to its result through every filter but the ignore rules. On macOS and Linux git's listing is not used, with the notice `ING_GIT_FALLBACK` naming the reason (CH-103), when: git writes to its standard error while listing (it does for a folder or a rule file it cannot read); or the repository's `core.ignorecase`, read after the listing succeeds (unset is false), differs from the root's case rule, which governs (ING-018, ING-019) (CH-108). When `git` is not on `PATH`, cannot start, times out or exits non-zero (a repository git refuses for its owner exits 128), the in-house matcher reads the repository without the global excludes and without the tracked files, and `ING_GIT_FALLBACK` says so. When the tracked-files call or the excludes path cannot be read, the in-house result stands without them and the notice says so. A folder outside a work tree does not read `.gitignore`. |
| ING-016 | A `.retrellysignore` file (gitignore syntax) in a root or subfolder applies to that folder and below, in every folder and git root. |
| ING-017 | `ingest.ignore.default_excludes`: `.git/`, `node_modules/`, `.venv/`, `venv/`, `__pycache__/`, `.DS_Store`, `Thumbs.db`, `~$*`, `.env`, `.env.*`, `*.pem`, `*.key`, `*.p12`, `id_rsa*`. The last six usually hold secrets (research 05, section 5.5). An explicit `file` root overrides them. The data home and every corpus directory (spec 02) are always excluded from discovery, whatever the root and its patterns, so a root that contains them never ingests stored originals. A `file` root, or an `ingest` call, naming a path inside them is refused with `ING_SOURCE_INVALID`; inside a `folder` or `git` root they are skipped silently and not counted. Paths are compared after resolution, by file identity (ING-012). |
| ING-018 | Gitignore matching is in-house. The `pathspec` package is MPL-2.0 (research 04, section 9.5), outside the bundled set (MST-022). The matcher supports comments, blank lines, `!`, leading `/`, trailing `/`, `*`, `?`, `[...]` and `**`, and never re-includes a file whose parent directory is excluded. A pattern with an unclosed `[` matches nothing, as in git. Patterns are matched against the NFC form of the raw relative path, not the identifier of ING-019, and the pattern text and the rule file's folder are read as NFC too: under an `exact` root as written, under a `fold` root by per-character case-insensitive matching (Python's `re.IGNORECASE`, which also matches `İ` and `ı` to `i` but keeps `ß` apart from `ss`), which treats a rule file's folder and its patterns alike (CH-069, CH-076). A test suite built from the gitignore documentation's examples must pass. |
| ING-020 | A file larger than `ingest.limits.max_file_bytes` (100 MiB `[CAL]`) is skipped, reason `too_large`. |
| ING-021 | Format is chosen by extension, then confirmed by content (`puremagic`, MIT; Office and EPUB archives by member names). Content wins on disagreement. |
| ING-022 | A file with no parser is skipped, never failed. The run report lists it with a reason: `unsupported_format` (with extension), `legacy_office` (.doc, .xls, .ppt), `encrypted`, `archive` (not expanded), `needs_ocr_extra` (image files without the OCR extra), `binary`, `too_large`. At most 1,000 skipped files `[CAL]` are listed; the rest are counted. |
| ING-023 | A file with an unknown extension whose first 8 KiB `[CAL]` have no NUL byte and decode as text is ingested as plain text when `ingest.unknown_text_as_plaintext` is true (default); otherwise it is skipped `binary`. |
| ING-024 | An explicit `file` root or `ingest` path that is unsupported or oversize returns `ING_UNSUPPORTED_FORMAT` or `ING_FILE_TOO_LARGE`. |

## 4. Sync

Sync is the only way content enters or leaves a corpus. It classifies each file against the ledger as `added` (never seen, or removed not by the user and reappeared), `changed` (active source, hash differs from its current version), `unchanged` (hash equals) or `removed` (active source whose file is gone from an available root).

Algorithm. Inputs: corpus, roots (default all), `dry_run`, `reprocess`, `retry_failed`, `allow_mass_removal`.

1. Enumerate each root (section 3). Per file collect URI, path, size and `mtime_ns`. Mark unreadable roots `unavailable`.
2. Load the ledger view per source: status, current version's `size_bytes`, `source_mtime_ns`, `content_sha256`, processing fingerprint, removed-by-user flag.
3. File with no source, or a source removed not by the user: `added`; hash it. Source removed by the user: skip, count `excluded_by_user` (ING-044).
4. File with an active source: size and `mtime_ns` equal the record, `unchanged` with no read. Otherwise hash: equal is `unchanged` (touched), different is `changed`.
5. Sweep: each active `file`, `folder` or `git` source in an available root not seen in step 1 is `removed`. URL sources are never swept (ING-043).
6. Pair moves: match each `removed` source to one `added` file with the same hash (ING-040).
7. Apply the mass-removal guard (ING-041).
8. Count `stale_processing`: unchanged sources whose recorded processing fingerprint differs from the current one (ING-045).
9. If `dry_run`, return the report and stop. Otherwise enqueue per-document work for `added`, `changed`, `removed`, and `stale_processing` when `reprocess`.

What each class triggers: `added`, a new source and version through steps 2 to 9; `changed`, a new version through steps 2 to 9 with supersession and change propagation (DAT-070, spec 01 section 9); `unchanged`, nothing (ING-031, ING-033); `removed`, removal as in `document_remove` (DAT-081).

| ID | Requirement |
|---|---|
| ING-030 | Classification is by content hash (SHA-256, MST-060), never by modified time alone. Size and `mtime_ns` only decide whether the file must be read. |
| ING-031 | An unchanged file costs a stat call, and a hash only when size or mtime differs. A sync of an unchanged corpus makes no LLM call, no embedding call and no parse, and writes nothing except refreshed mtimes (ING-033) and, when chunks left by an earlier run still want a vector or are marked, the `embed` job of ING-251 (2), which runs later as its own job, and, for a long job, its consent request and the audit event it writes (OPS-032; CH-056, CH-057). |
| ING-032 | A **dry run** reads only file metadata and bytes for hashing. It makes no parse, no model call, no network request other than the conditional URL requests of ING-076 (a URL with no stored validator is not fetched and is reported `unchecked`), and no write to the corpus database, originals store or job table. It returns per class the counts, paged paths, bytes to read, skipped files with reasons, moved pairs and `stale_processing`; with a previous run report it adds a time estimate from that run's bytes per second. It returns inline if finished within 5 s `[CAL]`, otherwise as an in-memory job read through `job_status`. |
| ING-033 | For a touched file (hash equal) a real sync updates the recorded `source_mtime_ns` and nothing else, except that it stores the original if `store_originals` was switched on since (DAT-053). |
| ING-035 | Classifying an unchanged 10,000-file corpus on the reference laptop takes under 10 s `[CAL]`. |
| ING-040 | **Moves.** A removed source and an added file with identical hash form a move. Identity depends on the URI (master section 5), so a move is a removal of the old source plus an addition of a new one, recorded with `moved_to` and `moved_from` in ledger details. Pairs are one to one; ties prefer the same file name, then parent folder name, then path order. A move reuses the old version's stored extracted text and date candidates when the processing fingerprint is unchanged: no parse and no LLM call. The new source has new chunk identifiers, so its chunks are indexed and embedded afresh. |
| ING-041 | **Mass-removal guard.** If a sync would remove more than `ingest.sync.max_removed_fraction` (0.5 `[CAL]`) of a root's active sources, and at least `ingest.sync.min_removed_for_guard` (20 `[CAL]`) sources, it removes none of that root's sources, reports `ING_MASS_REMOVAL_BLOCKED` and continues with the rest. `allow_mass_removal` overrides it. |
| ING-042 | With `ingest.sync.on_removed = report`, removed files are listed and nothing is removed. Default `remove`. |
| ING-043 | URL sources are never classified `removed` by sync. A 404 or 410 is reported `unreachable`; the user removes the source with `document_remove`. |
| ING-044 | A source removed by `document_remove` is not re-added by later syncs while its file stays in a root, even if the file changes (`excluded_by_user`). `ingest` of that file or URL by name re-adds it. |
| ING-045 | **Reprocessing** uses the processing fingerprint of MST-126. A difference between a version's recorded fingerprint and the current one is `stale_processing` and is acted on only when `reprocess` is set. Reprocessing re-runs steps 3 to 8 from the stored original, or from the live file when its hash equals the version's; with neither, the document is reported `reprocess_unavailable` and keeps its chunks. The content hash and the source and version identifiers do not change; chunk identifiers change when the chunker version does (ING-208). `toggles` holds each toggle's resolved value, so installing the OCR extra or a formula-providing parser (the layout extra), or enabling a toggle, changes the fingerprint and flags every version; among them are the documents it would improve, such as PDFs with no text layer. The fingerprint's bytes are fixed under **Processing fingerprint** below; a golden-vector test computes it from the inputs listed there and compares it with a fixed hex value written in the test (D-114). |
| ING-046 | A file that failed earlier is skipped `previously_failed` when its hash and processing fingerprint are unchanged, unless `retry_failed` is set. |

**Processing fingerprint.** MST-126's fingerprint is the full lowercase hex SHA-256 of the UTF-8 bytes of the compact JSON array `["processing", parser_name, parser_version, toggles, options, chunker_version, sizing_tokenizer, secret_rules_fingerprint, injection_rules_version]`, written as identifiers are (keys sorted, separators `,` and `:` with no spaces, non-ASCII characters written as themselves) (D-101, D-114). Each `options` key is written in the JSON type the `options` table below gives it: an integer key as a JSON integer; a float key as a JSON number in the shortest form that reads back as the same float, with `.0` for a whole value (`1.0`, `1.15`), even when it was configured as a whole number (every float key of the table has a default below 1e16, where that form is unambiguous, and a test holds each default below it; CH-121); a boolean key as `true` or `false`; a string key as a JSON string; a list key as a JSON array in configured order, each element in its JSON form. The fingerprint is compared, never decoded. Each slot holds:

| Slot | JSON value |
|---|---|
| `parser_name`, `parser_version` | Strings: the parser name and version declared by the registry entry of the parser that produced the version (ING-100). |
| `toggles` | An object with one key per special-object toggle (9.1), the full key name (`ingest.special.tables`, `.figures_extract`, `.figures_describe`, `.ocr`, `.formulas`), each value **resolved** to a string. `tables`, `figures_extract` and `figures_describe` are `"on"` when true and `"off"` when false. `ocr` and `formulas` are `"off"` when set `off` or when what they need is not installed (the `[ocr]` extra for `ocr`; a parser that provides formulas, from the layout extra, for `formulas`), since such a toggle has no effect (ING-132); otherwise `ocr` is `"on"` for `auto` and `"force"` for `force`, and `formulas` is `"on"` for `auto` and `on`. Installing an extra therefore changes the fingerprint (ING-045). |
| `options` | An object of the settings in the table below that apply to the version (column "Applies to"), so a setting of one format leaves the fingerprints of the others unchanged; keyed by full configuration key name, each value the setting in force for the corpus after spec 12's layers are merged (spec 12, section 2.1), in its JSON form, a list in its configured order. Every key of the table is in `options` from M1, at its default while the key is not yet registered (spec 12, section 13), so registering a key in a later milestone changes no fingerprint. |
| `chunker_version` | String: the chunker version of ING-207. |
| `sizing_tokenizer` | String `<name>@<sha256>`: the corpus's sizing tokenizer name and the lowercase hex SHA-256 of its file, as `corpus_meta.sizing_tokenizer` records them (MST-127, spec 02). The `chars4` counter, which has no file, is the string `chars4`. |
| `secret_rules_fingerprint` | String: the secret rules fingerprint defined below. |
| `injection_rules_version` | String: the version of the injection rule set (SEC-045). |

Settings that choose the parser (`ingest.layout.*`, `ingest.parsers.<format_id>`) enter through `parser_name` and `parser_version`; the chunk settings and `ingest.code.max_error_fraction` through `chunker_version` (ING-207); `ingest.chunk.tokenizer` through `sizing_tokenizer`; the secret allow-list and rule lists through `secret_rules_fingerprint`.

**Secret rules fingerprint.** `secret_rules_fingerprint` is the full lowercase hex SHA-256 of the UTF-8 bytes of the compact JSON array `["secret_rules", rules_version, allowlist, disabled, extra]`, written as D-101 writes identifiers (D-114). It is the one value through which the secret rule set enters the processing fingerprint (SEC-064), and so reaches the key of a skip record (ING-093; spec 02, `ingest_skips.processing_fingerprint`).

| Element | JSON value |
|---|---|
| `rules_version` | String: the version of the built-in rule set `security/secret_rules.toml`, the value a version stores as `secret_rules_version` (SEC-073). |
| `allowlist` | Array: the entries of `ingest.secrets.allowlist` (SEC-063) in configured order, each an object with exactly the keys `path_glob`, `regex`, `rule` and `value_sha256`, a key the entry does not set written as `null` (as D-103 writes an absent field), each set value its configured string. An entry's `reason` is left out: it changes no finding. |
| `disabled` | Array: the rule ids of `ingest.secrets.rules.disabled` (SEC-063), sorted by Unicode code point, each once. |
| `extra` | Array: the rules of `ingest.secrets.rules.extra` (SEC-063) in configured order, each an object with exactly the keys `group`, `id` and `regex`, an absent `group` written as `null`. |

**Golden vector** (ING-045). The test passes these slot values to the encoder directly, not through configuration, so `options` holds exactly the three keys named: `parser_name` `"pypdfium2"`, `parser_version` `"4.30.0"`; `toggles` with `ingest.special.tables` `"on"` and the other four `"off"`; `options` with `ingest.pdf.heading_size_ratio` `1.15`, `ingest.secrets.mode` `"mask"` and `ingest.tags.path_rules` an empty list; `chunker_version` `"1.0+0a1b2c3d"`; `sizing_tokenizer` `tok@` followed by 64 `0` characters; `injection_rules_version` `"1"`; and for `secret_rules_fingerprint`, `rules_version` `"1"`, one allow-list entry with `path_glob` `"docs/Straße/*"` and `reason` `"fixture"`, `disabled` configured as `["secret.jwt", "secret.entropy"]` and no extra rules. The `ß` of the glob is U+00DF. The test asserts the UTF-8 bytes of each array and then its lowercase hex SHA-256:

- `secret_rules` array: `["secret_rules","1",[{"path_glob":"docs/Straße/*","regex":null,"rule":null,"value_sha256":null}],["secret.entropy","secret.jwt"],[]]`, SHA-256 `92f1f935e32df2a30e6525029ac3bf85663706d77d432098c40df01bfb588442`.
- `processing` array: `["processing","pypdfium2","4.30.0",{"ingest.special.figures_describe":"off","ingest.special.figures_extract":"off","ingest.special.formulas":"off","ingest.special.ocr":"off","ingest.special.tables":"on"},{"ingest.pdf.heading_size_ratio":1.15,"ingest.secrets.mode":"mask","ingest.tags.path_rules":[]},"1.0+0a1b2c3d","tok@0000000000000000000000000000000000000000000000000000000000000000","92f1f935e32df2a30e6525029ac3bf85663706d77d432098c40df01bfb588442","1"]`, SHA-256 `d48c2124496acd8057962a36ebb741629b0ca1b79c911619307a51469b60cbaa`.
- A whole-valued float: the same inputs with `ingest.pdf.heading_size_ratio` given as the integer `2` give the `processing` array above with `2.0` in place of `1.15`, SHA-256 `5445c6d036bb5d15f6b2183fc66e66a67d7e9b46acbe4a81f238dfc7fc46768a`.

The test also checks that changing the entry's `reason` leaves both values unchanged and that listing `disabled` in the other order gives the same values.

The `options` table below, with its keys, its JSON types and its "Applies to" cells, is part of the encoding: a change to it marks every affected version `stale_processing` and is reviewed as a change to D-114's encoding. "Applies to" names formats of ING-100, `all`, the formats whose parser has a given capability, or the versions of `git_file` sources.

| `options` key (spec 12, section 5.3) | JSON type, in key order | Applies to | Changes |
|---|---|---|---|
| `ingest.secrets.mode` | string | all | Masked or stored text, findings, `original_has_secret`, whether a version exists (section 7) |
| `ingest.secrets.entropy.min_length`, `.base64_min`, `.hex_min`; `ingest.secrets.max_line_chars` | integer, float, float; integer | all | Findings and masks (SEC-060, SEC-065) |
| `ingest.injection.mode`, `ingest.injection.allow_paths` | string, list | all | `injection_suspected` flags (ING-095, SEC-044) |
| `ingest.tables.wide_columns`, `.summary_rows` | integer, integer | formats whose parser has the `has_tables` capability (ING-100) | Table rows in the extracted text; the table summary (ING-141, ING-144) |
| `ingest.pdf.strip_running_headers`, `.heading_size_ratio` | boolean, float | `pdf` | PDF text and heading paths (ING-114) |
| `ingest.ocr.min_chars_per_page` | integer | `pdf` | Pages without a text layer (ING-115) |
| `ingest.ocr.engine`, `.min_confidence` | string, float | `pdf`, `image` | OCR text and `low_ocr_confidence` flags (ING-152, ING-153) |
| `ingest.notebook.include_outputs` | boolean | `ipynb` | Notebook blocks (8.3) |
| `ingest.dates.body_scan_chars`, `.body_max_candidates` | integer, integer | all | Date candidates (ING-160) |
| `ingest.git.max_history_commits` | integer | versions of `git_file` sources | Date candidates (ING-085) |
| `ingest.language.detect` | boolean | all | Language (ING-172) |
| `ingest.scope.path_rules`, `.metadata_keys`, `.use_git_tag`; `conflicts.scope_keys` (spec 08) | list, list, boolean; list | all | Scope hints (ING-181: source (1) reads metadata keys equal to a scope key) |
| `ingest.tags.path_rules` | list | all | Rule tags (ING-183) |

## 5. Acquisition

| ID | Requirement |
|---|---|
| ING-060 | Acquisition reads the file once, computing SHA-256 while writing a temporary copy in the corpus directory (when `store_originals`). The copy stays in the corpus directory's `tmp/` until the scan of step 3 has passed and is moved to its content-addressed name only then, before the version becomes `current` (DAT-050), so the file is read once in every scan mode; identical bytes already stored are not copied again (DAT-051). A failed copy sets `original_state = not_stored`, warns in the run report and continues (DAT-054). The temporary copy and the stored original are created through `private_dir` and `private_file` (SEC-220). |
| ING-061 | An origin record is written for every acquired version, whether or not the original is stored (DAT-030). Fields by kind: `file` and `folder`, filesystem path, path relative to the root, birth time, and this platform's download metadata (DAT-032, DAT-033); `url`, the fetch fields (ING-072); `git`, the version-control fields (ING-082). A field whose metadata is absent stays null and is not counted; a lookup that fails leaves its fields null, is counted in the run report and never fails the document (DAT-031). |
| ING-063 | The recorded `source_mtime_ns` is the value read before hashing. If size or mtime changed while the file was read, the document is re-queued once to the end of the run (the end-of-run queue of ING-292), then failed with `ING_FILE_UNSTABLE`. This one re-queue does not count against `ingest.retries`. |

## 6. URL and git sources

### 6.1 URLs

The HTTP client is picked from the dependency lock. It is a client the model-provider SDKs already install: `httpx2` (BSD-3-Clause), which uses `truststore` (MIT) (research 09). Today `httpx2` comes in through `mcp`; the provider SDKs join the lock in M4. An MPL-2.0 package is allowed only when it is unmodified, not vendored, installed from the hashed lock and on the owner-approved list (`certifi`, `tqdm`) (D-045); the deny list of ING-122 is unchanged.

| ID | Requirement |
|---|---|
| ING-070 | Only `http` and `https` are fetched, only during an `ingest` or `sync` job for a declared URL source, never during a query or verification (DAT-212). |
| ING-071 | Limits: `ingest.url.max_redirects` (5 `[CAL]`); body size `ingest.url.max_bytes` (50 MiB `[CAL]`), enforced while streaming; connect timeout 10 s and read timeout 30 s `[CAL]`. Loopback, private and link-local addresses are refused, including as redirect targets, unless `ingest.url.allow_private`. `ingest.url.allow_private` is a security key (SEC-144): written only by `config` or the CLI. |
| ING-072 | The origin record keeps requested URL, final URL, retrieval time, HTTP status, content type, ETag and Last-Modified, with user-info removed (DAT-034, DAT-036). `source_modified_at` is Last-Modified when present. |
| ING-073 | Format comes from the content type, then the URL extension, then sniffing. `application/octet-stream` and unknown types are sniffed. A type with no parser fails with `ING_URL_CONTENT_TYPE`. |
| ING-074 | HTML is stored as fetched and parsed by the HTML parser. No script runs and no sub-resource is fetched. |
| ING-075 | No credentials, cookies or custom headers are sent; pages needing a login are unsupported. The user agent is `ingest.url.user_agent`. |
| ING-076 | Sync sends a conditional request with the stored ETag and Last-Modified; a 304 is `unchanged` with no body download. Without validators the body is downloaded and hashed, so an unchanged URL costs one fetch. A URL fetched within `ingest.url.min_refetch_minutes` (60 `[CAL]`) is not re-fetched unless forced. |
| ING-077 | A fetch error (timeout, 5xx, TLS) leaves the source unchanged, is reported `ING_URL_FETCH_FAILED` (retryable) and removes nothing. |
| ING-078 | When the network policy (spec 15) denies a declared URL source, it fails with `ING_NETWORK_DENIED` and nothing is fetched. |

### 6.2 Git working trees

| ID | Requirement |
|---|---|
| ING-080 | A git root lists files with `git ls-files -z`: tracked files only by default, plus untracked non-ignored files when `include_untracked`. Submodule contents are not read. Content is read from the working-tree file, not a git object. |
| ING-081 | Only read-only git commands run (`ls-files`, `rev-parse`, `log`, `status`, `config --get`, `describe`), with `GIT_TERMINAL_PROMPT=0` and `--no-optional-locks`. Never fetch, pull, checkout or any writing command. Every `git` call also carries the flags of SEC-093. |
| ING-082 | The origin record holds remote URL, `HEAD` commit (one per run), branch, repository-relative path and `vcs_dirty` (DAT-035), true for files `git status --porcelain -z` lists as modified. |
| ING-084 | Without `git` on `PATH` a git root fails `ING_GIT_UNAVAILABLE`; a plain folder still works (ING-015). |
| ING-085 | File dates come from one `git log --name-only` pass over at most `ingest.git.max_history_commits` (20,000 `[CAL]`) commits, not one call per file. Renames are not followed. |

## 7. Secret scan

Detection rules, the mask and the injection check belong to spec 15. This spec calls `security.scan(text) -> findings (start, end, rule_id)` and applies the result (MST-124, MST-125).

| Mode (`ingest.secrets.mode`) | Effect |
|---|---|
| `off` | No scan. |
| `report` | Scan. Findings are reported (rule, document, line; never the value). Text is stored as read. Original flagged. |
| `mask` (default) | As `report`, and each finding is replaced in the stored text by the same-length mask (`*` repeated, spec 15). |
| `skip` | A file with any finding is not ingested: no version, chunks or stored original (ING-093). The report lists rules and lines. |

| ID | Requirement |
|---|---|
| ING-090 | The scan runs on the version's assembled extracted text, in memory, after parsing and special-object handling have produced it and before anything is persisted. Every other string taken from the document and stored (table cells, figure captions, the title, the author and other document properties, date `raw_text`, tags read from the document) passes through the same scan and mask when it is produced, before any write (SEC-071). In `mask` mode no unmasked text reaches the database. |
| ING-091 | Masking keeps `\n` characters in place, so length, offsets and line numbers are unchanged (MST-124, DAT-100). |
| ING-092 | In `report` and `mask` the version's `original_has_secret` is set when any finding exists; the original is stored byte for byte (MST-125, DAT-059). |
| ING-093 | In `skip` mode nothing of the document reaches the originals store: a skipped document's copy is deleted from `tmp/` (ING-060). If the file was a current source, the previous version stays current and the document is reported `skipped_secret`. The skip record holds the file's content hash, the processing fingerprint of section 4 for the file's format (which holds the `secret_rules_fingerprint` and every secret-scan setting) and the scan mode. A sync consults it only while `ingest.secrets.mode` is `skip`: then a file with the same hash and processing fingerprint is skipped again without parsing (as ING-046), so a change of the rules or of any scan setting scans the file again (CH-068). Any other outcome for the file deletes the record. |
| ING-094 | Each finding is stored with its version as a secret-finding row, and the version records the scan mode and the rule-set version (DAT-060); no value is stored. In `skip` mode no version exists, so findings appear in the run report only. The run report counts findings per rule and per document. A scan failure sends that document to the dead-letter list with `ING_SCAN_FAILED` rather than storing unscanned text. |
| ING-095 | Hidden content is dropped at parse and counted. **HTML and EPUB:** `script`, `style`, comments, and an element with a `hidden` attribute or an inline `style` whose last `display` is `none` or last `visibility` is `hidden`, dropped with its descendants; hidden content in `head` is neither read, counted nor flagged (CH-128). **Word:** a run whose effective `w:vanish` is on. The levels are the run's own properties, its character style, its paragraph style, in a table the table style (its own run properties and the conditional parts, `w:tblStylePr`, that the table's `w:tblLook` turns on, for the cells they select; with no `w:tblStyle`, the document's default table style), then the document defaults (`w:docDefaults/w:rPrDefault`), each style through its `basedOn` chain. A run's own `w:vanish` decides absolutely (`w:val="0"` keeps the run); the style levels combine as ECMA-376 section 17.7.3 states for a toggle property (CH-123). **PowerPoint:** a shape with `hidden` on its `p:cNvPr` (a hidden group with its members, a hidden title shape included) and a slide with `show="0"` (its title, shapes and notes). **Excel:** a sheet with `state="veryHidden"`; ordinary hidden sheets, hidden rows and hidden columns are read (CH-123). Each dropped run, element, shape, slide or sheet that held text is counted once in the parser's warning `hidden_dropped=<n>`; one that held no text is neither counted nor flagged. A chunk is affected when its span holds the place where content was dropped; affected chunks carry `native.flags = ["hidden_text_dropped"]`. Spec 15's injection check runs on each chunk's text in step 10, when chunks are formed (SEC-040). Where `injection_check` returns `suspected` true (SEC-040), the chunk gets `injection_suspected` in `native.flags` and the matching rule identifiers in `native.injection_rules` (SEC-040). Plain-text formats are never altered (DAT-126). |

## 8. Parsing

### 8.1 Registry

| ID | Requirement |
|---|---|
| ING-100 | A registry maps a `format_id` (`pdf`, `docx`, `pptx`, `xlsx`, `html`, `markdown`, `epub`, `rtf`, `eml`, `msg`, `ipynb`, `csv`, `json`, `yaml`, `xml`, `text`, `code:<language>`, `image`) to a parser. An entry declares extensions, sniff rule, parser name and version, capabilities (`has_page`, `has_regions`, `has_char_offsets`, `has_tables`, `has_headings`) and the providing extra. |
| ING-101 | Parsers implement one `Protocol`: `parse(bytes, options) -> ParseResult` holding `blocks`, optional `text`, document metadata (title, author, raw date candidates, page count), capabilities used and warnings. Extras register through Python entry points. Callers never see a third-party type (MST-041). |
| ING-102 | When an extra provides a parser for a format and its corpus switch is on (for example `ingest.layout.enabled` for `pdf`), it replaces the base parser for that format. A corpus can pin a parser per format (`ingest.parsers.<format_id>`). |
| ING-103 | Parsers run in a pool of child processes (`ingest.parse_workers`, 0 = cores minus one, at most 4 `[CAL]`; the cap applies to that automatic value, and a number the user sets is used as given (CH-100)) with a per-file limit `ingest.limits.parse_timeout_s` (300 `[CAL]`). A crash, timeout or memory failure fails that document (`ING_PARSE_FAILED`, `ING_PARSE_TIMEOUT`), never the job. Children start with the scrubbed environment of SEC-090. XML, HTML and EPUB parsing uses the `lxml` options of SEC-091. Zip-based files are refused under SEC-092 (`ingest.limits.max_archive_bytes`, `.max_archive_ratio`). A malformed or hostile file fails that document and never hangs the child: the parse limits and the failure detail below are part of this requirement (CH-124, CH-125). |
| ING-104 | Decoding uses the byte-order mark, then UTF-8, then `charset-normalizer`. Undecodable bytes become U+FFFD and are counted. A BOM is dropped. Bytes that are not wholly valid UTF-8 are decoded as UTF-8 with replacement (each maximal invalid subpart, as the Unicode standard defines it, becomes one U+FFFD). That result is kept when its code points at or above U+0080, U+FFFD not counted, are more than its U+FFFD count `[CAL]`; then a UTF-8 file with a stray byte keeps its text and the U+FFFD are counted. Otherwise, a tie included, `charset-normalizer` chooses, and when it gives no answer the UTF-8 result is kept (CH-085). |
| ING-105 | Extraction is deterministic: the same bytes and parser version give the same extracted text and blocks. A base parser that reads with a third-party library has the version `<revision>+<library version>`: its own revision, raised when its logic changes, and the installed version of the library, read from the package metadata (`unknown` when it cannot be read). So a library update marks the versions it read `stale_processing` (ING-045). The PDF parser's is `<revision>+<pypdfium2 version>`; the Office parsers' `<revision>+<python-docx, python-pptx or openpyxl version>`; the HTML and XML parsers' `<revision>+<lxml version>`; the EPUB parser's `<HTML revision>.<own revision>+<lxml version>`, so a change to the shared HTML reader marks EPUB versions stale too; the Markdown parser's `<revision>+<markdown-it-py version>+<python-frontmatter version>`; the RTF and YAML parsers' `<revision>+<striprtf or ruamel.yaml version>`. Parsers on the standard library alone (plain text, CSV, JSON) have their revision only, and so has the code parser (open point 8) (CH-127). |

**Parse limits** (ING-103; CH-124). Each limit is a constant of the parser, not a setting.

| Limit | Rule |
|---|---|
| Stated ranges | An Office parser never walks a stated range position by position. A workbook is read as the cells its sheets store: no merged, hyperlink or comment range is expanded into cells and no drawing, chart or pivot table is loaded. A used range and a named table's range are clipped to the stored cells that hold text (a named table keeps its first row and column), a merged range to its table, and a Word cell's `w:gridSpan` to the columns of the table's `w:tblGrid`. A worksheet part that several `<sheet>` entries name, and a table part listed twice, are read once. |
| One table | A table of more than `MAX_TABLE_CELLS` positions (rows times columns, 1,048,576 `[CAL]`), or whose cells' spans (an Excel table's clipped merges included) cover more positions than that counted with repeats, is too large. An Office parser drops it with the warning `table_too_large=<sheet name or table index>`, counts it, and keeps the rest of the document. The HTML and EPUB parsers fail the document with `ING_PARSE_FAILED`, cause `table_too_large` (open point 6). |
| One Office document | The positions of all its tables and the characters of its extracted text are each held to a per-document budget `[CAL]`, counted as the text is built (a merged cell's text repeated in each spanned position, ING-141, counts each time). A document over either budget fails with `ING_PARSE_FAILED`, cause `document_too_large` (open point 7). |
| HTML nesting and text nodes | `libxml2` answers one of its own limits (nesting past 255 levels, a text node over 10 MB; `huge_tree` off) by stopping and keeping the tree so far. A parse whose error log holds `ERR_RESOURCE_LIMIT` fails with cause `resource_limit`, so a page is never silently cut. XML and EPUB items, parsed as XML, fail at the same limits with cause `malformed_xml`. |
| HTML attributes | `libxml2`'s HTML parser takes time quadratic in the attributes of one tag. A page with a start tag of more than `MAX_ATTRIBUTES` attributes (1,000 `[CAL]`) is refused before `lxml` reads it, cause `too_many_attributes`. |
| Nesting in the interpreter | A `RecursionError` while reading JSON, YAML, HTML or EPUB fails with cause `too_deep`. |

**Failure detail across the child** (ING-103; CH-125). A parser failure crosses the parse child's boundary as its code (`ING_PARSE_FAILED`, `ING_UNSUPPORTED_FORMAT` or `ING_FILE_ENCRYPTED`) with `detail` `{format_id, cause, exception}`, the same through the pool and in process. `cause` is the parser's own cause when it is on the fixed list below, else `exception`; `exception` is the type name of what the parser raised. No free text, no document text and no other detail key crosses (a JSON parser's `line` and `column` stay inside the child). Any other exception, a `RagError` of another code included, crosses as `ING_PARSE_FAILED`, cause `exception`. The parent refuses an answer whose code or cause is not on its list as cause `malformed_answer`. A test collects every literal cause the parser modules raise and checks each is on the list.

| Parser causes | Raised by |
|---|---|
| `archive_total_size`, `archive_ratio`, `archive_member_name` | SEC-092's check, for Office and EPUB files |
| `not_a_zip`, `malformed_xml`, `missing_part` | Office and EPUB parsers; `malformed_xml` also the XML parser, and the HTML parser when `lxml` refuses the page outright |
| `table_too_large` | HTML and EPUB parsers (an Office parser drops the table instead) |
| `document_too_large` | Office parsers |
| `resource_limit`, `too_many_attributes` | HTML parser, and EPUB through it |
| `too_deep` | JSON, YAML, HTML and EPUB parsers |
| `password_required` | PDF parser, with `ING_FILE_ENCRYPTED` |
| `not_rtf`, `malformed_rtf` | RTF parser |
| `malformed_json`, `malformed_yaml` | JSON and YAML parsers |

The pool adds causes of its own, not raised by a parser: `timeout` (`ING_PARSE_TIMEOUT`), `child_exited`, `malformed_answer`, `answer_too_large` and `spawn_failed` (`ING_PARSE_FAILED`; only `spawn_failed` is retried).

### 8.2 Neutral block model

Every parser emits an ordered list of blocks. Fields a format cannot provide are null.

| Field | Meaning |
|---|---|
| `kind` | `heading`, `paragraph`, `list_item`, `code`, `table`, `figure`, `caption`, `formula`. |
| `text` | Block text; for a table, its rows serialized (9.2). |
| `level`, `heading_path` | Heading level (headings only); enclosing heading texts, set by the parser where the format states structure, else derived from heading blocks. |
| `page_start`, `page_end`, `page_label` | Physical pages (1-based) and printed label. |
| `regions` | Boxes (`page`, `x0`, `y0`, `x1`, `y1`), `coord_origin`, `unit`, page size, and the character range of the block text each covers. |
| `char_start`, `char_end` | Offsets into the extracted text, set by parsers that supply `ParseResult.text`, else assigned by the assembler. |
| `line_start`, `line_end` | Always assigned by the assembler. |
| `table_id`, `table` | `t<n>` and the cell grid: rows, columns, header row count, caption, and per cell row, column, spans, text, `is_header`, box. |
| `figure_id`, `figure` | `f<n>`, caption, alt text, page, box, image reference. |
| `symbol_path`, `byte_start`, `byte_end`, `code_language` | Code only. |
| `native` | Format-specific address (spec 01, 7.2 and 7.4). |
| `source_kind`, `ocr_confidence` | `text_layer`, `ocr`, `layout`, `native_structure`; OCR confidence 0 to 1. |

| ID | Requirement |
|---|---|
| ING-110 | When a parser supplies `text`, blocks carry offsets into it. Otherwise the assembler builds the extracted text by joining blocks with a blank line, except consecutive list items and the rows of one table, joined with `\n`. All line breaks are `\n` (DAT-101). |
| ING-111 | For plain text, Markdown, code, CSV, JSON, YAML and XML the parser supplies `text`: the decoded file text with `\r\n` and `\r` turned into `\n` and secrets masked (DAT-126). Their line numbers are the file's. |
| ING-112 | `table_id` and `figure_id` are numbered in reading order from 1 within a version (spec 01, 7.4). Region coordinates keep their origin and unit, never converted (spec 01, 2.3). A PDF region is a line box in the displayed page's frame (ING-114 (0)), origin bottom-left, unit `pt`, cut to the page where text runs past its edge; `page_width` and `page_height` are the displayed page's size (the page box's, swapped for a page turned 90 or 270 degrees), so every region lies within `[0, page_width] x [0, page_height]` (CH-126). |
| ING-113 | Code byte offsets are computed against the original bytes, allowing for BOM, line-ending normalization and encoding (DAT-103). |

### 8.3 Base-install parsers

Bundled, permissively licensed, no model downloads (research 04, sections 2.2, 12.2, 12.3). Provenance per format is spec 01, section 7.2.

| Format | Parser (license) | Blocks and provenance |
|---|---|---|
| PDF, text layer | `pypdfium2` (BSD-3 / Apache-2.0); `pypdf` (BSD-3) for XMP | Text per page, line boxes as regions, page index and label, outline levels for headings, Info and XMP metadata (ING-114). An XMP packet `pypdf` cannot read (an error of its own, a cipher it has no library for, or a filter or security handler it does not support) leaves the XMP fields null with the warning `xmp_unreadable`; the text and the Info fields stand (CH-126). |
| Word `.docx` | `python-docx` (MIT) | Paragraphs by style (`Heading N` gives headings), lists, tables with grid, core properties. A content control (`w:sdt`) and a custom XML element (`w:customXml`) are transparent: the paragraphs, tables, rows, cells and cell content inside them are read in place, in the body and in tables (CH-123). No page numbers. |
| PowerPoint `.pptx` | `python-pptx` (MIT) | Slide title as heading, shape text, notes, tables. |
| Excel `.xlsx`, `.xlsm` | `openpyxl` (MIT) | Sheet name as heading; each named table, or the used range outside named tables, is a table (both clipped as **Parse limits** says); cached values. |
| HTML | `lxml` (BSD-3) | The page's `lxml` tree is read directly, parsed with the SEC-091 options the HTML parser takes (`no_network`, `huge_tree` off; it loads no DTD and no external entity); no Beautiful Soup, which could not carry those options (CH-128). Headings, paragraphs, lists, tables, code. `nav`, `header`, `footer` and `aside` are dropped with what they hold, as are `head` (read for metadata only) and elements a viewer does not show as text (`svg`, `canvas`, `iframe`, `object`, `embed`, `template`, form controls, media); not counted as hidden. |
| Markdown | `markdown-it-py` + `python-frontmatter` (MIT) | Block tokens with line maps give offsets; fenced code is `code`; pipe tables are tables; front matter is a block flagged `native.front_matter`. |
| EPUB | `zipfile` + `lxml` (never `ebooklib`) | SEC-092's check first; spine items in order, each XHTML item parsed as XML with the SEC-091 options and read by the HTML parser's block reader (CH-128). |
| RTF | `striprtf` (BSD-3) | Plain text, paragraphs at blank lines; offsets only. |
| Email `.eml`, `.msg` | stdlib `email`; `python-oxmsg` (MIT) | Header block (From, To, Cc, Subject, Date), plain-text body (HTML body through the HTML parser if no plain part), attachments one level deep with `native.attachment_name`; `native.message_id`, part index. |
| Jupyter | `nbformat` (BSD) | Markdown cells through the Markdown parser, code cells as `code`; outputs skipped unless `ingest.notebook.include_outputs`; `native` cell index and type. |
| CSV, TSV | stdlib `csv` | One table; blocks are records. |
| JSON, YAML, XML | stdlib `json`, `ruamel.yaml` (MIT), `lxml` | One block per top-level key, array element or root child, key as `heading_path`. |
| Plain text, logs | stdlib | Paragraphs split at blank lines; offsets and lines exact. |
| Source code | `tree-sitter` (MIT) + grammar wheels | Syntax-tree units (section 12). |

`lxml`'s wheels statically link libiconv (LGPL-2.1); it is accepted with a third-party
notice (D-108). Its exit, if ever needed, moves the formats that need it into an optional
extra, with HTML parsed by `beautifulsoup4` and the standard-library parser and XML by the
standard library with `defusedxml`.

**`native` keys per format** (spec 01, section 7.4; CH-129). Spec 01, section 7.2 names the parts; these are the keys that hold them, and the keys this spec adds (`table`, `table_name`, `columns`, `yaml_document`, and the code keys). Email and Jupyter keep the parts section 8.3's table names.

| Format | Keys |
|---|---|
| Word | `paragraph`: index among the body's paragraphs, from 0, on paragraph, heading and list blocks; `table`: index among the body's tables, from 0, on a table block |
| PowerPoint | `slide`: from 1; `shape_id`: the shape's id; `notes`: true on a notes block, which has no `shape_id` |
| Excel | `sheet`: the sheet name; `cell_range`: the table's range (`A1:C9`), clipped; `table_name`: a named table's name |
| HTML | `dom_path`: the element's XPath in the page as parsed, local names in lower case, every step with its 1-based index among same-named siblings, dropped and hidden siblings counted (`/html[1]/body[1]/main[1]/p[2]`); loose text takes its container's path |
| EPUB | `spine_item`: the item's archive path; `dom_path` within the item, as for HTML |
| Markdown | `front_matter`: true on the front-matter block |
| CSV | `row_range`: `[n, n]`, the record's 1-based number, the header being 1; `columns`: the header's field names |
| JSON | `json_pointer`: the block's RFC 6901 pointer |
| YAML | `yaml_mark`: `line` and `column` of the block's first character, 1-based, counting the file's `\n` and code points; `yaml_document`: the 0-based document of a multi-document file |
| XML | `xml_line`: the 1-based line of the block's first character |
| Source code | File block: `language`, `encoding` (the codec byte offsets count), `units` (count of unit blocks), `error_fraction`, `grammar` (`ok`, `missing` or null), `generated` (ING-245). Unit block: `language`, `unit` (`prelude`, `definition`, `statement`), `signature` (a definition's character range). A code chunk keeps `language` only (ING-242) |
| Every format | `flags` (`hidden_text_dropped`, `injection_suspected`, `row_split`, `oversize`, `low_ocr_confidence`) and `injection_rules` (ING-095, ING-143, ING-152, ING-202) |

| ID | Requirement |
|---|---|
| ING-114 | **PDF text layer.** (0) Positions (character boxes, outline destinations) are read in the page as displayed: relative to the page box (the crop box within the media box) and turned by the page's `/Rotate`. Lines are formed in the direction the text runs, whatever `/Rotate` and the content's own matrix say: the page's reading direction comes from its characters' baselines, and rules (1) to (5) read lines in the frame where that direction is horizontal, so the top and bottom zones of (3) are that frame's. Regions stay in the displayed frame (ING-112). So a page drawn turned with `/Rotate` set to show it upright, a page drawn upright with `/Rotate` then set, an offset or inverted page box and a `/Rotate` that is not a multiple of 90 (read as PDFium reduces it) each read as whole lines (CH-126). (1) Pages are read in order; lines join into paragraphs when the vertical gap is under 1.5 times line height `[CAL]`; a line that moves up, as a new column does, starts a new paragraph (CH-126). (2) A line ending in a hyphen before a lowercase letter joins without the hyphen. (3) Text repeated in the top or bottom 8 % `[CAL]` of at least 60 % `[CAL]` of pages (minimum 5 pages `[CAL]`) is dropped as a running header or footer (`ingest.pdf.strip_running_headers`), only where it stands in one of those zones: the same text in the body is kept (CH-126). (4) Heading path comes from the outline: each text block takes the last outline entry at or before its page, and its position when the destination gives one. (5) With no outline, a line whose largest font size is at least `ingest.pdf.heading_size_ratio` (1.15 `[CAL]`) times the body size (the size carrying most characters), of at most 120 characters `[CAL]` and not ending in a full stop, is a heading; levels follow distinct sizes, at most four `[CAL]`. (6) Heuristic paths are marked `heading_path_source = heuristic` (DAT-123). (7) Multi-column pages are read in content order and may interleave (ING-330). |
| ING-115 | A PDF page with fewer than `ingest.ocr.min_chars_per_page` (20 `[CAL]`) characters and at least one image object has no text layer (9.3). The base PDF parser reads the key, so it is registered in M1, ahead of the other OCR keys (spec 12, section 13). |
| ING-116 | Legacy binary Office files, encrypted files and archives are not parsed (ING-022). A PDF whose encryption sniffing cannot check (the standard handler's revision 6) goes to the PDF parser, which opens it with the empty user password: a file with only an owner password is parsed, and one that needs a user password raises `ING_FILE_ENCRYPTED` and is recorded as skipped `encrypted` (CH-125). |
| ING-117 | **Extensions per `format_id`** (ING-100), matched without regard to case. `pdf`: `.pdf`. `docx`: `.docx`. `pptx`: `.pptx`. `xlsx`: `.xlsx`, `.xlsm`. `html`: `.html`, `.htm`, `.xhtml`. `markdown`: `.md`, `.markdown`. `epub`: `.epub`. `rtf`: `.rtf`. `eml`: `.eml`. `msg`: `.msg`. `ipynb`: `.ipynb`. `csv`: `.csv`, `.tsv`. `json`: `.json`. `yaml`: `.yaml`, `.yml`. `xml`: `.xml`. `text`: `.txt`, `.log`, `.rst`. `image`: `.png`, `.jpg`, `.jpeg`, `.tif`, `.tiff`, `.bmp`. `code:<language>`, one per bundled grammar (section 12): `python` `.py`; `javascript` `.js`, `.mjs`, `.cjs`, `.jsx`; `typescript` `.ts`; `tsx` `.tsx`; `java` `.java`; `c` `.c`, `.h`; `cpp` `.cc`, `.cpp`, `.cxx`, `.hpp`, `.hh`; `csharp` `.cs`; `go` `.go`; `rust` `.rs`; `ruby` `.rb`; `php` `.php`; `bash` `.sh`, `.bash`; `sql` `.sql`; `kotlin` `.kt`, `.kts`. The `[codepack]` extra adds the extensions of its grammars. These code extensions are the "source-code extensions" other specs refer to (spec 05, shape rule W1). |

### 8.4 Optional extras

An extra is installed by the user and enabled per corpus. A missing or unconfigured extra degrades to base behavior and says so in `notices` (MST-102). No extra downloads models on its own: weights come from an explicit prefetch step the user approves (D-038, spec 09).

| Extra | Adds | Install weight | CPU speed | Source |
|---|---|---|---|---|
| Layout analysis (`[docling]`, Docling, MIT; models cdla-permissive or Apache-2.0) | Reading order, true heading hierarchy, table cell grids, figure boxes and captions, LaTeX formulas; OCR of scanned pages only when the `[ocr]` extra is also installed (ING-153) | about 1.2 GB packages plus about 0.5 GB models; first conversion with model download 286 s | 0.26 pages/s with 4 threads, OCR off, reference laptop (shared); about 75 times slower than the base PDF path | `[LIT]` research 04, section 2.3 |
| OCR (`[ocr]`) | Text for pages with no text layer; default RapidOCR (ONNX, Apache-2.0, no torch); alternative Tesseract (Apache-2.0, system binary) | not measured; smaller than layout (no torch) | about 0.2 s for an 800x600 image on an Apple-M CPU (secondary source, not measured here); EasyOCR over 30 s a page, not offered | `[LIT]` research 03, section 8.3; research 04, section 3.3 |
| Figure descriptions (`[vlm]`: a local vision model or the `vision` role) | A written description per figure | local weights by model; hosted Haiku 5.5 about $0.13 per 1,000 images of 1000x1000 px | CPU speed of small local vision models is undocumented | `[LIT]` research 03, sections 8.1, 8.2 |
| More code languages (`[codepack]`, `tree-sitter-language-pack`, MIT) | Grammars for about 370 further languages | 5.4 MB wheel; grammars download at first use (first call 8.2 s) | as bundled grammars | `[LIT]` research 04, section 4.4 |
| Better sentences (`[sentences]`, `pysbd`, MIT) | A fuller abbreviation and number rule set for the sentence splitter of section 11, step 6, run with language `en` for every document (CH-100) | small | fast | `[LIT]` research 04, section 4.3 |

| ID | Requirement |
|---|---|
| ING-121 | Every bundled or extra dependency carries a licence on the allow-list of SEC-301 (MST-022), or is an MPL-2.0 package on the owner-approved list (D-045). The base install downloads nothing when parsing. A continuous-integration license scan enforces an allowlist and the deny list in ING-122. |
| ING-122 | **Never bundled:** PyMuPDF, pymupdf4llm, pymupdf-layout (AGPL or commercial); `ebooklib` (AGPL); `extract-msg` (GPL); `pandoc` (GPL); `pygit2` (GPLv2 with exception); `pathspec`, `ocrmypdf`, `pikepdf` (MPL-2.0); Marker and Surya weights (RAIL-M use limits); MinerU (custom terms); fastText `lid.176` weights (CC BY-SA); `leidenalg`, `python-igraph` (GPL). The base install must not import them (research 04, sections 12.2, 12.5). |
| ING-123 | The layout extra pins a tested Docling version range and converts its output into neutral blocks. Docling's `charspan` is relative to each item's own text (research 04, section 2.3), so the adapter computes extracted-text offsets itself. |
| ING-124 | `ingest.layout.max_pages_per_file` (300 `[CAL]`) bounds layout analysis: a longer PDF uses the base parser and the report says so. `ingest.layout.formats` (default `["pdf"]`) selects the formats routed to the layout parser. |

## 9. Special objects

### 9.1 Toggles (D-037)

Per corpus, under `ingest.special`. Layout analysis is a separate per-corpus setting (`ingest.layout.enabled`, default false) and needs the optional extra.

| Toggle | Values | Default | Takes effect / needs |
|---|---|---|---|
| `tables` | on, off | on | Word, PowerPoint, Excel, HTML, Markdown, EPUB and CSV: with no extra. PDF: only when layout analysis is enabled for the corpus. |
| `figures_extract` | bool | false | Layout analysis (figure boxes and captions) or PDFium image objects. |
| `figures_describe` | bool | false | Needs `figures_extract`, a `vision` role model (spec 09) and, for a cloud provider, a recorded `allow` for the corpus (MST-021). |
| `ocr` | `auto`, `off`, `force` | `auto` | The OCR extra. `auto` reads only pages with no text layer; `force` reads every page. |
| `formulas` | `auto`, `on`, `off` | `auto` | A parser that provides formulas (layout analysis). `auto` is on when it does. |

| ID | Requirement |
|---|---|
| ING-130 | Toggles are recorded in the processing fingerprint (MST-126). Changing one changes nothing by itself; `stale_processing` shows what would change. |
| ING-131 | With `tables` on, a table is a `table` block (9.2). With `tables` off, or for a PDF without layout analysis, table text is read as ordinary paragraphs. |
| ING-132 | A toggle that needs a missing extra or model has no effect, adds a `notices` entry and counts affected documents in the run report (MST-102). |
| ING-133 | `figures_describe` never runs inline. It enqueues a separate job after the document is indexed. Its cost class is `paid` or `delegated` for those providers and `free` for a local model, with the usual consent (D-010). |

### 9.2 Tables

| ID | Requirement |
|---|---|
| ING-140 | The table's **cell grid** is kept as structure (spec 02 stores it): per cell row, column, spans, text, header flag and box. It is the canonical form; Markdown and HTML renderings are never stored as source text. |
| ING-141 | The table is serialized into the extracted text one row per line: pipe-separated cells (`\| a \| b \|`) for at most `ingest.tables.wide_columns` (12 `[CAL]`) columns, `column: value; column: value` for wider tables. Merged cells repeat their text in each spanned position. Inside a cell a `|` is written `\|` and a line break becomes one space, so a row is always one line. CSV keeps its own text (DAT-126). |
| ING-142 | **Row-group chunks.** Consecutive rows pack into a chunk up to `ingest.chunk.target_tokens`, never splitting a row. The chunk's `text` is the contiguous rows it covers. The first chunk starts at the header rows, so they are part of its text. Every later chunk carries the header rows as its **index header** (MST-064): in index text only, never in `text`. Placement records `table_id` and `cell_range`. |
| ING-143 | A single row above `ingest.chunk.max_tokens` is split by the oversize rule (section 11, step 6) and flagged `native.flags = ["row_split"]`. |
| ING-144 | **Table summary** (MST-066). Each table gets one derived artifact of kind `table_summary`, generator kind `algorithm`, built without a model from the caption, header, shape (rows and columns) and first `ingest.tables.summary_rows` (3 `[CAL]`) body rows. Its text is fixed, so the same table always gives the same summary: the caption when there is one; the line `Table: <rows> rows, <columns> columns.`; the line `Columns: ` followed by the header cells joined with `, `; then the first body rows in the form of ING-141. It has a `support` link to every row-group chunk of the table (DAT-148); its text is never placed in a chunk's `text`. LLM-written summaries are spec 04's (Tier 3). |
| ING-145 | The hand-off to spec 04 includes the summary, so it is keyword-indexed and embedded and returned only as `derived` with grounding (DAT-144). |
| ING-146 | Without layout analysis, a PDF's table text is ordinary paragraphs: no grid, no `table_id`, no row-group chunks, no summary. |
| ING-147 | A spreadsheet sheet without a named table is one table covering its used range; the sheet name is the first heading-path entry. |

### 9.3 Figures, OCR, formulas

| ID | Requirement |
|---|---|
| ING-150 | With `figures_extract` on, each figure stores its crop (layout box or PDFium image object; spec 02 holds the file), page, box and caption, and produces a **figure chunk** (MST-065): block type `figure`, `text` equal to the caption already in the extracted text (empty when there is none), and the figure's region in its placement. An empty-text chunk has `char_start = char_end` at the figure's position. |
| ING-151 | A figure description is a derived artifact of kind `figure_description`, generator kind `llm` or `local_model`, with a `support` link to the figure chunk, so an uncaptioned figure is grounded too. It is returned only as `derived`. |
| ING-152 | **OCR.** A page with no text layer (ING-115) is rendered and read by the OCR engine when `ocr` is `auto` or `force` and the extra is installed. OCR lines become blocks with `source_kind = ocr`, `ocr_confidence` and line boxes as regions; placements carry `native.ocr = true` and `native.ocr_confidence` (chunk mean). Lines below `ingest.ocr.min_confidence` (0.5 `[CAL]`) are kept and flagged `low_ocr_confidence` in `native.flags`. |
| ING-153 | OCR comes from the `[ocr]` extra alone; the layout extra reads no scanned page without it. Without the OCR extra, a PDF with no text layer yields no extracted text and no chunks. It is recorded as a version with empty text and `parse_status = no_text`; the run report names it and says the OCR extra would read it (DAT-122); it appears in `stale_processing` once the extra is installed. A PDF in which some pages have a text layer and others have none (ING-115) keeps the text pages: the version has `parse_status = partial`, the run report gives the count of unread pages, and it too appears in `stale_processing` once the extra is installed. Image files are skipped (`needs_ocr_extra`). |
| ING-154 | A formula block keeps its LaTeX in `text`, is never split inside, and has `kind = formula`. Without a formula-providing parser the formula is whatever text the base parser read. |

## 10. Metadata

### 10.1 Date candidates

Every date found is stored (DAT-090); spec 08 chooses. Confidence is set here on a 0 to 1 scale, all values `[CAL]`; spec 08 treats 0.7 and above as usable for recency.

| Kind | Where found | Confidence |
|---|---|---|
| `frontmatter` | Markdown front matter `date`, `created`, `updated`, `modified` | 0.95 |
| `header_date` | Email `Date` header | 0.95 |
| `embedded_created`, `embedded_modified` | PDF Info and XMP; Office core properties, read from the part the package relationship of type `.../metadata/core-properties` in `_rels/.rels` names, else from `docProps/core.xml` (CH-123); EPUB `dc:date`; HTML `<meta>` (`article:published_time`, `date`) and JSON-LD `datePublished`, `dateModified`; notebook metadata | 0.8 |
| `body_mention` | `dateparser` (BSD-3-Clause) over the first `ingest.dates.body_scan_chars` (20,000 `[CAL]`) characters: labeled ("last updated", "effective", "revised", "as of", "date") 0.7; bare date in the first 2,000 characters 0.4; other 0.2; ambiguous day-month order minus 0.2, never below 0.2 (CH-113), while ING-161's 0.1 still applies to an implausible date (CH-120) | 0.2 to 0.7 |
| `git_first`, `git_last` | The one `git log` pass (ING-085): clean tracked file 0.7; `git_last` of a `vcs_dirty` file 0.3; `git_first` when history was cut at the commit limit 0.3 | 0.3 to 0.7 |
| `http_last_modified` | Response header; 0.6, or 0.3 within 60 s of fetch time | 0.3 to 0.6 |
| `fs_mtime`, `fs_birth` | `stat`; birth time via `st_birthtime` where available | 0.4, 0.3 |

| ID | Requirement |
|---|---|
| ING-160 | Each candidate stores `kind`, `value`, `precision`, `found_in`, `raw_text`, offsets (body mentions), `confidence`, and `extractor` with version (spec 01, section 3). At most `ingest.dates.body_max_candidates` (10 `[CAL]`) body mentions are kept per version, highest confidence first. Date-only values carry no time zone; date-times are UTC. **Reading a date** (CH-120). Dates are read relative to the ingestion time, never the clock, and a date never takes a part from the ingestion time (DAT-003). A relative expression (`today`, `2 days ago`) is not a date. A text from a parser or the body gives a date only when it states its year (four digits standing alone, or a numeric day-month-year with a two-digit year, read as the latest such year not after the ingestion time) and every part its precision shows: year, month and day (precision `day`, or `datetime` with a time); a year and a month and nothing else (`month`); or a year alone with nothing else in the text that reads as a day or a time (`year`). So `March 12`, a quarter (`Q3 2021`), a month and a time without a day (`December 2021 10:00`), a year with a time (`2021 at 5pm`, `noon 2021`) and a year with a weekday (`Thursday 2021`) give no candidate, while `March 2021` and `Thursday March 2021` give `2021-03`, and `2021` and `in 2021` give `2021`. A parser's text that gives no date is counted as `date_unparsed`. A PDF date is `D:YYYY` with every later part optional; its zone is `Z` (optionally followed by `00'00'`, `00'00`, `00'`, `00` or `'`) or `+HH'mm'` or `-HH'mm'`. A body date or date-time that the `ingest.dates.body_scan_chars` limit cuts gives no candidate. **Extractor** (DAT-092). A candidate found in the parse (a parser's date or a body mention) has the extractor `<parser name>@<parser version>/metadata@1/dateparser@<version>`; `fs_mtime` and `fs_birth` have `metadata@1` (CH-120). |
| ING-161 | A date before 1980 `[CAL]` or later than one day after ingestion (a month or year value from its first day; exactly one day after is not later), and known defaults (1970-01-01, 1601-01-01, 1980-01-01), are stored with confidence 0.1 `[CAL]`. A default is a date-only value equal to one of them, or a date-time that falls on one in some zone from UTC-12 to UTC+14 (in UTC: on that date, or up to 12 hours into the next); a year or month value is never a default (CH-120). Re-extraction under a new parser version adds candidates, told apart by `extractor` (ING-160), and never edits old ones (DAT-092). |

### 10.2 Title, author, language

| ID | Requirement |
|---|---|
| ING-170 | Title is the first usable of: PDF Info title, Office core title (the core part found as section 10.1 says; CH-123), front-matter `title`, HTML `<title>` or `og:title`, email Subject, the first usable level-1 heading (each in document order; CH-122), the first non-empty line of up to 120 characters `[CAL]`, the file name without extension. The line source reads the first non-empty line after any front matter, in formats other than code and structured data (`json`, `yaml`, `xml`, `csv`); a longer first line is skipped and no later line is tried (CH-114). Each value before the file name is taken with runs of white space collapsed to one space; the file name is taken as it is, without either check (CH-122). Which values are not usable is listed below the table (CH-114, CH-122). Author is the first of: Info author, core creator, front-matter `author`, email From; else null. |
| ING-172 | Language is detected with `py3langid` (BSD-3) on the first 5,000 characters `[CAL]` of prose and stored as ISO 639-1 when normalized probability is at least 0.5 `[CAL]` and the text has at least 200 characters `[CAL]`; else null. Code and structured data have null language (a code file's programming language is `native.language`). The language does not select sentence-splitter rules: one rule set serves every language, so an edit that changes a document's detected language moves no boundary in a section nobody edited (ING-201; CH-097). `ingest.language.detect` switches detection off (CH-100). |

**Unusable titles** (ING-170). A value is not usable when it, compared without regard to case (CH-114, CH-122):

- is empty or has no letter or digit;
- begins with a tool string: `Microsoft` followed by `Word`, `Excel`, `PowerPoint`, `Publisher`, `Visio` or `Outlook` and a hyphen;
- is a placeholder: `Untitled` or `Untitled document`, alone or followed by a number (`Untitled document 2`);
- ends in a document-file extension: those of ING-117's formats other than code (`code:*`) and structured data (`json`, `yaml`, `xml`), and `.doc`, `.dot`, `.ppt`, `.xls`, `.odt`, `.ods`, `.odp`, `.pages`, `.key`, `.numbers`, `.tmp`. So `Learning Node.js`, `Using config.yaml` and `web.xml` are usable, while `x.pdf`, `Quarterly Report v2.docx`, `notes.md`, `d.csv` and `scan.jpg` are not.

### 10.3 Authority, scope, tags

| ID | Requirement |
|---|---|
| ING-180 | The metadata step calls spec 08's authority-rule evaluator (CFL-111) with source address, relative path, file type and document metadata (front matter, Office and PDF properties) and stores the class on the source. Reclassification is spec 08's (CFL-113) and needs no re-parse. |
| ING-181 | **Scope hints** (MST-202) are stored on the source version as key to value and origin; keys are `conflicts.scope_keys` plus user labels. Sources, strongest first: (1) document metadata keys named in `ingest.scope.metadata_keys` or equal to a scope key (origin `metadata`); (2) `ingest.scope.path_rules` over the relative path (origin `path`); (3) the exact git tag at `HEAD` as `version` when `ingest.scope.use_git_tag` (origin `vcs`). A stronger source wins per key, and among path rules the first in list order that gives a key wins (CH-111). A path rule (below the table) gives no hint when it does not apply, and a rule that cannot apply is counted and skipped; the document goes on (CH-118). Facts true of the whole corpus are not stored on versions: they are spec 08's `conflicts.scope_defaults`, applied at query time (CFL-015). Extraction is a pure function of its inputs with no model call (CFL-019). |
| ING-183 | **Tags** come from, in this order: the `ingest` call, the root's `tags`, `ingest.tags.path_rules`, and the document's `tags` and `keywords` properties (front matter's `tags` and `keywords`, the Office core property `keywords`, HTML `<meta name="keywords">`, EPUB `dc:subject`; CH-119). A tag rule is a table whose only fields are `glob`, matched as a path rule's `glob` (ING-181), and `tags`, a list of text or one text; one text, here and in a property, is split at `,` and `;`, and items of a list that are not text are ignored (CH-119). A rule with another field, a `glob` that is not text or `tags` that are neither text nor a list of text (a TOML date or time included) is an invalid value of the key, refused as the table below says. A rule without a `glob` or without `tags` is accepted at write, and at extraction is skipped and counted as `tag_rule` (CH-112, CH-119). Each tag is lowercased, trimmed and cut to 64 characters `[CAL]`, and appears once, at its first place. A document has at most 50 tags `[CAL]` over the merged list: the first 50 in the order above, so manual tags come first (CH-119). Manual tags (call and root, as they stand after the cap) are kept on the source and given back as the call's tags at the next version, so they persist across versions; rule and property tags are recomputed per version (CH-119). |
| ING-184 | Author, title, language and the document-property map are stored on the source version (interface dependency, section 22). |

**Path rules** (ING-181; CH-111, CH-118). An entry of `ingest.scope.path_rules` is a table with these fields, all text:

| Field | Meaning |
|---|---|
| `glob` | Matched against the whole relative path: `/` separators, `*` also matching `/`, case-sensitive whatever the root's case rule (ING-019); the path is the recorded relative path as found on disk. |
| `regex` | Searched for anywhere in the relative path (a search, not a match from the start), case-sensitive unless the pattern sets a flag. |
| `key` | The scope key the rule gives. |
| `value` | The value. In a rule with no `regex` it is used as written. In a rule with a `regex` it is a replacement template of Python's `re` module: captures are `\g<name>` or `\1`, `\\` gives one backslash, and other escapes are those of `re` (`\n` is a line break). The value is not trimmed. |

A rule has a `glob`, a `regex` or both, and applies when each it has matches. `regex = 'docs/v(?P<version>[0-9.]+)/'`, `key = 'version'`, `value = '\g<version>'` gives `version`. A rule whose `value` comes out empty gives no hint.

**The regex limit.** A path rule's `regex` runs in the worker over every relative path at every sync, so it is held to these limits, checked in this order; a regex that breaks more than one is refused for the first:

1. SEC-065's check: no repeat of varying count inside a repeat whose maximum is above 1, and no alternation of more than single characters under such a repeat.
2. At most one repeat whose count can vary: `*`, `+`, `?`, `{n,}` or `{n,m}` with m greater than n, greedy, lazy or possessive, counted wherever it sits (groups, alternations, lookarounds, conditionals, atomic groups). A fixed count `{n}` or `{n,n}` is not counted (the owner's choice; CH-118).
3. The alternation groups allow at most 4 ways together `[CAL]`: the product of their branch counts, counted wherever a group sits (inside groups, lookarounds, atomic groups, a `?` or another alternation). An alternation of single characters, or one whose branches share their first character and differ in one character after it, is read as a character class and is no group; a conditional `(?(1)a|b)` is not counted. So `^(docs|notes)/[^/]+\.md$` (2 ways) and `^(docs|notes|guides|api)/` (4) are accepted; `^(docs|notes|guides|api|blog)/` (5) and three two-way groups (8) are refused.

With one varying repeat and at most 4 ways, matching a path costs time at most linear in the path length times that repeat's span times the ways (the worst cases measured took 0.17 to 0.26 s at 4,096 characters; CH-118). Most rules need no regex: use a `glob` rule, one `[^/]+` to capture a path segment, or separate rules for more alternatives.

**Refused at write and at load** (CH-118, CH-119). A value of `ingest.scope.path_rules` or `ingest.tags.path_rules` holding a refused entry is an invalid value of the key. A write of it on any layer is refused with `CFG_VALUE_INVALID` (CFG-121), message `The value for <key> is not valid.`, never echoing the value (CFG-123); a layer holding it at load is handled as CFG-110 states, so that layer's whole list is ignored and the layer below supplies the key. Each refusal's `detail.expected` says what is wrong:

| Key | Entry refused | `detail.expected` |
|---|---|---|
| both | not a table | `list of values` |
| `ingest.scope.path_rules` | a field other than `glob`, `regex`, `key`, `value` | `list of tables whose only fields are glob, regex, key and value, each text` |
| `ingest.scope.path_rules` | a field that is not text | `list of tables whose <field> is text` |
| `ingest.scope.path_rules` | a `regex` that does not compile, or nests or counts past what `re` holds | `list of tables whose regex compiles` |
| `ingest.scope.path_rules` | limit 1 | `list of tables whose regex has no repeat of varying count inside a repeat and no alternation under a repeat; spell the group out or use a character class` |
| `ingest.scope.path_rules` | limit 2 | `list of tables whose regex has at most one repeat whose count can vary (*, +, ?, {n,} or {n,m}; a fixed count {n} is not counted); use a glob rule instead, or match a path segment with one [^/]+` |
| `ingest.scope.path_rules` | limit 3 | `list of tables whose regex's alternation groups (a\|b) allow at most 4 ways together (the product of their branch counts); use a glob rule or separate rules instead` |
| `ingest.tags.path_rules` | a field other than `glob` and `tags` | `list of tables whose only fields are glob (text) and tags (a list of text or one text)` |
| `ingest.tags.path_rules` | a `glob` that is not text (a TOML date-time included) | `list of tables whose glob is text` |
| `ingest.tags.path_rules` | `tags` that is neither text nor a list of text (a TOML date or time, or a list holding one) | `list of tables whose tags is a list of text or one text` |

**Skipped at extraction** (CH-118). A scope rule with no `key` or an empty one, no `value`, neither `glob` nor `regex`, or a `value` its `regex` cannot expand (a capture the regex lacks, an escape `re` does not accept, such as `C:\docs`) gives no hint. A tag rule without a `glob` or without `tags` gives no tag. Each such rule is counted once per document in the metadata step's failure counts (`scope_rule`, `tag_rule`), which the run report sums (ING-294); the document goes on.

## 11. Chunking

Evidence: recall is flat across sizes while precision rises as chunks shrink; overlap rarely helps; semantic chunking is not worth its cost; structure-aware chunking is competitive (research 04, section 4.1). Defaults are in section 20.

Algorithm (input: the ordered, masked blocks of one version).

1. **Count.** Count tokens with the corpus's sizing tokenizer (`tokenizers` file shipped with the model; nothing downloaded). A count leaves out the tokenizer's special tokens and ignores any truncation or padding stored in its file (CH-090). A corpus created when no tokenizer file was on disk has the `chars4` counter (code points divided by 4, rounded up; CH-090) as its sizing tokenizer for life (MST-127, MOD-075). If a corpus's recorded tokenizer cannot be opened on this machine, ingestion into it refuses with `ING_TOKENIZER_MISSING`, whose `detail.reason` says why, and never substitutes another counter (CH-091): `absent`, no file at `<models dir>/<name>/tokenizer.json`, a folder in its place, or a file in place of a folder of the name (an imported corpus, OPS-136); `hash_mismatch`, the file's SHA-256 is not the one the fact records; `unreadable`, the bytes are the recorded ones but `tokenizers` cannot parse them, its internal panic on a damaged file included; `invalid_fact`, the recorded fact is not `chars4` or `<name>@<64 lowercase hex>`, or its name is outside MOD-075's name form. The message of the first three names the tokenizer and the download into its folder; `invalid_fact` names no download, since no file can stand for the recorded value, and its hint asks to create the corpus again or import it again from its export (CH-091). An operating-system error while reading the file (permission denied, an I/O error), or a memory error while loading it, is not a fault of the file and is not this code: it propagates unchanged as an unexpected error (API-006), with no fallback (CH-091).
2. **Sections.** A chunking section is the run of blocks from one heading block up to the next heading block of any level. Section 0 holds the blocks before the first heading. Nesting is carried by `heading_path`, not by sections.
3. **Units.** Within a section: each `table` block is a table unit, each `code` block a code unit, each `figure` block a figure unit, each `formula` block an indivisible unit; the rest are text atoms (a paragraph; a whole list when it fits the target, otherwise one list item).
4. **Heading line.** A section's heading block joins its first text atom. If the section's first unit is a table, code, figure or formula, or the section has no text, the heading is its own chunk (block type `heading`).
5. **Pack text.** Add atoms in order to the open chunk while the total stays at or below the target; otherwise close it and open a new one. A chunk never spans two sections and never contains a special unit. Packing restarts at each section.
6. **Oversize atoms.** An atom above the hard maximum is split at sentence boundaries, then at whitespace, then between characters; pieces are packed to the target. The sentence splitter is the one `ingest.chunk.sentence_splitter` names: by default the built-in rule-based splitter with one abbreviation list for every language, or `pysbd` when that extra is installed and chosen, run with language `en` for every document (CH-100). In the built-in splitter, `。`, `！` and `？` end a sentence in every text, whatever its language (CH-100). While the extra is absent, a choice of `pysbd` runs the built-in splitter, `chunker_version` hashes `builtin`, and ING-132's notice is added (CH-097). With `overlap_tokens` above 0, whole sentences up to that many tokens repeat at the start of the next piece, inside oversize splits only. Spec 04 also uses this splitter, for the sentence nodes of the entity graph (TIR-150).
7. **Small tails.** The last chunk of a run of text chunks (before a special unit or at the section's end) merges into the previous chunk of that run when it is below the minimum and the result stays within the hard maximum (CH-097).
8. **Special units.** Tables become row-group chunks (ING-142) and a summary (ING-144); code units follow section 12; figure units become one chunk (ING-150); formula units one chunk each.
9. **Whole units.** A code or figure unit that fits the hard maximum is one chunk, even above the target. A table is the exception: its rows pack to the target, as ING-142 says.
10. **Emit.** Set `text` as the exact extracted-text span from the first block's start to the last block's end (DAT-010), `heading_path`, `block_type` (the unit's kind for a special unit: `table`, `code`, `figure`, `formula` or `heading`; `list` for a text chunk made only of list items; `paragraph` for any other text chunk), placement fields (offsets, lines, pages, regions, `table_id`, `figure_id`, `cell_range`, `symbol_path`, byte range, `native`), `occurrence` (earlier chunks in the source with the same text and heading path) and the index header (ING-142, ING-241). Link `prev` and `next` in document order; `parent_chunk_id` is the first chunk of the chunk's section (null on that chunk itself) and, for a row-group chunk, the table's first row-group chunk.
11. **Identity.** Compute `chunk_id` (master section 5). A chunk whose id already exists keeps its row and gets a new placement (MST-062).

| ID | Requirement |
|---|---|
| ING-200 | Chunking follows these 11 steps: fixture documents produce the expected chunk boundaries. It is deterministic (ING-105) and runs for every tier, T0 included (MST-011). |
| ING-201 | Boundaries depend only on a section's content, not its position in the document. Editing one section changes chunk identifiers in that section only. |
| ING-202 | No chunk exceeds `ingest.chunk.max_tokens` as counted by the sizing tokenizer, except an indivisible unit, flagged `native.flags = ["oversize"]`. |
| ING-203 | The heading path is not part of `text`; spec 04 prepends it to index text (MST-064). A heading line inside a section's first chunk stays in `text` (step 4). Chunk size is measured on `text` only. |
| ING-204 | **Chunk-size settings.** `ingest.chunk.target_tokens` and `ingest.tables.wide_columns` are at least 1; a write of a smaller value is refused with `CFG_VALUE_INVALID`, and at load such a value is ignored as CFG-110 says. Cross-key rule (spec 12, CFG-103): `ingest.chunk.min_tokens` ≤ `ingest.chunk.target_tokens` ≤ `ingest.chunk.max_tokens`, evaluated on the effective values. A write of any of the three keys that would break it is refused with `CFG_VALUE_INVALID` and nothing is written. At load, when the effective values break it, the values of all three keys from the highest layer that sets any of them are ignored, each key that layer sets with notice `CFG_KEY_IGNORED`, reason `invalid_value`, and the layers below supply them; if the values still break the rule, the same is done with the next layer down that sets any of them, and the built-in defaults keep it (CH-100). Test, through spec 12's file write path: writing each of the three keys alone so that the rule breaks is refused with `CFG_VALUE_INVALID` and the file is unchanged; `target_tokens` or `wide_columns` written as 0 is refused; a valid triple is accepted; at load, a corpus layer setting only `max_tokens` below the user layer's `target_tokens` has its `max_tokens` ignored with one `CFG_KEY_IGNORED` notice, reason `invalid_value`, while the user layer's values apply; when the user layer breaks the rule too, its values are ignored in turn and the defaults apply (CH-100). |
| ING-207 | **Chunker version.** `chunker_name` is `structure`; `chunker_version` is `<major>.<minor>+<8 hex>`, the hex hashing the effective chunk settings (target, maximum, minimum, overlap, tokenizer id, splitter, code settings). Any algorithm change in this section raises the number. The version is part of `chunk_id` and of the processing fingerprint. |
| ING-208 | A changed chunker version marks the corpus's chunks stale (MST-121). Nothing is re-chunked until a sync with `reprocess` (ING-045). Re-chunking applies spec 01 section 9 with the version as both old and new: unchanged ids keep rows, vectors and artifacts; lost chunks leave the indexes and stale their dependents. |

## 12. Code chunking (D-006)

Syntax-aware chunking with file and line attribution. No symbol table, call graph or import graph; identifiers are ordinary text.

**Bundled grammars** (15, individual MIT wheels, offline): Python, JavaScript, TypeScript, TSX, Java, C, C++, C#, Go, Rust, Ruby, PHP, Bash, SQL, Kotlin. Their wheels on PyPI are `tree-sitter-<language>`, with `tree-sitter-c-sharp` for C#; TSX is in `tree-sitter-typescript` and the PHP variants in `tree-sitter-php` (ING-246, CH-066). The all-in-one grammar pack is only the `[codepack]` extra because it downloads grammars at first use, which fails offline (research 04, section 4.4, risk 6).

Algorithm per code file.

1. Parse with the file's grammar. If error nodes cover more than `ingest.code.max_error_fraction` (0.3 `[CAL]`) of the bytes, or no grammar exists, use the fallback (ING-243).
2. Take the root's children as units. Comments and decorators directly above a definition belong to it. Imports and top-level statements before the first definition form a **prelude** unit.
3. A definition (function, method, class, interface, struct, impl) at most the hard maximum is one chunk.
4. A larger definition is split by recursing into its children (a class's methods; a function's statements). The enclosing signature, from the definition's start through the opening of its body, becomes the index header (ING-241), not part of the chunks' `text`.
5. Merge consecutive small sibling units while the total stays at or below the target. Never merge across a definition larger than the target.
6. A single statement above the hard maximum is split at line boundaries, then by section 11 step 6.
7. Record per chunk `symbol_path` (for example `Class.method`), line range, byte range and language.

| ID | Requirement |
|---|---|
| ING-240 | A function or class that fits the hard maximum is never split. Unrelated definitions merge only when both are small (steps 3 and 5). |
| ING-241 | **Signature as context.** When a definition is split, every piece but the first gets an index header holding the enclosing signatures and symbol path. It is index text only and is never quoted (MST-064). |
| ING-242 | Each code chunk records file path (the source's canonical path), repository-relative path (origin record, when in a work tree), line range, byte range, `symbol_path`, language (`native.language`) and, for git files, the commit (origin record). Ranges satisfy DAT-010 and DAT-103. |
| ING-243 | **Fallback** for unsupported languages, failed parses and error-heavy files: pack at blank-line boundaries to the target size (section 11, steps 5 to 7); `symbol_path` null. |
| ING-244 | A code chunk's `heading_path` is empty. Its retrieval context is the index header: relative path, symbol path, enclosing signature. |
| ING-245 | A file with a line over 10,000 characters `[CAL]` is skipped as generated or minified, reason `generated`. |
| ING-246 | Each of the 15 bundled grammars has a wheel for Windows x64, macOS arm64 and Linux x64 and arm64 on Python 3.12 and 3.13, and loads in the locked `tree-sitter`; a test loads all 15 on every system (CH-066). The code chunker never downloads a grammar. A missing grammar uses the fallback and adds a `notices` entry naming the language and the extra. |

## 13. Hand-off to indexing

| ID | Requirement |
|---|---|
| ING-250 | In the step 8 transaction ingestion calls spec 04's indexing entry point with the added and removed chunk identifiers, and in `changed` each kept chunk whose incoming index header differs from the stored one (spec 04, section 2.4); it writes keyword rows for the corpus's enabled switches (`index.lexical`). A document is keyword-searchable when its transaction commits. |
| ING-251 | Ingestion enqueues jobs and never runs them inline. (1) **Re-embed marks.** A kept chunk whose index header changes is marked for re-embedding inside the document's transaction by `index_changes` (spec 04, TIR-025 and TIR-063; spec 02, section 5, Re-embed marks), not after commit, so a crash after the commit loses no mark. (2) **The end-of-run `embed` job.** While `index.dense` is on, at the end of the run the lease holder runs spec 04's write step (section 5.3) for each space whose `state` is `active` or `building`. It writes one `embed` job, bounded to the chunks and marks present when it is written, when the space has chunks wanting a vector (STO-105) or marked chunks and no `embed` job for it is `queued` or `paused` with no `cancel` pending; a `running` job does not count, as it takes no work beyond its bound. Its estimate is the count of distinct chunks and artifacts within its bound that want a vector or are marked, each once, times the space's stored time per chunk (MOD-064, TIR-061), and the job takes no more ids than that count (spec 04, 5.3, Bounded jobs; CH-057). Its class is `free` when the estimate is at most 5 minutes `[CAL]`, otherwise `cpu-heavy`, which asks through TIR-007 before the job is written (D-092); the run's report carries the notice of spec 04's step 4. The final check and the write run in one fenced transaction (`enqueue_in`, STO-160), so a run resumed after a crash writes no second job while the first is `queued` or `paused` (CH-057). With `index.dense` off no `embed` job is written. Until a chunk is re-embedded its old vector keeps serving (TIR-063). Marks left by a run that failed or was cancelled, or by a cancelled or failed `embed` job, wait for the next run's write step (CH-056). (3) After commit: `figure_describe` (ING-133), and only where the corpus's switches are `eager`, the higher-tier jobs spec 04 names, subject to consent. Lazy switches enqueue nothing. |
| ING-252 | The hand-off per chunk is `chunk_id` and its index header (null when none). It also lists new `table_summary` and `figure_description` artifacts to index. Spec 04 builds index text from heading path, index header, any context prefix and `text`. |
| ING-253 | Chunks with and without vectors, and chunks marked for re-embedding, are reported to `corpus_info` and `status` from `coverage` (STO-105), so a half-embedded corpus and stale vectors are visible (D-022). When some chunks want a vector or are marked and no `embed` job of the space is `queued`, `running` or `paused`, `status` adds the hint that a `sync` writes the job (ING-251 (2); CH-056). When a `paused` `embed` job of the space is present and more chunks want a vector or are marked than it will take (those outside its bound or beyond its `count`, spec 04, 5.3), `status` names that job and says the work waits until it is resumed or cancelled (CH-057). Tests: with wanting chunks and no `embed` job the hint is shown, and with a `queued` one it is not; with a `paused` job and a chunk committed after it was written, `status` names the job (CH-057). |
| ING-254 | A chunk present in the previous version keeps its identifier (MST-062) and so its vectors and derived artifacts (DAT-162). Only new chunk identifiers are queued, plus a kept chunk whose index text changed (TIR-063). |

## 14. Updates and deletions

| ID | Requirement |
|---|---|
| ING-270 | A `changed` file creates a new version and runs steps 2 to 9. The commit transaction writes chunks (existing ids get only a new placement), makes the new version `current` and the old `superseded`, removes chunks absent from every searchable version from all indexes, runs change propagation (spec 01 section 9), writes the ledger event and raises the index epoch (MST-123). |
| ING-271 | If steps 2 to 7 fail for a changed file, the old version stays `current`, the failure goes to the dead-letter list, and verification reports the live file `stale` (spec 01 section 11). |
| ING-272 | A `removed` file sets version and source `removed`, removes chunks no other searchable version needs from the indexes, and propagates (DAT-081). The stored original stays until the version expires (DAT-077); `originals_purge` (spec 13) frees space sooner. |
| ING-273 | When `history_searchable` is true, a superseded version's chunks stay in the indexes and the version stays `searchable` (DAT-074). Ingestion sets nothing else. |
| ING-274 | At the end of each run the record step evaluates expiry (DAT-076) for every source the run visited, unchanged ones included, and runs the full pass when it is due. The **full pass** runs DAT-076 over every source; it is due when the last one, whose time the corpus database records, is more than a day `[CAL]` old. The daily pass is a job of kind `expiry_pass` (cost class `free`, priority `background`), which runs the full pass, records the pass time (`corpus_meta.last_expiry_pass`, spec 02) and enqueues its successor with `not_before` one day `[CAL]` later. The process holding the worker lease enqueues an `expiry_pass` job when the full pass is due and none is queued: the server's start and `retrellys worker` register this check in the lease's `on_acquire` hook list (`WorkerLease.on_acquire`, spec 02). |
| ING-275 | An unchanged file produces no ledger event, new version or new chunk identifier (DAT-257). |

## 15. Job behaviour and the run report

| ID | Requirement |
|---|---|
| ING-290 | `ingest` and `sync` return a job ID at once (MST-035). Cost class is `free`, or `cpu-heavy` when the estimate exceeds 5 minutes `[CAL]`. The estimate uses the previous run's bytes per second (ING-032) or, on a first run, the bytes to read and the embedding rate of the hardware timing results (MOD-064); for a `cpu-heavy` run the result states the estimate and the caller may start the job `deferred` (state `paused`) or cancel it. **Consent** (D-092; CH-058). A `cpu-heavy` run asks before its job is written, as spec 13 section 4, step 7 says for a new job: the start operation fixes the `job_id` (STO-160), then calls `request_consent` outside any transaction with the estimate, `origin = user_call` (`system` when the plugin starts the run) and `mode = one_off` (OPS-020), then writes the job through STO-160 with the answer. `approved_told` (an estimate within `budgets.consent.cpu_heavy_ask_minutes`) or an elicited `approved` gives a `queued` job, or `paused` with `deferred` when the caller asked for that, carrying the answer's `consent_ref` when it has one. `pending` gives a job `paused` with `needs_consent`, `wait_for = 'cost'` and the `approval_id`, and the result carries `OPS_APPROVAL_PENDING`; it runs after `retrellys approve` (OPS-089). After writing a `pending` job the start reads its request once more, as spec 04 section 5.3's write step does at its step 6, so a request decided before the job existed reaches it. `refused` writes no job and returns `OPS_CONSENT_DECLINED`. A `free` run asks nothing. MST-035 holds: the job ID is fixed before the request and returned whenever a job is written, and the call waits for no work, only, on a host that elicits, for the person's answer (spec 13 section 4, step 6). Tests, with a fake consent gate: a first run estimated at 10 minutes asks once and is `queued` with the estimate stated; one estimated at 2 hours on a host without elicitation returns the job ID of a job `paused` with `consent`, `wait_for = cost` and the request's `approval_id`; a refusal writes no job; a `free` run makes no request. |
| ING-291 | The unit of work and checkpoint is one document (MST-092). Killing the job loses at most the documents in progress. The worker lease rules of MST-032 apply. |
| ING-292 | A document failing for a transient cause (a locked file, a permission or I/O error while reading the file, a fetch error) is retried up to `ingest.retries` (2 `[CAL]`) times, each retry re-queueing it to the end of the run, not retrying at once; after the retries it fails with `ING_FILE_UNREADABLE` (or `ING_URL_FETCH_FAILED` for a fetch). ING-063's one re-queue uses the same end-of-run queue and does not count against `ingest.retries`. A deterministic cause (parse failure, unsupported content) is not retried. The document then enters the dead-letter list with address, step, error code, message, attempts and time, and the run continues (MST-042). |
| ING-293 | A failed document never changes its source's current version and never leaves partial chunks (ING-003). |
| ING-294 | The **run report** (MST-093) holds: counts per class and skip reason; per step counts, bytes and timings; documents per parser and version; tables, figures, OCR pages and formulas handled; secrets per rule; chunks created, reused and removed; chunks queued for embedding; failed origin lookups; the metadata step's failure counts per kind summed over the run (`date_unparsed`, `dateparser`, `langid`, `scope_rule`, `tag_rule`; CH-118); PDFs with no text layer; the dead-letter list; effective toggles; tokens and cost (zero for the base pipeline). |
| ING-295 | Ingestion's stage events (MST-110), stage names `discover`, `acquire`, `scan`, `parse`, `special`, `metadata`, `chunk`, `index`, `record`, are kept per batch. A batch is the documents of one record checkpoint (`record:<b>`, every 50 `[CAL]` documents). Its per-document stage spans, the start and end time of each stage for each document of the batch, are written in that checkpoint's detail (STO-162), so ING-001's order is observable per document. A span holds only what the process writing the checkpoint observed: a stage that ran in an earlier process, such as a document's `acquire` or `parse` before a crash and resume (ING-002), is omitted from the batch's spans and aggregates. The final run report (STO-168) holds, as `events`, per-batch aggregates for every batch (per stage: document count, total and maximum time) with the fields of MST-110 that apply, and the per-document spans of only the last 20 `[CAL]` batches; the runner reads the details before `finish` (STO-168). Each event is also logged at debug. ING-001's test reads the spans from the checkpoint detail of a running or stopped job (`unit_detail`, STO-162), or, for a finished run of at most 20 batches, from the report's spans. |
| ING-296 | Skips and dead-letters log at warning with path and reason; each run logs counts and duration at info; origin lookup failures log at debug (DAT-280). No log line contains a secret value or document text. |
| ING-297 | Each committed document raises the index epoch (MST-123) in its own transaction, so a query during a long run sees a consistent corpus that grows document by document. |

## 16. Keeping a corpus current

| ID | Requirement |
|---|---|
| ING-310 | Sync is on demand (`sync` tool, CLI). Nothing syncs a corpus in the background unless the user enabled watching or scheduled refresh. |
| ING-311 | **Session-start check.** `staleness_check(corpus)` compares size and `mtime_ns` of every active file source with the ledger and walks each folder root for unknown files, within `ingest.refresh.startup_check_budget_ms` (1,500 `[CAL]`). It returns counts `changed_probably`, `missing`, `new`, `unchecked` (budget reached), `unavailable_roots`, and for git roots whether `HEAD` moved. It hashes, parses, fetches and writes nothing and never starts a sync. Spec 11's hook and spec 13's `status` call it. |
| ING-312 | **Folder watching** (`ingest.watch.enabled`, false per corpus) uses `watchfiles` (MIT) and runs only in the process holding the corpus's worker lease. Events are debounced (`ingest.watch.debounce_ms`, 2000 `[CAL]`) and trigger a sync of the touched paths. Watchers are hints and scans are truth (research 04, section 9.5): a full sync runs at lease start and every `ingest.watch.reconcile_minutes` (60 `[CAL]`). |
| ING-313 | When the watch limit is hit (Linux inotify default about 8,192 watches, `[LIT]` research 04, section 9.5) or events are unreliable, watching falls back to polling every `ingest.watch.poll_seconds` (30 `[CAL]`) and `status` says so. |
| ING-314 | **Scheduled refresh** (`ingest.schedule.interval_minutes`, 0 = off) enqueues a sync when the interval has passed, checked by the lease holder at start and once a minute. With no daemon (MST-020), changes made while no process runs are found by the session-start check or the next sync. `retrellys worker` keeps scheduling running without an agent. |
| ING-315 | Watching and scheduled refresh arrive in milestone M7, use the same sync algorithm and write the same run reports as a manual sync. |

## 17. Known limits

| ID | Requirement |
|---|---|
| ING-330 | Word files have no page numbers (DAT-120); PowerPoint, Excel, EPUB and HTML have none either (DAT-121). Multi-column PDF pages in the base parser may read across columns. |
| ING-331 | A PDF with no outline gets its heading path from font-size heuristics unless layout analysis is enabled (DAT-123). The base install cannot read scanned pages or image files (DAT-122, ING-153). |
| ING-333 | Legacy `.doc`, `.xls`, `.ppt`, password-protected files and archives are skipped with the reasons of ING-022. From Office files the base parsers read what section 8.3 lists. They do not read footnotes, text boxes or comments of Word files, legacy comments of PowerPoint files, or cell comments and drawing text boxes of Excel files: a fixture holding each shows its text absent from the extracted text. Headers, footers and endnotes of Word files are other parts and are not read either, each shown absent by a fixture (CH-123). PowerPoint's modern threaded comments are other parts too and are not read; no fixture holds one. A PowerPoint text box is an ordinary shape, and its text is read as shape text (section 8.3) (CH-115). Hidden content of each format is dropped as ING-095 says. |
| ING-334 | PDF tables need layout analysis (ING-146). Charts are not interpreted. Notebook outputs, images in documents, audio and video are not ingested in the base install. URL sources need no login; one URL is one document. |

## 18. Tools

Spec 10 turns these into exact schemas. All four are in the `admin` toolset (MST-130) and return job IDs where work can exceed a few seconds.

**`ingest`** declares source roots and syncs them. Inputs: `corpus`; `sources` (roots as in 3.1); `remember` (default true: keep the roots in `ingest.sources`, each with the `name` it used written out, explicit or default, so a later change of its `path` keeps its name (ING-014; CH-089, CH-091); false ingests once and later syncs do not see them); `dry_run`; `defer`. Names are checked against each other and against the roots in `ingest.sources`: a root given a remembered root's name explicitly, at another path, rebases that root, while an unnamed root whose default name is a remembered root's name at another path is refused and asked for a `name` (ING-014; CH-091). Output: `job_id`, or for a dry run the report of ING-032. Errors: `ING_SOURCE_NOT_FOUND`, `ING_SOURCE_INVALID` (bad pattern, URL scheme or git name; two roots with one name, an unnamed root whose default name is a remembered root's at another path, a remembered root's name with another kind, or a rebase with `remember` false (ING-014; CH-089, CH-091); a `path` that is not valid Unicode (ING-013; CH-091); or a path inside the data home or a corpus directory, ING-017), `ING_UNSUPPORTED_FORMAT`, `ING_FILE_TOO_LARGE`, `ING_NETWORK_DENIED`, `ING_GIT_UNAVAILABLE`, `ING_TOKENIZER_MISSING`, `ING_ROOT_NAME_FIXED`, and spec 07's access errors for a read-only corpus. It writes the audit event `ingest.start` (OPS-097).

**`sync`** compares declared roots with the ledger and processes the difference. Inputs: `corpus`; `roots` (subset by name or path; default all); `dry_run`; `reprocess`; `retry_failed`; `allow_mass_removal`; `force_refetch` (URLs); `defer`. Output: `job_id` or the dry-run report. Errors: `ING_NO_SOURCES`, `ING_TOKENIZER_MISSING`; `ING_MASS_REMOVAL_BLOCKED` is reported per root and is not fatal. It writes the audit event `sync.start`, and `reprocess.start` when it reprocesses; a sync that reprocesses more than `data.snapshots.reprocess_min_docs` documents first calls `request_auto_snapshot(corpus, before_reprocess)` (OPS-097, OPS-156).

**`document_list`** returns the manifest of a corpus. It is read-only and returns no document text. Filters: `status` (`active` default, `removed`, `failed` for current dead-letter entries, `all`); `path_glob`, `uri_prefix`, `title_contains`; `format`, `mimetype`, `language`, `tag`, `authority_class`; size, `ingested_*` and `modified_*` ranges; `has_secret`, `original_state`, `parse_status` (`ok`, `no_text`, `partial`, `failed`), `has_warnings`. `sort` is `uri` (default), `ingested_at`, `size`, `title` or `modified_at`, either direction. `limit` defaults to 100 `[CAL]` (at most 1,000 `[CAL]`) with an opaque `cursor`. Each row: `source_id`, `address` (with version pin), `uri`, `uri_kind`, `title`, `mimetype`, `size_bytes`, first 16 hex of the content hash, `status`, version count, `ingested_at`, `source_modified_at`, `page_count`, chunk count, `tags`, `authority_class`, `language`, `original_state`, `original_has_secret`, `parse_status`, `warnings`, `scope_hints`; a `failed` row carries dead-letter fields instead. The result adds `total_matching`, counts by status and `next_cursor`. Error: `ING_FILTER_INVALID` (a `path_glob` that does not compile, or a range whose minimum is above its maximum; API-018).

**`document_remove`** removes sources from search; it needs approval each call (MST-131). Inputs: `corpus`; one selector form: `source_ids`, `uri_prefix`, `path_glob` or `tag`; `dry_run`. Output: count and paged list of affected sources and, unless a dry run, a `job_id` for propagation: a job of kind `document_remove` (cost class `free`, priority `normal`) whose unit of work is one source. Behavior: DAT-081, marking the sources removed by the user (ING-044). It does not purge originals (use `originals_purge`). Only a dry run pages the affected list with `cursor`; a real call returns the first `limit` rows and the full count, because it removes the whole selection. Errors: `ING_NO_MATCH`, `ING_SELECTOR_INVALID` (no selector, more than one, or a pattern that does not compile; API-018). A real call writes the audit event `document.remove`; one that selects more than `data.snapshots.bulk_removal_pct` of the active sources first calls `request_auto_snapshot(corpus, before_bulk_removal)` (OPS-097, OPS-156).

| ID | Requirement |
|---|---|
| ING-350 | `document_list` pages with a keyset cursor over (sort key, `source_id`), so changes between calls neither repeat nor skip a row that exists throughout. |
| ING-351 | An unfiltered `document_list` on a 100,000-document corpus returns its first page in under 1 s `[CAL]`. |
| ING-352 | Error codes: `ING_SOURCE_NOT_FOUND`, `ING_SOURCE_INVALID`, `ING_NO_SOURCES`, `ING_UNSUPPORTED_FORMAT`, `ING_FILE_TOO_LARGE`, `ING_FILE_UNSTABLE` (retryable), `ING_FILE_UNREADABLE` (retryable: a locked file, a permission or I/O error, recorded after `ingest.retries`, ING-292), `ING_SCAN_FAILED` (the secret scan raised; nothing of the document is stored, ING-094), `ING_DOCUMENT_FAILED` (an unexpected error in a per-document step: the document is dead-lettered and the run goes on (D-037); after 25 `[CAL]` consecutive documents fail with it, the job ends `failed` with it and a hint that names `retry_failed`: the documents already committed stay committed, the re-embed marks it wrote wait for the next `embed` job (ING-251), and a new `sync` skips the documents already committed as unchanged (ING-030) and processes the rest; the documents of the streak are skipped `previously_failed` unless `retry_failed` is set (ING-046). Test: a run whose documents fail with it 25 times in a row after some commits ends `failed` with a hint naming `retry_failed`; a new `sync` writes no new version of a committed document, processes the documents the failed run did not reach, and skips the streak's documents `previously_failed`, which a `sync` with `retry_failed` processes), `ING_PARSE_FAILED`, `ING_PARSE_TIMEOUT`, `ING_FILE_ENCRYPTED` (an encrypted file whose text cannot be read without a password: a parser raises it, for example the PDF parser when PDFium needs a user password, and the document is recorded as skipped `encrypted`, ING-022; CH-116), `ING_URL_CONTENT_TYPE`, `ING_URL_FETCH_FAILED` (retryable), `ING_NETWORK_DENIED`, `ING_GIT_UNAVAILABLE`, `ING_MASS_REMOVAL_BLOCKED`, `ING_NO_MATCH`, `ING_SELECTOR_INVALID`, `ING_FILTER_INVALID`, `ING_TOKENIZER_MISSING`, `ING_ROOT_NAME_FIXED`, `ING_CASE_COLLISION` (a run-report warning, ING-019), `ING_NAME_UNDECODABLE` (a run-report warning, ING-013; CH-091), `ING_GIT_FALLBACK` (a notice: git's listing of a work-tree folder could not be used on macOS or Linux (git unusable, a warning, or a `core.ignorecase` other than the root's case rule), or git could not be asked for the tracked files or the global excludes, so the in-house matcher read it without what git could not give, ING-015; CH-103). Others are not retryable. Each carries `message`, `retryable` and `hint` (MST-100). |

## 19. Performance expectations

All `[LIT]` research 04, reference machine i7-1065G7 (shared during measurement, so conservative): SHA-256 490 MB/s (section 9.3); `pypdfium2` text 20 pages/s, `pypdf` 4.8 pages/s (section 2.1); Docling with OCR off 0.26 pages/s and 1.14 GB resident (section 2.3). So 100,000 PDF pages take about 83 minutes on the base path and days with layout analysis (derived). Embedding after ingestion: static about 1,000 chunks/s, small transformer 8 to 18 chunks/s (D-033, research 03). Keyword search works when a document's transaction commits (ING-250); vectors catch up at embedding speed (ING-253). `[CAL]` targets: ING-035, ING-351.

## 20. Configuration keys

Keys of spec 01 (`ingest.originals.*`, `ingest.origin.*`, `ingest.history.*`, `ingest.locator.*`) are not repeated. Spec 12 compiles this table.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `ingest.sources` | list of tables | empty | Source roots (3.1). |
| `ingest.ignore.default_excludes` | list | see ING-017 | Excluded in every root. |
| `ingest.unknown_text_as_plaintext` | bool | true | Ingest unknown-extension text files. |
| `ingest.limits.max_file_bytes` | int | 100 MiB `[CAL]` | Larger files are skipped. |
| `ingest.limits.parse_timeout_s` | int | 300 `[CAL]` | Per-file parser limit. |
| `ingest.parse_workers` | int | 0 (auto) | Parser child processes. |
| `ingest.retries` | int | 2 `[CAL]` | Retries for transient failures. |
| `ingest.sync.on_removed` | `remove`, `report` | `remove` | Action for removed files. |
| `ingest.sync.max_removed_fraction` | float | 0.5 `[CAL]` | Mass-removal guard. |
| `ingest.sync.min_removed_for_guard` | int | 20 `[CAL]` | Fewest removals at which the guard applies (ING-041). |
| `ingest.url.max_bytes` | int | 50 MiB `[CAL]` | Largest fetched body. |
| `ingest.url.max_redirects` | int | 5 `[CAL]` | Redirect limit. |
| `ingest.url.allow_private` | bool | false | Allow private and loopback hosts. A security key read from user configuration only (spec 15 section 20, SEC-144). |
| `ingest.url.min_refetch_minutes` | int | 60 `[CAL]` | Minimum gap between fetches of one URL. |
| `ingest.url.user_agent` | text | `RetrellysRAG/<version>` | Fetch user agent. |
| `ingest.git.max_history_commits` | int | 20000 `[CAL]` | Commits read for file dates. |
| `ingest.secrets.mode` | `off`, `report`, `mask`, `skip` | `mask` | Secret scan mode. |
| `ingest.special.tables` | bool | true | Table handling. |
| `ingest.special.figures_extract` | bool | false | Store figure crops and figure chunks. |
| `ingest.special.figures_describe` | bool | false | Describe figures with the `vision` role. |
| `ingest.special.ocr` | `auto`, `off`, `force` | `auto` | OCR policy. |
| `ingest.special.formulas` | `auto`, `on`, `off` | `auto` | Formula handling. |
| `ingest.layout.enabled` | bool | false | Layout analysis for this corpus (needs the extra). |
| `ingest.layout.formats` | list | `["pdf"]` | Formats routed to it. |
| `ingest.layout.max_pages_per_file` | int | 300 `[CAL]` | Longer PDFs use the base parser. |
| `ingest.parsers.<format_id>` | text | unset | Pin a parser for a format. |
| `ingest.ocr.engine` | `rapidocr`, `tesseract` | `rapidocr` | OCR engine. |
| `ingest.ocr.min_chars_per_page` | int | 20 `[CAL]` | Below this a page has no text layer. |
| `ingest.ocr.min_confidence` | float | 0.5 `[CAL]` | Below this OCR lines are flagged. |
| `ingest.tables.wide_columns` | int | 12 `[CAL]` | Columns above which rows use `name: value`; at least 1 (ING-204). |
| `ingest.tables.summary_rows` | int | 3 `[CAL]` | Body rows in a table summary. |
| `ingest.pdf.strip_running_headers` | bool | true | Drop repeated headers and footers. |
| `ingest.pdf.heading_size_ratio` | float | 1.15 `[CAL]` | Heading font-size ratio. |
| `ingest.notebook.include_outputs` | bool | false | Index notebook outputs. |
| `ingest.dates.body_scan_chars` | int | 20000 `[CAL]` | Characters scanned for body dates. |
| `ingest.dates.body_max_candidates` | int | 10 `[CAL]` | Body mentions kept. |
| `ingest.language.detect` | bool | true | Detect the language. |
| `ingest.scope.path_rules` | list | empty | Path to scope hint rules. |
| `ingest.scope.metadata_keys` | list | empty | Extra metadata keys read as hints. |
| `ingest.scope.use_git_tag` | bool | true | Exact tag at `HEAD` gives `version`. |
| `ingest.tags.path_rules` | list | empty | Glob to tags rules. |
| `ingest.chunk.tokenizer` | text | embedder's at creation | Sizing tokenizer, fixed per corpus (MST-127). |
| `ingest.chunk.target_tokens` | int | 350 `[CAL]` (a starting value from research 04, section 4.1: 300 to 400) | Target chunk size; at least 1, and `min_tokens` ≤ `target_tokens` ≤ `max_tokens` (ING-204). |
| `ingest.chunk.max_tokens` | int | 512 `[CAL]` | Hard maximum; at least `target_tokens` (ING-204). |
| `ingest.chunk.min_tokens` | int | 60 `[CAL]` | Minimum before a tail merges; at most `target_tokens` (ING-204). |
| `ingest.chunk.overlap_tokens` | int | 0 `[CAL]` (a starting value from research 04, section 4.1) | Overlap inside oversize splits; at most 10 % `[CAL]` of target. |
| `ingest.chunk.sentence_splitter` | `builtin`, `pysbd` | `builtin` | Sentence splitter. |
| `ingest.code.max_error_fraction` | float | 0.3 `[CAL]` | Syntax-error share that triggers the fallback. |
| `ingest.refresh.startup_check_budget_ms` | int | 1500 `[CAL]` | Time limit of the session-start check. |
| `ingest.watch.enabled` | bool | false | Folder watching (M7). |
| `ingest.watch.debounce_ms` | int | 2000 `[CAL]` | Event debounce. |
| `ingest.watch.reconcile_minutes` | int | 60 `[CAL]` | Full reconcile interval. |
| `ingest.watch.poll_seconds` | int | 30 `[CAL]` | Polling fallback interval. |
| `ingest.schedule.interval_minutes` | int | 0 (off) | Scheduled refresh (M7). |

## 21. Milestones

**M1** (D-041): the pipeline; sync and dry run; `ingest`, `sync`, `document_list`, `document_remove`; folder and file roots with ignore rules; all base formats (8.3) including tables in structural formats; bundled code grammars; secret scan; date, title, language, scope hint and tag extraction; chunking; hand-off; session-start check; run reports. Authority class (ING-180) is M2: it calls the evaluator of CFL-111, and until then `authority_class` is unset; the first reclassification pass (CFL-113) fills it.

Clauses of M1 requirements that wait for M7, delivered with the git and URL sources and the extras (spec 16 marks these requirements `parts`): the URI of `url` and `git` sources (ING-011); `.retrellysignore` in git roots (ING-016); the URL and git behaviour of ING-032, ING-043 and ING-061; the behaviour once an extra is installed, the documents it would improve flagged `stale_processing` (ING-045, ING-153); source (3) of ING-181, the git tag with origin `vcs`; the commit of git files (ING-242); fetch errors as a transient cause (ING-292); whether a git root's `HEAD` moved (ING-311); the sentence on URL sources (ING-334).

Clauses tested in a later M1 phase are listed in the M1 phase map, section 5.1.

**M7**: layout analysis, OCR, figure extraction and description, formulas; `[codepack]` and `[sentences]` extras; URL and git connectors (with the version-control origin fields and git date candidates they need); folder watching; scheduled refresh.

## 22. Interface dependencies

What this spec needs from other specs. These are agreed requirements on those specs, not open questions.

| Spec | Needed |
|---|---|
| 01 | Artifact kind `figure_description`. A field on the source version for author, title, language and the document-property map (ING-184). The `reprocessed` ledger event and mutable parse fields under MST-126 (parser name and version, extracted-text hash, page count, language, `parse_status`). Change propagation that accepts one version as both old and new (ING-208). |
| 02 | Storage of the table cell grid, figure crops, the dead-letter list across runs with its `content_sha256` and `processing_fingerprint` columns (ING-046), the `ingest_skips` table (ING-093), the `corpus_meta` row `last_expiry_pass` (ING-274), and the processing fingerprint and `parse_status` columns on the source version. Re-embed marks written in the document's transaction (`reembed_marks`, section 5; ING-251); a job checked for and written inside the caller's transaction, and the `deferred` start (`enqueue_in`, STO-160; ING-251, ING-290); a checkpoint's detail (STO-162; ING-002, ING-295); the lease's `on_acquire` hook list (ING-274). |
| 04 | An indexing entry point taking added and removed chunk identifiers (ING-250); indexing of `table_summary` and `figure_description` artifacts; index text built with the index header (MST-064); section spans built from `parent_chunk_id` links. |
| 08 | The authority-rule evaluator (CFL-111); the use of `scope_hints` (CFL-015). |
| 15 | `security.scan` and the mask (`*` repeated to the same length); the injection check (ING-095); the network policy treating a user-declared URL source as an approved network use during ingestion (ING-070, ING-078). |

## Open points

To be verified when M1 is implemented:

5. Whether a document whose encoding `charset-normalizer` guessed (ING-104) should carry a warning naming the codec: the library reads some cp1252 French and Portuguese text as cp1250 (`è` becomes `č`) with no replacement, so nothing in the run report shows it.

6. Whether the HTML and EPUB parsers should drop a table over `MAX_TABLE_CELLS` with a warning, as the Office parsers do (that decision covered the Office parsers only; CH-124), instead of failing the document with `table_too_large` (**Parse limits**, section 8.1).
7. The values of the Office parsers' per-document budgets on table positions and extracted characters (**Parse limits**, section 8.1), and whether the HTML and EPUB parsers get such budgets too. The budgets are being set in fix batch FB-U16c, near the parse answer's cap; their numbers go into the table once that batch lands.
8. Whether the code parser's version should carry the `tree-sitter` and grammar wheel versions, as the other parsers that read with a library carry theirs (ING-105), so that a grammar update marks code versions `stale_processing`.

(Numbers 1 to 4 were used; they are not reused.)
