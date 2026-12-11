# Spec review: spec 03 (CH-044) and spec 01 (CH-048), M1 P2 planning clarifications

Files reviewed: `docs/specs/03-ingestion.md` and `docs/specs/01-data-model-and-provenance.md`,
as committed in `f85ed11` (diff against `dffa845`). The review started on the uncommitted
diff. The commit also changed ING-251: the parameter is now `fingerprint`, as TIR-063 has it,
and "when no `embed` job without a re-embed list is queued". Two findings drafted on the
earlier text are therefore dropped.

Read: the decision log (D-016, D-037, D-075 to D-077, D-101, D-114 in full), the master spec
(MST-083, MST-090, MST-093, MST-110, MST-126, MST-127, section 6.3), specs 02 (section 5,
STO-105, STO-160, STO-162, STO-168), 04 (TIR-025, TIR-061, TIR-063, open point 15), 12
(sections 2, 5.3, 13), 13 (OPS-103), 15 (SEC-045, SEC-064, SEC-072, SEC-073, SEC-090, SEC-093)
and 16 (section 11 rows and 11.2). Also the phase map, sections 5.1 and 5.2; the plan's
choices and Tasks 1 and 3; the plan review; research 13; and both writers' reports.

## Checks run

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 defined, no duplicates, none undefined, 0 range problems |
| `uv run python tools/doc_check.py decisions` | 0 | |
| `uv run python tools/doc_check.py open-items` | 0 | |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210` ("the plan is not approved", the P2 plan's draft status), not these specs |

## Answers to the questions asked

- **Clarification or substance?** Spec 01's changes are clarifications inside D-016. Spec 01
  has no must-fix and can stay `approved`. Most of spec 03's changes are clarifications
  inside approved requirements: ING-046, ING-093, ING-274, ING-292 and ING-094 already
  required the record, the pass or the code, and D-114 covers the fingerprint. The owner
  should be told about two of them (S-9, S-17):
  - ING-352's new rule that 25 consecutive `ING_DOCUMENT_FAILED` documents fail the job.
  - DAT-031 no longer counts an "unsupported" lookup.

  The three must-fix findings are gaps and contradictions, not changes of direction. Once
  they are fixed, spec 03 can stay `approved`.
- **Is the per-format `options` reading consistent with D-114?** Yes. D-114 puts in
  `options` "every other ingestion setting that changes stored output" and leaves the list
  to spec 03 ("spec 03 lists them"). A PDF setting does not change a Word version's stored
  output, so leaving it out of that version's fingerprint stays inside the decision's text
  and its reason. The writer read it as corpus-wide; that reading is also allowed, but it
  stales more than D-114 requires. One caveat: under this reading the "Formats" column
  becomes part of the stable encoding, so every narrow cell must be right (S-1, S-2, S-3).
- **Section 21 against spec 16 and the phase map.** The M7 list matches:
  - spec 16's `parts` rows: ING 005-069, ING 153, ING 181-311 and ING 330-999;
  - spec 16 section 11.2;
  - phase map section 5.2, rows DAT-032 / ING-011 ... ING-334, and ING-045 / ING-153.

  The later-phase paragraph is a partial copy of phase map section 5.1 (S-5).
- **Untestable, contradictory or unmarked numbers.** Every new number is marked `[CAL]`:
  5,000, 50, 25 and 64 KiB. ING-295 is untestable as written (M-3). Every other new
  requirement is testable.

## Must fix

### M-1. MST-126 does not list `options`, which D-114 adds (master spec agreement)

Spec 03 section 4 says: "MST-126's fingerprint is the full lowercase hex SHA-256 of ... `["processing", parser_name, parser_version, toggles, options, ...]`". MST-126 still lists only
"the parser and its version, the special-object toggles in force, the chunker version, the
tokenizer used to size chunks, and the security rule sets applied to its text". D-114
extends MST-126 with "every other ingestion setting that changes stored output". The master
spec owns this definition, and CLAUDE.md rule 1 says to "update every affected spec" after
a decision. As things stand, a reader of MST-126 gets a narrower fingerprint than spec 03
uses.

**Fix.** Amend MST-126 in place: "..., the special-object toggles in force, the ingestion
settings that change stored output (spec 03 section 4), the chunker version, ...
(D-114)". Add the change to a CH row and set the master spec's "Last changed".

### M-2. Three slots of the fingerprint array have no defined bytes (D-114)

D-114 exists so that the bytes are fixed across releases ("a changed encoding would make
every version of every corpus stale"). Three slots of the array are still left to the code:

- **`secret_rules_fingerprint`** is "SEC-064's value". SEC-064 defines no single value. It
  says only that "the allow-list hash, the disabled and extra rules and the rule-set version
  are part of the processing fingerprint", and "the allow-list hash" is defined nowhere.
  The same undefined value is now ING-093's skip key ("the secret rule-set fingerprint
  (SEC-064)"). Spec 02's `ingest_skips.rules_fingerprint` calls it "ING-093's rule-set
  version", which is a different stored value (`secret_rules_version`, SEC-073).
- **`sizing_tokenizer`.** Spec 02 stores it as "(name, file sha256; MST-127)". Nothing says
  whether the slot holds a string such as `<name>@<sha256>`, a two-item array or the name
  alone.
- **`toggles`** is "the object of the effective special-object toggles". "Effective" does
  not say whether an `auto` value is written as `auto` or resolved against the installed
  extras. ING-045's "Installing the OCR or layout extra ... flags the documents" needs the
  resolved value, but the paragraph does not say so.

**Fix.** In spec 03 section 4, or in SEC-064 with spec 03 referring to it, define each
slot's JSON value:

- `secret_rules_fingerprint`: the lowercase hex SHA-256 of the compact JSON
  `["secret_rules", rules_version, allowlist, sorted(rules.disabled), rules.extra]`, written
  as D-101 writes identifiers, with `allowlist` and `rules.extra` in configured order.
  Spec 02's column then says "the `secret_rules_fingerprint` of spec 03 section 4", not
  "rule-set version".
- `sizing_tokenizer`: for example the string `<name>@<sha256>`.
- `toggles`: each value after resolution, for example `ocr: "auto"` written as `"on"` or
  `"off"` by whether the extra is installed. Or state that the configured value is written,
  and change ING-045 to match.
- `parser_name`, `parser_version` and `chunker_version`: the strings of ING-100 and ING-207.

Add a test clause: a fixed set of inputs gives a stated hex value (a golden vector), as the
D-101 identifiers have.

### M-3. ING-295's "flushes of the report" contradict STO-168, and the requirement is untestable

ING-295: "a batch being the documents recorded between two flushes of the report, which is
flushed every 50 `[CAL]` documents". STO-168: "`run_reports` holds one JSON report per job,
written in the transaction that moves the job to a final state". Storage has no report
flush, so "a batch" has no observable boundary. Plan choice 3 keeps the batch counts in the
`record:<b>` checkpoint, which is not a report flush either. The events also carry a
per-document start and end time for each of nine stages. On a 100,000-document run that is
about 1.8 million timestamps in the one `report_json` row (tens of MB). Nothing bounds it,
and nothing says where the events wait until the final write.

**Fix.** Replace "flushes of the report" with the real mechanism:

> A batch is the documents of one record checkpoint (`record:<b>`, every 50 `[CAL]`
> documents). Its stage events are written in that checkpoint's detail (STO-162), and the
> final report (STO-168) assembles them.

Either bound the per-document times or state the cost. For example, keep the per-document
spans in the checkpoint detail only, and in the final report keep per-batch aggregates plus
the spans of the most recent N `[CAL]` batches. ING-001's test reads the spans from the
checkpoint detail or from a run below the bound. Then check that spec 02 (STO-162, STO-168)
supports exactly this.

## Should fix

### Spec 03

**S-1. Fingerprint table: OCR keys omit `image`.** The row is `ingest.ocr.engine`,
`.min_confidence` | `pdf`. ING-153 says "Image files are skipped (`needs_ocr_extra`)"
without the extra, and ING-331 says the base install "cannot read ... image files". With
the M7 extra, image files are read by OCR, and `.engine` and `.min_confidence` then change
their text and `low_ocr_confidence` flags. No image version exists before M7, so widening
the cell now changes no fingerprint. Widening it after M7 would.

**Fix.** Write the OCR row's Formats as "`pdf`; `image` for `.engine` and
`.min_confidence`", or split the row.

**S-2. Fingerprint table: "git sources" is not a format.** The "Formats" column of
`ingest.git.max_history_commits` reads "git sources", which is a source kind (`uri_kind`
`git_file`).

**Fix.** Rename the column "Applies to", and define its values as formats of ING-100, "all"
or "versions of `git_file` sources". The `has_tables` cell is fine, since the capability
belongs to the chosen parser and a parser change already changes `parser_name`.

**S-3. The table is part of the encoding; say so.** The paragraph says that registering a
key later changes no fingerprint. It does not say that adding a key to the table, removing
one, or widening a Formats cell changes the fingerprint of every affected version.

**Fix.** Add one sentence: "The table, keys and Formats cells, is part of the encoding: a
change to it marks every affected version `stale_processing` and is reviewed as a change to
D-114's encoding." Also write "(spec 12, section 2.1)" in place of the bare "(section 2.1)":
spec 03 has no section 2.1.

**S-4. `toggles` is not filtered by format, but `options` is.** The paragraph filters
`options` "so a setting of one format leaves the fingerprints of the others unchanged".
`toggles` stays corpus-wide, as D-114 says, so turning `ingest.special.tables` off stales
every version, plain text and code included. ING-045's "flags the documents it would
improve" reads as if the effect were selective.

**Fix.** In ING-045 write "flags every version; among them the documents it would improve,
such as ...". Alternatively, ask the owner whether `toggles` should be filtered the same way,
since D-114 fixes `toggles` as the full object.

**S-5. Section 21's later-phase paragraph is a partial copy of the phase map.** The text:
"Within M1, ING-271's ... is delivered with verification (phase P4), and the callers of
ING-311 with `status` (P5) and the session hook (P6)." Phase map section 5.1 has more
spec 03 rows:

| Requirement | Phase |
|---|---|
| ING-006 | P3, P4 |
| ING-024 | P3 |
| ING-032 | P5 |
| ING-253 | P3, P5 |
| ING-274 | P6 |
| ING-290 | P3 |

Phases are plan structure: no other spec body names one, and the phase map (CH-046) holds
them.

**Fix.** Delete the paragraph and let the phase map hold phase placement. If a pointer is
wanted, write "Clauses tested in a later M1 phase are listed in the M1 phase map, section
5.1."

**S-6. ING-115 cites the wrong section.** The text: "so it is registered in M1, ahead of the
other OCR keys (section 21)". Section 21 does not mention the key; spec 12 section 13 does
(CH-047).

**Fix.** Change the citation to "(spec 12, section 13)".

**S-7. ING-093 states a rule for every mode inside the `skip`-mode requirement.** The text:
"In `skip` mode nothing of the document reaches the originals store: acquisition keeps its
copy in the corpus directory's `tmp/` until the scan has passed". Plan choice 17 applies
this to every mode (the copy enters the store only after the scan). As placed, the sentence
reads as skip-only, and ING-060 does not say it.

**Fix.** Move the sentence to ING-060: "The copy stays in the corpus directory's `tmp/`
until the scan of step 3 has passed and is moved to its content-addressed name only then."
In ING-093 keep "a skipped document's copy is deleted".

**S-8. ING-292 and ING-063 leave the retry count unclear.**
- ING-292 lists an error code among the causes: "a locked file, a permission or I/O error,
  `ING_FILE_UNREADABLE`; a fetch error". `ING_FILE_UNREADABLE` is the code a document gets
  after its retries are spent, not a cause.
- "ING-063's single re-queue is the same mechanism" does not say whether an unstable file
  also uses up `ingest.retries`. ING-352 marks `ING_FILE_UNSTABLE` retryable, so an
  implementer could re-queue it up to three times.

**Fix.** In ING-292 write "(a locked file, a permission or I/O error while reading the file,
a fetch error) ... after the retries the document is dead-lettered with
`ING_FILE_UNREADABLE` (or `ING_URL_FETCH_FAILED`)". Add: "ING-063's one re-queue uses the
same end-of-run queue and does not count against `ingest.retries`."

**S-9. ING-352's job-level failure is new failure behaviour; tell the owner.** The rule:
"after 25 `[CAL]` consecutive documents fail with it, the job fails with it". D-037 says "one
bad document never stops a run". The literal text holds, but discovery order is sorted, so
a folder of 25 similar hostile files is consecutive and stops the run.

**Fix.** Keep the rule if the owner agrees, but say what the job's failure leaves: the
documents done stay committed, and a new `sync` resumes. Consider counting only failures
whose exception type repeats, or a fraction over a window, as a `[CAL]` alternative.

**S-10. ING-274's `expiry_pass` and section 18's `document_remove` job name no cost class or
priority.** MST-090 says every job has a cost class.

**Fix.** Add "cost class `free`, priority `background`" to `expiry_pass`, and "cost class
`free`, priority `normal`" (or what is intended) to `document_remove`. In ING-274, also
replace "install that hook" with the storage hook it means (`on_acquire` of the worker
lease, spec 02), so the term is defined.

**S-11. ING-017 does not say what happens to an explicit `file` root inside the data home.**
The text: "always excluded from discovery, whatever the root and its patterns, an explicit
`file` root included". It does not say what such a root yields: skipped with a reason,
`unavailable`, or refused at declaration with `ING_SOURCE_INVALID`. Nor does it say how the
paths are compared (resolved, with the root's case rule) or whether excluded files are
counted.

**Fix.** Add: "A `file` root or `ingest` call naming a path inside them is refused with
`ING_SOURCE_INVALID`; inside a folder root they are skipped silently and not counted.
Paths compare after resolution, by file identity (ING-012)."

**S-12. ING-019's parenthetical no longer covers every case.** The text: "by case folding
under a `fold` root (possible after a move to a case-sensitive file system)". With
`str.casefold` (ING-011), two names that a folding file system keeps apart (`Straße.txt` and
`Strasse.txt` on APFS or NTFS) also collide on that file system itself. The plan tests this
(PR-29), but the spec text says it happens only after a move.

**Fix.** Write "(possible after a move to a case-sensitive file system, or where full case
folding joins names the file system keeps apart, such as `ß` and `ss`)".

### Spec 01

**S-13. The `[LIT]` table states some secondary or partial claims as fact.** Research 13
supports parts of the table only weakly:
- "Chromium and Firefox write all three keys (Windows 10 1703 and later)". Research 13
  §3.1: Chromium appends `ReferrerUrl` and `HostUrl` "only when the
  `kAugmentedZoneIdentifier` feature is on", and the referrer only "if valid". The Firefox
  claim and "1703" are [S].
- "Browsers on Linux no longer write them" is [S] (commit titles only).
- "Safari and Chromium, in that order": Safari's order is [S].

**Fix.** Reword the Windows cell to "Chromium (when its augmented zone identifier is on) and
Firefox write `HostUrl` and `ReferrerUrl` beside `ZoneId` ...", and mark the
secondary-source sentences, for example "(research 13, secondary)". Change "in that order"
to "with the URL first and the referrer second".

**S-14. The "not verified" paragraph understates what is unverified.** The paragraph names
two unverified errors. Research 13 section 7 also lists as unverified:
- that `open(path + ":Zone.Identifier")` raises `FileNotFoundError` when the stream is
  absent;
- the `ENOATTR` and `ENODATA` names.

Those are exactly the read table's "No metadata present" column. If any is wrong, absent
metadata is counted as failed, the outcome DAT-031 is built to avoid.

**Fix.** List all three, and say that Task 26's native tests on the three CI systems confirm
them. Alternatively, add an open point that the M1 P2 implementation settles.

**S-15. Volumes that cannot hold the metadata count every file as failed.** The holdings
table says "A volume without streams (FAT32, exFAT) has none", which reads as "no metadata
present". The read table makes its error a failed lookup, and DAT-031 promises "so a Linux
corpus without download attributes reports no failures". Some volumes cannot hold the
metadata at all:
- an exFAT drive on Windows;
- on Linux, tmpfs before 6.6 and many NFS, SMB and FUSE mounts, which answer `user.*` reads
  with `ENOTSUP` or `EOPNOTSUPP`.

On such a volume every file is then counted as a failed lookup.

**Fix.** Pick one rule and state it:
- (a) A file system that refuses the attribute or stream kind (`ENOTSUP` or `EOPNOTSUPP` on
  Linux; the stream-less-volume error on Windows once verified) is "no metadata present".
- (b) Keep it a failure, and qualify DAT-031's sentence to "a Linux corpus on a file system
  that supports `user.*` attributes".

**S-16. The value rules leave decisions to the implementer.**
- Rule 1 does not say whether the section name and keys match case-sensitively, whether
  whitespace around key and value is stripped, which value wins for a repeated key, or that
  a leading UTF-8 byte-order mark is dropped. With a BOM, `[ZoneTransfer]` is not found and
  every field is silently null.
- Rule 3 ("present and read") is unclear for a stream or attribute that was read but is
  malformed (rule 5) or over the size limit (rule 4).
- Rule 6 does not give the DAT-031 outcome of a zero or negative birth time.

**Fix.** Rule 1: "A leading BOM is dropped; the section name and keys match without regard
to case; whitespace around the key and the value is stripped; the first occurrence of a key
wins." Rule 3: "set when the stream or an attribute was present and its bytes were read,
malformed included; not set under rule 4." Rule 6: "... is null, with outcome no metadata
present."

**S-17. DAT-031 reverses one clause; record it.** The old text said "A failed or unsupported
lookup ... is counted in the run report". Now "a platform with no birth time" is "no
metadata present" and is not counted. This is reasonable (research 13 §5), but it is a
behaviour reversal, and CH-048 does not name it.

**Fix.** Tell the owner with the other P2 points. Optionally add "an unsupported lookup is no
longer counted" to the CH-048 row's text, as a correction of a record.

**S-18. The sentence on who writes the metadata contradicts the Windows row.** The text:
"Download metadata is written by the program that downloaded the file, not by the operating
system". The Windows row then names "Windows Attachment Services" as a writer.

**Fix.** Write "is written by the program that downloaded the file (on Windows sometimes
through the system's Attachment Services), so most files have none."

**S-19. Missing blank line between the DAT-039 row and `## 5. Originals`.** The table now
runs straight into the heading. GitHub renders it, but other Markdown readers, and the
repository's spec-table parsers if they change, may not.

**Fix.** Restore the blank line.

## Checked and found sound

- ING-061 against the new DAT-031: absent metadata is not counted and a failed lookup is
  counted. ING-294 ("failed origin lookups") and DAT-280 agree.
- ING-251 as committed agrees with TIR-063 (`fingerprint`, `reembed_chunk_ids`, 5,000,
  coalescing while `queued`), TIR-061 (`free`, with the size question in spec 04 open point
  15) and STO-160 (`enqueue_in`, `append_in`).
- ING-093's skip record agrees with spec 02 `ingest_skips` (mode, consulted only in `skip`)
  and with OPS-103, apart from the naming in M-2.
- ING-015 agrees with SEC-093 as committed (home variables, global excludes).
- ING-115 agrees with spec 12 section 13 (`ingest.ocr.min_chars_per_page` in M1).
- ING-011's `str.casefold` and ING-019's NFC collisions stay inside D-077; no identity code
  exists yet in `src/`.
- `conflicts.scope_keys` in `options` is within D-114's "scope ... settings". It is
  registered in M2 and enters at its default until then, as the paragraph says.
- Every key in the `options` table exists in spec 12 section 5.3. No setting that changes
  stored output was found outside both `options` and the other slots:
  - `ingest.layout.max_pages_per_file` switches the parser (ING-124);
  - the chunk keys enter through `chunker_version` (ING-207);
  - `ingest.locator.affix_chars` is computed at citation time (DAT-110);
  - the limits keys decide only whether a version exists.
- Open points: spec 03's point 4 is gone with its answer in the body and the CH-044 row;
  spec 01's point 1 is gone, with "None. (Numbers 1 and 2 were used; they are not
  reused.)". No numbers are reused. "Last changed" reads `2026-12-10 (CH-044)` and
  `2026-12-10 (CH-048)`. No dated history is in either body.

Not ready: 3 must-fix findings
