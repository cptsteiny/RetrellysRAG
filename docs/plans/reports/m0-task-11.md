# M0 Task 11: path checks, cache directory and private creation

Status: done, not committed. Written 2026-11-20.

## Files

- Created `src/retrellysrag/storage/paths.py`: `PathCheck`, `KNOWN_LOCAL_FS`, `NETWORK_FS_MARKERS`,
  `SYNC_FOLDER_NAMES`, `fs_type`, `check_path`, `is_dataless`, `cache_dir` (takes a `CacheSettings`
  `Protocol` with `plugin_data` and `data_home`), `ensure_data_home`, `refusal`.
- Created `src/retrellysrag/security/files.py`: `private_dir`, `private_file` (create only; modes are M1).
- Created `tests/storage/test_paths.py` (46 tests; no `tests/storage/__init__.py`, as the other test
  folders have none).

## Requirement IDs covered by passing tests

STO-012, STO-013, STO-019, STO-234 (the `check_path` seam in `ensure_data_home`), SEC-220 (the
`private_dir` and `private_file` seam only), spec 02 open point 10 (a) (printed fs name of the temp
directory; this Mac gives `apfs`). Review Focus 1 (NFD name) covered by `test_nfd_path_on_macos__STO_013`.

## Commands and results

- `uv run pytest -q`: 228 passed, 1 deselected (manual).
- `uv run ruff check`: All checks passed. `uv run ruff format --check`: 72 files already formatted.
- `uv run pytest tests/storage/test_paths.py -q -m manual --run-manual -s`: 1 passed.

## Manual test `test_real_macos_cloud_folders__STO_012` (run once, owner pre-approved)

Directory names only; nothing inside a folder was read. `~/Library/CloudStorage/` has no directory
entries. `~/Library/Mobile Documents/` has 106 directory entries; for all 106 `check_path` returned
`STO_PATH_SYNCED` (refused) and `fs_type` was `apfs`. This confirms the path rule is what catches
iCloud folders on this Mac, since the file-system type is the ordinary local one. The CloudStorage
case (what a third-party sync client reports) stays unobserved on this machine (Task 28, 3 a).
The test prints an entry number, never a folder name.

## Deviations and judgement calls

1. STO-013 says each hint says the check is a heuristic, but the hint text of spec 02 section 16 is
   compared word for word with `storage/codes.py`. So the sentence "This check is a heuristic and can
   be wrong." is appended to the message (still at most 300 characters), for the refusal errors
   (`refusal()`) and for the notice. The hint is unchanged.
2. `check_path` returns a refusal as `PathCheck.error_code`; `ensure_data_home` raises `RagError`. It
   returns the `PathCheck` so Task 14 can pass its notices on. It checks before creating.
3. A file-system type that psutil cannot find (None) is treated as "not known local" and gives the
   notice. `is_dataless` is checked on the path and on its direct `*.db` children (macOS only).
4. `cache_dir` raises `ValueError` when neither `plugin_data` nor `data_home` is set.
5. Windows remote drives are detected through the `remote` option of `psutil.disk_partitions`
   (`_is_remote_drive`); not exercised on real Windows here (patched in the test; CI runs Windows).

## Open issues

- Sync folder names are matched exactly (STO-013). OneDrive business folders are usually named
  `OneDrive - <organisation>` and would not match. The spec says "a component named", so left as is;
  worth a spec 02 open point or a prefix rule if the owner agrees.
- `KNOWN_LOCAL_FS` may need names from the CI runs (Windows ReFS dev drives, Linux overlay). The
  `fs_type` test fails on an unlisted name and prints it, so the first CI run will say.
