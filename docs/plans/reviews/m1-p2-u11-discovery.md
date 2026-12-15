# M1 P2 U11 review: discovery and format sniffing (Task 14)

Unit: Task 14 of `docs/plans/2026-12-10-m1-p2-ingestion.md` (the discovery interface block as
changed by CH-103; the U11 row of the review-unit table), commit c0c9755
(`src/retrellysrag/ingest/discover.py`, `src/retrellysrag/ingest/sniff.py`, the
`ING_GIT_FALLBACK` entry of `ingest/codes.py`, `tests/ingest/test_discover.py`,
`tests/ingest/test_formats.py`, `tests/support/discover_fixtures.py`). Report:
`docs/plans/reports/m1-p2-task-14.md`. Requirements: ING-010, ING-012 (through `claim`),
ING-013, ING-015 to ING-017, ING-019, ING-020 to ING-023, ING-116, ING-117, ING-352, SEC-093;
D-112. Inputs read: `ingest/roots.py` (`claim`, `assign_uris`, `_resolve`), `ingest/ignore.py`
(`IgnoreStack`), `security/gitcmd.py`, `security/zipcheck.py`.

Method: read the specs, `.claude/rules/testing.md`, every `docs/plans/m*-lessons.md`, the code and
tests in full. Probes ran under `tests/_review_u11/` (removed afterwards) with
`.venv/bin/python -m pytest -n 0 -p no:randomly -q -s tests/_review_u11`; each probe named below
failed, which confirms its defect. Planted faults ran in a scratch worktree at HEAD (removed
afterwards) with the brief's command form
(`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> .venv/bin/python -m pytest -p no:randomly -n 0 -q tests/ingest/test_discover.py tests/ingest/test_formats.py`,
`git` on `PATH`, so the three `slow` git tests ran). The unmodified copy passed (29 passed). All
runs were on macOS with Python 3.13; the Windows findings are by emulation or by reading
CPython's own source.

Counts: 4 must-fix, 7 should-fix, 3 minor, 1 unverified.

## Findings

### U11-F1 (must-fix): the vanished-root test recurses without end on Windows

| Field | Content |
|---|---|
| ID | U11-F1 |
| Severity | must-fix |
| Status | confirmed (probe, Windows code path emulated) |
| Requirement | ING-013; D-112 (CI runs Windows on every push) |
| Where | `tests/ingest/test_discover.py:766-769` |
| Scenario | The spy on `os.scandir` calls `shutil.rmtree(root)` when it sees the root's path. On Windows `shutil._use_fd_functions` is false, so `rmtree` uses `_rmtree_unsafe`, which is `os.walk`, which calls `os.scandir(<root as str>)`: the spy again, with `root.exists()` still true, so it calls `rmtree` again, and so on. The test raises `RecursionError` on both Windows legs. On POSIX `rmtree` lists by file descriptor, which the `isinstance(path, str)` check passes over, so the local run is green. |
| Evidence | Probe `test_probe_vanished_root_windows_rmtree`: the same test with `shutil._use_fd_functions` set to `False` (what Windows has) fails with `RecursionError: maximum recursion depth exceeded`, traceback `test_discover.py:768 in vanish -> shutil.rmtree -> _rmtree_unsafe -> os.walk -> vanish`. Both 3.12's and 3.13's `_rmtree_unsafe` are `os.walk` based. |
| Suggested fix | Make the spy fire once (a `done` flag set before `rmtree`), or remove the root by renaming it out of the way with `os.rename` inside the spy. Exit test: the test passes on the Windows CI legs, and still fails with fault F28 (a root gone between resolve and listing treated as empty). |

### U11-F2 (must-fix): `add_entries` never adds its entries on Windows, so the case-collision test fails there

| Field | Content |
|---|---|
| ID | U11-F2 |
| Severity | must-fix |
| Status | confirmed (exact reasoning from CPython's `ntpath.realpath`) |
| Requirement | ING-019 (ING-013 test as named); D-112 |
| Where | `tests/support/discover_fixtures.py:206-213`; `tests/ingest/test_discover.py:364-373` |
| Scenario | On NTFS `open(root / "note.txt", "x")` raises `FileExistsError`, so the test takes the `add_entries` branch. `add_entries` compares `os.path.realpath(path)` of each listed folder with `os.path.realpath(folder)`. Discovery lists `_fs(root)`, which on Windows is the extended-length form; `ntpath.realpath` keeps a `\\?\` prefix it was given (`had_prefix`) and returns the plain form otherwise. The two never compare equal, no `FakeEntry` is added, no collision occurs, and `assert len(collisions) == 1` fails on both Windows legs. |
| Evidence | `ntpath.realpath` (3.12 and 3.13): `had_prefix = path.startswith(prefix)` ... `if not had_prefix and path.startswith(prefix): <strip>`; so `realpath("\\\\?\\C:\\t\\root") != realpath("C:\\t\\root")`. `discover.py:181-188` gives the walk the prefixed form on Windows. The report records that the Windows branches were never run. |
| Suggested fix | Compare `os.path.normcase(plain_path(os.path.realpath(path)))` on both sides in `add_entries`. Exit test: the collision test passes on Windows CI and still fails there with F26 (collision warning dropped). |

### U11-F3 (must-fix): with git, an untracked folder that cannot be read is dropped silently, so sync removes its sources

| Field | Content |
|---|---|
| ID | U11-F3 |
| Severity | must-fix |
| Status | confirmed (probe) |
| Requirement | ING-013 ("Its sources are neither changed nor removed"), ING-292; CH-103 (`Discovery.unreadable`) |
| Where | `src/retrellysrag/ingest/discover.py:635-653` (`_git_listing` ignores stderr), `discover.py:543-621` (`listed` learns of a folder only through the paths git prints) |
| Scenario | A root in a work tree holds `sub/x.md`, untracked, already ingested. `sub/` becomes unreadable (permission change, a locked network folder). `git ls-files --others` prints `warning: could not open directory 'sub/'` on stderr and exits 0, listing nothing under it. Discovery returns neither `sub/x.md` nor an `Unreadable` entry for `sub`, so Task 28 sees the source gone and removes it. The in-house walk records `sub` as unreadable (F23), so the two paths disagree on the case ING-013 is about. |
| Evidence | Probe `test_probe_unreadable_untracked_folder_in_work_tree`: repo `top` with `a.md` and `sub/x.md`, `sub` at mode 0: `files ['a.md']`, `unreadable ()`, no warning. |
| Suggested fix | Treat any `could not open directory` warning on git's stderr as a reason to fall back to the in-house walk for the root (with the notice), or walk the root's folders for readability alongside the listing and add each unreadable one to `unreadable`. Exit test: the probe's tree gives `Unreadable(rel_path="sub", is_dir=True)` with git on `PATH`, on every system (Windows: a folder whose ACL denies listing, or the `scandir` refusal the other tests use), and fails with the fix removed. |

### U11-F4 (must-fix): `%PDF-` anywhere in the first KiB makes a text file a PDF

| Field | Content |
|---|---|
| ID | U11-F4 |
| Severity | must-fix |
| Status | confirmed (probe) |
| Requirement | ING-021 (content confirms the extension), ING-023, ING-117 |
| Where | `src/retrellysrag/ingest/sniff.py:224-225` |
| Scenario | Any text, Markdown or code file that mentions `%PDF-` within its first 1,024 bytes is `pdf`: a code file that writes or checks PDF headers, notes about the PDF format, this project's own `sniff.py`. With a PDF parser installed it fails to parse (`ING_PARSE_FAILED`, dead-lettered every sync); without one it is skipped. Either way the text is never ingested. The 1 KiB tolerance exists for junk bytes before a real header, not for text that names the header. |
| Evidence | `detect_format("src/retrellysrag/ingest/sniff.py", head)` returns `pdf` (`%PDF-` at offset 565 of its docstring); a `notes.md` holding `A PDF file starts with %PDF-1.7 ...` returns `pdf`. |
| Suggested fix | Accept `%PDF-` at offset 0 always; at a later offset only when the extension is `.pdf` or the head is not text (`is_text` false). Exit test: `notes.md` and `.py` files naming `%PDF-` in their first KiB detect as `markdown` and `code:python`; `late.bin` (junk then a PDF) and a `.pdf` with a short preamble still detect as `pdf`; the test fails on today's line. |

### U11-F5 (should-fix): every PDF with an `/Encrypt` entry is skipped, including those that open without a password

| Field | Content |
|---|---|
| ID | U11-F5 |
| Severity | should-fix |
| Status | confirmed (probe) |
| Requirement | ING-022, ING-116, ING-333 ("password-protected files ... are skipped") |
| Where | `src/retrellysrag/ingest/sniff.py:144-150`, `sniff.py:224-225` |
| Scenario | Many PDFs (statements, publisher and government documents) carry only an owner password: an `/Encrypt` dictionary with an empty user password, restricting printing or copying. They open and read without any password. Discovery skips them all as `encrypted`. |
| Evidence | A one-page PDF written by `pypdf` with `user_password=""` and an owner password: `pypdfium2.PdfDocument(path)` opens it with no password (1 page); `detect_format` returns `encrypted`. |
| Suggested fix | Detect `pdf` for any PDF and let the PDF parser (Task 17) skip with `encrypted` only when opening with an empty password fails; or have sniffing try the empty password through the PDF wrapper. Either needs the parser side to report `encrypted` as a skip, not a failure. Exit test: the owner-only fixture is found as `pdf` (and, once Task 17 lands, parsed); a user-password PDF is skipped `encrypted`. |

### U11-F6 (should-fix): with git, a submodule's (gitlink's) files are dropped; without git they are found

| Field | Content |
|---|---|
| ID | U11-F6 |
| Severity | should-fix |
| Status | confirmed (probe) |
| Requirement | ING-015, ING-013 (the result must not depend on whether git ran) |
| Where | `src/retrellysrag/ingest/discover.py:580-621` (`is_dir` is taken from the trailing `/` unless the entry is a link) |
| Scenario | `ls-files --cached` lists a submodule or any committed nested repository as `nested`, without the trailing `/` it gives an untracked nested repository. `listed` takes it for a file, `file()` finds it is not regular and returns: nothing under it is discovered and nothing is counted. The in-house fallback walks into it. A sync while git works removes every source under a submodule that a sync without git added. |
| Evidence | Probe `test_probe_gitlink_contents_dropped`: nested repo with a commit, `git add nested` in the outer repo: `files ['a.md']`, `nested/n.md` missing. |
| Suggested fix | Take `is_dir` from the `lstat` already made (`stat.S_ISDIR(info.st_mode)`) for every listed entry, so a gitlink folder is walked like an untracked nested repository. Exit test: the probe's tree lists `nested/n.md` with git and without it, and fails with the `lstat`-based check removed. |

### U11-F7 (should-fix): the global excludes are not applied inside a nested repository while git is on `PATH`, and no notice says so

| Field | Content |
|---|---|
| ID | U11-F7 |
| Severity | should-fix |
| Status | confirmed (probe) |
| Requirement | ING-015 ("With `git` on `PATH`, enumeration uses `git ls-files` ... which applies ... the user's global excludes") |
| Where | `src/retrellysrag/ingest/discover.py:615-619`, `discover.py:483-485` |
| Scenario | git lists a nested repository as `nested/`; discovery walks it with the in-house matcher, which reads its `.gitignore` files and `info/exclude` but never the global excludes. A global excludes file that ignores `*.glob` (or, realistically, editor backups, `*.log`, secrets) keeps `d.glob` out of the outer repository and lets `nested/n.glob` in, with no `ING_GIT_FALLBACK` notice although the global excludes were skipped. |
| Evidence | Probe `test_probe_global_excludes_in_nested_repo`: `rels ['nested/n.glob', 'nested/n.md']`, warnings `[]`, while top-level `d.glob` is excluded. |
| Suggested fix | Run `git ls-files ... -- .` again with the nested repository's top as `cwd` and feed its listing through `listed` with the right prefix (falling back, with the notice, only when that call fails). Exit test: the probe's tree excludes `nested/n.glob` with git and includes it, with the notice, without git. |

### U11-F8 (should-fix): twelve guards survive their removal; the git listing's link and never-walk branches have no test

| Field | Content |
|---|---|
| ID | U11-F8 |
| Severity | should-fix |
| Status | confirmed (planted faults) |
| Requirement | D-112; ING-013, ING-017, ING-292 for the first five |
| Where | as listed |
| Scenario | Each fault below is a one-line change in `src/`; with it the unit's 29 tests all pass (exit 0). The first two are the brief's focus: in a work tree, links are not followed only because of `discover.py:610-612`, and a link into the data home is cut only by `discover.py:613-614`; no test puts a link in a work tree. |
| Evidence | P1 `listed`: link branch removed (links followed) - 29 passed. P3 `listed`: `inside_never` for links removed - 29 passed. P9 `listed`: an unreadable `.retrellysignore` read as none - 29 passed. P14 `claim`'s `unreadable` dropped (`discover.py:814-818`) - 29 passed. P17 `file()`: the `S_ISREG` check removed (a FIFO becomes a candidate and `_classify` blocks opening it) - 29 passed. P10 git's start-up `OSError` not caught - 29 passed. P15 `listed`: `recursive = false` ignored - 29 passed. P22 the root's own unreadable rule file not making it unavailable (`discover.py:466-467`) - 29 passed. P23 `_read_rules`: `S_ISREG` check removed - 29 passed. P4 `commondir`'s `info/exclude` not read - 29 passed. P5 a `.git` file's `gitdir:` not read - 29 passed. P21 the git path's root not marked visited - 29 passed. Spot checks of the report's table held: F2, F7, F12b and F16 each fail their named test. |
| Suggested fix | Add, test first: a symbolic link (POSIX) and a junction (Windows) inside a work tree, counted and not followed, and followed into the data home and cut (P1, P3); an unreadable `.retrellysignore` under the git listing (P9) and at the root (P22); a `claim`-time `PermissionError` (spy on `os.stat`) ending in `unreadable` (P14); a FIFO in a root (POSIX) neither found nor blocking (P17, P23); git that cannot start (a non-executable `git` on `PATH`, or a spy raising `PermissionError`) falling back with the notice (P10); `recursive = false` in a work tree (P15); a linked work tree (`git worktree add`) whose common `info/exclude` applies in the fallback (P4, P5). Record each fault's red run. |

### U11-F9 (should-fix): discovery reads the content of every file at every sync

| Field | Content |
|---|---|
| ID | U11-F9 |
| Severity | should-fix (plan-level; needs the coordinator's call) |
| Status | confirmed (exact reasoning) |
| Requirement | ING-031 ("An unchanged file costs a stat call"); plan choice 18 (Task 31's stat-only walk) |
| Where | `src/retrellysrag/ingest/discover.py:820-844`, `discover.py:862-885`; `sniff.py:144-166`, `sniff.py:182-188` |
| Scenario | `discover` classifies every claimed file on every call: it reads 8 KiB of each, the last 64 KiB of each PDF, the whole central directory of each zip-based file, and each compound file in 1 MiB chunks until all six stream names are found, which for an Outlook `.msg` (it never holds all six) means the whole file. A sync of an unchanged corpus of 100,000 files reads about 800 MB of heads plus every `.msg` in full, where ING-031 allows one `stat` each. The plan's interface put `format_id` in `FoundFile`, so the task followed the plan; Task 28 cannot meet ING-031 on top of it. |
| Evidence | `_classify` opens `candidate.fs_path` for every claim with no condition but the size limit (`discover.py:867-872`); `_cfb_streams` loops `while len(found) < len(wanted)` to EOF. The report's own note for Task 31 says a stat-only mode must be added. |
| Suggested fix | Let `discover` take a map of known (size, `mtime_ns`, `format_id`) by URI (or a stat-only flag) and sniff only new or changed files, reusing the stored format otherwise; this also gives Task 31 its stat-only walk. The plan's interface block and Task 28 change with it. Exit test: a second `discover` over an unchanged tree, with the first run's map, opens no file (spy on `open`), and a file whose `mtime_ns` changed is sniffed again. |

### U11-F10 (should-fix): a compound file's stream names are searched for in its whole content, so an email with an encrypted attachment is skipped `encrypted`

| Field | Content |
|---|---|
| ID | U11-F10 |
| Severity | should-fix |
| Status | confirmed (probe) |
| Requirement | ING-021, ING-022 |
| Where | `src/retrellysrag/ingest/sniff.py:153-179` |
| Scenario | `_cfb_streams` looks for the UTF-16 names anywhere in the file's bytes, not in the compound file's directory. An Outlook `.msg` whose attachment is a password-protected Office file carries that attachment's bytes, which hold `EncryptedPackage` in UTF-16; `EncryptedPackage` is tested before the message stream, so the email is skipped `encrypted` and its body is never ingested. The same scan gives `legacy_office` to any other compound file (an installer, a Visio drawing) that embeds an Excel or Word object. |
| Evidence | `cfb_bytes("__properties_version1.0", "__substg1.0_37010102") + cfb_bytes("EncryptedPackage")` named `mail.msg`: `detect_format` returns `encrypted`. |
| Suggested fix | Read the names from the compound file's directory (the root directory's sector chain, or `olefile` if a licence-checked dependency is acceptable), or at least test the `.msg` property stream before `EncryptedPackage` and confine the search to the directory sectors. Exit test: the probe's `.msg` is `msg`; a real encrypted Office file is still `encrypted`. |

### U11-F11 (should-fix): in a work tree, excluded folders and the data home are still enumerated, and an excluded folder can be reported unreadable

| Field | Content |
|---|---|
| ID | U11-F11 |
| Severity | should-fix |
| Status | confirmed (probe) |
| Requirement | ING-010 ("Excluded directories are not descended into"), ING-017 (data home never walked), ING-013 |
| Where | `src/retrellysrag/ingest/discover.py:580-609` (`local_for` and `os.lstat` run before `excluded`); `_git_listing` (`--others` enumerates everything not gitignored) |
| Scenario | Root `exclude = ["skip/"]` in a work tree. git enumerates `skip/` (and `node_modules/`, `.venv/`, the data home when the repository does not ignore them), and for each listed path discovery reads the folder's `.retrellysignore` and `lstat`s the file before asking whether it is excluded. If `skip/.retrellysignore` cannot be read, `skip` is recorded in `unreadable`, so Task 28 keeps every source under the excluded folder forever (the user excluded it to get rid of them) and reports `ING_FILE_UNREADABLE` each run. A data home of many originals inside a work tree is listed by git in full at every sync. |
| Evidence | Probe `test_probe_excluded_dir_rules_read_in_work_tree`: `exclude=("skip/",)`, `skip/.retrellysignore` at mode 0: `unreadable` holds `Unreadable(rel_path='skip', is_dir=True, error='PermissionError')`. The in-house walk never opens it (F1 of the report). |
| Suggested fix | In `listed`, test the default excludes, the root's `exclude` and `in_never` on each ancestor folder before `local_for` and `lstat`, so nothing of an excluded folder is read. git's own enumeration cannot be pruned through SEC-093's allow-list (literal pathspecs only, no exclude pathspec or `--directory`), so record that cost in the module docstring. Exit test: the probe's tree gives no `Unreadable` and opens no file under `skip/` (spy on `open`), and fails with today's order. |

### U11-F12 (minor): two paths into one folder keep the first walked, not the first in ING-012's order, and the second is counted

| Field | Content |
|---|---|
| ID | U11-F12 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | ING-012 ("at the first of those paths in sorted order of the raw relative paths ... compared as a whole string"; "The other paths are not counted and give no warning"; CH-100) |
| Where | `src/retrellysrag/ingest/discover.py:447-449` |
| Scenario | Root with folder `a/f.txt` and a followed link `a-b` to `a`. The walk lists `a` before `a-b` (segment order), walks `a`, and cuts `a-b` as a folder already visited, so `claim` never sees `a-b/f.txt`. ING-012 orders `a-b/f.txt` before `a/f.txt` (`-` sorts before `/`), and says the other path is not counted; the cut adds 1 to `links_skipped`. The result is deterministic, so there is no churn, but it differs from the spec text and from what `claim` would choose (report deviation 9 names this). |
| Evidence | Probe `test_probe_two_paths_into_one_folder_order`: `rels ['a/f.txt'] links_skipped 1`; the spec gives `a-b/f.txt` and 0. |
| Suggested fix | Either amend ING-012 to say a folder reached twice is walked at its first path in walk order and the cut is counted (a spec change through the coordinator), or remember each cut folder's alternative prefixes and hand those paths to `claim` too, without counting them. Exit test: the probe's tree, in whichever form is chosen. |

### U11-F13 (minor): a FIFO named `.git` blocks discovery for ever

| Field | Content |
|---|---|
| ID | U11-F13 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | ING-013 (the rest of the root is discovered) |
| Where | `src/retrellysrag/ingest/discover.py:290-307` (`_git_dir` opens `.git` with no type check), `discover.py:313-318` (`commondir` likewise) |
| Scenario | A folder in a root (outside a work tree, or with git absent) holds a named pipe called `.git`. `folder_rules` sees `.git` among the names, `_git_dir` finds it is not a folder and `open`s it, which blocks until a writer appears: the sync hangs with no timeout. A `.git` file of gigabytes with no newline is read whole by `readline()`. `_read_rules` already guards rule files with `S_ISREG`; these two reads do not. |
| Evidence | Probe `test_probe_fifo_dot_git_hangs`: `os.mkfifo(root/"sub"/".git")`, `PATH` empty; `discover` was still blocked after 3 s (released by the probe writing to the pipe). |
| Suggested fix | Check `stat.S_ISREG` before opening `.git` and `commondir`, and read at most a few KiB. Exit test: the probe's tree (POSIX) is discovered within its time limit, and fails with the check removed. |

### U11-F14 (minor): reading zip member names with `zipfile` costs about seven times the file's size in memory, in the parent process

| Field | Content |
|---|---|
| ID | U11-F14 |
| Severity | minor |
| Status | confirmed (measurement) |
| Requirement | ING-021; SEC-092's intent; CLAUDE.md rule 6 (4 cores, 16 GB) |
| Where | `src/retrellysrag/ingest/sniff.py:182-188` |
| Scenario | Judgement on report deviation 4. Detection decompresses nothing and uses no name as a path, so there is no zip-bomb risk, and `security.zipcheck` would have cost more (it takes the whole file in memory). But `ZipFile` reads the whole central directory and builds one `ZipInfo` per entry. The file size is bounded only by `ingest.limits.max_file_bytes`, which has no upper limit. |
| Evidence | A 99 MiB zip of 1.2 million empty members: `ZipFile(...).infolist()` took 1.95 s and raised peak RSS to 702 MiB in a fresh process. At a user-set `max_file_bytes` of 1 GiB the same shape needs about 7 GiB. Fuzzing 20,000 corrupted Office zips found no exception escaping `_zip`: each became `archive`, `docx`, `binary`, `encrypted` or `unsupported_format`. |
| Suggested fix | Read the end-of-central-directory record from the file's tail. If the directory is larger than a `[CAL]` bound (for example 4 MiB) or has more than a bound of entries, return `archive`. Otherwise search the directory's bytes for the few names needed, without building `ZipInfo` objects. Exit test: a zip whose central directory is over the bound is `archive` with peak memory under the bound plus a margin, and Office fixtures still detect. |

### U11-F15 (unverified): Git for Windows may list files under a junction, and the listing checks only the last path segment for a link

| Field | Content |
|---|---|
| ID | U11-F15 |
| Severity | should-fix if confirmed |
| Status | unverified |
| Requirement | ING-013 (junctions are not followed unless `follow_symlinks`) |
| Where | `src/retrellysrag/ingest/discover.py:595-612` |
| Scenario | Git for Windows' `lstat` emulation reports a reparse point as a symbolic link only for the symlink tag, as far as recalled. If it treats a junction as a folder, `ls-files --others` lists `junction/o.txt`. Discovery then `lstat`s `junction/o.txt`, sees a regular file, and finds it. The junction is followed although `follow_symlinks` is false, and it is not counted. No test puts a junction (or any link) in a work tree (see F8, P1). |
| Evidence | Code reading only. The in-house walk checks each entry, but `listed` checks only the final segment of each path git prints. |
| Suggested fix | Settle it with a Windows CI test: a junction inside a work-tree root, `follow_symlinks` false, expecting no file under it and `links_skipped == 1`. If it fails, check each ancestor folder of a listed path for a link or junction, cached per folder, before taking the path. |

## Report deviations, one by one

1. **Interface additions** (`FoundFile.tags`, `Discovery.unreadable`, `detect_format`'s keyword). These are accepted and in the plan through CH-103. `Unreadable.error` (a required field) is not in the plan's interface block, so the block should gain it.
2. **Notice code.** The commit uses `ING_GIT_FALLBACK` (CH-103, catalog entry, spec 03 ING-015 and ING-352, `test_codes.py` updated). The report still describes emitting `ING_GIT_UNAVAILABLE` and says "Not committed". The report is a record and is now stale on this point; a correction note there would help Task 28. The notice's hint ("Install git ...") is misleading when git is installed but timed out or exited non-zero.
3. **`-- .` in the resolved root.** Sound. It limits the listing to the root (F16 fails without it), and output paths come back relative to `cwd`.
4. **`zipfile` rather than `security.zipcheck`.** Accepted, with the memory bound of F14.
5. **Skip-reason semantics.** Accepted, except the PDF `encrypted` rule (F5) and the compound-file scan (F10).
6. **"Decode as text".** Sound against ING-023 and ING-104. The BOM allowance is limited to known text extensions, and the tests pin both sides.
7. **Collisions as warnings.** Consistent with ING-019.
8. **Undecodable names.** Consistent with ING-013 and ING-294.
9. **Links.** See F12. A followed link that leads nowhere is counted, which is reasonable.
10. **Independent rule layers.** Sound. ING-017's secret excludes cannot be undone by a `.gitignore` `!` rule (F18).
11. **Fallback differences.** Accepted as documented. One consequence goes unstated: a sync made while git times out lists a different set (tracked but ignored files drop out, globally excluded files come in). The next sync with git removes and re-adds those files. ING-041's guard limits the size of such a swing. F3, F6 and F7 are further differences between the two paths that the docstring does not list.
12. **File root inside the data home.** Accepted. Task 31 refuses it.

## Checked and found sound

- Links and loops in the in-house walk. Links are never resolved with `Path.resolve`: roots use `os.path.realpath(strict=True)`, and a self-loop is counted, not raised (F9 of the report, run on 3.12). The visited set cuts an ancestor link (F7 fails without it). Junctions are detected by `DirEntry.is_junction` (3.12+) and by `st_reparse_tag` in the listing.
- `never_walk` in the in-house walk. Identity is checked on entering every folder (F2). Followed links and file links are checked by their resolved ancestors (F3). Roots and file roots are checked too (F4, F4b). Identity is `(st_dev, st_ino)` with the resolved-path fallback, so case, `..`, a symlinked spelling and 8.3 short names all reach the same key.
- SEC-093. Every git call goes through `run_git`. The arguments pass `_check_ls_files`, `--literal-pathspecs` is added, the `-c` overrides and the scrubbed environment apply, and the hooks-directory `ValueError` propagates (F30). `ls-files --cached --others --exclude-standard` runs no filter, hook or transport. An embedded bare repository at the root makes `ls-files` exit non-zero, which leads to the fallback.
- Error classes. A root `OSError` makes the root unavailable. A sub-folder, rule file, `stat` or head `OSError` other than "gone" goes to `unreadable`. "Gone" is ignored. git absent, timed out or exiting non-zero falls back with the notice (F12a, F12b, F29a, F29b). `zipfile` and `puremagic` errors were fuzzed (20,000 corrupt zips, 30,000 random heads) and none escaped.
- ING-020 bound (F20, F20b), ING-022 reasons and cap (F21, F21b, F22, F22b, F22c), ING-021 content-over-extension for Office, EPUB, RTF, images and archives (S1, S2, S2b, S11, S12, S14, S15), ING-023 NUL rule and key (S6, S8, S9, S9b, S16), ING-116 and ING-117 (S5, S5b, S10, S10b, S13). The report's planted-fault table names tests that exist. F2, F7, F12b and F16 were re-run and fail their named tests.
- Test hygiene. The three git tests are `slow`. No test exceeds 0.1 s locally. Environment changes go through `monkeypatch`, and modes are restored in `finally`. No fixed names fall outside `tmp_path`. The other Windows branches (long paths, junctions, `msvcrt` locking, `scandir` refusals, self-links with WinError 1921) were read against CPython's Windows code paths and look correct. F1 and F2 are the two failures found.
- Privacy. Notices carry root names, relative paths and error class names only, never absolute paths or content.

## Audit

| Finding | Outcome |
|---|---|
| U11-F1, F2 | Fix now, in FB-U11: both tests made sound on Windows |
| U11-F3 | Fix now, in FB-U11 (data loss: sync would remove the sources of an unreadable untracked folder); the owner is told |
| U11-F4 | Fix now, in FB-U11: a PDF is told by `%PDF-` at the start of the file (the specification allows a short offset; the reading is recorded) |
| U11-F5 to F8, F10 to F13 | Fix now, in FB-U11 |
| U11-F9 | Coordinator's call: `discover` takes `known`, a map by canonical URI of the stored (size, `mtime_ns`, `format_id`), and sniffs only a new file or one whose size or `mtime_ns` differs; with `known` it also serves Task 31's stat-only walk. Plan interface changed (CH-104); Task 28 passes the map |
| U11-F14 | Fix now, in FB-U11: member names read without holding the whole central directory as `ZipInfo` objects, or with a bound on the entries read, so the parent's memory stays a small multiple of the directory |
| U11-F15 | To CI at C2: a Windows test of a junction under git; the kickoff keeps it open until CI answers |
