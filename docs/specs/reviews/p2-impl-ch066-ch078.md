# Spec review: M1 P2 implementation changes CH-066 to CH-078

Scope: the spec edits recorded in `docs/changes.md` rows CH-066 to CH-078, read from `git diff 5c7c679 HEAD`
on `docs/specs/02-storage.md`, `03-ingestion.md`, `15-security-and-privacy.md` and `16-roadmap.md`, against
the decision log (D-045, D-077, D-101, D-107, D-108, D-114 to D-123), the master spec and the other specs.

Checks run (exit codes):

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 IDs, no duplicate, no undefined, 396 ranges, no problem |
| `uv run python tools/doc_check.py decisions` | **1** | `16-roadmap.md:631: body cites D-117` and `D-119, which the header does not name` |
| `uv run python tools/doc_check.py open-items` | 0 | Spec 03 keeps open point 2 only; spec 15 open point 16 unchanged |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 0 | 1395 passed |

## Findings, most serious first

### F1 (must fix): spec 16's header does not name D-117 and D-119; the docs CI job fails

- **Where:** `16-roadmap.md` header "Implements decisions"; the `SEC 300-305` map row (line 631) cites
  D-117 and D-119 (D-119 added by CH-070).
- **Wrong:** RDM-221 requires every decision cited in a spec's body to be named in its header.
  `doc_check.py decisions` exits 1, and `.github/workflows/docs.yml` runs that command, so the next push
  fails CI.
- **Fix:** add "D-117, D-119" (or "D-116 to D-123" if F4's fix cites the others) to the header of spec 16.
  Rerun `doc_check.py decisions` until it exits 0.

### F2 (must fix): SEC-301 leaves out the release-bundle duty of D-119, D-120 and D-123

- **Where:** SEC-301, the sentence "A release that ships a bundle containing such a wheel carries the
  bundled components' licence texts, and for libiconv and `adodbapi` (LGPL-2.1) their source offers".
- **Wrong:** "such a wheel" refers back to "a dependency whose wheel bundles a runtime library under any
  other licence". That list covers `numpy`, `lxml`, `pywin32`, `pypdfium2` and `Pillow`. The decisions ask
  for more:
  - D-119 says a bundle that contains `hf-xet`'s wheel carries the licence texts of `colored` and
    `option-ext`. D-045 (4) also asks for a link to the source of MPL-2.0 code.
  - D-120 says a bundle carries the licence text of each component accepted under D-120's list (Unicode-3.0
    and the others). D-121 and D-122 (Scintilla) extend that list.
  - D-123 says "a release that ships a bundle containing the wheel carries the licence texts the wheel
    holds (SEC-301)". This applies to every wheel, allow-list components included, and D-123 cites SEC-301
    as the place that says so. SEC-301 does not say it.

  No other spec states a release-bundle licence duty (a grep for "licence texts" or "release bundle" finds
  only SEC-301 and spec 16's map row).
- **Fix:** replace the sentence with: "A release that ships a bundle containing a dependency's wheel
  carries the licence texts that wheel holds, among them those of every component named above (D-120,
  D-123); for libiconv and `adodbapi` (LGPL-2.1) a source offer (D-108, D-122); and for MPL-2.0 code
  (`certifi`, `tqdm`, and `colored` and `option-ext` in `hf-xet`) its notice and a link to its source
  (D-045, D-119)."

### F3 (must fix): the scan's per-document time budget has no requirement

- **Where:** SEC-065 (CH-078) and ING-094. The P2 kickoff, deferred row U1-F17, places "a per-document
  time budget for the secret scan; past it is a scan failure" under "SEC-065, ING-094", with an exit test,
  in Task 29.
- **Wrong:** neither requirement states a budget, its configuration key or its value. Nor does either say
  that a scan past the budget counts as a scan failure. SEC-065 still opens with "A scan completes without
  catastrophic backtracking", but its CH-078 sentence says an accepted user rule can take quadratic or worse
  time on one line. `max_line_chars` bounds only the entropy pass (the `_compile` docstring in
  `security/secrets.py` says so too).

  The exit test would therefore verify behaviour that no requirement states. CLAUDE.md rule 11 and D-112
  require a deferral to have a requirement that holds it. A time budget is also a threshold, so it needs
  `[CAL]`.

  The design is still open. The scan runs in memory after parsing (ING-090), so a Python `re` match cannot
  be stopped by a timer in the same thread. Where the budget is enforced (a child process, the parser child
  under `parse_timeout_s`, or a check between lines) is a decision the spec must make, not the plan.
- **Fix:** do one of the following:
  - Add the budget to SEC-065. Example wording: "The scan of one document stops after
    `ingest.secrets.scan_timeout_s` (N `[CAL]`); a scan that passes it has failed (ING-094,
    `ING_SCAN_FAILED`), and the run continues." Add the key to the settings table of spec 15 section 20 and
    to spec 12's key table, and state where the scan runs so the budget can be enforced.
  - Or record the point in spec 15's "Open points", with Task 29 as owner, and change the kickoff row to
    cite it until it is settled.

### F4 (should fix): SEC-301 says "runtime library" where D-120 says "component"

- **Where:** SEC-301, "A dependency whose wheel bundles a runtime library under any other licence is added
  only by an owner decision".
- **Wrong:** D-120 covers "a component bundled inside a dependency's wheel (a native library, or a Rust
  crate compiled into it)". A copyleft or unlisted crate also goes to the owner. The earlier sentence of
  SEC-301 already uses "component", so the two sentences differ in scope.
- **Fix:** write "whose wheel bundles a component (a native library or a compiled crate) under any other
  licence".

### F5 (should fix): spec 16 does not place the D-120 to D-123 clauses of SEC-301

- **Where:** `16-roadmap.md` map row `SEC 300-305` and the parts list in section 11.
- **Wrong:** the M1 parts listed are the clause for bundled runtime libraries, the `numpy`, `lxml`,
  `pypdfium2` and `Pillow` entries, CNRI-Python, the override, D-117 and the `hf-xet` NOTICE entry. These
  M1 P2 clauses are missing:
  - the accepted licence list for bundled components (D-120, D-121, Scintilla in D-122);
  - `pywin32`'s `adodbapi` with its source offer (D-122);
  - the naming rule (D-123);
  - the record of development-only tools (D-121).

  The SEC row is placed at M0, which is complete, so an unlisted clause reads as M0. M1's exit criteria
  would then not cover it.
- **Fix:** add to both places: "its accepted licences and register and NOTICE entries for bundled
  components (D-120 to D-123), `pywin32`'s `adodbapi` and its source offer (D-122)".

### F6 (should fix): SEC-065's scope and its refusal error

- **Where:** SEC-065.
- **Wrong:**
  - "(patterns have no nested quantifier)" reads as covering every pattern. The user-regex check accepts
    some nested quantifiers: a fixed count inside a repeat, `(?:[a-z]{4})+`, and a repeat under `?`,
    `(a+)?`.
  - "refused when loaded" names no error code and no point of refusal. Spec 12 refuses invalid values with
    `CFG_VALUE_INVALID` (CFG-121), and the code refuses through the key's checker.
- **Fix:**
  - Write "the built-in patterns have no nested quantifier".
  - State the refusal: "refused with `CFG_VALUE_INVALID` (CFG-121) when written, and when a configuration
    layer holding it is loaded, its `detail.expected` naming the forms and the hint".

### F7 (should fix): SEC-061's "prefix rule" is wider than the code and the rest of the sentence

- **Where:** SEC-061, "A prefix rule's finding (a key with its own fixed prefix, such as `sk-ant-` or
  `github_pat_`) is never dropped by the encoded-data exclusions".
- **Wrong:** the same requirement applies the encoded-data exclusions to `secret.entropy` and to all extra
  rules. A user's extra rule with a fixed prefix is a "prefix rule" by this definition, but its finding is
  dropped on a base64 line. The FB-U1 code gives the exclusions to no built-in rule, so the guarantee holds
  for built-in rules only.
- **Fix:** write "A built-in rule's finding (for example a key with its own fixed prefix, such as ...) is
  never dropped by the encoded-data exclusions".

### F8 (should fix): SEC-093's `config` and `ls-files` clauses are loose, and its tests omit `ls-files`

- **Where:** SEC-093 (CH-069, CH-076).
- **Wrong:**
  - "then at most `--null`, `--type=<t>` or `--path`" can be read as "at most one of these". The code
    (`security/gitcmd.py`, `_check_config`) allows each of them once.
  - `<t>` is unrestricted in the spec, but the code accepts only `CONFIG_TYPES`.
  - "(a section and a key)" can be read as refusing `section.subsection.key`, which the code accepts (it
    checks only for a `.`).
  - The M1 test list gives refusals for `config`, `log` and `status`, but none for the new `ls-files`
    allow-list.
- **Fix:**
  - Write "then any of `--null`, `--type=<t>` (`<t>` one of git's `bool`, `int`, `bool-or-int`, `path`,
    `expiry-date`, `color`, as the code holds) and `--path`, each at most once, and one name holding at
    least one `.`".
  - Add to the M1 tests: "`ls-files --modified`, an abbreviation (`--mod`), bundled short options, a
    repeated option and an option after the first path are refused with no process started; a path after
    `--` that begins with `:(` or `-` is read literally".

### F9 (should fix): spec 03 section 12 has a testable statement with no ID, and its test traces to ING-121

- **Where:** spec 03 section 12, "Each has a wheel on PyPI ... and each loads in the locked `tree-sitter`
  (a test loads all 15 on every system, CH-066)".
- **Wrong:** this is a testable statement without a requirement ID. The `.claude/rules/specs.md` rule says
  every testable statement is a requirement. Its test, `test_grammar_wheels_load__ING_121`, cites ING-121,
  which is the licence rule plus "downloads nothing when parsing" and says nothing about wheels or loading.
  "about 15" is also now exactly 15.
- **Fix:** give the sentence an ID (a free ING number in section 12), or add it to ING-246 ("every bundled
  grammar has a wheel for each supported platform and loads in the locked `tree-sitter`"). Retrace the test
  to that ID. Change "about 15" to "15".

### F10 (should fix): MST-022 no longer describes what the base install bundles

- **Where:** master spec MST-022: "Copyleft or restricted tools are optional extras ... The one exception
  is an MPL-2.0 package ...".
- **Wrong:** by decision, the base install now carries copyleft code inside dependency wheels:
  - `hf-xet`'s MPL-2.0 crates (D-119);
  - `pywin32`'s LGPL-2.1 `adodbapi` (D-122);
  - before these changes, libiconv (D-108) and the GCC runtimes (D-107, D-117).

  The decisions govern, so this is no contradiction in force, but the master spec states a narrower rule
  than the one in use.
- **Fix:** add a clause to MST-022: "Components bundled inside a dependency's wheel follow SEC-301; those
  under a copyleft licence are accepted only by owner decision (D-107, D-108, D-117, D-119, D-122)."

### F11 (should fix): ING-018 does not say whether pattern text is normalized

- **Where:** ING-018, "Patterns are matched against the NFC form of the raw relative path".
- **Wrong:** a rule file written on macOS may hold NFD names. The text normalizes the path but says nothing
  about the pattern, so `é` in NFD in a `.gitignore` may never match an NFC path. Two implementations could
  differ, and so could a test.
- **Fix:** add "and the pattern text is read as NFC too" (or "as written", if that is the intent and git's
  behaviour is the model).

### F12 (minor): a code comment cites the removed open point 1

- **Where:** `tests/tools/test_supply_chain.py`, line 1397 at HEAD: `# --- grammar wheels (spec 03 section
  12, open point 1)`.
- **Wrong:** the open-points rule says a code comment that cites a removed point is changed to cite where
  the answer is.
- **Fix:** cite "spec 03 section 12" alone, or the ID from F9.

### F13 (minor): STO-162 does not mention the `None` detail of CH-073

- **Where:** STO-162, "`unit_details(job_id, key_prefix)` returns the key and detail of every done unit".
- **Wrong:** the plan's interface (CH-073) returns `dict | None` per unit. The spec does not say that a done
  unit written without detail is listed with a null detail rather than left out.
- **Fix:** add "(null for a unit checkpointed without detail)".

### F14 (minor): SEC-301 is hard to read

- **Where:** SEC-301.
- **Wrong:** the requirement is one cell of about 400 words, with eight decision references.
- **Fix:** keep the ID and move the bundled-component rules into a table: licence class, accepted by,
  register entry, NOTICE entry, and what a release bundle must carry.

## Confirmed correct

- **CH-066.** Section 12 matches research `supply-chain/2026-12-p2-parser-packages.md` section 7: 14
  packages, Windows x64, macOS arm64 and Linux x64 and arm64 (MST-050 and D-048 scope macOS to Apple
  Silicon). Open point 1 is removed, and the note "Numbers 1, 3 and 4 were used" keeps the numbers.
- **CH-067, CH-070.** No spec text says "excluded" for `hf-xet`. D-118 is no longer cited by any spec.
  Spec 15's header lists D-115 to D-117 and D-119 to D-123 and leaves out the superseded D-118.
- **CH-068.** Spec 02's `ingest_skips.processing_fingerprint`, ING-093 and spec 03 section 4 agree. The
  entropy and line settings are in the `options` table (`ingest.secrets.entropy.*`, `max_line_chars`), so
  "every secret-scan setting" holds. D-114's bytes are unchanged. No `rules_fingerprint` is left in any
  spec.
- **CH-069, CH-076.** ING-015's command `ls-files --cached --others --exclude-standard -z` fits SEC-093's
  allow-list. An unclosed `[` matching nothing agrees with git's wildmatch, which aborts.
- **CH-071, CH-074, CH-075.** SEC-301's lists match D-120 to D-123 one for one: Unicode-3.0,
  Unicode-DFS-2016, BSL-1.0, Unlicense, Apache-2.0 WITH LLVM-exception and Scintilla; naming only outside
  the allow-list; development-only tools recorded; `adodbapi` with a source offer.
- **CH-072.** "Standard base64" is defined by its alphabet. The 76-character line keeps `[CAL]`.
- **CH-073.** A document's dead-letter `subject` as its canonical URI agrees with STO-167's key
  (`kind`, `subject`, `step`), ING-292's "address" and DAT's `canonical_uri`.
- **CH-077, CH-078.** The refusal rule matches `security/secrets.py` (`nested_quantifier`,
  `repeated_alternation`) and the key help in `config/keys_ingest.py`. It is testable as worded.
- **Headers.** Spec 02 reads CH-073, spec 03 CH-076, spec 15 CH-078 and spec 16 CH-070. Each is the latest
  row that touches the file.
- **Spec 16 and RDM-004.** No date or effort figure appears outside the header.
- **Placeholders and history.** No placeholder, TBD or "etc." stands in for content. No dated or inline
  history appears in the changed text. Every changed number carries `[CAL]`.

Not ready: 3 must-fix findings

## Second pass: CH-079 and CH-080

Scope: `git show 6ee5ce6 c28b533 -- docs/specs`, the fix report `docs/plans/reports/m1-p2-spec-fixes-ch066-078.md`,
against the decision log (D-045, D-107, D-108, D-115 to D-124), spec 12 (CFG-110, CFG-116, CFG-121) and the code
the edits describe (`security/secrets.py`, `security/gitcmd.py`).

Checks run (exit codes):

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 IDs, no duplicate, no undefined, 396 ranges, no problem |
| `uv run python tools/doc_check.py decisions` | 0 | no output; F1 is cleared |
| `uv run python tools/doc_check.py open-items` | 0 | spec 15 lists open point 17 beside 7, 9, 12, 15 and 16; spec 03 keeps point 2 |

### Resolution of the first-pass findings

| Finding | Result | Evidence |
|---|---|---|
| F1 (must) | Resolved | Spec 16 header names "D-117, D-119 to D-124 (the M1 parts of SEC-301)"; `doc_check.py decisions` exits 0. Spec 15's header reads D-119 to D-124; the master header gains the seven decisions MST-022 now cites. Every body citation is in its header. |
| F2 (must) | Resolved | SEC-301 "Release bundle" covers every wheel: the licence texts it holds, including every component section 17.1 names (D-107, D-116, D-117, D-120, D-123, D-124); a source offer for libiconv and `adodbapi` (D-108, D-122); a notice and a source link for MPL-2.0 code (D-045, D-119). The text matches D-107, D-108, D-117, D-119, D-120, D-122 and D-123, and widens none. |
| F3 (must) | Resolved by option 2 | Spec 15 open point 17 has a number, an owner (M1 P2 Task 29), the question, the options for where the scan runs and the consequence if a budget exists (`ING_SCAN_FAILED`, ING-094). The body holds no placeholder: SEC-065 says only "Whether the scan of one document has a time budget is open point 17". The numbers line "Numbers 1 to 6, 8, 10, 11, 13 and 14 were used" stays right (12, 15, 16, 17 are live). The kickoff row U1-F17 cites open point 17. See M1 below on the owner. |
| F4 | Resolved | SEC-301 says "component (a native library, or a Rust crate compiled into it)"; "runtime library" no longer states the rule. A copyleft or unlisted crate goes to the owner (D-120). |
| F5 | Resolved | Spec 16 map row `SEC 300-305`, section 11.2 and spec 15 section 22 place the accepted licences, section 17.1 entries, `adodbapi`, development-only tools and per-file notices in M1. |
| F6 | Resolved | SEC-065 says "the built-in patterns"; the refusal is `CFG_VALUE_INVALID` (CFG-121) on write, with `detail.expected`, and an invalid value held as CFG-116 states at load. The fix report is right that the review's "refused with `CFG_VALUE_INVALID` when loaded" was wrong: CFG-110 turns a bad loaded value into a `CFG_KEY_IGNORED` notice and CFG-116 holds a restrictive key, and `ingest.secrets.*` is class S. |
| F7 | **Not resolved; the new wording contradicts the requirement (M1 below)** | |
| F8 | Resolved | `--null`, `--type=<t>` and `--path` each at most once; `<t>` equals `CONFIG_TYPES` in `security/gitcmd.py` (six names); one name holding a `.`; `ls-files` refusals added to the M1 tests. "a path not preceded by `--`" is a correct narrowing of the review's wording. |
| F9 | Resolved, with one gap (S2) | ING-246 holds the wheel and load clause; section 12 says "15" and cites ING-246; the test is `test_grammar_wheels_load__ING_246` and the plan cites it. The fix report says the rename was left for an implementer, but the commit holds it. |
| F10 | Resolved | MST-022 names each owner-accepted copyleft component and sends the rest to SEC-301. Nothing widens: each named case is a decision (D-107, D-117, D-108, D-119, D-122). See minor m1. |
| F11 | Resolved | ING-018 reads the pattern text and the rule file's folder as NFC. |
| F12 | Resolved | The comment at `tests/tools/test_supply_chain.py:1789` cites "spec 03 section 12, ING-246". The report says it was not changed; the commit changed it. |
| F13 | Resolved | STO-162: "a null detail for a unit checkpointed without one, so the unit is listed, not left out". |
| F14 | Resolved in part, reason holds | Section 17.1 tabulates the classes. The SEC-301 cell is still long (about 560 words) but has bold parts (scan, bundled components, release bundle). The licence names stay in the cell because `test_supply_chain.py` reads them there. Accepted; see m3. |

### Must fix

**M1. SEC-061 now contradicts itself, and the code.** The requirement says the base64-line and data-URI exclusions
apply "for `secret.entropy` and extra rules only", then says "A built-in rule's finding (for example a key with its
own fixed prefix ...) is never dropped by the encoded-data exclusions". `secret.entropy` is a built-in rule (it is in
the rule table of section 5.1, line 138, and in `secret_rules.toml`), and its findings are dropped by those
exclusions: `security/secrets.py` passes `True` for them at line 669, and its docstring (lines 18 to 20) says "a
bundled prefix rule's finding" is the exempt kind. A test written from the sentence ("no built-in rule's finding is
dropped on a base64 line") would fail on `secret.entropy`, and one written from the first clause would fail the
sentence. F7's suggested wording had the same flaw; the fix copied it.
Fix: "A finding of a built-in rule other than `secret.entropy` (for example a key with its own fixed prefix, such as
`sk-ant-` or `github_pat_`) is never dropped by the encoded-data exclusions, so a key alone on a long line is still
found (CH-072)." The test names one built-in prefix rule (kept) and `secret.entropy` (dropped) on the same base64 line.

### Should fix

**S1. The X11 reading (Pillow's `libxcb`, `libXau`, `libXdmcp`): the reading holds, but the spec does not say so.**
Judgement: D-116 says the components "whose licences were not read in the review are read when the dependency is added,
and one under a copyleft licence comes back to the owner". The research file lists `libxcb/Xau/Xdmcp` as "not read"
(`docs/research/supply-chain/2026-12-p2-parser-packages.md`, lines 249 and 602); the Pillow register entry
(`supply-chain/register.toml`, line 445) records that the licences were read from the wheel's `LICENSE` as X11 licences,
which are permissive and not copyleft. So D-116's own clause accepts them without a new decision, and nothing in the
text of D-116 limits that clause to licences of a named list. D-120's sentence "a licence not listed here still comes to
the owner, as for D-107, D-108, D-116, ..." does not undo it: it names D-116 as an owner route, and D-116 handed the
reading of unread components to the project for these two wheels. The reading is narrow: it covers only `Pillow` and
`pypdfium2` components that were unread at D-116 and have since been read, and never a copyleft one. A component of
another dependency under X11 still goes to the owner under D-120.
The gap: section 17.1 row 3 says "Other permissive licences | owner decision (D-107, D-116)" and lists only the cases
the decisions name. No spec text says that D-116 covers read-when-added components, so the test's `# D-116` comment
(`DECIDED_COMPONENTS`, lines 1252 and 1253) has no sentence in the spec behind it, and a later reader will take the
test as widening D-120.
Fix: add to row 3's cases, or as a sentence below the table: "A component of `pypdfium2` or `Pillow` that D-116 left
unread, and that is read when the wheel is locked and is not copyleft, is accepted under D-116 and named (today
`libxcb`, `libXau` and `libXdmcp`, X11); a copyleft one comes to the owner." If the owner prefers that every unlisted
licence reach them, D-120 needs a clarifying decision instead; the coordinator may want to note the X11 case to the
owner at the next stop.

**S2. ING-246's platform clause cannot be tested by the test that traces it.** "A wheel for Windows x64, macOS arm64
and Linux x64 and arm64" is checked by `test_grammar_wheels_load__ING_246` only for the runner's own system, and CI has
no Linux arm64 runner (D-112 names Windows, macOS and Linux). Fix: word the clause as "the lock holds a wheel of each
of the 15 grammars for each of those platforms and Python versions, and each loads in the locked `tree-sitter` on
every system CI runs", and add a lock-reading test for the first half under the same ID.

**S3. SEC-301's per-file clause is silent on a non-permissive notice.** D-124 covers a permissive per-file notice only.
SEC-301 and section 17.1 repeat that and say nothing of a copyleft or unclear per-file notice. By D-120 it would go to
the owner, but the text should say so, since D-124's "counts as part of that package" invites the opposite reading.
Fix: add "a notice that is not permissive comes to the owner".

### Minor

- **m1. MST-022 repeats the "today" list of SEC-301 and section 17.1.** Two files now list the same components, and
  the list changes with each new decision. Replace "today the GCC runtimes ... `adodbapi` in `pywin32` (D-122)" with a
  pointer to SEC-301 and section 17.1, keeping the rule.
- **m2. Spec 16 still says "SEC-301's clause for bundled runtime libraries"** in the map row (line 631) and the parts
  list (line 717), while SEC-301 now names its part "Bundled components". Use the same words.
- **m3. Section 17.1, GCC row:** "GPL-3.0 WITH GCC-exception-3.1" for `libgfortran`; D-107 says GPL-3.0-or-later. Use
  "GPL-3.0-or-later WITH GCC-exception-3.1" or "GPL-3.0 (any later version) WITH ...".
- **m4. Open point 17's owner is an implementation task.** A time budget adds a setting, a `[CAL]` value and a place
  where the scan runs, which are design choices. Write "Owner: the coordinator with the owner, before M1 P2 Task 29
  starts", so Task 29 does not settle a spec question on its own.
- **m5. The fix report is stale on F9 and F12** (it says the test rename and comment were left; commit 6ee5ce6 holds
  both). Reports are records; no change needed beyond a note in the kickoff if it repeats the claim.

### Within the decisions

No edit widens a decision. Checked one by one:

- SEC-301's accepted licence list is D-120 plus D-121 (Unicode-DFS-2016) plus D-122 (Scintilla). The "Named" rule is D-123. The per-file rule is D-124 (the clause "carried by its package's licence texts" is D-124's reason, stated as a duty; acceptable).
- Section 17.1 rows match the decisions' cases: ICU4X in `hf-xet` (D-120), UTF headers in `tree-sitter` (D-121), Scintilla and `adodbapi` in `pywin32` (D-122), LAPACK (D-107), the `pypdfium2` and `Pillow` libraries (D-116), `libgcc_s` and `libstdc++` in musllinux wheels (D-117), libiconv (D-108), `colored` and `option-ext` (D-119).
- A source link for the MPL-2.0 crates comes from D-045 (4) through D-119's "D-045's list gains them".
- MST-022 and spec 16 add no obligation; they place or cite what the decisions say.
- Spec 16 holds no date, effort figure or history outside its header. Headers: 02 (CH-080, no new decision cited), 03 (CH-080), 15 (CH-080, D-119 to D-124), 16 (CH-080), 00 (CH-080). Each is the latest row touching the file; `CH-079` touched only spec 15 and is superseded by CH-080 in its header.
- No placeholder, "TBD" or "etc." in the changed text; no dated history in the bodies.

Not ready: 1 must-fix finding

## Audit of the second pass

| Finding | Outcome |
|---|---|
| Must-fix SEC-061 | Fixed (CH-081): a finding of a built-in rule other than `secret.entropy` is never dropped by the encoded-data exclusions |
| S1 | Fixed (CH-081): section 17.1 names D-116's clause for the other non-copyleft components read in `pypdfium2` and `Pillow` |
| S2 | Fix with FB-U2 round 5: a test reads the runtime lock and finds a wheel of each grammar for every platform ING-246 names |
| S3 | Fixed (CH-081): a per-file notice that is not permissive comes to the owner (D-120) |
| Minor: GCC licence, spec 16 wording | Fixed (CH-081) |
| Minor: MST-022's list, open point 17's owner, the stale fix report | No change: MST-022 points to SEC-301 for the rule; a task owns an open point its plan settles; the report is a record |

No must-fix remains: specs 00, 02, 03, 15 and 16 stay approved.
