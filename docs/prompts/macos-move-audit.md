# Audit: moving development to macOS

| | |
|---|---|
| Date | 2026-11-19 |
| Question | What changes in the specs, roadmap, kickoffs and owner questions now that development moves from the Windows laptop (the reference CPU) to an Apple Silicon Mac |
| Read | Specs 00 to 16, the decision log, both kickoffs, the review findings, research 03, 04 and 06, `.claude/`, `CLAUDE.md`, the git repository |
| Status | Process decisions P1 to P4 settled by the owner on 2026-11-19 and carried out (section 3; D-044). Design questions 45 to 49 were settled on 2026-11-20 (D-048, D-053, D-077, D-052, D-049) and carried into the specs. The technical items of section 4 are for the M0 and M1 plans. |

This machine: Apple Silicon (arm64), 18 cores in two classes, 48 GB unified memory,
macOS 27, case-insensitive APFS. It is the `apple` profile of MST-052, not the
CPU-only baseline.

## 1. Summary

- **The design survives the move.** No decision (D-001 to D-043) is invalidated, the
  44 owner questions are platform-neutral, and the architecture (SQLite in WAL mode,
  memory-mapped vector files, a file-lock lease, a POSIX launcher, an exec-form hook)
  fits macOS at least as well as Windows.
- **The repository needed attention first.** The last three days of Windows work
  were uncommitted, there is no remote, and the copy brought Windows git settings
  that would drop the executable bit of the plugin launcher. Fixed on 2026-11-19,
  except the remote (D-044).
- **The next kickoff could not run as written.** Both spec checks were PowerShell
  scripts, and this machine had no PowerShell, no uv and no Python 3.12 or 3.13.
  Fixed on 2026-11-19 (P4).
- **The specs assume CI on three systems; the workspace has none.** Eleven
  requirements name continuous integration. D-043 says nothing is pushed, and no
  remote exists. From this Mac only macOS can be tested directly.
- **This Mac is not the baseline.** Figures measured here overstate the 4-core,
  16 GB, no-GPU baseline (MST-025), and no current Mac matches that machine class.
- **Four design gaps show up on macOS:** source identity across machines (ING-011),
  the runtime of the `apple` profile (MOD-053), synced-folder detection (STO-013),
  and the platform scope of MST-050.

## 2. Repository state on this machine

| Finding | Evidence | Recommendation |
|---|---|---|
| Uncommitted work | 22 modified files (specs 00 to 16, the spec index, research 06, three prompts) and the untracked `kickoff-owner-questions.md`. Last commit 2026-11-16; files changed up to 2026-11-19. Both checks pass on this copy: 1,859 IDs, none duplicated or undefined; 389 ranges, 0 problems. That is the result the kickoff records. | **Done.** Committed as one local commit (P1). |
| No remote | `git remote -v` is empty. Apart from the Windows machine, this is the only copy. | D-044: one private remote with CI. Not created yet; creating it and the first push need the owner's go-ahead. |
| Windows git settings | `.git/config` had `core.filemode = false` and `core.symlinks = false`. | **Done.** Both are `true`. With `filemode = false`, `bin/retrellys` (spec 11) would be committed without its executable bit, so the plugin's server would fail to start on macOS and Linux. `core.ignorecase = true` is right for this volume. |
| File permissions | Files were world-writable (666) and directories 777. 14 files carried a stray executable bit (`.claude/*`, `.gitattributes`, `.gitignore`). | **Done.** Files are 644 and directories 755; git shows no mode changes. |
| Line endings | Five benchmark logs had CRLF in the working tree; the index holds LF. | **Done.** Rewritten from the index with LF. |
| `.claude/settings.json` | Rules exist for both Bash and PowerShell. Nothing asks before `brew install` or `uv python install`. | Add both to `ask` (rule 8). Keep the PowerShell rules while the Windows laptop is in use. |
| Local paths | Research 03 and several benchmark logs hold Windows paths under a generic `user` account. | Optional scrub (rule 10). Not caused by the move. |
| No `docs/plans/` | The directory does not exist; no milestone plan is written yet. | Nothing to audit. The roadmap (spec 16) was audited in its place. |

## 3. Decisions for the owner

Process decisions (P1 to P4) were needed before the next kickoff could run. The
owner answered them on 2026-11-19; each one's **Decided** line records the answer.
Design decisions are owner questions 45 to 49 in `kickoff-owner-questions.md`.

### P1. The uncommitted Windows work

- **Question.** Was the work of 2026-11-17 to 2026-11-19 committed on the Windows
  machine? If not, it exists only as uncommitted files here and there.
- **Recommendation.** If it is not committed anywhere: fix the git settings and
  permissions (section 2), then make one local commit. If Windows holds newer
  commits, copy that history over first and re-run the checks.
- **Decided:** not committed anywhere. Committed here after the fixes of section 2.

### P2. Testing on three systems, and CI

- **Question.** How are Windows and Linux tested, now that development is on a Mac?
- **What the specs do now.** They assume CI in RDM-102 (harness on Windows, macOS
  and Linux at M0), RDM-104, RDM-105, RDM-110, MOD-250, PLG-012 and SEC-300 to
  SEC-306 (eleven requirements). Spec 02 open points 6 and 10 put the lock and
  memory-map tests on all three systems at the start of M0.
- **What the decision log says.** D-043 (1): "Nothing is pushed." CLAUDE.md rule 9:
  never push without being asked.
- **Options.**
  - (a) A private remote with hosted CI on the three systems. A new entry supersedes
    D-043 (1): pushing to that one remote is allowed, and each push is still asked.
    Cost: the repository leaves this machine (private), CI minutes, a push step at
    checkpoints.
  - (b) Local only. Linux in a container on this Mac; Windows by hand on the old
    laptop. The specs say "the check command" where they say "CI", and the release
    build (SEC-306) is made locally. Cost: Windows-only behaviour (locks, `\\?\`
    paths, the access-list check, the launcher form) is tested rarely.
  - (c) macOS only at M0; decide before the M1 plan. RDM-102 fails as written.
- **Recommendation: (a).** The specs already depend on it, building a local
  substitute first doubles the work, and the Windows coverage must not depend on a
  laptop being replaced. Earliest milestone: M0.
- **Decided: (a).** Logged as D-044. Spec 16's header lists it. No requirement
  text changed, because the specs already assume CI. Creating the remote and
  setting up CI wait for the owner's go-ahead, at the latest in the M0 plan.

### P3. The reference machine

- **Question.** What stands for the 4-core, 16 GB, no-GPU baseline now?
- **What the specs do now.** The `[LIT]` speeds and the measurements behind D-029,
  D-031 and D-033 come from the i7-1065G7 (working agreement). M1 records a benchmark
  for every `[CAL]` figure of spec 02 (RDM-114, STO-340). RDM-110 lets CI runners
  stand for the machine class and requires one run by hand on a real 4-core, 16 GB
  machine per system before release.
- **Options.**
  - (a) Keep the laptop as the reference CPU and Windows test machine.
  - (b) Retire it. 4-core hosted runners are the baseline for automated runs, and the
    by-hand run uses another 4-core machine.
  - (c) Approximate on this Mac with 4 threads and `hardware.profile = cpu`. Not
    representative: each core is several times faster.
- **Recommendation: (a), with (b) for automated runs.** Whatever the answer, update
  the working agreement. The i7 stays the reference for the existing `[LIT]`
  figures, and this Mac is never used to calibrate a CPU-baseline value.
- **Decided: (b), retire it.** Recorded in D-044 and the working agreements. Two
  consequences:
  - RDM-110's run by hand on a real baseline machine now needs another machine.
    That is owner question 49.
  - The Windows-only checks now run only on CI's Windows runner: the launcher form
    (spec 11 open point 18) and the access-list check (spec 15 open point 7). T6,
    the runner size, becomes important: if a private repository's runners are
    smaller than 4 cores and 16 GB, the baseline class has no stand-in.

### P4. Running the spec checks on this Mac

- **Options.**
  - (a) Install uv (Homebrew) and a uv-managed Python 3.13. Port both checks to one
    standard-library Python script, embedded in spec 16 section 11.1 as today and
    run with `uv run --no-project --python 3.13 <script>`.
  - (b) Install PowerShell 7 with Homebrew and keep the scripts.
  - (c) Install nothing. Use a Perl port (Perl ships with macOS and with Git for
    Windows).
- **Recommendation: (a).** M0 needs uv and Python anyway, and one script runs on all
  three systems. A Perl port already reproduced both checks on this copy (scratch
  only, not committed).
- **Decided: (a).** uv 0.13.9 (Homebrew) and Python 3.13.18 (uv-managed) are
  installed. The Python script replaces the PowerShell block in spec 16
  section 11.1 (RDM-006 reworded to cover both checks), and the kickoff's "The two
  checks" points to it. It gives the same result: 1,859 IDs, 389 ranges,
  0 problems. A planted duplicate, an undefined reference and an unplaced ID each
  fail it with exit status 1.

### Q45. macOS scope, and what the baseline means on a Mac (group 1, M0)

- **What the spec does now.** MST-050 says "Windows 10/11, macOS, Linux", with no chip
  or version. RDM-110 asks for "a clean machine of 4 cores, 16 GB and no GPU" for each
  system. Every current Mac has an integrated GPU and at least 8 cores. Apple said
  macOS 26 is the last release for Intel Macs, so macOS 27 runs on Apple Silicon only.
- **Options.**
  - (a) macOS on Apple Silicon only, with a minimum version set in the M0 plan from
    the wheel tags. On macOS, RDM-110 runs on the smallest current Mac (16 GB) at the
    `apple` profile. The `cpu` path is tested on macOS by forcing
    `hardware.profile = cpu` with 4 threads.
  - (b) Also Intel Macs, at the `cpu` profile. That adds an end-of-life platform
    whose wheels are thinning (PyTorch stopped Intel-Mac builds in 2024).
  - (c) Keep MST-050 as written and decide when the M1 plan is written.
- **Recommendation: (a).** Changes MST-050, RDM-102 and RDM-110.

### Q46. Runtime for the `apple` profile (M1; suggested new group after group 2)

- **What the spec does now.** MOD-053: "On GPU and `apple`, bf16 or fp16 is used." No
  runtime is named. The `apple` defaults (spec 09 section 2.1) are
  Qwen3-Embedding-0.6B and Qwen3-Reranker-0.6B. Research 03 mentions MLX, torch MPS
  and Ollama for Apple. The base install (MOD-252) has only model2vec and ONNX
  Runtime; torch is an extra. On this Mac, M1's detection selects `apple`, so
  development meets the gap first.
- **What the decision log says.** D-004: "GPU acceleration when present". D-033: the
  embedder is picked by timing, with the static model as the floor.
- **Options.**
  - (a) On `apple`, use the base runtimes as on `cpu` (ONNX Runtime on the CPU, int8
    or fp32), and reword MOD-053. Apple GPU acceleration is researched later and
    offered as an extra through the bake-off (M3). This defers part of D-004 on
    Apple, which needs its own log entry.
  - (b) torch with the MPS device through the existing `torch` extra, offered at
    setup on Apple.
  - (c) MLX through a new extra.
- **Recommendation: (a).** M1 then has one runtime path to build and test, the install
  stays wheels-only with no torch-sized download, and D-033's timing run still picks
  what is fast enough. Risk: the Apple GPU stays unused until later. Confidence:
  moderate. Research on ONNX builds of the Qwen3 models and their speed on Apple CPUs
  would raise it.

### Q47. Source identity across machines (group 7 with question 4, M1)

- **What the spec does now.** ING-011 folds case in `folder:` URIs on Windows only and
  does not normalize Unicode. APFS is case-insensitive by default (as on this Mac),
  and macOS file names may be stored decomposed (NFD). A corpus built on Windows and
  imported here, or built here and imported on Linux, gets a new identity for every
  path with capitals or accents. That breaks ING-014's promise that identity
  survives an import. The review of spec 03 noted it as open; no owner question
  carries it.
- **Options.**
  - (a) Always normalize to NFC. Record per root, when the root is created, whether
    its paths fold case (by probing its file system), and carry that with the root
    in exports.
  - (b) Always NFC and always fold case. Two files that differ only by case on a
    case-sensitive file system then clash and need a rule.
  - (c) Keep as written.
- **Recommendation: (a).** Changes ING-011 and ING-014, the `canonical_uri`
  description in spec 01, and spec 13's import (the root carries the flag).

### Q48. Corpus databases in synced folders on macOS (group 2, M0)

- **What the spec does now.** STO-013 refuses a path with a component named `OneDrive`,
  `Dropbox`, `Google Drive`, `iCloudDrive`, `Mobile Documents` or `Box`. Current macOS
  sync clients mount under `~/Library/CloudStorage/<Provider>-<account>` (for example
  `OneDrive-Personal`), which the names miss. iCloud's Desktop and Documents option
  syncs `~/Desktop` and `~/Documents` in place, with no marker in the path, and
  "Optimize Mac Storage" can evict files to placeholders. A corpus database there
  risks I/O errors or corruption.
- **Options.**
  - (a) Refuse any path under `~/Library/CloudStorage/` or `~/Library/Mobile
    Documents/` (a prefix rule). On macOS, warn without refusing for `~/Documents`
    and `~/Desktop`, since their sync state cannot be read cheaply.
  - (b) As (a), but also refuse `~/Documents` and `~/Desktop` on macOS.
  - (c) Names only, as drafted.
- **Recommendation: (a).** It also adds macOS type names (`webdav`, the macFUSE names)
  to the network list, to verify at M0 (spec 02 open point 10).

### Q49. The release run on a real baseline machine (group 1 with Q45, M1)

- **What the spec does now.** RDM-110 lets hosted runners stand for the 4-core,
  16 GB, no-GPU class. It also asks for the same steps to be run by hand once on a
  real machine of that class per system before release (SEC-306). The laptop that
  was that machine is retired (P3), and no current Mac is of that class (Q45).
- **Options.**
  - (a) Drop the run by hand; the hosted runners are the release check.
  - (b) Keep it, on a rented 4-core, 16 GB cloud machine for Windows and Linux, with
    macOS as Q45 decides.
  - (c) Keep it as written and find a machine per system at release time.
- **Recommendation: (b).** An hour's rental per release is cheap. It catches
  first-use problems a runner cannot, such as a real host install or a host started
  from the desktop.

## 4. Technical changes for the M0 and M1 plans (no owner decision)

| # | Change | Where | Milestone |
|---|---|---|---|
| T1 | Fix the git settings and permissions (section 2). **Done.** | Workspace | Now |
| T2 | **Durability on macOS.** `os.fsync` does not flush the drive cache on macOS. Use `F_FULLFSYNC` for the vector-file rebuild (STO-113) and the originals store (STO-140). Set SQLite's `checkpoint_fullfsync` on macOS. Measure the commit cost on APFS. This answers spec 02 open point 10 (e) for macOS. | Spec 02 | M0 |
| T3 | **Open-file limit.** Hosts launched from the Dock give child processes a soft limit of 256 open files (measured: `launchctl limit maxfiles` is 256 here). The server raises its soft limit toward the hard limit at start, and `doctor` reports it. | Specs 02, 13 | M0 |
| T4 | **Finding uv.** A host started from the Dock may not have Homebrew's or uv's install directory on its PATH. The launcher checks uv's standard locations before it prints PLG-161's "not installed" message. Test with a minimal PATH. | Spec 11 | M0 |
| T5 | **Spaces in paths.** The macOS data home is under `Application Support`. Every test that starts the launcher, hook or worker uses a data home with a space in its path. | Specs 02, 11 | M0 |
| T6 | **Hosted runner size.** If P2 (a), check that the hosted runners have 4 cores and 16 GB, as RDM-110 assumes. | Spec 16 | M0 |
| T7 | **File origin on macOS.** Python's `os.getxattr` exists only on Linux. On macOS, read `kMDItemWhereFroms` through `ctypes` or the `xattr` package (licence check first), and decode it as a binary plist with `plistlib`. | Spec 01 | M1 |
| T8 | **Threads on two-class CPUs.** MOD-054 defaults to all physical cores. On Apple Silicon and recent Intel chips, measure whether the fastest class alone is quicker. `[CAL]`. | Spec 09 | M1 |
| T9 | **Weight cache and backups.** MOD-181 puts gigabytes of weights under `Application Support`, which Time Machine backs up. Exclude `models/weights` from backup, or use `~/Library/Caches` on macOS. | Spec 09 | M1 |
| T10 | **Wheel coverage.** Research 03's dry run covered Windows x64 on Python 3.14 only. Verify wheels-only installs of the base set on macOS arm64 and Linux for Python 3.12 and 3.13, and the minimum macOS those wheels need. | Spec 09, research | Before the M1 plan |
| T11 | **Measure the `apple` profile here.** Spec 09 open point 3 lists Apple speeds as unmeasured; this Mac can measure them. Ask first (rule 8). | Spec 09 | M1 |
| T12 | **Keychain.** SEC-210's macOS Keychain may ask for access again when the environment is rebuilt with a new interpreter path. Tests use a fake keyring backend. | Spec 15 | M4 |

Ideas only, no action needed: APFS clones could make snapshots and `copy_consistent`
cheaper (spec 13). A long worker job on a laptop could hold a power assertion so the
Mac does not sleep mid-job.

## 5. Recommended updates by file

| File | Change | Depends on |
|---|---|---|
| Decision log, working agreements | **Done:** D-044 (supersedes D-043 (1)), and the machine bullet updated (the i7-1065G7 is the retired reference CPU of the `[LIT]` figures). Still to come: an entry for Q46 (a) if chosen (D-004 on Apple). | Q46 |
| Spec 00 | MST-050: chip and minimum version for macOS. | Q45 |
| Spec 01 | Origin table: how macOS metadata is read (T7). | — |
| Spec 02 | STO-013 (Q48). Open point 10 (e) (T2). A new requirement on the open-file limit (T3). D-029's and STO-233's "measured on Windows": add the macOS measurement at M0. | Q48 |
| Spec 03 | ING-011 and ING-014 (Q47). ING-313: macOS watches through FSEvents, which has no inotify-style watch limit. | Q47 |
| Spec 09 | MOD-053 and the `apple` column of section 2.1 (Q46). MOD-054 (T8). MOD-250's CI step (P2). MOD-181 (T9). | Q46, P2 |
| Spec 11 | PLG-032 and PLG-161 (T4). PLG-012 needs the `claude` CLI wherever it runs. Paths with spaces (T5). | P2 |
| Spec 13 | `doctor` reports the open-file limit (T3). Open point 10: measure snapshot hard links on APFS too. | — |
| Spec 15 | SEC-300 to SEC-306: "CI" per P2. SEC-210 (T12). | P2 |
| Spec 16 | **Done:** section 11.1 and RDM-006, the Python script (P4); D-044 in the header. Still to come: RDM-102 and RDM-110 per Q45 and Q49; the M0 risk table, macOS durability (T2). | Q45, Q49 |
| `kickoff-owner-questions.md` | **Done:** section 6. | — |
| `.claude/settings.json` | Ask before `brew install` and `uv python install`. | — |
| `CLAUDE.md` | No change needed. | — |

## 6. Changes to the owner-questions kickoff

All made on 2026-11-19. Question 49 was added after P3 was answered.

1. **The two checks.** Replace the PowerShell instruction and block with the Python
   script and its `uv run` command. Keep the "Last result" line.
2. **Start here, step 1.** Add: confirm `uv --version` works and `git status` is
   clean. Read this audit for the machine context.
3. **Group plan.** Questions 45 and 49 join group 1, question 48 group 2, and
   question 47 group 7 (related to 4). Question 46 has a new group, 2b, because the
   M1 plan needs it.
4. **Research leads.** Group 1: wheel coverage of the base install on macOS arm64 and
   Linux for Python 3.12 and 3.13, the minimum macOS those wheels need (T10), and
   hosted runner sizes (T6). Group 2: macOS sync locations and type names. Group 2b:
   the Apple runtimes.
5. **Tracker.** Rows 45 to 49. The next free question number is 50. The push rule
   follows D-044, and the start step names D-044 and this file.

## 7. What does not change

- Every decision from D-001 to D-043. D-029's multi-process measurement was made on
  Windows only, but it still stands; M0 adds the macOS run.
- The 44 owner questions and their recommendations. None depends on the platform.
- The `[LIT]` figures. They remain valid as measured on the reference CPU.
- The plugin design. Exec-form hooks, a shell launcher and `bin/` on the Bash tool's
  PATH all suit macOS. The Windows launcher form (spec 11 open point 18) and the
  Windows access-list check (spec 15 open point 7) still need a Windows machine,
  which P2 covers.

## 8. Installs on this machine

Present already: git 2.54, Xcode Command Line Tools, Homebrew, `gh`. Node is present
but the project does not use it. The Claude Code extension in the editor is enough
for the kickoff's sessions and sub-agents.

| When | Item | How | Size (estimate) | Why |
|---|---|---|---|---|
| Before the kickoff | uv | `brew install uv` | 34 MB | **Installed** (0.13.9). CLAUDE.md rule 7; runs the checks (P4) |
| Before the kickoff | Python 3.13, uv-managed | `uv python install 3.13` | 66 MB | **Installed** (3.13.18). The checks; M0 |
| M0 | Python 3.12, uv-managed | `uv python install 3.12` | about 100 MB | Test both supported versions (MST-051) |
| M0, if P2 (a) | GitHub login for `gh` | `gh auth login` | none | Remote and CI |
| M0, if P2 (b) | A Linux container runtime, for example Colima with the Docker CLI (MIT and Apache-2.0) | Homebrew | about 1 GB plus the VM disk | Linux tests |
| M1 | Claude Code CLI (`claude`) | The native installer | not checked | `claude plugin validate --strict` (PLG-012, PLG-900); plugin tests in a terminal session |

Not needed: PowerShell (if P4 (a)), Tesseract and Ollama (optional extras, later),
Docker Desktop (licence terms; prefer Colima or Lima if a container is needed).

## 9. Facts to verify

Checked on this machine, 2026-11-19: the uv-managed Python 3.13.18 (arm64) bundles
SQLite 3.53.1. It supports FTS5, `contentless_delete` with deletes, renaming a
contentless table, and `dbstat`, and it allows loading extensions. That answers
spec 02 open points 1 and 8 for macOS. Windows and Linux still need the CI run.

| Fact | Where it matters |
|---|---|
| Hosted runner sizes for a private repository (now the only stand-in for the baseline, D-044) | RDM-110 (T6, Q49) |
| Wheel coverage of the base set on macOS arm64 and Linux, Python 3.12 and 3.13, and the minimum macOS they need | MOD-250, MST-050 (T10, Q45) |
| `psutil.disk_partitions` type names on macOS for SMB, NFS, WebDAV, macFUSE and FSKit mounts | STO-013 (Q48) |
| Commit cost of `checkpoint_fullfsync` on APFS | Spec 02 (T2) |
| ONNX builds and Apple-CPU speed of Qwen3-Embedding-0.6B and Qwen3-Reranker-0.6B | Q46 |
