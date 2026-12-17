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

## Re-review of FB-U11

Scope: commit fc21c8d (`src/retrellysrag/ingest/discover.py`, `src/retrellysrag/ingest/sniff.py`,
`tests/ingest/test_discover.py`, `tests/ingest/test_formats.py`,
`tests/support/discover_fixtures.py`), the FB-U11 section of `docs/plans/reports/m1-p2-task-14.md`,
and the discovery interface block of the plan (CH-103, CH-104, CH-106). U11-F5's revision 6 case
went to Task 17 and is not reported here.

Method: probes under `tests/_review_u11r/` (removed afterwards), run with
`.venv/bin/python -m pytest -p no:randomly -n 0 -q -s tests/_review_u11r`, git 2.54 on macOS,
Python 3.13. Planted faults ran one at a time in a scratch worktree at HEAD (removed afterwards),
`<dir>/.git` and the edited file's path checked before each edit, with
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q --timeout=60 <test>`.
Baseline there: 50 passed.

Counts: 0 must-fix, 3 should-fix, 3 minor, 1 unverified.

### Planted faults re-run

| Fault | Test | Result |
|---|---|---|
| F3 (`if warned` off), F3b (nested check off), F3c (no de-duplication) | `test_unreadable_untracked_folder_in_work_tree_kept__ING_013` | 1 failed each |
| F9a (`known` ignored), F9c (text rule off), F9d (size limit skipped for a known file) | `test_known_unchanged_files_not_opened__ING_031` | 1 failed each |
| `mtime_ns` not compared; text rule without the extension check; installed parsers not applied to a known format (new) | same | 1 failed each |
| F11, F12a, F12b, F6, F7, G1, G2, G3, P1, P3, P9, P14 | their named tests | 1 failed each |
| loop check (`key in self.chain`) off (new) | whole `test_discover.py` | 3 failed |
| F4, F14 | their named tests | 1 failed each |
| `blocked` not checked in `enter` (new) | both files, 50 tests | **50 passed** (U11-R2) |
| `_read_pointer` reads the whole file, not 4 KiB (new) | `test_discover.py` | **33 passed** (U11-R5) |

### U11-R1 (should-fix): the folder check runs after git, with other filters, so an unreadable folder git saw can still drop out of both lists

| Field | Content |
|---|---|
| ID | U11-R1 |
| Severity | should-fix |
| Status | confirmed (two probes) |
| Requirement | ING-013 ("Its sources are neither changed nor removed"), ING-292; U11-F3 |
| Where | `src/retrellysrag/ingest/discover.py:658-663` (`git_tree`), `discover.py:666-695` (`check_folders`) |
| Scenario | The fix decides which folders git could not open by walking them again after git has returned, with the in-house rules. Two gaps follow. (a) **Time.** A folder git could not open (a network share that drops for a moment, an `EIO`, a permission changed back and forth) can be readable when the check walks it: the check finds nothing, git listed nothing under it, and its files are in neither `files` nor `unreadable`, so Task 28 removes their sources. The next sync adds them again, with every parse and embedding paid twice. (b) **Filters.** The check skips folders by the in-house `.gitignore` matcher with the root's case rule, while git used its own (`core.ignorecase`). Where they differ, a folder git walked and could not open is never checked. Example: a `fold` root whose repository has `core.ignorecase=false` and `.gitignore` `build/`. git lists `Build/b.md` and warns for `Build/locked/`. The check treats `Build/` as ignored and does not walk it, so `Build/locked/z.md` is lost, and stays lost at every sync while the folder stays shut. |
| Evidence | Probe (a): a spy on `run_git` sets `sub/` to mode 0 for git's call only. Result: `files ['a.md']`, `unreadable []` (`sub/x.md` missing from both). Probe (b): the tree above, `case_rules {"top": "fold"}`. Result: `files ['.gitignore', 'Build/b.md', 'a.md']`, `unreadable []`. Both pass a fix that falls back (below). |
| Suggested fix | Make the warned case safe without depending on the check matching git. After git warns, either walk that folder (root or nested repository) with the in-house matcher, giving the fallback notice; or, keeping git's listing, fall back when the check finds fewer unreadable folders and rule files than git's standard error has lines. Also run the check with the filters `listed` applies (the default excludes, `exclude`, `.retrellysignore`, `never_walk`), not with the in-house `.gitignore` rules. Exit test: both probes' trees give `sub` (and `Build/locked`) in `unreadable`, or their files in `files`. Each fails on today's code and with the new guard removed. |

### U11-R2 (should-fix): the `blocked` guard has no test; it is what keeps files a `.gitignore` excludes out when that `.gitignore` cannot be read

| Field | Content |
|---|---|
| ID | U11-R2 |
| Severity | should-fix |
| Status | confirmed (planted fault and probe) |
| Requirement | D-112; ING-015, ING-016; U11-F3 |
| Where | `src/retrellysrag/ingest/discover.py:783` (`rel_dir in self.blocked`); the report's guard table names the F3 test for it |
| Scenario | git cannot read `sub/.gitignore` (`*.secret`). It warns (`unable to access`), applies no rule from it, and lists `sub/k.secret` and `sub/x.md`. The check records `sub` as unreadable and adds it to `blocked`. Only `blocked` stops `listed` from taking `sub/k.secret`, a file the user's `.gitignore` excludes. With the check removed from `enter`, all 50 tests pass. The report credits the F3 test with this guard, but that test shuts whole folders, and git lists nothing under those. |
| Evidence | Planted fault: `if rel_dir in self.blocked or self.excluded(...)` changed to `if self.excluded(...)`. Both files: 50 passed, exit 0. Probe `test_unreadable_gitignore_in_untracked_folder[False, True]` (root and nested repository, `sub/.gitignore` at mode 0): passes on HEAD, both items fail under the fault, with `k.secret` found. |
| Suggested fix | Add the probe's case as a test: an unreadable `.gitignore` in an untracked folder of the root and of a nested repository. Expect `sub` in `unreadable` and nothing under it in `files`. Emulate it on Windows by refusing `open` for that path. Exit test: it fails with the `blocked` check removed. |

### U11-R3 (minor): on macOS `blocked` compares the walk's raw name with git's precomposed one, so a folder with a decomposed name is not closed

| Field | Content |
|---|---|
| ID | U11-R3 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | ING-015, ING-013; U11-F3 |
| Where | `src/retrellysrag/ingest/discover.py:692-695` (the check stores `gone.rel_path` from `os.scandir` names), `discover.py:783` (compared with git's paths) |
| Scenario | git on macOS has `core.precomposeunicode` true by default and prints names in NFC. A folder created with a decomposed (NFD) name, as older macOS file systems and many archives write them, is listed by the walk in NFD. When its `.gitignore` cannot be read, the check blocks `cafe\u0301` while `listed` asks about `café`. The folder is reported unreadable, and its files, including those its `.gitignore` excludes, are also found. |
| Evidence | Probe `test_nfd_folder_unreadable_gitignore`: names on disk `b'cafe\xcc\x81'`, `precomposeunicode` true. Result: `files ['a.md', 'café/k.secret', 'café/x.md']`, `unreadable [('café', True), ('café/.gitignore', False)]`. Without git the folder is closed and nothing under it is found. |
| Suggested fix | Key `blocked` (and the de-duplication of `unreadable`) by the NFC form of the relative path, which is what ING-018 matches against. Exit test: the probe's tree on macOS gives no `k.secret`, and fails with the raw key. |

### U11-R4 (minor): a stored `format_id` outlives any change to the detection rules

| Field | Content |
|---|---|
| ID | U11-R4 |
| Severity | minor |
| Status | confirmed (exact reasoning) |
| Requirement | ING-021, ING-031, ING-045; CH-104 |
| Where | `src/retrellysrag/ingest/discover.py:1080-1083`; `KnownFile` (`discover.py:169-176`) |
| Scenario | `known` reuses the stored format of every file whose size and `mtime_ns` have not changed, and the stored format is checked only against the size limit, the installed parsers and the text rule. A release that changes `sniff` changes nothing for files already stored. This fix round made three such changes: `%PDF-` inside text (U11-F4), compound-file names (U11-F10) and owner-only PDFs (U11-F5). After such a release, a file detected wrongly before keeps the wrong parser at every sync until it is edited. `reprocess` (ING-045) does not help, because the format comes from discovery. ING-031 asks only that an unchanged file costs one `stat`, which a versioned map still allows. |
| Evidence | `_classify` returns `held.format_id` whenever `(size, mtime_ns)` match. `KnownFile` carries no detection version, and the interface block gives Task 28 none to compare. |
| Suggested fix | Give the detection rules a version (`sniff.DETECT_VERSION`, raised with each rule change). Either `KnownFile` carries it or Task 28 stores it, and a stored format from another version is not reused. Exit test: a `KnownFile` with another version is sniffed again (spy on `detect_format`), and one with the current version is not opened. |

### U11-R5 (minor): the 4 KiB bound on `.git` and `commondir` reads has no test

| Field | Content |
|---|---|
| ID | U11-R5 |
| Severity | minor |
| Status | confirmed (planted fault) |
| Requirement | D-112; U11-F13 ("read at most a few KiB") |
| Where | `src/retrellysrag/ingest/discover.py:341` |
| Scenario | A `.git` file of gigabytes with no newline (U11-F13's second case) is again read whole if `stream.read(_POINTER_BYTES)` becomes `stream.read()`, and no test notices. |
| Evidence | Planted fault `data = stream.read()`: `test_discover.py`, 33 passed, exit 0. The named-pipes test covers only the regular-file check. |
| Suggested fix | Add a test: a `.git` file of `_POINTER_BYTES` × 4 bytes with no newline (or a spy on the read size) in a folder of a root without git. Expect discovery to read at most `_POINTER_BYTES` of it. Exit test: it fails with the bound removed. |

### U11-R6 (minor): a second path into a folder repeats that folder's warnings and skip counts, which ING-012 says the other paths do not give

| Field | Content |
|---|---|
| ID | U11-R6 |
| Severity | minor |
| Status | confirmed (exact reasoning; not reproducible on APFS, which refuses undecodable names and holds one letter case) |
| Requirement | ING-012 ("The other paths are not counted and give no warning"), ING-013, ING-019; U11-F12 |
| Where | `src/retrellysrag/ingest/discover.py:537-546` (a second path is walked in full), `discover.py:489-500` (`note_undecodable`), `discover.py:1001-1009` (collisions per candidate path) |
| Scenario | With `follow_symlinks`, folder `a/` holds a file whose name is not valid Unicode (Linux), or both `Note.txt` and `note.txt` under a `fold` root. A link `a-b` points to `a/`. The walk lists both paths, so `skipped_total` counts the undecodable file twice and two `ING_NAME_UNDECODABLE` warnings are given (or two `ING_CASE_COLLISION` warnings). It is one entry reached by two paths. Report deviation 4 states this; neither the Audit nor a CH entry accepted it. |
| Evidence | `walk` walks every path up to `MAX_PATHS_PER_FOLDER`. `visit` calls `note_undecodable` for each path. `assign_uris` takes the candidates of both prefixes, and `claim`'s de-duplication covers only files that got an identifier. |
| Suggested fix | Give the warnings and skips of a folder walked again only at its first walked path (record, per folder key, whether it has been reported). Or amend ING-012 to say a second path repeats them. Exit test (Linux leg, or with `add_entries` fake entries on every system): the `a-b` tree gives one warning and a count of 1. |

### U11-R7 (unverified): on Windows the U11-F3 test replaces git's behaviour, so CI cannot show whether Git for Windows warns for a folder it cannot open

| Field | Content |
|---|---|
| ID | U11-R7 |
| Severity | should-fix if confirmed |
| Status | unverified |
| Requirement | ING-013; U11-F3; D-112 |
| Where | `tests/ingest/test_discover.py:870-886` (the `hiding` spy writes git's warning itself) |
| Scenario | The whole U11-F3 fix depends on git writing to its standard error. On Windows the test removes the shut folder's paths from git's real output and writes the warning in git's place. Git for Windows lists folders through its own `opendir` and its file-system cache (`core.fscache`, on by default). If that path reports an ACL-denied folder as missing (`ENOENT`, which `dir.c` does not warn for), the loss U11-F3 fixed comes back on Windows. The Windows leg would still pass. |
| Evidence | Code reading only. The FB-U11 report lists this test among those "only CI shows", but on Windows the test does not run git's own behaviour for the shut folder. |
| Suggested fix | Add a Windows-only item that denies listing with a real ACL (`icacls <dir> /deny *S-1-1-0:(RD)`, restored in `finally`), runs the real `git`, and expects `sub` in `unreadable`. If it fails, take U11-R1's fallback for every warning, or set `core.fscache=false` in SEC-093's overrides (a spec change). Exit test: the item passes on both Windows legs. |

### Checked and found sound

- **U11-F1, U11-F2.** The spy fires once, and `walk-rmtree` runs Windows' `os.walk`-based `rmtree` on every system. F28 fails both items. `add_entries` compares `normcase(plain_path(realpath))` on both sides. Read against `ntpath.realpath` (3.12, 3.13), it is equal for the prefixed and plain forms.
- **U11-F3, as asked.** Nested repositories and submodules: an untracked folder shut inside a committed submodule is `unreadable` (probe). A folder shut after git's listing is caught by `enter`'s rule read (probe, `sub/deep`). A localised git still writes its warning, and the check reads no message text. A folder git's untracked cache skips still draws the warning (probe with `core.untrackedCache`). A folder that is readable but not searchable (mode `r--`) is `unreadable` (probe). An unreadable `.retrellysignore` closes its folder under git and in the check (P9 fails its test), and at the root makes the root unavailable. An unreadable `.gitignore` in an untracked folder is closed for the root and for a nested repository (probe), but untested (U11-R2) and not for decomposed names (U11-R3).
- **`known` (U11-F9).** An unchanged file is neither opened nor sniffed (the test spies on `open`, `io.open` and `detect_format`). The size limit is applied first. The installed parsers and the text rule apply to the stored format. Faults on `mtime_ns`, the extension check and availability each fail the test. A file replaced with the same size and `mtime_ns` keeps its stored format and is not read. ING-031 ("a hash only when size or mtime differs") and ING-030 accept this, so it is not a defect.
- **U11-F12.** Loops are cut by the chain of folders on the current path, under the walk and in `enter`. Each folder is walked at most `MAX_PATHS_PER_FOLDER` times, so a link farm costs at most eight times the reachable tree, not 2^n. Removing the loop check fails 3 tests, and F12a and F12b fail theirs.
- **U11-F14.** The end record, the comment search and the ZIP64 record are read with bounded sizes; `record_at` is clamped. The directory is read only when it is at most 4 MiB and no larger than the bytes before it. The record walk is bounded by the directory's length. No path reads more than 4 MiB plus 64 KiB, and the names set stays a small multiple of the directory. A legitimate Office or EPUB file with a central directory over 4 MiB (about 50,000 members) becomes `archive`; that is the `[CAL]` bound's stated cost.
- **U11-F4, F6, F7, F10, F11, F13, F15 (in part).** Each named fault fails its test (table above). `is_dir` comes from `lstat`. A nested repository gets its own call and its own fallback notice. Folders are checked before anything in them is read. A link or junction in git's listing is counted once and closes its paths.
- **Windows paths.** `_fs` and `plain_path` are used in the right places: git's `cwd` is plain, a cwd too long for `CreateProcess` raises `OSError` and falls back, and `realpath` keeps a given `\\?\` prefix that `_key` strips. `inside_never`'s walk up from a `\\?\C:\` path ends at the drive. `os.lstat` does not follow junctions (`st_reparse_tag`), so `_info_is_link` sees them, and `Path.unlink` removes a directory symlink on Windows. The open-refusal emulations compare `normcase(plain_path(...))` with the test's own paths, which pytest resolves.
- **Test hygiene.** Every test that starts git (`git_home`, `_git`) is marked `slow`. The other discover tests clear `PATH`. The longest call is 0.10 s. Environment, `os.scandir`, `open`, `shutil._use_fd_functions` and module constants are changed only through `monkeypatch`. Modes are restored in `finally`. Nothing is written outside `tmp_path`. The `GIT_TIMEOUT_S = 0.0` timeout is deterministic. The named-pipe test's 10 s limit is reached only on failure. Its POSIX skip is under `tests/ingest`, where a skip is allowed.

## Audit of the FB-U11 re-review

U11-F1, F2, F4 and F6 to F14 are closed; U11-F3 is not (U11-R1). The second round, FB-U11b, works against this invariant.

**Invariant (U11-F3, U11-R1, U11-R2): under git or the fallback, every regular file under a root that the rules do not exclude ends a `discover` call in `files`, in `skipped`, or under an entry of `unreadable`. One set of filters decides what is excluded, whichever way the tree was listed.** Cases:

| Case | What holds |
|---|---|
| (a) | A folder git could not open that is readable by the time it is checked |
| (b) | A `fold` root with `core.ignorecase=false`, and the reverse |
| (c) | An unreadable `.gitignore` in an untracked folder, at the root and in a nested repository (the `blocked` guard) |
| (d) | A folder with a decomposed (NFD) name on macOS (U11-R3) |
| (e) | A nested repository and a submodule with a shut folder |
| (f) | A folder shut after git's listing |
| (g) | An unreadable `.retrellysignore` |
| (h) | Every case of U11-F3's earlier tests |

| Finding | Outcome |
|---|---|
| U11-R1, R2, R3 | Fix now, in FB-U11b, against the invariant |
| U11-R4 | Fix now, in FB-U11b: `KnownFile` carries the detection version, and a stored format from another version is sniffed again; Task 28 stores the version with the format |
| U11-R5 | Fix now, in FB-U11b: a test of the 4 KiB bound |
| U11-R6 | Fix now, in FB-U11b: a second path into a folder gives no warnings or counts (ING-012) |
| U11-R7 | Fix now, in FB-U11b: a Windows test with a real `icacls` deny, run by CI at C2 |

If FB-U11b's re-review finds a new must-fix, it goes to the owner.

## Audit of FB-U11b

FB-U11b (`45a23f1`) fixes against the invariant above. git's listing is kept only when it cannot hide a folder; a listing with any stderr, or a repository whose `core.ignorecase` differs from the root's case rule, is walked in-house with `ING_GIT_FALLBACK`. That removes the folder comparison, and with it U11-R1, R2 and R3. R4 to R7 are fixed as asked; the plan's interface carries `sniff_version` (CH-107).

| Point the report raises | Decision |
|---|---|
| The root's case rule governs, not `core.ignorecase` | Accepted: ING-018 and ING-019 make the root's rule the one for matching and identity, and SEC-093's fixed arguments rule out `-c core.ignorecase=…` |
| An unreadable entry reached by a second path is reported at each path | Accepted: ING-012's "not counted" is about the skip and link counts. Reporting it at each path keeps the sources under both prefixes, which is the safe side of ING-031 |
| Hard links in two different folders warn at each path | Accepted as is: each is a different entry |
| One more git process per repository listing (about 8 ms) | Accepted |
| A repository whose git always warns, or with `core.ignorecase` unset under a `fold` root, falls back at every sync | Accepted: the fallback keeps every file, gives a notice each time, and loses only the global excludes. `git init` sets the key on a case-insensitive file system, so this is rare |
| The Windows `icacls` tests run only in CI | Open until Windows CI answers, with U11-F15. If Git for Windows does not warn, the remedy (`core.fscache=false` in SEC-093) is a spec change and goes to the owner |
| A `.git` file or `commondir` naming an over-long path makes the root unavailable | Accepted: the root's sources are kept (ING-034), and the notice names the root |

Next: a short re-review of FB-U11b against cases (a) to (h). A new must-fix there goes to the owner.

## Re-review of FB-U11b

Scope: commit 45a23f1 (`src/retrellysrag/ingest/discover.py`, `src/retrellysrag/ingest/sniff.py`,
`tests/ingest/test_discover.py`, `tests/support/discover_fixtures.py`), the FB-U11b section of
`docs/plans/reports/m1-p2-task-14.md`, and the plan's discovery interface (CH-104, CH-106,
CH-107). Discovery's files are unchanged from 45a23f1 to HEAD.

Method: a scratch worktree at 6920aaf (removed afterwards), `<dir>/.git` checked before every
planted edit, one fault at a time, the file restored after each, with
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q --timeout=120 <dir>/tests/ingest/test_discover.py`.
Baseline there: 47 passed. Probes under `<dir>/tests/_review_u11s/` (removed with the worktree).
git 2.54 on macOS (APFS, case-insensitive), Python 3.13.

Counts: 0 must-fix, 1 should-fix, 2 minor.

### Cases (a) to (h)

| Case | How the code keeps the invariant | Test | Planted fault | Result |
|---|---|---|---|---|
| (a) | git's warning makes `_git_listing` return a reason; the repository is walked in-house | `test_folder_git_could_not_open_is_read_in_house__ING_013` | W1 (`if result.stderr.strip()` → `if False`) | fails |
| (b) | `config --get --type=bool core.ignorecase` before each listing; a mismatch with the root's rule falls back | `test_git_case_setting_against_the_root_case_rule__ING_015` (6 items) | W2 (mismatch check off): 3 items fail; W3 (exit 1 not read as unset): 2 fail | fails |
| (c) | the in-house walk's `folder_rules` raises for the unreadable `.gitignore`; reached because git warned | `test_unreadable_gitignore_in_untracked_folder_closes_it__ING_015[plain]` | W1 | fails |
| (d) | no comparison of git's paths with the walk's remains | `...closes_it__ING_015[decomposed]` (the parameter holds NFD bytes in the source) | W1 | fails |
| (e) | a nested call that warns returns a reason; `folder_in_listing` walks that repository in-house | `test_folder_denied_to_git_is_unreadable__ING_013` (gitlink), `test_unreadable_untracked_folder_in_work_tree_kept__ING_013` (untracked) | W1: both fail; NF (the in-house walk after a nested fallback removed): both fail | fails |
| (f) | `enter` reads `.retrellysignore` by name; a folder shut after listing raises there, so it is `unreadable` | `test_folder_shut_after_git_listing_keeps_its_files__ING_013` | E1 (`enter` reads no `.retrellysignore`) | fails |
| (g) | unchanged: `enter` and the walk close a folder whose `.retrellysignore` cannot be read | `test_unreadable_rule_files_under_git_listing__ING_016` | E1 | fails |
| (h) | the F3 test now expects the notice | `test_unreadable_untracked_folder_in_work_tree_kept__ING_013` | W1, NF | fails |

Further faults: RG (the root's fallback walk without `_fallback_git_rules`) fails 9 tests. A
nested repository whose `core.ignorecase` differs from the root's rule falls back alone, with
its own notice (probe, passes).

With both triggers, git's listing is used only when git read every folder and rule file it
met, so no folder can drop out of both lists; and `enter` remains the net for a folder shut
after the listing (also where git's untracked cache skipped the folder). The fallback itself
does not keep the invariant for one class of file: U11-S1.

### U11-S1 (should-fix): the new fallback triggers drop tracked files that a `.gitignore` names, with git working

| Field | Content |
|---|---|
| ID | U11-S1 |
| Severity | should-fix |
| Status | confirmed (two probes) |
| Requirement | ING-015 ("With `git` on `PATH`, enumeration uses `git ls-files --cached --others --exclude-standard`"), ING-013, ING-031; the invariant of the FB-U11 audit |
| Where | `src/retrellysrag/ingest/discover.py:867-908` (`_git_listing`: stderr and case mismatch return a reason), `discover.py:928-948` (`_walk_folder`), `discover.py:848-851` (`folder_in_listing`) |
| Scenario | A tracked file inside a folder its `.gitignore` names (`build/keep.md`, added with `git add -f`, as generated docs and vendored notes often are) is in `files` under git's listing, since `--cached` lists every tracked file. The in-house walk does not list it (the known difference in the module docstring). Before FB-U11b only an absent, failing or timed-out git reached that walk. Now any output on git's standard error does, and so does a `core.ignorecase` that differs from the root's rule. (1) An unrelated folder `other/` is shut for one sync (a share that drops, an editor's lock folder, a permission changed back and forth): git warns, the repository falls back, and `build/keep.md` is in neither `files`, `skipped` nor `unreadable`, so Task 28 removes its source; the next sync adds it again, parsed and embedded again. That is the swing U11-R1 (a) was raised for, moved from the shut folder's files to the tracked ignored files of the whole repository. (2) A repository whose `core.ignorecase` differs from the root's rule never ingests its tracked ignored files, while git works and ING-015 says git lists them. The audit row "the fallback keeps every file ... and loses only the global excludes" rests on this not happening |
| Evidence | Probe 1: tracked `build/keep.md` under `.gitignore` `build/`, untracked `other/o.md`; clean sync: `files` holds `build/keep.md`; with `other/` at mode 0: `files ['.gitignore', 'a.md']`, `unreadable ['other']`, no skip for it, one fallback notice. Probe 2: the same tree without `other/`; with `core.ignorecase` false (agrees with `exact`) `build/keep.md` is found, with it set true it is not |
| Suggested fix | When git can run but its listing is not used (stderr or case mismatch), add the tracked files: `git ls-files --cached -z` reads only the index, opens no folder (so nothing can be hidden) and matches no pattern (so `core.ignorecase` does not change it), and SEC-093 already allows it. Pass those paths through `listed`'s filters (default excludes, `exclude`, `.retrellysignore`, `never_walk`, links) and merge them with the walk's candidates; a folder the walk found unreadable keeps its files under that entry. Exit test: both probes' trees keep `build/keep.md` in `files`, and each fails with the merge removed |

### U11-S2 (minor): a repository git refuses for its owner (`safe.directory`) gets a notice that blames `core.ignorecase`

| Field | Content |
|---|---|
| ID | U11-S2 |
| Severity | minor |
| Status | confirmed (reproduced with git 2.54) |
| Requirement | ING-015, ING-352 (`ING_GIT_FALLBACK`), MST-100 (a message that says what to fix) |
| Where | `src/retrellysrag/ingest/discover.py:877-893` |
| Scenario | A repository owned by another account (an external disk, a shared folder, a checkout made as root). `git config --get` does not die for dubious ownership: it reads no repository configuration and exits 1 ("not set"), which the code reads as false. Under a `fold` root (the macOS and Windows default) that is a mismatch, so the notice says "git's core.ignorecase (false) differs from the root's case rule (fold)" though the repository has it `true`; the user is sent to change a setting that is right. Under an `exact` root `ls-files` then exits 128 and the notice is correct. No file is lost: the fallback runs either way |
| Evidence | In a scratch repository with `core.ignorecase true`, `GIT_TEST_ASSUME_DIFFERENT_OWNER=1 git config --get --type=bool core.ignorecase` exited 1 with no output; `ls-files` in the same environment exited 128 with "detected dubious ownership" |
| Suggested fix | Run `ls-files` first and read `core.ignorecase` only when it succeeded, or treat exit 1 as unset only after `ls-files` exits 0. Exit test: a spy on `run_git` that answers `config` with exit 1 and `ls-files` with exit 128 under a `fold` root gives the notice "git exited with status 128" |

### U11-S3 (minor): ING-015 and ING-352 do not state the new fallback triggers or the case rule's precedence

| Field | Content |
|---|---|
| ID | U11-S3 |
| Severity | minor |
| Status | confirmed (document reading) |
| Requirement | ING-015, ING-352; living documents say what is true now (`docs/README.md`, conventions) |
| Where | `docs/specs/03-ingestion.md:63` (ING-015), `docs/specs/03-ingestion.md:507` (ING-352, `ING_GIT_FALLBACK`: "`git` could not list a folder in a work tree") |
| Scenario | ING-015 says that with `git` on `PATH` enumeration uses `git ls-files`, and the notice is described as git being unable to list. The code now also reads in-house when git lists fine but wrote to its standard error, and when `core.ignorecase` differs from the root's case rule; the audit's choice that the root's rule governs (ING-018, ING-019) is recorded only in the review file and the module docstring. CH-107 covers the `KnownFile` change only. A reader of the spec, or Task 28's implementer, cannot learn that a working git still falls back, or why |
| Evidence | `grep -n "ignorecase\|standard error" docs/specs/03-ingestion.md docs/plans/2026-12-10-m1-p2-ingestion.md` finds nothing |
| Suggested fix | Edit ING-015 in place to list the three triggers (git unusable, a warning on its standard error, `core.ignorecase` other than the root's case rule) and that the root's rule governs; widen ING-352's description of `ING_GIT_FALLBACK` to match; one CH row naming U11-S3. If U11-S1's fix is taken, say there that tracked files are kept |

### R4 to R7

| Finding | State | Evidence |
|---|---|---|
| U11-R4 | Fixed. `KnownFile.sniff_version` is required; `_classify` reuses a stored format only at `SNIFF_VERSION`. The plan's interface and Task 28 carry it (CH-107) | Fault R4 (version check → `True`) fails `test_known_file_of_another_detection_version_sniffed_again__ING_031`; the test spies on `detect_format` for versions one below and one above |
| U11-R5 | Fixed (test). | Fault R5 (`stream.read()`) fails `test_git_pointer_files_read_at_most_4_kib__ING_015` |
| U11-R6 | Fixed. Links and undecodable names are kept by entry (folder identity, raw name); collisions are warned once per entry; the first path in sorted order is the one named. The folder keys of the walk (`_identity`) and of git's listing (`_key` of `lstat`) are the same `(st_dev, st_ino)` form | Faults R6c (links per path) fail 2 tests; R6b (undecodable per path), R6d (collisions per path), R6s (first walked path, not first sorted) each fail `test_second_path_into_a_folder_gives_no_warning_or_count__ING_012` |
| U11-R7 | Test in place; open until Windows CI runs it (the audit's row). `fx.shut` denies with a real `icacls` entry, restored in `finally`; the test asserts git's own warning before the outcome, so a Git for Windows that stays silent fails at `warned == ["top"]` with a clear cause | Reading; W1 fails it on macOS |

### Checked and found sound

- **The fallback triggers cannot hide a folder.** With no output on standard error, git opened every folder and read every rule file it met (`dir.c` warns for any `opendir` or rule-file `open` error other than "not there"). `core.fsmonitor` is off (SEC-093). A folder skipped by git's untracked cache (`core.trustctime` false, a shut folder) is listed from the cache; `enter` then cannot read its `.retrellysignore` and records it `unreadable` (reasoning, the same path as fault E1).
- **The triggers apply no filter git would not, except the known ones.** The in-house walk adds the files the global excludes hide (the safe side) and drops tracked ignored files (U11-S1). The `ValueError` of a non-empty hooks directory still propagates, from either call.
- **Error classes at the boundary.** `config` exit 0 and 1 are normal, other codes fall back; a timeout or `OSError` from either call falls back; stderr only on `ls-files` counts. A nested repository with a differing `core.ignorecase` falls back alone (probe).
- **Removal of `check_folders`, `blocked` and `dirs_only`.** No path comparison between git's output and the walk remains, so U11-R3's NFD case is gone; the decomposed item uses real NFD bytes and passes on macOS, where git prints NFC.
- **Tests.** The report's planted-fault table names tests that exist; W1, W2, W3, E1, R4, R5, R6b, R6c, R6d, RG and NF were re-run here and each fails (results above). Every new test that starts git is `slow`; the three without git clear `PATH`; `builtins.open`, `run_git` and `detect_format` are patched only through `monkeypatch`; `fx.shut` restores modes and ACL entries in `finally`; `icacls` is found through `SystemRoot`, so a cleared `PATH` does not break it. The (c) and (d) expectations sort the same on every system.
- **Privacy.** The new notice reasons name the setting, the case rule and an exit status, never a path or git's own message text.

## Audit of the FB-U11b re-review

The invariant holds for cases (a) to (h), and every planted fault fails its test. The fallback itself drops one class of file (U11-S1), so the audit row "the fallback keeps every file" was wrong for force-added tracked files.

| Finding | Decision |
|---|---|
| U11-S1 (should-fix): the fallback walk drops tracked files that a `.gitignore` names | Confirmed: ING-015 lists `--cached` files under git, and the in-house matcher excludes them, so a fallback sync removes their sources and the next good sync adds them back. A data-loss case on a third round, so it went to the owner, who chose to fix it now (FB-U11c). When git runs but its listing is not used, `git ls-files --cached -z` (allowed by SEC-093 and `security/gitcmd.py`) is merged through `listed`'s filters, except the ignore rules. The coordinator checks the fix with a planted fault; there is no further review round |
| U11-S2 (minor): `config --get` exit 1 under `safe.directory` is read as "not set" | Fix in FB-U11c: run `ls-files` first and read `core.ignorecase` only after it succeeds, so the notice names the real cause |
| U11-S3 (minor): ING-015 does not name the fallback triggers or that the root's case rule wins | Fix as a spec clarification with a CH row after FB-U11c, written to match the code |

## Audit of FB-U11c

FB-U11c (`a79dce6`) fixes U11-S1 and U11-S2. Following the owner's choice, there was no further review round; the coordinator checked it against its report. When git runs but its listing is not used, `git ls-files --cached -z` is merged after the in-house walk, for the root and for every nested repository the walk entered, through every filter but the ignore rules. It only adds files: never one under a folder found unreadable, never a second path for the same file, and nothing the walk found is removed. `ls-files` runs before `core.ignorecase` is read, so a repository git refuses gets the notice `git exited with status 128`.

- **Red run on HEAD:** 12 of the 15 selected tests failed. The 3 that passed are earlier tests whose names matched the selection.
- **Planted faults:** 21 new faults, 20 of which fail their tests. The six earlier faults (W1–W4, NF, RG) were run again after the reorder, and all six still fail.
- **Checks:** the `pipeline` suite passed (960), the discovery and format tests passed on 3.12 (76), and the publishable scan passed.

ING-015 and ING-352 now state the fallback triggers, the case rule and the tracked-file merge (CH-108), which closes U11-S3.

| Point the report raises | Decision |
|---|---|
| Fault D2 (the duplicate check keyed on the identifier alone) does not fail on macOS: APFS makes `straße/` and `strasse/` one folder | Open until Linux and Windows CI run the test at C2 |
| Nested repositories get the tracked call too | Accepted: the same loss would happen there. It costs one more git process per nested repository in a fallback sync |
| A failing `config --get` after a good listing makes no tracked call | Accepted: git is then treated as unusable, as on the first trigger row |
| A link with a decomposed name can be counted twice in a fallback | Accepted: it affects only a count (ING-012), not a file or a source |
| The two new `icacls` tests show their Windows behaviour only in CI | Open with U11-R7 and U11-F15 until Windows CI answers |

U11 is closed, apart from the CI items above.

## Windows CI at check-in C2

CI run 49967128992, the C2 push, answered U11-R7: Git for Windows lists a repository without a warning when an ACL deny entry shuts one of its folders, and leaves that folder's files out. Under git on Windows those files were in no list. Four real-`icacls` tests failed. One of them also showed that the tracked-file merge added `sub/t.md` under a list-denied `sub/`; the cause is not yet known. This is a data-loss case, so it went to the owner, who chose to stop using git's listing on Windows. There the in-house walk reads every folder, together with the global excludes file and git's tracked files (CH-109). FB-U11d implements it. Each attempt is checked on a short-lived CI branch, and `main` gets the result once Windows passes (owner's choice). U11 reopens until then.

## Audit of FB-U11d

FB-U11d (`66a74f1`) implements CH-109. Windows reads every work-tree folder in-house, and the in-house walk applies the global excludes and the tracked files wherever git is usable. Its red run had 24 failures, all of them behaviour. Each of its 41 planted faults fails a test in one branch or the other. CI run 49983319093 on branch `ci/windows-discovery` passed all six legs, and `main` was pushed at `956bc27`.

The deny probe settles what run 49967128992 could not. On the hosted Windows runners `SeBackupPrivilege` is enabled, so an ACL deny entry does not stop a folder's listing: git lists the file and gives no warning. On macOS and Linux the listing is denied and git warns. CH-109's first reason was wrong, and CH-110 corrects it. The rule stands, since the in-house walk keeps a denied folder's sources whatever git does. A real denial on Windows cannot be shown on a hosted runner. The Windows branch is proven by forcing it on with real denials on macOS and Linux, and the Windows tests check the invariant whichever way the deny turns out.

| Point the report raises | Decision |
|---|---|
| On Windows with `HOME` unset, git's default file is found the way Git for Windows finds it (`HOMEDRIVE`+`HOMEPATH`, else `USERPROFILE`) | Accepted: it is "git's default file" of ING-015 |
| A tracked-files call that exits non-zero drops the global excludes too | Accepted: ING-015 counts a non-zero exit as git unusable |
| Each nested repository where git fell short gets its own notice | Accepted |
| Two git processes per repository per sync on Windows | Accepted |
| A folder root outside any work tree that holds repositories is read in-house on macOS and Linux without asking git, with no notice | Deferred to P2's close as U11-D1 (kickoff's "Deferred findings"): ING-015 says a nested repository is listed by its own call |

U11 is closed, apart from U11-D1.
