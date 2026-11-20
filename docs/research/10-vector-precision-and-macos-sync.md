# 10 - Float16 embedding storage, and macOS cloud-sync and file-system detection

Date: 2026-11-20. Web research only. Nothing was installed, downloaded or run.
Labels: [V] verified from a primary source (vendor docs, the paper, a standard, the SQLite/Apple/Microsoft pages); [S] secondary (blog, forum, community post, article by a third party); [C] my own calculation; [U] unverified.
Several fetches returned only a summary by a small model, not the raw page. Those are marked "summary only".

## 1. The question

Is float16 storage of L2-normalized embeddings a safe default for exact cosine search, and how should a local tool detect macOS locations (iCloud Drive, File Provider folders, network and user-space file systems) where a WAL-mode SQLite database must not live?

## 2. Conclusions first

- Part A: Yes. Float16 storage of normalized embeddings is a safe default for exact search. The best evidence is a paper measuring MTEB retrieval nDCG@10 for two models: float32 0.595 vs float16 0.595 (bge-small) and 0.593 vs 0.594 (nomic), within 0.2% [V]. Vendor tests on pgvector, Vespa (bfloat16) and SingleStore agree: differences are inside noise. I found no published case where float16 storage of unit-norm vectors hurt. Absence of reports is not proof, so keep a cheap self-check (section 3.4).
- Part B: There is no reliable cheap detector for "iCloud Desktop & Documents is on". Path rules are reliable for File Provider folders and iCloud Drive proper. For Desktop and Documents, combine a path rule (resolve symlinks, check the real path) with a dataless-file flag check on the database directory. The Finder preference keys are undocumented and should only be a hint.
- Surprising: no source I found documents SQLite WAL corruption inside File Provider folders specifically. The risk case rests on SQLite's own rules (WAL needs shared memory on one host; journal/WAL must stay paired with the database) and on file-provider eviction mechanics. Treat it as strongly expected but not measured.

## 3. Part A - float16 storage

### 3.1 Published measurements

| Source | Format | Result | Label |
|---|---|---|---|
| Paper on embedding compression, MTEB retrieval, nDCG@10 averaged over retrieval datasets, bge-small-en-v1.5 (384-d) and nomic-embed-text-v1.5 (768-d). https://arxiv.org/html/2505.00105v1 (abstract https://arxiv.org/abs/2505.00105) | float32 / float16 / bfloat16 / fp8 e4m3 / fp8 e5m2 | bge-small: 0.595 / 0.595 / 0.595 / 0.594 / 0.593. nomic: 0.593 / 0.594 / 0.592 / 0.594 / 0.592. Paper says float8 loses under 0.3%. | [V] for the paper's numbers (summary only for the table) |
| Vespa, bfloat16 for BGE models, BEIR trec-covid nDCG@10. https://blog.vespa.ai/bge-embedding-models-in-vespa-using-bfloat16/ | float32 vs bfloat16 | bge-small 0.7395 vs 0.7346 (-0.005); bge-base 0.7662 vs 0.7656 (-0.0006). One dataset. Query-time conversion cost 20-30% in Vespa. | [V] vendor blog, summary only |
| Supabase on pgvector 0.7.0 `halfvec` (HNSW). https://supabase.com/blog/pgvector-0-7-0 | float32 vs float16 | Recall 0.945 for both at ef_search=40; 0.819 vs 0.809 at ef_search=10. Index build 264 s vs 90 s. Column labels in the table were inferred by the searcher. | [S] summary of search snippet, not read in full |
| Neon on `halfvec`. https://neon.com/blog/dont-use-vector-use-halvec-instead-and-save-50-of-your-storage-cost | float32 vs float16 | Storage down nearly 50%, build 23% faster, equivalent recall. | [S] snippet only |
| pgvector issue 326. https://github.com/pgvector/pgvector/issues/326 | float32 vs float16 | Recall differences about 0.001-0.002 at most ef_search values; index 538 MB vs 782 MB. | [S] snippet only |
| SingleStore, GIST 1M. https://www.singlestore.com/blog/float16-vector-type-support-in-singlestore-cheaper-faster-better/ | F32 vs F16 | Statistically equivalent recall; sub-1% variation attributed to ANN noise. | [S] snippet only |

Caveat on all rows: most of the pgvector, SingleStore and Neon figures are for approximate indexes (HNSW), where index noise swamps the quantization effect. The arXiv paper is the closest to the project's case, because it compares stored-vector formats on retrieval quality. The project's case is stricter: exact search, so the only error source is the 16-bit rounding. I did not find an exact-search float16 study with recall@k, near-tie or rank-flip statistics. That is a gap [U].

I did not verify Qdrant, Milvus, Weaviate or Elasticsearch float16/bfloat16 documentation in this pass. The search results did not surface them, which is not evidence that they have none.

### 3.2 Format facts

| Format | Exponent / mantissa bits | Max | Min normal | Min subnormal | Label |
|---|---|---|---|---|---|
| float16 (IEEE binary16) | 5 / 10 (11 bits precision) | 65504 | 6.10e-5 | 5.96e-8 | [V] https://en.wikipedia.org/wiki/Half-precision_floating-point_format (secondary encyclopedia, matches IEEE 754) |
| bfloat16 | 8 / 7 (range of float32) | about 3.4e38 | about 1.2e-38 | n/a | [S] same page gives bit counts; range values are standard but not on that page |

Calculation [C]: float16 rounds each component to a relative error of at most 2^-11, about 4.9e-4. For a unit vector the error in a cosine is the sum over components of (x_i times e_i times y_i-like terms), which averages out. A rough estimate is a cosine error of order 1e-4 or below. Two documents whose true cosines differ by less than that may swap places. With bfloat16 (8 bits precision) the equivalent figure is about 8 times larger, about 4e-3 per component relative, giving cosine errors of roughly 1e-3 order. Both are [C], not measured.

### 3.3 Where float16 could hurt

| Concern | Finding | Label |
|---|---|---|
| Overflow | Unit-norm components are at most 1, far under 65504. No overflow. Un-normalized vectors with large norms (above 65504 per component) would overflow to infinity; rare, but a guard is cheap. | [C] from format facts |
| Underflow | Components smaller than 6e-8 flatten to zero, smaller than 6e-5 lose precision (subnormal). For a 4096-d unit vector a typical component is about 1/64 = 0.016, so only near-zero components are affected, and these contribute almost nothing to the dot product. | [C] |
| Very high dimensions | Per-component error does not accumulate in a way that grows with dimension for unit vectors (errors are independent, the sum of squared components is fixed at 1). I found no report of dimension-specific harm. | [C]; no published report found [U] |
| Models whose activations break in fp16 | That is an inference problem, not a storage problem. EmbeddingGemma needs fp32/bf16 for inference (research 03 line 146, from the model card). The output vector it produces can still be stored as float16 after it is computed in fp32/bf16. | [V] via research 03 |
| Near-tie ranking changes | Expected but small. Not measured in any source found. | [U] |
| Matryoshka truncation and re-normalization | Truncate and re-normalize in float32, then store as float16. Do not renormalize in float16. | [C] design advice |

### 3.4 bfloat16 vs float16 for normalized vectors

- float16 has 3 more mantissa bits, about 8 times finer resolution. For values in [-1, 1] the extra range of bfloat16 is not needed. float16 is the better storage format for unit vectors [C].
- Measured retrieval is the same for both in the paper: 0.595 vs 0.595 (bge-small), 0.594 vs 0.592 (nomic) [V]. bfloat16 is a good choice only if the same bytes must also serve a bf16 inference runtime or a platform with native bf16 dot products.
- numpy has no float16 BLAS path (research 04 section 6.2: 2.8 s per query). The project's design of converting once to a float32 matrix is therefore the right one.

### 3.5 Verdict and cheap safeguards

Float16 is a safe default for normalized embeddings with exact search. Suggested safeguards (all [C], design advice):

1. Normalize in float32 before the cast; store the model's norm only if vectors are un-normalized.
2. Refuse the cast (store float32) if any component's absolute value exceeds 60000 or any value is NaN/inf.
3. Optionally at index build, on a sample of 1000 chunks, compare float32 and float16 top-10 for 100 random queries and log overlap; warn below 0.99. This is the "self-check".
4. Record `dtype` per row (already in the design, research 04 section 12.1), so float32 can be selected per space.

## 4. Part B - macOS sync and file systems (macOS 14 to current, 26.x)

### 4.1 Where sync folders live

| Client | Location | Notes | Label |
|---|---|---|---|
| iCloud Drive | `~/Library/Mobile Documents/com~apple~CloudDocs/` (the Finder "iCloud Drive"). Per-app containers are `~/Library/Mobile Documents/<bundle-id>/`. | iCloud Drive adopted File Provider fully in macOS 14 (Sonoma). | [S] location from https://eclecticlight.co/2024/03/13/desktop-documents-folders-in-icloud-drive/ ; File Provider adoption from https://eclecticlight.co/2026/05/09/explainer-file-provider-and-cloud-services/ |
| Dropbox (File Provider) | `~/Library/CloudStorage/Dropbox` (account suffix may be added for multiple accounts) | Dropbox says its folder "will be moved to ~/Library/CloudStorage"; opting out returns it to the original location without naming it. Some users can now place it on an external APFS drive (macOS 15.4+, under 500,000 files). | [V] https://help.dropbox.com/installs/macos-support-for-expected-changes (summary only); external-drive details [S] https://teamdynamix.umich.edu/TDClient/30/Portal/KB/Article/13897/Dropbox-File-Provider-on-macOS-Computers |
| Dropbox (legacy) | `~/Dropbox` | Legacy path inferred; the page did not name it. | [U] |
| OneDrive | `~/Library/CloudStorage/OneDrive-<Name>` (e.g. OneDrive-Personal). Default setup places a symlink from the user's chosen folder to this path. Files On-Demand needs APFS. Newer client can put the sync root on an external APFS drive. | | [S] search summary of https://techcommunity.microsoft.com/blog/onedriveblog/inside-the-new-files-on-demand-experience-on-macos/3058922 and https://techcommunity.microsoft.com/blog/onedriveblog/improved-filename-and-external-drive-support-for-onedrive-mac/4372026 |
| Google Drive, Box | `~/Library/CloudStorage/GoogleDrive-<account>` and `~/Library/CloudStorage/Box-Box` | Names from general knowledge; the "all cloud storage lives under ~/Library/CloudStorage" statement is from TidBITS. | [S] https://tidbits.com/2023/03/10/apples-file-provider-forces-mac-cloud-storage-changes/ ; exact folder names [U] |
| Third-party mount tools (ExpanDrive, Mountain Duck, etc.) | Also `~/Library/CloudStorage/` when they use File Provider | | [S] https://www.expandrive.com/mac |
| Other clients with symlinks from home | Possible (OneDrive does this). Always resolve symlinks (`realpath`) before testing a path. | | [S] |

Rule that follows: test the resolved real path of the database directory, not the path the user typed.

### 4.2 iCloud "Desktop & Documents Folders"

Facts:

- Turning it on moves the contents of `~/Desktop` and `~/Documents` into the iCloud Drive area on the same APFS volume (no copy). A relocation symlink is created. A symlink to Documents appears in `~/Library/Mobile Documents/com~apple~CloudDocs`, but none for Desktop [S] https://eclecticlight.co/2024/03/13/desktop-documents-folders-in-icloud-drive/ (summary only; the symlink detail came from a search snippet of the same page).
- Turning it off creates new empty local Desktop and Documents folders; content stays in iCloud Drive [V] Apple: https://support.apple.com/en-ie/HT206985 (cited through search snippet).
- Eviction: with "Optimize Mac Storage" off, iCloud Drive replicates and files cannot be evicted. With it on, macOS or the user can evict files to dataless placeholders [S] https://eclecticlight.co/2026/05/09/explainer-file-provider-and-cloud-services/ . Dataless files have no data extents; a flag in their attributes marks them, described in Apple TN3150 [S] (I could not read TN3150; its page body was not returned) https://developer.apple.com/documentation/technotes/tn3150-getting-ready-for-data-less-files
- From macOS Tahoe 26, Desktop and Documents show under iCloud Drive in the Finder sidebar [V] Apple (snippet) https://support.apple.com/en-am/109344

Detection options:

| Method | Reliability | Label |
|---|---|---|
| `defaults read com.apple.finder FXICloudDriveDesktop` / `FXICloudDriveDocuments` (1 = on); `FXICloudDriveEnabled` also exists | Undocumented keys. Community scripts use them, and another poster reports the folder/symlink check giving false negatives. May change between releases. Hint only. | [S] https://community.jamf.com/t5/jamf-pro/search-criteria-for-computers-that-have-desktop-and-documents-in/td-p/186282 (search snippet) |
| Symlink check: `~/Library/Mobile Documents/com~apple~CloudDocs/Documents` exists and points back | False negative reported when no Documents/Desktop folder previously existed in iCloud. Desktop has no symlink. | [S] eclecticlight and Jamf thread above |
| `realpath` of the target directory; test for prefix `~/Library/Mobile Documents/` | Reliable for iCloud Drive proper. Whether `~/Documents` itself resolves into that prefix when D&D is on is not established by what I read (the article implies content moves and symlinks relate the two). Do not rely on it without a test on a real Mac. | [U] |
| Dataless flag on files in the directory (`st_flags & SF_DATALESS`, via `os.stat().st_flags` in Python on macOS) | Detects actual evicted files; it does not detect the setting while files are materialized. The flag name SF_DATALESS comes from the search tool's general knowledge, not from a page I read. | [U] flag name; mechanism [S] |
| MDM key `allowCloudDesktopAndDocuments` | Only shows policy, not state. | [S] https://developer.apple.com/documentation/devicemanagement/finder.md (snippet) |
| `brctl` / FileProvider APIs (`fileproviderctl`) | Not verified. `fileproviderctl domain list` was suggested by a search summary only. Slow, not suitable for a library call. | [U] |
| Extended attribute on `~/Desktop` or `~/Documents` | No source found for any specific attribute. A search returning nothing is not evidence of absence. | [U] |

Practical consequence: treat `~/Desktop` and `~/Documents` (and anything below them) as "warn" unless proven safe, because the setting cannot be read reliably.

### 4.3 SQLite in iCloud Drive / File Provider folders

- SQLite's WAL mode needs a shared-memory wal-index and so requires all processes on one host; it does not work on network file systems [V] https://www.sqlite.org/wal.html (via research 04 section 9.1).
- SQLite warns that background backup software can copy a database mid-transaction, and that the journal or WAL file must be copied together with the database. Cloud sync is not named on the page [V] https://sqlite.org/howtocorrupt.html (summary only). A sync client uploads `.db`, `-wal`, `-shm` as independent files, so a restore or a second Mac can see a mismatched set. That inference is mine [C].
- Reports: a mailing-list thread about an iOS database says a cloud service syncing the database file probably also affects the WAL file and raises corruption risk [S] https://groups.google.com/g/yapdatabase/c/y-BmIVXGlJA ; Apple developer forum posts describe an iCloud Backup restore with the `.sqlite` present and `-wal` missing, after which the database would not open [S] https://developer.apple.com/forums/thread/787418 . That is Backup, not iCloud Drive.
- Dropbox (File Provider) says some file types are unsupported and some are not synced while an app is editing them; it does not mention SQLite [S] https://help.dropbox.com/installs/macos-support-for-expected-changes (summary only).
- Eviction: a dataless database file would be re-downloaded on open. This stalls or fails the open and can race with the sync daemon [C]. Also, dataless files are not backed up by Time Machine [S] eclecticlight comment.
- I found no primary source documenting measured WAL corruption in iCloud Drive or File Provider folders [U]. The recommendation to refuse still follows from the rules above.

### 4.4 File-system type names from `statfs` `f_fstypename`

Apple's guidance is to use the name string, not the numeric `f_type` [S] https://developer.apple.com/forums/thread/87745 .

| Volume | `f_fstypename` | Label |
|---|---|---|
| APFS | `apfs` | [S] code sample and Apple forum threads in search results |
| HFS+ | `hfs` | [S] https://lists.apple.com/archives/cocoa-dev/2003/Apr/msg01102.html |
| SMB | `smbfs` | [S] same mailing-list post |
| AFP | `afpfs` | [S] same post (AFP client removed in later macOS; the name remains in old data) |
| NFS | `nfs` | [S] same post |
| WebDAV | `webdav` | [S] mentioned in the same post, as a question, not a confirmed value; also the user-given name |
| exFAT | `exfat` | [U] not confirmed from a page |
| FAT32/FAT16 | `msdos` | [U] not confirmed from a page |
| ISO 9660 | `cd9660` | [S] code sample in search results |
| macFUSE / osxfuse | `macfuse` on current macFUSE, `osxfuse` on older versions; FUSE-T mounts appear as NFS or SMB | [U] for the names; FUSE-T point from a forum post https://forum.rclone.org/t/how-to-use-nfs-mount-on-macos-sonoma/44203 (user report, search snippet) |
| FSKit user-space file systems (macOS 15.4+) | The type is set by the extension; I could not find an example of the string. FSKit is available from macOS 15.4 (a forum report; it was removed from the final macOS 15 SDK) and macFUSE uses it to run without a kext | [S] https://developer.apple.com/forums/thread/776322 ; https://eclecticlight.co/2025/11/18/which-local-file-systems-does-macos-26-support/ ; name [U] |
| File Provider folders (`~/Library/CloudStorage/...`) | Unverified. Files live on the user's APFS data volume (iCloud Drive local data is on the same APFS volume per Eclectic Light). OneDrive requires APFS. So `statfs` of the sync folder most likely reports `apfs`, which means a file-system type check cannot catch them. Path rule required. | [S] for APFS being the backing store; the statfs result itself [U] |

Conclusion: type names alone are not enough. Use both the path rule and the type rule.

### 4.5 Windows and Linux (brief, versus research 04 section 9.1)

Research 04 section 9.1 says "do not put the database on a network drive, OneDrive-synced folder... [V for network; U for sync/AV]". Nothing I found changes that.

- Windows OneDrive Files On-Demand: online-only files are placeholders that take no local space; content is not searchable until downloaded; may not be compatible with some third-party antivirus [V] https://support.microsoft.com/en-us/office/0e6860d3-d9f3-4971-b321-7092438fb38e (search snippet) and https://learn.microsoft.com/en-us/onedrive/files-on-demand-windows . I found no Microsoft statement about SQLite specifically [U].
- The Windows cloud-files placeholder detail (reparse points, `FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS` / `FILE_ATTRIBUTE_RECALL_ON_OPEN`) is from my general knowledge, not read on any page in this pass [U].
- Linux: the Dropbox client's file-system requirements were not found [U]. No other Linux sync client was checked.

## 5. Recommended macOS detection rule

Resolve the database directory with `os.path.realpath` first. Compare case-insensitively (default APFS is case-insensitive). Then:

| Class | Rule | Action |
|---|---|---|
| Refuse | Resolved path under `~/Library/CloudStorage/` | Refuse to create or open a WAL database there. Explain, suggest a local path. |
| Refuse | Resolved path under `~/Library/Mobile Documents/` (all of iCloud Drive, including `com~apple~CloudDocs`) | Refuse. |
| Refuse | `f_fstypename` in `smbfs`, `nfs`, `afpfs`, `webdav` | Refuse (network). |
| Refuse | `f_fstypename` containing `fuse` (`macfuse`, `osxfuse`, `fuse-t`) or an unknown name on a volume where `MNT_LOCAL` is not set | Refuse (user-space or unknown remote). Use the `f_flags` `MNT_LOCAL` bit as a second signal for any name not on the allow list. |
| Warn | Resolved path under `~/Desktop` or `~/Documents` | Warn that iCloud "Desktop & Documents Folders" may sync it; if `FXICloudDriveDesktop`/`FXICloudDriveDocuments` is 1 or the Documents symlink under CloudDocs exists, escalate to refuse. |
| Warn | Any file in the database directory has the dataless flag | Warn; escalate to refuse if the `.db` itself is dataless. |
| Warn | Path contains a symlink whose target changed class, or a legacy `~/Dropbox`, `~/OneDrive`, `~/Google Drive`, `~/Box` path | Warn. Only the real-path test is authoritative. |
| Allow | `apfs`, `hfs`, `exfat`, `msdos` outside the paths above | Allow. exFAT and FAT32 are local but lack some features; warn if the volume is removable. [C] |

Allow-list is safer than deny-list: unknown type names should warn, not pass silently [C].

Add a first-run self-test as a stronger check: write a small WAL database in the target directory and verify two connections see each other's commits. Cheap, but it cannot detect later cloud eviction [C].

## 6. What I could not verify

1. The Qdrant, Milvus, Weaviate and Elasticsearch float16 storage figures (not surfaced).
2. Any exact-search float16 vs float32 study with recall@k, near-tie or rank-flip statistics. The cosine error estimate in section 3.2 is my arithmetic.
3. The Supabase, Neon, pgvector-issue and SingleStore numbers: read from search snippets, not from the pages.
4. The `f_fstypename` strings for exfat, msdos, macfuse/osxfuse, FUSE-T and FSKit-based file systems; and what `statfs` reports for `~/Library/CloudStorage` folders.
5. Whether `~/Documents` resolves into `~/Library/Mobile Documents/` when Desktop & Documents sync is on.
6. The Finder preference keys: only a community post, undocumented, not stable.
7. Any `xattr`, `brctl` or FileProvider API for the setting. None found; this is not proof none exists.
8. The TN3150 text (SF_DATALESS, materialization). The page body was not returned.
9. Documented SQLite corruption specific to File Provider or iCloud Drive folders.
10. Legacy `~/Dropbox` location on current macOS; exact Google Drive and Box folder names.
11. Windows cloud-files attribute names and Linux sync-client requirements.
12. Licenses: this report covers no library, model or dataset to bundle. The models named (bge-small-en-v1.5, nomic-embed-text-v1.5) were not license-checked here; see research 03.

No page contained text addressed to an AI assistant.

## 7. Sources

- https://arxiv.org/abs/2505.00105 and https://arxiv.org/html/2505.00105v1
- https://blog.vespa.ai/bge-embedding-models-in-vespa-using-bfloat16/
- https://supabase.com/blog/pgvector-0-7-0
- https://neon.com/blog/dont-use-vector-use-halvec-instead-and-save-50-of-your-storage-cost
- https://github.com/pgvector/pgvector/issues/326
- https://www.singlestore.com/blog/float16-vector-type-support-in-singlestore-cheaper-faster-better/
- https://en.wikipedia.org/wiki/Half-precision_floating-point_format
- https://eclecticlight.co/2024/03/13/desktop-documents-folders-in-icloud-drive/
- https://eclecticlight.co/2026/05/09/explainer-file-provider-and-cloud-services/
- https://eclecticlight.co/2025/11/18/which-local-file-systems-does-macos-26-support/
- https://support.apple.com/en-ie/HT206985 and https://support.apple.com/en-am/109344
- https://developer.apple.com/documentation/technotes/tn3150-getting-ready-for-data-less-files
- https://developer.apple.com/documentation/devicemanagement/finder.md
- https://developer.apple.com/forums/thread/87745 , /776322 , /787418
- https://lists.apple.com/archives/cocoa-dev/2003/Apr/msg01102.html
- https://help.dropbox.com/installs/macos-support-for-expected-changes
- https://teamdynamix.umich.edu/TDClient/30/Portal/KB/Article/13897/Dropbox-File-Provider-on-macOS-Computers
- https://tidbits.com/2023/03/10/apples-file-provider-forces-mac-cloud-storage-changes/
- https://techcommunity.microsoft.com/blog/onedriveblog/inside-the-new-files-on-demand-experience-on-macos/3058922
- https://techcommunity.microsoft.com/blog/onedriveblog/improved-filename-and-external-drive-support-for-onedrive-mac/4372026
- https://www.expandrive.com/mac
- https://community.jamf.com/t5/jamf-pro/search-criteria-for-computers-that-have-desktop-and-documents-in/td-p/186282
- https://forum.rclone.org/t/how-to-use-nfs-mount-on-macos-sonoma/44203
- https://sqlite.org/howtocorrupt.html
- https://www.sqlite.org/wal.html
- https://groups.google.com/g/yapdatabase/c/y-BmIVXGlJA
- https://support.microsoft.com/en-us/office/0e6860d3-d9f3-4971-b321-7092438fb38e
- https://learn.microsoft.com/en-us/onedrive/files-on-demand-windows
