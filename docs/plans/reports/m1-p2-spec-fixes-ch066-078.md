# Report: spec fixes for the review of CH-066 to CH-078, and D-124 (CH-080)

Review: `docs/specs/reviews/p2-impl-ch066-ch078.md`. Change row: CH-080 in `docs/changes.md`.
Files changed: specs 00, 02, 03, 15, 16 and `docs/changes.md`. Nothing committed.

## Findings

| Finding | What changed, or why not |
|---|---|
| F1 (must) | Spec 16's header names D-117 and D-119 to D-124 (the M1 parts of SEC-301). `doc_check.py decisions` exits 0. |
| F2 (must) | SEC-301's release-bundle duty now covers every wheel: the licence texts it holds, among them those of every component section 17.1 names (D-107, D-116, D-117, D-120, D-123); a source offer for libiconv and `adodbapi` (D-108, D-122); for MPL-2.0 code (`certifi`, `tqdm`, `hf-xet`'s `colored` and `option-ext`) its notice and a source link (D-045, D-119). |
| F3 (must) | Not settled. Spec 15 open point 17 (owner M1 P2 Task 29): whether a per-document scan time budget exists, its key and `[CAL]` value, where the scan runs so it can be enforced, and that a scan past it is a scan failure dead-lettered with `ING_SCAN_FAILED` (ING-094). SEC-065 points to it. |
| F4 | SEC-301 says "component" (a native library, or a Rust crate compiled into it) throughout; "runtime library" is gone from the rule. |
| F5 | Spec 16's `SEC 300-305` row and section 11.2 place the M1 parts: accepted licences and register and NOTICE entries for bundled components (D-120 to D-123), `adodbapi` and its source offer (D-122), development-only tools (D-121), per-file notices (D-124). Spec 15 section 22's M1 row says the same. |
| F6 | SEC-065: "the built-in patterns have no nested quantifier". Refusal: `CFG_VALUE_INVALID` (CFG-121) on write, `detail.expected` with the hint; at load an invalid value (CFG-110), held as CFG-116 states. Not "`CFG_VALUE_INVALID` at load" as the review wrote: spec 12 makes a bad loaded value a `CFG_KEY_IGNORED` notice and holds a restrictive key, and `ingest.secrets.*` is restrictive. |
| F7 | SEC-061: "A built-in rule's finding (for example a key with its own fixed prefix ...)". |
| F8 | SEC-093: `--null`, `--type=<t>` (`bool`, `int`, `bool-or-int`, `path`, `expiry-date`, `color`, as `CONFIG_TYPES`) and `--path`, each at most once, and one name holding a `.`. M1 tests gain the `ls-files` refusals. Changed from the review's wording: "an option after the first path" became "a path not preceded by `--`", since the code refuses any argument before `--` that is not an allowed option. |
| F9 | ING-246 now holds the statement (15 grammars, the four platforms, Python 3.12 and 3.13, loads in the locked `tree-sitter`, a test on every system); section 12 says "15" and cites ING-246. Left for an implementer: rename `test_grammar_wheels_load__ING_121` to trace ING-246 (`tests/` is outside this task's files). |
| F10 | MST-022 names the owner-decided copyleft components bundled in wheels (GCC runtimes D-107, D-117; libiconv D-108; `hf-xet`'s MPL crates D-119; `adodbapi` D-122) and sends every other bundled component to SEC-301 (D-116, D-120). Header gains D-107, D-108, D-116, D-117, D-119, D-120, D-122. |
| F11 | ING-018: the pattern text and the rule file's folder are read as NFC too, as `ingest/ignore.py` does. |
| F12 | Not changed: the comment is in `tests/tools/test_supply_chain.py`, outside this task's files. It should cite "spec 03 section 12, ING-246". |
| F13 | STO-162: a unit checkpointed without detail is listed with a null detail. |
| F14 | SEC-301 split into labelled parts (scan, bundled components, per-file notices, release bundle) and new section 17.1 tabulates each licence class: accepted by, cases the decisions name, named or not, what a release bundle carries. D-120's licence names stay in the SEC-301 row, because `test_supply_chain.py` reads them from that line. |
| D-124 | SEC-301 and section 17.1: a permissive per-file notice in a package's own source is part of the package, recorded in its register entry, not named in NOTICE, carried by its licence texts. |

## Checks

`spec_check.py` 0; `doc_check.py decisions` 0; `doc_check.py open-items` 0; `pytest -q --suite docs --suite config --suite pipeline` 0 (1400 passed).

## For the coordinator

- Status: every change clarifies an existing decision or requirement, so the specs stay `approved` after a `spec-reviewer` pass with no must-fix finding.
- The kickoff row U1-F17 can cite spec 15 open point 17.
- Gap between the code and the decisions: `DECIDED_COMPONENTS` in `tests/tools/test_supply_chain.py` accepts `Pillow`'s `libxcb` and `libXau` under X11, citing D-116. D-116 does not list X11, and X11 is in neither the allow-list nor D-120's list. Under D-120 an unlisted licence goes to the owner.
