# 01 - Data model and provenance

| | |
|---|---|
| Status | approved |
| Last changed | 2026-12-22 (CH-143) |
| Implements decisions | D-016, D-017, D-020, D-021 (date candidates), D-030, D-037 (provenance parts); D-075, D-076 (c) (table ids, 7.2), D-077; D-101, D-109 |
| Requirement prefix | `DAT` |
| Depends on | `00-master-spec.md`; interfaces to 02, 03, 04, 05, 07, 08, 13, 15 |

## 1. Purpose

This file defines the logical entities and the chain of custody from a returned
quote to the bytes it came from: corpus, source, origin record, source version,
original, extracted text, chunk, chunk placement, derived artifact. It covers what is
recorded about a file's origin, versions and history, the locator, change
propagation, citation fields and query-time verification. It owns the tools
`open_source` and `verify_citation`. It is the logical model only: the schema is spec
02, parsing and chunking spec 03, claims and conflicts spec 08. Identifiers, the index
epoch, secret masking and the evidence-package shape are master-spec definitions used
here, not redefined.

```
corpus 1-n source 1-n source_version 1-1 extracted_text
                |         |-- 1-1 original (by content hash; may be purged)
                |         |-- 1-n date_candidate, ledger_event
                |         \-- 1-n chunk_placement n-1 chunk;  chunk_placement 1-n chunk_region
                \-- 1-n origin_record (one per acquisition, linked to a source_version)
corpus 1-n derived_artifact n-n (chunk | derived_artifact) through derivation_link
```

| ID | Requirement |
|---|---|
| DAT-001 | Identifiers are those of master spec section 5. This spec adds no identifier form. |
| DAT-002 | Every row is reachable from exactly one `corpus_uid`. Nothing references another corpus's rows. |
| DAT-003 | A nullable field is null only when its source was read and held no value, or could not be read. A producer never guesses. Each parser fixture that supplies a value asserts the field is not null. |
| DAT-004 | Timestamps are UTC ISO 8601. Sizes are bytes. Character offsets are Unicode code points (DAT-100). |

## 2. Entities

### 2.1 Source and source version

Corpus settings used here: `store_originals`, `history_searchable` (spec 07 owns the record).

| Entity | Field | Type | Meaning |
|---|---|---|---|
| source | `source_id`, `corpus_uid` | ids | |
| | `canonical_uri` | text | Identity of the source: a root-relative `folder:` or `file:` URI (every segment NFC, after case folding under a root whose case rule says so; ING-011, D-077, CH-091), a normalized `https:` URL, or a repository-relative git path (spec 03 normalizes, ING-011). It holds no absolute path, so a corpus keeps its source identifiers when its folders move or it is imported elsewhere. |
| | `uri_kind` | enum | `file`, `url`, `git_file`. |
| | `title`, `mimetype` | text | Of the current version. |
| | `authority_class`, `tags` | text, list | Set by spec 08 rules or manually. |
| | `status`, `current_version_id` | enum, id | `active` or `removed`; null id when removed. |
| | `first_seen_at` | timestamp | |
| source version | `source_version_id`, `source_id` | ids | |
| | `content_sha256`, `size_bytes` | hex, integer | Of the raw bytes read or fetched. |
| | `source_modified_at`, `source_mtime_ns` | timestamp, integer, null | Filesystem or `Last-Modified` time; nanosecond mtime for the cheap check (section 11). Null mtime for URLs. |
| | `status` | enum | `current`, `superseded`, `removed`, `expired`. |
| | `ingested_at`, `superseded_at`, `removed_at`, `expired_at` | timestamps | Set when the status changes. |
| | `replaced_by` | id, null | The version that superseded this one. |
| | `parser_name`, `parser_version`, `extracted_text_sha256` | text, hex | Producer and hash of the extracted text. |
| | `processing_fingerprint` | text | Parser and version, special-object toggles, the ingestion settings that change stored output, chunker version, chunk-sizing tokenizer, and the secret and injection rule sets with the corpus's allow-list and rule overrides, in force when this version was processed (MST-126, SEC-045, SEC-064; bytes in spec 03, section 4). |
| | `parse_status` | enum | `ok`, `partial`, `failed`, `no_text`. A failed version is on the dead-letter list and has no chunks. `no_text` is a file that parsed but has no text to extract (a scanned PDF without the OCR extra, ING-153): empty extracted text, no chunks, and not a failure. |
| | `doc_properties` | json | Author, language and other document properties found at ingestion (spec 03). |
| | `scope_hints` | json | Scope qualifiers for this version (MST-202), populated by spec 03 and used by spec 08. |
| | `page_count`, `language` | integer, text, null | |
| | `original_state` | enum | `stored`, `purged`, `not_stored`. |
| | `original_has_secret` | bool | True when the secret scan found a secret in this version (MST-125). |
| | `secret_scan_mode`, `secret_rules_version` | enum, text | The scan mode in force when this version was processed (`off`, `report`, `mask`; a `skip` leaves no version) and the version of the rule set used (SEC-073). |
| | `searchable` | bool | True for `current`, and for retained `superseded` versions when history is searchable. |

### 2.2 Extracted text, original, ledger event

| Entity | Field | Type | Meaning |
|---|---|---|---|
| extracted text | `source_version_id` | id | |
| | `text`, `text_sha256` | text, hex | The exact text all offsets refer to, stored compressed, with any secret replaced by a same-length mask (MST-124). `text_sha256` equals `extracted_text_sha256` on the version. |
| | `char_count`, `line_count` | integer | Code points of `text` (DAT-100); lines of `text` as DAT-104 counts them. |
| original | `content_sha256` | hex | Key. Shared by every version in the corpus with identical bytes. |
| | `size_bytes`, `stored_at`, `ref_count` | | `ref_count` is the number of versions with `original_state = stored` that use it. |
| | `storage_ref` | text | Location in the corpus directory (spec 02). |
| secret finding | `source_version_id`, `rule_id`, `rules_version` | id, text, text | One row per finding of the secret scan in a version: the rule that matched and the rule-set version (SEC-072). A secret that a table's readings mask at several places is one row per rule that masked it, at the earliest place that rule found it (spec 15, section 5.4; CH-131). |
| | `char_start`, `char_end`, `line_start`, `line_end` | integers | Where the finding sits in the extracted text. No value, hash or character of the secret is kept. |
| ledger event | `event_id`, `at` | UUIDv7, timestamp | Append-only; never deleted while the corpus exists. |
| | `source_id`, `source_version_id` | ids | |
| | `kind` | enum | `added`, `superseded`, `removed`, `expired`, `reprocessed`, `original_stored`, `original_purged`. |
| | `detail` | map | For example `replaced_by`, `content_sha256`, `chunk_count`, `bytes_freed`, `artifacts_staled`, `artifacts_tombstoned`, and for `reprocessed` the processing fingerprint before and after. |

A version whose original is purged or never stored has no `original` row; its
`content_sha256` stays on the version row.

### 2.3 Chunk and chunk placement

A **chunk** is identified by its content (master spec MST-062), so it is the same
chunk in every version in which it appears. Where it sits in one version is a
**chunk placement** (MST-063).

| Entity | Field | Type | Meaning |
|---|---|---|---|
| chunk | `chunk_id`, `source_id` | ids | |
| | `text` | text | The exact span of extracted text the chunk covers. This is what is quoted. For a table row-group chunk it is the contiguous rows it covers. |
| | `text_sha256` | hex | |
| | `heading_path` | list of text | Part of the identity. |
| | `occurrence` | integer | Distinguishes repeated identical text in one source. |
| | `block_type` | enum | `paragraph`, `code`, `table`, `figure`, `list`, `heading`, `formula`. Spec 03 maps its parse blocks to these: a chunk made only of `list_item` blocks is `list`, and a text chunk that mixes kinds is `paragraph` (ING section 11, step 10). |
| | `index_header` | text, null | A repeated table header, or the signature of the function or class a code fragment belongs to (MST-064). Part of index text; never quoted. Not part of the identity (master section 5): it takes the value of the latest commit or reprocess that places the chunk, and it is the one field of a stored chunk that a later commit or reprocess changes in place (section 9, step 1; spec 04, section 2.4). |
| | `chunker_name`, `chunker_version` | text | |
| chunk placement | `chunk_id`, `source_version_id` | ids | One row per chunk per version. |
| | `ordinal` | integer | Position among the version's chunks, from 0. |
| | `char_start`, `char_end` | integer | Offsets into the extracted text, 0-based, end exclusive. |
| | `line_start`, `line_end` | integer | 1-based, inclusive, lines of the extracted text. |
| | `page_start`, `page_end`, `page_label` | integer, text, null | Physical pages (1-based) and printed label. |
| | `table_id`, `figure_id`, `cell_range` | text, null | Section 7.4. |
| | `symbol_path`, `byte_start`, `byte_end` | text, integer, null | Code only. |
| | `native` | map, null | Format-specific address (section 7.4; what each format provides is section 7.2). |
| | `parent_chunk_id`, `prev_chunk_id`, `next_chunk_id` | ids, null | Structure links within this version. |
| chunk region | `chunk_id`, `source_version_id`, `region_no` | | Zero or more per placement, numbered from 0 in reading order. |
| | `page`, `x0`, `y0`, `x1`, `y1` | | Box corners in `unit` from `coord_origin`. |
| | `coord_origin`, `unit` | enum | `top-left` or `bottom-left`, always stored; `pt` (1/72 inch) or `px`. |
| | `page_width`, `page_height` | number | In `unit`, so a viewer can scale the box. |
| | `char_start`, `char_end` | integer, null | The part of the extracted text this box covers. |

A chunk has two texts (MST-064). `text` is quoted. **Index text** (heading path,
index header, context prefix, then `text`) is embedded and keyword
indexed, is built by spec 04, and is never quoted.

| ID | Requirement |
|---|---|
| DAT-010 | For every placement, `chunk.text` equals `extracted_text[char_start:char_end]` of that placement's version. |
| DAT-011 | A chunk exists while at least one retained (not `expired`) version has a placement for it. The chunk row is deleted when the last such placement is deleted. |
| DAT-012 | A chunk is **live** when a `current` version has a placement for it, and **indexed** when a `searchable` version has one. |
| DAT-013 | Index text is never returned as `text` of an evidence item and never used for any quote check. |

## 3. Date candidates

Every date found for a source version is kept. Spec 03 extracts them; spec 08
chooses among them for conflict resolution and for `as_of`.

| Field | Type | Meaning |
|---|---|---|
| `candidate_id`, `source_version_id` | ids | |
| `kind` | enum | `embedded_created`, `embedded_modified` (PDF Info or XMP, Office core properties), `frontmatter` (date key in a header), `header_date` (email `Date`), `body_mention` (date written in the body), `git_first`, `git_last` (commit dates of the file), `http_last_modified` (fetched URL header), `fs_birth`, `fs_mtime` (filesystem). Embedded, git and filesystem kinds follow research 04, section 5. |
| `value`, `precision` | text, enum | ISO 8601 value; `year`, `month`, `day` or `datetime`. |
| `found_in` | text | A metadata key, front-matter key, email header, `git log`, `filesystem`, `http_header`, or `body`. |
| `raw_text`, `char_start`, `char_end` | text, integer | The string as found and, for `body_mention`, its offsets in the extracted text. |
| `confidence`, `extractor` | number 0 to 1, text | Set by the extractor (spec 03 owns the scale); name and version. |

| ID | Requirement |
|---|---|
| DAT-090 | The extractor stores every candidate it finds, including unlikely ones, with a confidence. It does not choose a winner. |
| DAT-091 | A new kind is added only by amending this table. |
| DAT-092 | A candidate is never edited. Re-extraction under a new parser version adds rows, told apart by `extractor`. |
| DAT-093 | The expanded citation lists all candidates of the cited version. The compact form carries only the date spec 08 chose, or null. |

## 4. Origin record

Decision D-016. One origin record is created each time a source version is acquired
and is linked to that version. The source's current origin record is the one linked to
its current version. Every field except the identity group is best-effort and nullable.

| Group | Fields | Meaning |
|---|---|---|
| Identity | `origin_id`, `source_id`, `source_version_id`, `acquired_at`, `acquired_on_host` | Host name lets a path be read in the right place. |
| Filesystem | `fs_path`, `fs_relative_path`, `fs_birthtime` | Absolute path at acquisition; path relative to the registered folder. |
| OS download metadata | `os_meta_kind` (`zone_identifier`, `macos_wherefroms`, `xdg_origin`), `os_download_url`, `os_referrer_url`, `os_zone_id` | Where the file was downloaded from and the page that linked to it. |
| URL fetch | `fetch_requested_url`, `fetch_final_url`, `fetch_at`, `http_status`, `content_type`, `http_etag`, `http_last_modified` | For sources the plugin fetched. Header values are stored raw. |
| Version control | `vcs_kind` (`git`), `vcs_remote_url`, `vcs_commit`, `vcs_commit_date`, `vcs_branch`, `vcs_relative_path`, `vcs_dirty` | `vcs_dirty` is true when the file differs from the commit, so it cannot be rebuilt from `vcs_commit`. |

Download metadata is written by the program that downloaded the file (on Windows
sometimes through the system's Attachment Services), so most files have none. A file copied from another system keeps it
only if the copy tool kept it. What each platform holds `[LIT]` (research 13, sections
3 and 6):

| OS | Where it is held | Who writes it | Fields filled |
|---|---|---|---|
| Windows | NTFS alternate data stream `<file>:Zone.Identifier`: INI text, section `[ZoneTransfer]`, keys `ZoneId`, `HostUrl`, `ReferrerUrl`. Other keys (`LastWriterPackageFamilyName`, written by Edge) are ignored. | Browsers, directly or through Windows Attachment Services. Chromium writes `ZoneId`, and `ReferrerUrl` (when valid) and `HostUrl` only when its augmented zone identifier is on; Firefox writes `HostUrl` and `ReferrerUrl` beside `ZoneId` (research 13, secondary), on Windows 10 1703 and later (research 13, secondary); some tools keep only `ZoneId`. `HostUrl` may be the literal `about:internet` (DAT-033). A volume without streams (FAT32, exFAT) has none. | `os_meta_kind` `zone_identifier`; `os_zone_id` (`ZoneId` as an integer), `os_download_url` (`HostUrl`), `os_referrer_url` (`ReferrerUrl`) |
| macOS | Extended attribute `com.apple.metadata:kMDItemWhereFroms`: a binary property list holding a list of strings. The first is the download URL, the second (optional) the referrer. | Chromium, and Safari by Chromium's account (research 13, secondary), with the URL first and the referrer second; a one-item list is normal. The order is the browsers' convention, not an Apple-documented schema. `com.apple.quarantine` holds no URL and is not read. | `os_meta_kind` `macos_wherefroms`; `os_download_url` (first item), `os_referrer_url` (second item) |
| Linux | Extended attributes `user.xdg.origin.url` (in freedesktop's list of proposed attributes) and `user.xdg.referrer.url` (a curl and wget convention, not freedesktop's). | `curl --xattr`, `wget --xattr` and some browser extensions. Browsers on Linux no longer write them (research 13, secondary), so null is the usual Linux result. | `os_meta_kind` `xdg_origin`; `os_download_url` (origin), `os_referrer_url` (referrer); `os_zone_id` stays null |

How each is read. The plugin uses the Python standard library only (research 13,
section 5). A read follows a symbolic link to the file it names; whether a link is
ingested at all is ING-013's rule.

| OS | Download metadata read | No metadata present | `fs_birthtime` |
|---|---|---|---|
| Windows | Open the `:Zone.Identifier` stream of the file (the path with `:Zone.Identifier` appended) as text, decoded as UTF-8 with replacement. | The open raises `FileNotFoundError` (no stream), or an `OSError` with `winerror` 123, `ERROR_INVALID_NAME` (a volume that holds no streams). | `st_birthtime` from `os.stat`. |
| macOS | The `getxattr` system call through `ctypes` (Python has no `os.getxattr` on macOS), with position 0 and no options, then `plistlib.loads`. | `getxattr` fails with `ENOATTR` (no attribute) or `ENOTSUP` (a file system without extended attributes). | `st_birthtime` from `os.stat`. |
| Linux | `os.getxattr` for each of the two attributes, decoded as UTF-8 with replacement. | Each of the two reads fails with `ENODATA` (no attribute), `ENOTSUP` or `EOPNOTSUPP` (a file system that refuses `user.*` attributes: tmpfs before Linux 6.6, many NFS, SMB and FUSE mounts). | Null: Python 3.12 and 3.13 expose no birth time on Linux. |

A file system that refuses the attribute or stream kind counts as "no metadata present",
not as a failed lookup, so a corpus on such a volume reports no failures (DAT-031).

Value rules, applied after the read:

1. Windows: a leading UTF-8 byte-order mark is dropped; lines outside `[ZoneTransfer]`
   are ignored, and either line ending (CRLF or LF) is accepted. The section name and
   the keys match without regard to case. A key's value is the text after the first `=`
   to the end of its line, with no interpolation and no comment stripping, because URLs
   hold `%` and `;`. Whitespace around the key and the value is stripped. The first
   occurrence of a key wins.
2. A key, attribute or list item that is absent or empty fills null.
3. `os_meta_kind` is set when the stream or at least one attribute was present and its
   bytes were read, a malformed value (rule 5) included; a value not read under rule 4
   does not set it. Otherwise it is null.
4. A stream or attribute value larger than 64 KiB `[CAL]` is not read; the lookup has failed.
5. A value not of the expected form is malformed: a `ZoneId` that is not an integer, a
   macOS value that is not a property list holding a list, or a list item that is not a
   string. Only the fields it would fill are null, and the lookup has failed.
6. A birth time that is zero or negative is null, with outcome "no metadata present".

Not verified (research 13, section 7), and each is a cell of the "No metadata present"
column of the read table:

- that opening the `:Zone.Identifier` stream of a file that has none raises
  `FileNotFoundError` on Windows;
- the `errno` names of an absent attribute: `ENOATTR` on macOS and `ENODATA` on Linux;
- the errors of a file system that refuses the metadata kind: `ERROR_INVALID_NAME` on a
  Windows volume without streams, `ENOTSUP` on macOS, `ENOTSUP` or `EOPNOTSUPP` on Linux.

If one were wrong, absent metadata would be counted as a failed lookup, the outcome
DAT-031 avoids. The M1 native tests of DAT-031 on the three CI systems confirm the first
two on each system. A refusing file system cannot be produced on the CI runners, so the
third is tested by injecting the error. Every other error is a failed lookup (DAT-031).

| ID | Requirement |
|---|---|
| DAT-030 | Acquisition creates one origin record per acquired version, whether or not `store_originals` is on. |
| DAT-031 | An origin lookup has one of three outcomes. **Read**: the fields take the values found. **No metadata present** (the cases named in the read table above: no stream or attribute, or a file system that refuses that kind of metadata; a platform with no birth time; a birth time that is zero or negative): the fields stay null and nothing is counted, so a Linux corpus without download attributes reports no failures. **Failed** (any other error reading the stream, attribute or birth time; a value over the size limit; a malformed value; value rules 4 and 5): the fields it would fill stay null, ingestion goes on, and the run report counts it as a failed origin lookup. A lookup never fails ingestion. |
| DAT-032 | For `file` and `git_file` sources the plugin reads the download metadata of its own platform only, by the method of the read table above and the value rules, unless `ingest.origin.read_os_metadata` is false. It reads `fs_birthtime` by the same table whatever that setting: the `st_birthtime` of `os.stat` on Windows and macOS, null on Linux. |
| DAT-033 | A download or referrer value that is not a URL (for example the `HostUrl` `about:internet` on Windows) is stored as read, subject only to DAT-036. |
| DAT-034 | For a source the plugin fetched, the record holds the URL, final URL, retrieval time, ETag, Last-Modified, status and content type. Spec 03 uses the ETag and Last-Modified for conditional requests. |
| DAT-035 | For a file in a git working tree the record holds remote URL, commit, repository-relative path, branch and `vcs_dirty`, read by running `git`. Without git the fields stay null. |
| DAT-036 | The plugin removes the user-info part (`user:password@`) from every stored URL. When `ingest.origin.redact_query` is true it also removes the query string from the origin URL fields (`os_download_url`, `os_referrer_url`, `fetch_final_url`, `vcs_remote_url`). The `canonical_uri` of a URL source and its `fetch_requested_url` keep the query: it is part of the source's identity, and the next sync needs it to fetch (ING-011, SEC-083). |
| DAT-061 | In an export copy, spec 15 masks credential-bearing values in stored URLs: the `canonical_uri` of URL sources and the origin URL fields (SEC-290, SEC-083). A stored URL can therefore differ between a corpus and its export. Identifiers are not recomputed: `source_id` keeps the value derived from the unmasked URI. On the importing machine such a source is refetched only after its root is declared again with the full URL; the sync then matches it by `source_id` and stores the full URI again. |
| DAT-037 | Re-acquisition with the same hash writes a new origin record only when some origin field differs from the previous one. |
| DAT-038 | Origin records are never deleted while the version's ledger entry exists, and an originals purge does not touch them. |
| DAT-039 | `open_source` and the `missing` branch of `verify_citation` return the non-null origin fields as recovery hints (section 11.2). |

## 5. Originals

| ID | Requirement |
|---|---|
| DAT-050 | When `store_originals` is true (default), acquisition copies the raw bytes into the corpus's original store keyed by `content_sha256`, before the version becomes `current`, and sets `original_state` to `stored`. |
| DAT-051 | Versions in one corpus with identical bytes share one stored object, removed when `ref_count` reaches zero. Originals are not shared across corpora. |
| DAT-052 | When `store_originals` is false, acquisition still records `content_sha256` and the origin record, and sets `original_state` to `not_stored`. Changing the setting purges or backfills nothing by itself. |
| DAT-053 | Turning the setting on stores originals for versions acquired afterwards, and for an unchanged current version whose file a sync reads and whose hash equals `content_sha256` (spec 03). A sync never stores again the original of a version whose `original_state` is `purged`; only the restore action of spec 13 does. |
| DAT-054 | A failed copy (for example disk full) sets `original_state` to `not_stored`, warns in the run report and does not fail the document. |
| DAT-055 | An originals purge (tool `originals_purge`, spec 13) deletes the chosen stored objects, sets `original_state` to `purged` and writes `original_purged` with `bytes_freed`. It keeps `content_sha256`, the origin record, the extracted text and the chunks. |
| DAT-056 | A purge changes no verification outcome except the recovery options offered for a missing source. |
| DAT-057 | `corpus_info` (spec 07) and `status` (spec 13) report, per corpus: stored originals, stored bytes after deduplication, logical bytes before it, purged versions, versions not stored. |
| DAT-058 | When stored bytes exceed `ingest.originals.warn_bytes`, `status` carries a notice naming the size and offering the purge. The plugin never purges on its own. |
| DAT-059 | The stored original is the raw bytes, unmodified, and the version's `original_has_secret` is set when the secret scan found a secret (MST-125). Handling of flagged originals is spec 15. |
| DAT-060 | Each finding of the secret scan is stored as a secret-finding row (section 2.2), and the version records `secret_scan_mode` and `secret_rules_version` (SEC-072, SEC-073). The rows are replaced when the version is reprocessed and deleted with the version's extracted text. No query tool returns them; the run report, `document_list` (`has_secret`) and the export gate of spec 15 read them. |

## 6. Versions and history

Decision D-017.

| ID | Requirement |
|---|---|
| DAT-070 | A new `content_sha256` for an existing `source_id` creates a new version. The previous `current` version becomes `superseded` (with `superseded_at` and `replaced_by`) in the same transaction that makes the new one `current`. |
| DAT-071 | A version row changes after creation only in these fields. Always: `status`, the status timestamps, `replaced_by`, `searchable` and `original_state`. For a file touched without a content change: `source_mtime_ns` (ING-033; section 11.1, step 5). When the version is reprocessed from its original (MST-126, DAT-166): `parser_name`, `parser_version`, `extracted_text_sha256`, `processing_fingerprint`, `parse_status`, `doc_properties`, `scope_hints`, `page_count`, `language`, `original_has_secret`, `secret_scan_mode` and `secret_rules_version`. The identifiers, `content_sha256`, `size_bytes` and `ingested_at` never change. |
| DAT-072 | When a version stops being `current`, every chunk that is no longer indexed leaves all search indexes (keyword, dense, graph) in the same transaction (change propagation, section 9). |
| DAT-073 | A ledger event is written for every status change: `added` when a version becomes `current` (its `detail` carries the chunk count), `superseded`, `removed`, `expired`. `original_stored` is written when an original is stored after its version was created (the backfill of DAT-053, or a restore, OPS-196), `original_purged` by a purge (DAT-055) and `reprocessed` by DAT-166. Ledger events and version rows are permanent while the corpus exists. |
| DAT-074 | If `ingest.history.searchable` is true, a superseded version stays `searchable` and its chunks stay indexed until it expires. Search excludes non-current versions unless the query carries `as_of` (DAT-078). Turning the setting on affects only versions superseded afterwards. Turning it off enqueues a job that clears `searchable` on every superseded version and runs change propagation for them, so their chunks leave the indexes; the versions stay until they expire. |
| DAT-075 | Superseded and removed versions keep their extracted text and placements, so a stale citation can still show what it quoted. Expiry removes them. |
| DAT-076 | A non-current version expires when more than `ingest.history.retention_versions` non-current versions of its source exist (oldest first), or it has been non-current longer than `ingest.history.retention_days`. A value of 0 disables that limit. |
| DAT-077 | Expiry sets `status` to `expired`, deletes the version's placements, regions and extracted text, runs change propagation, and writes a ledger event. After the commit it releases the version's stored original with storage's per-version `release_originals(source_version_ids)` (STO-143): `original_state` becomes `purged`, an `original_purged` event follows the `expired` one, and the object is deleted when no other version holds it as `stored` (`ref_count` zero). A crash between the expiry commit and the release leaves the version `expired` with `original_state = 'stored'`; the next expiry pass releases every `expired` version still `stored`. The version row, date candidates and origin record remain. Test: a process killed between the expiry commit and the release; the next expiry pass sets `original_state = 'purged'` and writes the `original_purged` event. |
| DAT-078 | A query with `as_of = T` selects, per source, the newest `searchable` version whose document date (chosen by spec 08 from the date candidates) is on or before T. When a version has no date its `ingested_at` is used and the expanded item shows `date_basis = ingested_at`. A source with no such version is skipped. |
| DAT-079 | When `as_of` is given and history is not searchable, `as_of` filters current versions only, and the package carries the notice `DAT_HISTORY_NOT_SEARCHABLE`. |
| DAT-080 | An item from a non-current version shows `version_status` in the expanded form and the notice `DAT_NONCURRENT_VERSION`, naming the `as_of` date or the conflict that surfaced it. Superseded versions otherwise appear only inside a conflict, flagged (spec 08). |
| DAT-081 | Removing a source (spec 03 `document_remove`) sets its current version to `removed` and the source to `removed`, then follows DAT-072 to DAT-075. Removed versions expire under DAT-076. |
| DAT-082 | A source that a sync removed, and whose file later reappears, becomes `active` again at the next sync. If the content hash equals that of one of its retained versions, that version row becomes `current` again (a `source_version_id` is derived from the content hash, so no second row can exist); if the version had expired, its text and placements are built again. Otherwise a new version is created. Either way an `added` event is written. A source removed with `document_remove` stays removed (ING-044). |

## 7. Locators

### 7.1 Coordinates and parts

| ID | Requirement |
|---|---|
| DAT-100 | Character offsets count Unicode code points in the (masked) extracted text, from 0, end exclusive. Not bytes, not UTF-16 units. |
| DAT-101 | The extracted text uses `\n` as its only line break. Lines are 1-based and inclusive. |
| DAT-102 | Page numbers are 1-based physical page indexes. The printed label, when the format gives one, is kept as `page_label`. |
| DAT-103 | Code byte offsets are 0-based, end exclusive, and count bytes of the original file in its encoding. |
| DAT-104 | `line_count` of an extracted text is the number of lines of DAT-101, so it is the highest line number a locator can name in that text. The empty text has `line_count` 0. Any other text has one more line than it has `\n` characters, except that a final `\n` ends a line and opens none. So `"a"` has 1 line, `"a\nb"` has 2, `"a\nb\n"` has 2 and `"\n"` has 1. A producer computes it with this rule, and the repository refuses to store an extracted text whose `line_count` differs from it. |

A locator is a set of parts, each present only when the format can provide it.

| Part | Fields | Meaning |
|---|---|---|
| `text_quote` | `exact`, `prefix`, `suffix` | The quote and the characters around it. Survives re-extraction when offsets move. |
| `text_position` | `basis` (`extracted_text`), `start`, `end` | Character offsets. |
| `lines`, `page` | `start`, `end` (`page` adds `label`) | |
| `heading_path` | list of text | |
| `regions` | list of (`page`, `box`, `origin`, `unit`) | |
| `table_id`, `figure_id`, `cell_range` | text | |
| `symbol_path`, `byte_range` | text; `start`, `end` | Code only. |
| `native` | map | Section 7.4. |

| ID | Requirement |
|---|---|
| DAT-110 | `prefix` and `suffix` are up to `ingest.locator.affix_chars` code points from the extracted text, shorter at its ends. |
| DAT-111 | A quote locator addresses the quoted span, which lies inside its chunk's placement. It inherits the placement's page, heading path and table, figure and symbol fields. Its `regions` are the placement's regions whose character range overlaps the quote; if regions carry no range, all of them. |
| DAT-112 | `text_quote.exact` equals `extracted_text[start:end]` of the same locator. |
| DAT-113 | The address fragment (master spec section 5) is `page` for paginated formats, `line` for plain text, Markdown, code, CSV and structured text, and `char` otherwise. The address resolves the same way whichever it carries. |

### 7.2 What each format can provide

`Y` provided, `P` partly, `-` not available. Every format with extracted text
provides `text_quote` (research 04, section 12.3; decisions D-030, D-037).

| Format | Chars, lines | Page | Heading path | Regions | Table / figure id | Native address |
|---|---|---|---|---|---|---|
| PDF, text layer | Y | Y with label | P: outline, else font-size heuristic | Y: line boxes | - | - |
| PDF, layout extra | Y | Y | Y | Y | Y: cell grid, figure box and caption | - |
| PDF, scanned, no OCR | - | - | - | - | - | page index; no text |
| PDF, scanned, OCR extra | Y | Y | - | Y: OCR line boxes | - | - |
| Word | Y | **-** | Y: styles | - | Y: table, row, column | paragraph index |
| PowerPoint | Y | - | P: slide title | - | P: table cell | slide, shape id, notes flag |
| Excel | Y | - | - | - | Y: each named table, or the used range of a sheet with none | sheet, cell range |
| HTML | Y | - | Y | - | P | DOM path |
| Markdown | Y | - | Y | - | P | front-matter flag |
| EPUB | Y | - | Y | - | P: as HTML, through its spine items (D-076; CH-131) | spine item |
| Email | Y | - | - | - | P: tables of the HTML body when the message has no plain-text part, through the HTML parser; attachments are open point 3 (D-076; CH-131, CH-143) | Message-ID, part index, attachment name |
| Jupyter | Y | - | P: Markdown cell headings | - | P: tables of Markdown cells, through the Markdown parser (D-076; CH-131) | cell index, cell type, line range in cell |
| CSV | Y | - | - | - | Y: the file is one table (D-076; CH-131) | row range, column names |
| JSON, YAML, XML | Y | - | - | - | - | JSON pointer, YAML mark, XML line |
| RTF, plain text | Y | - | - | - | - | - |
| Source code | Y | - | - | - | - | `symbol_path`, `byte_range`, language; path and commit from the origin record |
| Images | Y with OCR extra, else no text | - | - | Y with OCR extra | - | file hash |

### 7.3 Known limits

| ID | Requirement |
|---|---|
| DAT-120 | Word files carry no page numbers, because the format does not store them. Their citations have `page` null and rely on heading path, table identifiers and offsets. The plugin does not estimate pages. |
| DAT-121 | PowerPoint, Excel, EPUB, HTML and the text formats have no page. Their slide, sheet or spine item is a `native` part. |
| DAT-122 | In the base install a PDF with no text layer yields no extracted text and no evidence. The run report names the document and says the OCR extra would read it. |
| DAT-123 | A PDF heading path from the font-size heuristic is marked `heading_path_source = heuristic` in the expanded form. |
| DAT-124 | For converted formats (all except plain text, Markdown, code, CSV and structured text), lines refer to the extracted text, not to the original file. |
| DAT-125 | A quote has `regions` only where the parser reported boxes. |
| DAT-126 | For plain text, Markdown, code, CSV, JSON, YAML and XML, the extracted text equals the decoded file text with line endings normalized to `\n` (and secrets masked, MST-124), so line numbers are the source file's line numbers. Spec 03 parsers must honor this. |

### 7.4 Native address and table identifiers

The last column of 7.2 names the parts of each format's native address. Spec 03
(section 8.3) names the `native` key that holds each part and may add keys for a
format; it does not drop a part named there (CH-131). A `table_id` or `figure_id` is
`t<n>` or `f<n>`, numbered in reading order from 1, unique within a version and
stable while the version and parser version are unchanged.

A placement's `cell_range` is not its `native` cell range: the Excel parser's
`native.cell_range` is the range of the block it is on (a table; a row outside named
tables, or every row when `ingest.special.tables` is off), while the placement's
`cell_range` names the rows its chunk covers. Spec 03 records it (ING-142) in this
form, tested under ING-142 (CH-131, CH-143):

- It is set on a table's row-group chunks only; every other chunk has `cell_range`
  null. A piece of a split row (ING-143) carries that row's range.
- It names the whole rows the chunk covers, across every column of the table, in
  spreadsheet form `<column><row>:<column><row>`.
- For an Excel table, whose block's `native.cell_range` holds a sheet address, it is
  the sheet's own range of those rows, offset from the table's first cell: a table at
  `C5:E11` gives `C5:E6` for its first two rows and `C7:E8` for the next two.
- For every other table it is relative to the table: column `A` is its first column
  and row 1 its first row, header rows counted and a Markdown delimiter row not, so
  `A2:C5` is rows 2 to 5 of a three-column table.
- Rows are counted as the unmasked extracted text lays them out, so a mask never
  shifts a range.
- When a table held in one block does not have one line per grid row (nor, for
  Markdown, one per grid row besides the delimiter row), each line of the block
  counts as a row, in order, blank lines included in the count, and the range counts
  those lines; the row numbers can then pass the grid's row count, and a Markdown
  delimiter row is counted. The columns still span the grid's columns.

## 8. Derived artifacts

### 8.1 Entities

| Entity | Field | Type | Meaning |
|---|---|---|---|
| derived artifact | `artifact_id`, `corpus_uid` | ids | |
| | `kind` | enum | `context_prefix`, `table_summary`, `figure_description`, `entity`, `relation`, `community_report`, `corpus_card`. `entity` and `relation` artifacts hold LLM-written descriptions (T5). Entity nodes and communities themselves are graph rows, not artifacts (spec 04, section 8.1). |
| | `text`, `text_sha256` | text, hex | `text` is null after tombstoning. |
| | `generator` | record | Below. |
| | `input_fingerprint` | hex | SHA-256 over the sorted (`input_id`, `input_hash`) of all links, plus the generator fingerprint. The bytes are D-109's: the compact JSON array `["input_fingerprint", [[input_id, input_hash], ...], generator_fingerprint]` written in D-101's form, with one pair per link, duplicates kept, sorted by `input_id` and then by `input_hash`, comparing strings by Unicode code point. The value is the full 64 lowercase hex characters of the digest, not truncated as an identifier is. |
| | `status` | enum | `valid`, `stale`, `tombstoned`. |
| | `generated_at`, `invalidated_at`, `invalid_reason` | | |
| generator | `generator_kind` | enum | `llm`, `local_model`, `algorithm`. |
| | `provider`, `model`, `model_version` | text, null | Provider per spec 09. |
| | `prompt_sha256` | hex, null | Hash of the prompt template. |
| | `parameters`, `code_version` | map, text | For example temperature, maximum tokens, resolution; plugin version. |
| | `generator_fingerprint` | hex | Hash of the fields of this record that change the output (spec 09, MOD-242). It enters `artifact_id` (master section 5) and `input_fingerprint`. |
| derivation link | `artifact_id`, `input_kind`, `input_id` | | `input_kind` is `chunk` or `artifact`. |
| | `input_hash` | hex | `text_sha256` of the input at derivation time. |
| | `role` | enum | `support` (grounds the artifact), `context` (shown to the generator but not what the artifact states), `member` (links a community report to the `entity` artifacts of its community's members). |
| | `support_start`, `support_end` | integer, null | Offsets inside the input chunk's `text`, 0-based. |

A `table_summary` is grounded in the row-group chunks of its table through
`support` links. It is returned as `derived` with grounding, never as source text.

| ID | Requirement |
|---|---|
| DAT-140 | Every artifact has a generator record, an `input_fingerprint` and at least one link at creation. A producer that cannot name its inputs does not create the artifact. |
| DAT-141 | Every chunk or artifact the generator was shown is recorded as a link, with role `context` when it is not grounding. A `context` input that is lost stales the artifact. |
| DAT-142 | A link records the input's hash at derivation time. The full link set is stored without a cap. Only what is shown to a caller is capped (DAT-196). |
| DAT-143 | Links are queryable from an artifact to its inputs, and from a chunk or artifact to everything depending on it, transitively. |
| DAT-144 | A derived artifact is never returned as source text. Its evidence item has `kind` `derived` (MST-080). |
| DAT-145 | `input_fingerprint` is recomputable from the current inputs and the generator record without calling a model. A mismatch means stale. |
| DAT-146 | `artifact_id` never changes after creation. |
| DAT-147 | Embedding vectors, keyword rows and graph passage nodes are index assets with fingerprints (MST-121), not artifacts. They are removed with their chunks. Storage may keep a removed chunk's vector for `data.vectors.reuse_grace_hours` (STO-103), marked orphaned, so that the same index text reappearing under a new chunk identifier (a moved or renamed file) reuses it instead of being embedded again (STO-102, STO-103). An orphaned vector is not an index entry: no search reads it and the audit of DAT-170 ignores it. |
| DAT-148 | A `table_summary` has `support` links to every row-group chunk of its table in that version. Its text is never stored in a chunk's `text`. |

## 9. Change propagation

Runs inside the job that caused the change, when a source version is superseded,
removed, expired or reprocessed (DAT-166). Because chunk identity is content-based, a chunk that appears in
both the old and the new version keeps its `chunk_id` and so keeps its dependents, and
its embeddings and index rows unless its index header changed (step 1); it only gets a
new placement, and that new header. Only chunks that disappear trigger invalidation.

1. Open one write transaction. For a supersession, write the new version's chunks and
   placements. A chunk whose `chunk_id` already exists gets only a new placement; any
   other chunk gets a new row. When such a kept chunk's incoming `index_header` differs
   from the stored one, the new header is written in place, and the chunk, when it stays
   indexed, is passed to spec 04's indexing entry point in `changed` (spec 04, section
   2.4, TIR-025), which replaces its keyword row and lists it for re-embedding (TIR-063).
   A reprocess (DAT-166) does the same for the chunks it keeps.
2. Update statuses: the new version `current` and the old `superseded`, or `removed`
   or `expired`.
3. Compute the **lost set**: chunks with a placement in the changed version and no
   placement in any `current` version.
4. Remove from every index asset (keyword, vector, graph passage nodes) the chunks that
   are no longer indexed, that is, with no placement in a `searchable` version.
5. Collect the **affected set**: every artifact with a link whose input is a lost chunk.
6. For each affected artifact, count its `support` and `member` links whose input is
   live (a live chunk, or an artifact still `valid`). If none, set `tombstoned`, erase
   `text`, and keep id, kind, generator, fingerprint and links. Otherwise set `stale`.
   A lost `context` input sets `stale` when support remains. A `context_prefix` that
   leaves `valid` here while its support chunk stays indexed passes that chunk to the
   indexing entry point in `changed`, so its keyword row is rebuilt in this transaction
   from the prefix that stays `valid`, if any (spec 04, TIR-125).
7. Repeat 5 and 6 for artifacts whose inputs include an artifact just changed, until no
   artifact is added. The closure uses a recursive query over links.
8. Invalidate caches holding old content. Raise the index epoch (MST-123), on which
   every result-cache entry is keyed. Delete the entries of the query-time LLM cache
   (spec 04, TIR-276) whose inputs include a lost chunk. LLM-written text that can be
   returned as evidence is held only as derived artifacts (context prefixes,
   descriptions, reports), which steps 5 to 7 have already handled. Any other cache a
   spec adds is keyed on the index epoch or on the content hashes of its inputs.
9. Delete chunk rows with no placement left in a retained version (DAT-011).
10. Write the ledger event with the counts of artifacts staled and tombstoned. Commit.
11. Enqueue regeneration for stale artifacts per the corpus's lazy or eager mode. Paid
    or delegated regeneration is a job that needs consent (master spec section 6.3).
12. Run the audit query (DAT-170); report the result in the run report.

| ID | Requirement |
|---|---|
| DAT-160 | Steps 1 to 10 happen in one transaction. A reader never sees an unindexed-version chunk in an index, or a `valid` artifact whose only support is a lost chunk. |
| DAT-161 | A sync that finds a source unchanged (same `content_sha256`) runs none of this. |
| DAT-162 | A new version whose chunks all existed in the old version invalidates no artifact and re-embeds nothing, except a chunk whose index text changed (TIR-063). |
| DAT-163 | An artifact supported by chunks of two sources survives the removal of one as `stale`, and is tombstoned only when its last supporting chunk is lost. |
| DAT-164 | Stale artifacts are not returned unless `query.stale_derived` is `flag`, in which case they carry `verification` `stale`. Tombstoned artifacts are never returned. |
| DAT-165 | Regeneration with changed inputs or a changed generator creates a new artifact, with the new `artifact_id` that master section 5 derives, and tombstones the old one. Regeneration with the same kind, inputs and generator has the same `artifact_id`: it is skipped while that artifact is `valid`, and otherwise rewrites that row's `text`, `text_sha256`, `generated_at` and `status`. No other field of an artifact is edited in place. For a `context_prefix` accepted from a work item, the old prefix is tombstoned in the owning job's follow-on step, not in the accepting transaction (spec 04, TIR-125). |
| DAT-166 | **Reprocessing** a version (MST-126, ING-045) runs steps 1 to 12 with that version as both the old and the new one. Step 1 replaces its extracted text, placements, regions and secret findings and adds date candidates (DAT-092). Step 2 changes no status. The lost set of step 3 is the chunks that had a placement in the version before and have none in any `current` version after; a changed chunker version changes chunk identifiers, so every old chunk of the version can be lost. Step 10 writes a `reprocessed` event with the processing fingerprint before and after and the chunk counts. |
| DAT-170 | After propagation, the audit query finds no index entry, cache entry, `valid` artifact, or live reference to a lost chunk that is no longer indexed. Under searchable history (DAT-074) a lost chunk may stay indexed while a retained version holds it; the audit does not count its index entries. A non-empty result is logged at error level and written to the run report; it does not roll back the change. |
| DAT-171 | A test supersedes a version, removes a source and expires a version, and checks after each that the audit query is empty. |

## 10. Citation fields

Master spec section 8 defines the shapes. This section says what each field is made
from. The version pin in every address (section 5) and the `native` entry in `where`
(MST-087) are master-spec rules.

| Field | Content |
|---|---|
| `id` | Label `E1`, `E2`, ... per package. The short label the agent cites. |
| `kind` | `source_text` or `derived`. |
| `text` | `source_text`: the quote, `extracted_text[start:end]`. `derived`: the artifact text. |
| `source` | `corpus` (`corpus_id`), `title` of the version, `address` with pin and fragment. |
| `where` | `page` (first page or null), `lines` (`[start, end]`), `heading_path`; `native` per MST-087. |
| `doc_date` | The date spec 08 chose, or null. |
| `verification`, `conflicts` | Section 11; conflict labels (spec 08). |
| `derived_kind`, `grounding` | Derived items only. |

Expanded form adds the following to the compact form (MST-088 adds the index epoch at
package level).

| Field | Content |
|---|---|
| `locator` | The full locator (7.1), each part only when present. |
| `version` | `source_version_id`, full `content_hash` (the version's `content_sha256`), `ingested_at`, `source_modified_at`, `status`, `date_basis` when `as_of` applies, all `date_candidates`. |
| `authority_class`, `retrieval` | From the source; rank, per-stage scores, stages run, tier, weight (spec 05). |
| `origin` | Non-null fields of the origin record of the cited version. |
| `verification_detail` | `status`, `checked_at`, `reason`, `basis`. The compact `verification` string stays, so the expanded form is a superset (DAT-194). |
| Derived items | Full `grounding` (source-text records), `generator`, `artifact_status`, `citable_as_source_text` (always false). |

| ID | Requirement |
|---|---|
| DAT-190 | Every evidence item carries the version pin in `source.address` and a `where` with at least one of `page`, `lines`, `native`. For a `derived` item these, the `title` and the version fields are those of its first grounding entry, `support` links first (DAT-196). A transient derived item with no stored artifact (TIR-180) is described the same way, from the spans it cites. |
| DAT-191 | Labels are unique within a package. The same chunk cited twice keeps one label. |
| DAT-193 | The compact form carries no locator part, score or date candidate that master spec section 8 does not list. |
| DAT-194 | The expanded form of an item is a superset of its compact form. |
| DAT-195 | A derived item's text is never placed in a `source_text` item. The two kinds never share a label. |
| DAT-196 | A derived item's compact `grounding` lists at most `query.grounding_display_max` entries, each with `address`, `where` and `text`, plus `grounding_total`. The expanded form lists all, `support` links first. |
| DAT-197 | An item from a non-current version has `where` and `address` describing that version. |
| DAT-198 | The `text` of a `source_text` item is a span of a chunk's `text`, taken through its placement; it is never taken from index text. |

## 11. Verification at query time

Every returned item has `verification` computed during that query; nothing is read
from a stored status.

### 11.1 Statuses and algorithm

| Status | Meaning | Reasons |
|---|---|---|
| `verified` | The cited version is current, the live source matches it, and the quote equals the stored extracted text at its offsets. | `ok_stat` (size and mtime equal), `ok_hash` (hash equal after a stat difference), `url_current` (URL source, version current, not re-fetched) |
| `stale` | Exact against the version it cites, but that version is no longer the live truth. | `superseded` (newer version in corpus), `changed_on_disk` (hash differs), `changed_unhashed` (stat differs, file over the size limit), `quote_mismatch` (stored quote differs from text at offsets; integrity error), `artifact_stale`, `grounding_stale` |
| `missing` | The live source cannot be found or read, or the version left the corpus. Stored text still holds the quote unless the version expired. | `file_not_found`, `unreadable`, `removed_from_corpus` (status `removed` or `expired`), `grounding_missing` |

Algorithm, per distinct source version in the result (each checked once per query):

1. Version `superseded`: `stale`, `superseded`. Version `removed` or `expired`:
   `missing`, `removed_from_corpus`. No disk access.
2. `uri_kind` is `url`: `verified`, `url_current`, with `basis` `last_fetch` and the
   `fetch_at` time. No network access.
3. `stat` the live file. For a folder or file source its path is the root's current
   `path` joined with the source's relative path (ING-011, ING-014), and for a git
   source the working tree's current path joined with the repository-relative path,
   so a moved root or an imported corpus still verifies. The origin record's
   `fs_path` is a recovery hint only (11.2). Absent, or the root is not declared on
   this machine: `missing`, `file_not_found`. Unreadable: `missing`, `unreadable`.
4. Size equals `size_bytes` and mtime equals `source_mtime_ns`: `verified`, `ok_stat`.
5. Otherwise, if size exceeds `query.verification.max_hash_bytes`: `stale`,
   `changed_unhashed`. Else hash the file. Equal: `verified`, `ok_hash`, and refresh the
   recorded mtime if the database is writable without waiting. Different: `stale`,
   `changed_on_disk`.
6. Whatever steps 1 to 5 returned, compare each `source_text` item's quote with the
   extracted text at the offsets of its version's placement. Mismatch: `stale`,
   `quote_mismatch`, unless the item is already `missing`.
7. A derived item takes the worst of its artifact status and its grounding items, in
   the order `missing`, `stale`, `verified`. Its reason is `artifact_stale`,
   `grounding_stale` or `grounding_missing`, naming what set the status.

| ID | Requirement |
|---|---|
| DAT-210 | Verification follows this algorithm. A query on an unchanged corpus whose files keep size and mtime reads no file content. |
| DAT-211 | A file touched without a content change returns `verified` with `ok_hash`. |
| DAT-212 | Verification makes no network request. A URL source is never `missing` through verification alone. A change to a URL is found by a sync, which makes a conditional request (spec 03). |
| DAT-213 | `stat` calls run concurrently. A path slower than `query.verification.timeout_ms` returns `missing` with `unreadable` and delays nothing else. |
| DAT-214 | `checked_at` is the time the check ran. |
| DAT-215 | `query.verification.always_hash` true hashes every file in step 4 as well. |
| DAT-216 | Verification writes nothing except the optional mtime refresh in step 5. |

### 11.2 Recovery offered for a missing source

The item stays in the results. The expanded form lists the options that apply, in
this order.

| Option | Offered when | Content |
|---|---|---|
| Stored text | The version's extracted text exists | The quote and its context, through `open_source`. |
| Stored original | `original_state` is `stored` | The path of the stored object. |
| Origin hints | Any origin field is non-null | Original path; download and referrer URLs; for fetched sources the URL, ETag and Last-Modified; for git files the remote URL, commit, relative path and `vcs_dirty` (a dirty file cannot be rebuilt from the commit). |

| ID | Requirement |
|---|---|
| DAT-220 | A `missing` item lists every option that applies and none that does not. |
| DAT-221 | The plugin fetches, clones or restores nothing to perform recovery. It reports what exists. |
| DAT-222 | Restoring a stored original to its old path happens only when the caller asks, through an administrative action outside this spec (spec 13, OPS-190 to OPS-196). |

## 12. Guarantees

Decision D-020. Each is checkable against any query result.

| ID | Requirement |
|---|---|
| DAT-250 | Every evidence item has a `source_version_id`, a `content_hash` and a locator with at least one of `text_position`, `lines`, `page`, `native`. For a derived item they are those of its first grounding entry (DAT-190). A violating item is dropped and logged at error level. |
| DAT-251 | For every `source_text` item, `text` equals the stored (masked) extracted text of the cited version at `[start:end)` of its `text_position`, character for character, and lies inside a chunk `text` at that version's placement. |
| DAT-252 | Every `derived` item has a `grounding` list with at least one `source_text` entry and is never labelled or returned as `source_text`. A derived item with empty grounding is dropped and logged. |
| DAT-253 | Every returned item has a `verification` value computed during the query. |
| DAT-254 | No chunk is returned as current evidence unless it is live. A non-current version appears only under DAT-078, DAT-080 or inside a conflict, marked. |
| DAT-255 | After a supersession, removal or expiry, no artifact whose only support is a lost chunk is returned, and every artifact with lost support is `stale` or `tombstoned` (DAT-163, DAT-170). |
| DAT-256 | An export followed by an import (spec 13) preserves DAT-250 to DAT-255. |
| DAT-257 | Ingesting a file with unchanged bytes leaves every `chunk_id`, `artifact_id` and ledger row unchanged and writes no event. |
| DAT-258 | A quote of a secret span is the mask, never the secret (MST-124). |

## 13. Tools

Spec 10 defines parameters and results. Both are `query` toolset tools, need no
approval, and return text inside the untrusted-content envelope (MST-086).

**`open_source`** returns the text of a source, or part of it, from the stored
extracted text. Inputs: `address` (optional pin and fragment; without a pin the current
version) or `evidence_id`; optional `range` (line, character or page; default the
fragment, else the whole text up to a limit), `context` (lines or characters around
it) and `max_chars` (default `query.open_source.max_chars`, spec 10; a truncated result
gives the next range); `want` is `text`
(default) or `original_path`. Output: the text slice, its locator, the version record,
the verification result, the non-null origin fields, the original state and, for
`original_path`, the stored original's path. Errors: `DAT_SOURCE_NOT_FOUND` (no such source, or not visible
under spec 07 access rules), `DAT_VERSION_NOT_FOUND` (unknown pin), `DAT_TEXT_EXPIRED`
(the version expired; the error carries its ledger entry), `DAT_RANGE_INVALID`,
`DAT_ORIGINAL_UNAVAILABLE` (`original_state` is not `stored`; the error carries the
origin hints). For an original flagged as holding a secret, `original_path` returns
`SEC_ORIGINAL_FLAGGED` and no path (SEC-100, MST-125).

**`verify_citation`** checks a citation the caller holds. Inputs: `evidence_id` (the
caller's latest package in the session) or `address`, with optional `quote`. Output: `status`, `reason`, `basis`, `checked_at`; `quote_matches_stored` (the supplied
or item quote equals the stored text at the offsets); the cited and the current version;
`re_anchor` when the status is `stale` or the offsets no longer match; recovery options
when `missing`. Errors: `DAT_CITATION_UNRESOLVABLE`, `DAT_SOURCE_NOT_FOUND`.

Re-anchoring searches only the source's current stored version: an exact search using
`prefix` and `suffix`, then a fuzzy one accepting at least
`query.verification.reanchor_min_similarity`. It reports `found` with new offsets,
lines, page and similarity, or `not_found`. If the live file changed and was not
synced, the tool says so and does not parse it.

| ID | Requirement |
|---|---|
| DAT-270 | `open_source` returns text only from the stored extracted text, never raw original bytes. |
| DAT-271 | `open_source` returns the same verification fields as a search result for that version. |
| DAT-272 | `verify_citation` on an item from a current, unchanged source returns `verified` and `quote_matches_stored` true. |
| DAT-273 | `verify_citation` on an item whose file was edited and then synced returns `stale`, `superseded` and, when the quote still exists, `re_anchor.found` true with offsets that satisfy DAT-251 in the current version. |
| DAT-274 | `verify_citation` never parses the live file, never uses the network and never writes to the corpus. |
| DAT-275 | Both tools emit one telemetry event (MST-110, stage `verify` or `open`) with status and latency. |

## 14. Configuration keys

| Key | Type | Default | Meaning |
|---|---|---|---|
| `ingest.originals.store` | bool | true | Default `store_originals` for a new corpus. |
| `ingest.originals.warn_bytes` | integer | 10 GiB `[CAL]` | Stored-original size that triggers the `status` notice. |
| `ingest.origin.read_os_metadata` | bool | true | Read OS download metadata (DAT-032). |
| `ingest.origin.redact_query` | bool | false | Remove query strings from stored origin URLs (DAT-036). |
| `ingest.history.searchable` | bool | false | Default `history_searchable` for a new corpus. |
| `ingest.history.retention_versions` | integer | 3 `[CAL]` | Non-current versions kept per source; 0 is no limit. |
| `ingest.history.retention_days` | integer | 365 `[CAL]` | Days a non-current version is kept; 0 is no limit. |
| `ingest.locator.affix_chars` | integer | 32 `[CAL]` | Length of `prefix` and `suffix`. |
| `query.stale_derived` | enum | `exclude` | `exclude` or `flag` (DAT-164). |
| `query.grounding_display_max` | integer | 5 `[CAL]` | Grounding entries in a compact derived item. |
| `query.verification.always_hash` | bool | false | Hash every file (DAT-215). |
| `query.verification.max_hash_bytes` | integer | 256 MiB `[CAL]` | Largest file hashed during a query. |
| `query.verification.timeout_ms` | integer | 2000 `[CAL]` | Time limit for one path check. |
| `query.verification.reanchor_min_similarity` | number | 0.85 `[CAL]` | Fuzzy match floor for re-anchoring. |

## 15. Logging

| ID | Requirement |
|---|---|
| DAT-280 | Each supersession, removal or expiry logs at info: source, versions, artifacts staled and tombstoned, caches purged, duration. A non-empty audit, a dropped item (DAT-250, DAT-252) and `quote_mismatch` log at error with the offending references. An origin lookup failure logs at debug and a failed original copy at warning; both are counted in the run report. Each verification stage emits one telemetry event with items checked, counts by status, files hashed and latency. |

## Open points

Numbers 1 and 2 were used; they are not reused.

3. **Tables in an email's attachments.** Spec 03 reads an email's attachments one
   level deep. Whether a table in an attached Word, Excel, HTML or other file gives
   the email's version table ids (and `has_tables`), or only the attachment's own
   blocks, is settled by M1 P2 Task 21 (email and notebooks) with 7.2's Email row.
