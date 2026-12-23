# Kickoff: milestone M1 (Tier 1 end to end), built in phases

Use this prompt to start a new session cold. M1 is the first usable release: a person or
agent adds documents and gets attributed, verified evidence back, with the safety,
approval and recovery machinery in place (spec 16 section 4). It holds 1,019 requirement
IDs, given to seven phases and the interim phase I1 (test and CI foundation, between P1 and
P2; D-112) by the phase map `docs/plans/2026-11-29-m1-phases.md`. M0 is complete.

**Session setting.** The next session implements P2 (Ingestion) from its approved plan
`docs/plans/2026-12-10-m1-p2-ingestion.md`: Opus at **medium** effort (CLAUDE.md). Planning,
closes and spec work run at high.

## Authority (from the owner)

Granted without asking again:

- Every task, wave, review and fix of an approved phase plan, sub-agents and local commits
  included. Pushes happen at check-ins (CLAUDE.md rule 9; D-111, D-112).
- Writing the plans of P2 to P7, and approving each once the `plan-reviewer` finds no
  must-fix issue and it stays inside the approved specs and decisions; tell the owner.
- Low-risk deviations in the spirit of M1 (reorder, split or merge tasks; helper code; a
  defect fixed on the way), each recorded in the task report.
- Spec clarifications of behaviour chosen while building, without changing a decision:
  `spec-writer`, `spec-reviewer`, a CH row, and tell the owner.
- Placing deferred work in a later milestone with its own requirement ID.

Come to the owner only for:

1. **Ask first** (rule 8), stating time and disk: model or dataset downloads, the floor
   embedder included; benchmarks (STO-340, RDM-114); installs outside the uv environment,
   the plugin into a host included; the release build (SEC-306); manual runs on the owner's
   or a rented machine (RDM-110, spec 02 open point 10); the phase map's section 7.
2. **Decisions:** a conflict with a decision-log entry (`change-decision`), a licence outside
   SEC-301's allow-list, a blocker, a finding that risks data loss or safety (rule 11).
3. **A material departure** from an approved plan: a requirement dropped or postponed, a
   public interface other phases rely on, a change of scope.
4. **Truly blocked:** what you tried, the options, your recommendation.

## Start here

1. Read `CLAUDE.md`, `docs/README.md`, `docs/specs/README.md`, `docs/changes.md`, the whole
   decision log (D-001 to D-123 and the working agreements; the next entry is D-124), every
   `docs/plans/m*-lessons.md`, and `.claude/rules/`.
2. Read the P2 plan in full: its choices, interfaces, waves, check-ins, error boundaries,
   review units and requirement map. Then the specs it names, starting with spec 03.
3. Run `git status`, `git log --oneline -15`, `uv run pytest` (parallel, about 80 s),
   `uv run pytest --serial` and `uv run python tools/doc_check.py open-items`. Tell the owner
   in a few lines what this session will do, then do it from "Resume here".
4. Work wave by wave (`start-milestone` section 5): dispatch the tasks of a wave (at most
   four), run lint and one parallel run after each wave, commit each task by path, review each
   unit before the next connected unit starts, audit every finding, and stop at each check-in.

## How sessions follow each other

Planning, implementation and each close are separate sessions (CLAUDE.md rule 2); each
rewrites this prompt for the next and stops. P2's plan has six check-ins; a session may run
several segments. At C2 the P3 plan is written in its own planning session (Opus, high),
after which P3's waves may run beside P2's from C3 on, never mixing files of both phases in
one wave. When P2's last task is done, `close-phase` runs in a new session. After P7,
`close-phase` runs M1's exit checks.

## Rules that bite hardest

- Test first (rule 3): the report quotes the red run; a test of existing code fails on the
  old code in a scratch worktree, never with `git stash`.
- A new dependency: licence checked (rule 5), register entry with its release history read
  first (`register_check.py`). A lock change moves cutoff and refresh date together. P2
  adds the parser packages of spec 03 section 8.3.
- Tests never download a model or call a paid API: fakes behind the protocols.
- Every test is in one capability suite and within the time budget (RDM-222 to RDM-224);
  a plan names each task's suites. CI runs the full matrix on every code push (D-112).
- Shared tree: never `git stash`, `checkout -- <path>`, `reset` or `clean`; tasks of one
  wave touch disjoint files; commit by path.
- No personal names, emails or local paths in committed files (RDM-226); spec 16 holds no
  dates (RDM-004).

- P2 specifics: parsers run only in the parse pool's children; a test that starts a child,
  `git` or a worker is marked `slow`; fixtures are built by `tests/support` builders, never
  copied files; secret fixtures are built at test time.

## Sub-agents: model and effort

At most four in flight; each writes its output to a file and returns a short summary.
Choose type, model and effort by the work, quality first, and set both on every dispatch.
After a usage limit, re-dispatch a stopped task from its report and the files on disk.
Tell the owner at once of an agent waiting on a permission prompt; never claim a result
before its notification arrives; update the state below after every sub-agent, and commit.

| Work | Agent | Starting point |
|---|---|---|
| A task of the plan; a review fix | `implementer` | The plan's model table: Opus high for security, concurrency, crash safety, identity and public interfaces; Sonnet for contained parsers and rules |
| Unit review | `code-reviewer` | The plan's review-units table |
| Spec change or clarification | `spec-writer`, then `spec-reviewer` | Opus, high |
| Licence and release-history check | `researcher` | Sonnet, high (web only) |

## State

| Phase | Status |
|---|---|
| P1 Storage and records | Closed (CH-016, CH-038). Lessons in `docs/plans/m1-lessons.md` |
| I1 Test and CI foundation | Closed (CH-041). Suite about 80 s on 8 workers in six capability suites, budgeted (RDM-224); CI runs the full matrix on every code push |
| P2 Ingestion | Implementing: waves 3 and 4 committed; U7 to U10 and U13 closed; U7 to U14 closed; C2 reached |
| P3 to P7 | Not started; P3's plan is written at P2's check-in C2 |

### P2 tasks

Waves (the plan's "Execution order and waves"): W0 the coordinator commits the `SUITE_TABLE` lines; W1 4, 5, 8, 11; W2 6, 9, 10, 15; C1; W3 7, 12, 13, 36; W4 14, 16, 33, 35; C2;
W5 17, 18, 25, 37; W6 19, 20, 22, 23; C3; W7 21, 24, 26, 32; W8 27, 28; C4; W9 29; W10 30, 31; C5; W11 34; C6.

| Task | State | Review unit | Review state |
|---|---|---|---|
| 1 Spec clarifications | Done in planning | spec-reviewer | Done |
| 2 Review of the parser packages (SEC-302) | Done in planning | coordinator | Done |
| 3 OS download metadata | Done in planning | spec-reviewer | Done |
| 4 Secret scan and mask | Done (`5fa1d94`); `RuleSet` gains four entropy and line settings with defaults, outside the fingerprint (CH-067) | U1 | FB-U1 and FB-U1b committed (`1da52f3`, `907b32d`; CH-072, CH-077); re-review: 1 major test gap (U1-F15), 3 minor; Closed: FB-U1c (`c28b533`; CH-078, CH-079) re-reviewed; FBU1c-N1 fixed (`3f74279`) |
| 5 Add the parser dependencies | Done (`d3bb3a5`); advisory audit 0 blocking | U2 | Rounds 1 to 3 committed; re-review found 4 major: owner decided D-122, D-123 (CH-075); round 4 committed (`8ba2067`); D-124 (`98ceeca`); re-review of round 4: 1 must-fix of the invariant's licence-files clause, 1 should-fix, 2 minor; Closed: round 5 committed and checked; Linux auditwheel SBOM root is CI evidence |
| 8 Process, git and archive hardening | Done (`a0cf8a1`) | U3 | FB-U3 re-reviewed: 3 minor; spec aligned (CH-076); Closed: FB-U3b (`4f31ba5`) re-reviewed; U3-F12 fixed (`c2c3e4a`) |
| 11 Gitignore-style matcher | Done (`a7c697d`) | U3 | Closed with Task 8 |
| 6 Injection check | Done (`2607782`); a rule reports at most 1,000 findings (CH-082) | U4 | Closed: F1 to P3 (CH-084), F3 to Task 25, F6 to Task 24; FB-U4a (`1655b2a`; CH-083) and FB-U4b (`6f06817`) re-reviewed; U4-R1 fixed (`10864e2`) |
| 9 Ingestion keys and error codes | Done (`800c484`); `ingest.special.ocr` and `.formulas` registered in M1 (spec 12 section 13 names only `ingest.ocr.*` as M7) | U4 | Closed with Task 6 |
| 10 Schema additions and ingestion records | Done (`e5e3d9f`); `unit_details` gives `dict | None` per unit; `failure_of` keyed by the canonical URI (Task 29 records document failures with the URI as subject) | U5 | Closed: FB-U5 (`52e4cd9`) re-reviewed, 2 minor (U5-R1 placed in P3) |
| 15 Block model, assembler, decoding, registry, plain text | Done (`5414a86`); T9-1 closed. For later tasks: parser modules load by static import through `parser_for`/`choose_parser` (SEC-305), so Task 16's child goes through them; a parser imports its third-party library inside `parse`; the assembler refuses block offsets that do not slice to the block's text, so Task 20's Markdown tables carry the file's lines as block text | U6 | Closed: FB-U6 (`8ddb587`) re-reviewed; U6-R1 fixed (`c14369c`); F6 to Tasks 19 and 21; ING-104 decided by the owner (CH-085); spec 03 open point 5 (CH-086) |
| 7 Redaction | Done (`7ea13af`); `setup_logging()` in `cli/main.py` (`entry`), `storage/worker.py` and `mcp/server.py` | U7 | Closed: FB-U7, FB-U7b, FB-U7c (`361a44e`, `a48b4a7`, `2cb6d61`); SEC-083 widened by the owner (CH-088, CH-091); R4, R5 placed before P2's close |
| 12 Roots and source identity | Done (`5a67efd`); Task 14 builds each root's `found` from its walk and calls `claim`, which returns `Claims(claims, unreadable, vanished)` (an unreadable file keeps its source, `ING_FILE_UNREADABLE`); Task 28 calls `settle_case_rules(record=False)`; Task 31's `remember` writes every root's name and refuses a name clash with `ingest.sources`; `check_rename` needs a caller in Task 31 | U8 | Closed: FB-U8c (`9d2d0d4`) last; owner rules CH-089, CH-091, CH-093; CH-094; audit `1bd2d7a` |
| 13 Sizing tokenizer | Done (`e927446`) | U9 | Closed: FB-U9, FB-U9b, FB-U9c (`ac46ac0`, `aa1dfe4`, `2cb6d61`); clarifications CH-090, CH-091; R-F5 placed in P3 |
| 36 Re-embed marks in `VectorIndex` | Done (`eb821ba`); `delete_space`'s last transaction in `storage/vecfile.py` deletes the space's marks | U10 | Closed: FB-U10 (`97b477d`) |
| 14 Discovery | Done (`c0c9755`); notice `ING_GIT_FALLBACK` (CH-103); Task 26 opens `FoundFile.abs_path` as is (`plain_path()` for the origin record); Task 28 keeps the sources of `unavailable_roots` and of `Discovery.unreadable`, everything under an unreadable folder's prefix included; `discover` takes `known` (size, `mtime_ns`, `format_id`, `sniff_version` by URI) and opens only new or changed files (CH-104, CH-107): Task 28 passes it and stores `sniff.SNIFF_VERSION` with each file's format (a spec row if the ledger has no field for it), Task 31's stat-only walk uses it | U11 | Review `08aebe6`; FB-U11 `fc21c8d`; re-review `2fde682` (U11-F3 not closed under git: timing and case filters): FB-U11b `45a23f1`, audit `2566ea5`; re-review `bfb7693`; FB-U11c `a79dce6` (CH-108); FB-U11d `66a74f1`: Windows never uses git's listing (CH-109, CH-110, owner's choice), green on all six CI legs; U11 closed but U11-D1 (deferred); U11-F5 revision 6 to Task 17; U11-F15 and R7 open until Windows CI answers |
| 16 Parser process pool | Done (`e4c653d`); test parsers reach the child by running the test file as its script (CH-096); a child that fails to start is `ING_PARSE_FAILED` with `detail["cause"] = "spawn_failed"`, which Task 29 retries; "at most 4" read as a cap on the automatic value | U12 | Review `933cfc6`; FB-U16 `36dbe6d`; re-review `77efdbf` (1 major: two guards untested; 4 minor): FB-U16b `9100ab3`, audit `a0ed5e0`; re-review found no must-fix; its three findings fixed directly (FB-U16c `841f805`): U12 closed; the timeout test's one grandchild start inside 2 s is watched in Windows CI |
| 33 `retrellys secrets test` and STO-348's scan | Done (`a081a11`); local commands (`LocalCommand`) dispatched in `cli/main.py`; `rules_in_force` public in `security/secrets.py` | U13 | Closed: FB-U13 (`a36a481`), U13-R1 and R2 fixed (`2fa0039`); F3 dropped; F5 to P6 (CH-095); PLG-269 (CH-098) |
| 35 Chunk drafts, packing helpers and the sentence splitter | Done (`52ae5b5`, FB-U14 `66ec0a1`); one splitter rule set (CH-097); Tasks 22, 23, 24 and 27 build one `PlacementIndex` per version (source encoding for code) and call `placement_for(index, ...)`; Task 24 hashes `effective_splitter(...).name`; for Task 27: ING-132's missing-extra notice has no catalogue code yet (add one with a spec row), a chunk with no line stores line 1 to 1, and a region with no page size is settled against the regions table (U14-F11) | U14 | Closed: FB-U14 `66ec0a1`, FB-U14b `f08789f`, FB-U14c `cacd7bc` (against written invariants); U14-T1 fixed; F3 by the owner (CH-097) |
| 17 PDF parser | Done; the warning `no_text_layer_pages=<n>` carries the count of pages with no text layer (Tasks 27 and 30 read it). U11-F5's revision 6 case fixed in FB-U16b: the PDF parser raises `ING_FILE_ENCRYPTED` (cause `password_required`), which Task 29 records as skipped `encrypted` | U16 | Review: 4 must-fix, 2 should-fix, 6 minor, audited; FB-U16a (Office) done: `MAX_TABLE_CELLS` `[CAL]` with cause `table_too_large` (FB-U16b adds it to `parse_child.CHILD_CAUSES`), xlsx read through `openpyxl`'s reader internals (pinned 3.1.5), Office parser revision 2; FB-U16b done: PDF read in displayed frame (rotation, box origin), parser version `1+<pypdfium2>`, allow-listed `cause` crosses the child (`CHILD_CAUSES`; a parser adding a cause adds it there), `ING_FILE_ENCRYPTED` (CH-116), `SNIFF_VERSION` 2; re-review `3adc542`: U16-R1 (document budgets, `document_too_large`), R2 (PDF reading direction, a regression), R3 (`w:vanish` toggle, table-style conditional formatting), R4, R5 (`CHILD_CAUSES` scan), R6 (an oversized table dropped and warned, the rest kept: coordinator's choice, tell the owner at C3) done in FB-U16c (`65366a1`: budgets 2^24 characters and 2^22 table positions `[CAL]`, Office revision 4, PDF `PARSER_REVISION` 2); re-review `106b1f2`: S1 to S4 (more unbounded routes) went to the owner, who chose one per-document work counter (`document_too_large`); S5 (Word's paragraph-style reset, MS-OI29500), S7 (position labels, coordinator), S6, S8, S9: all in FB-U16d, done (Office revision 5; `MAX_DOCUMENT_WORK` 2**26 `[CAL]`; two library routes, python-docx style lookup and python-pptx row cells, also bounded); its re-review found T1 (library lookups rescan long lists) and T2 (openpyxl builds a whole row first); owner: index each part once and read Excel rows with our own reader; FB-U16e done (`4b80c43`; office revision 6, `superseded` at four sites); its re-review audited (`c145979`): U16-V1 to V3 must-fix (quadratic steps inside `openpyxl` and python-docx), V4 owner, 2026-12-19: an element budget `[CAL]` for library-built parts, failing `document_too_large`; FB-U16f done (see commit after `759aeaa`; office revision 7; format codes over 255 characters not dates, package caps 10,000 parts and 20,000 relationships, a 750,000-node budget counting attributes too, all `[CAL]`; its re-review audited (`4dca3d8`): U16-X1 must-fix (namespace declarations uncounted); owner, 2026-12-20: count namespaces and comments, count only library-built parts, budget about 1.5 million nodes `[CAL]`, the parse memory limit bounds the rest); FB-U16g done (see commit after `032b242`; office revision 8; refused at about 190 to 230 pages of dense Word tables, 2,660 of formatted prose; peak under 410 MiB at the budget; the two-million-element probes take 0.73 s against a 2 s bound, least margin on slow runners); its re-review audited (`45baed1`): U16-Y1 must-fix (DTD entities uncounted, bounded only by the memory limit); owner, 2026-12-21: refuse any DOCTYPE in Office parts; FB-U16h done (`a5882fe`, revision 9): any DOCTYPE or other `<!` before the root refused in every member libxml2 reads, as are declared encodings that do not keep ASCII (UTF-7) and members the counting pass cannot read (replaces FB-U16f's skip); `[Content_Types].xml` entries counted as read and only those naming a member kept; probes time-bounded at 8 s; its re-review audited (`3a8fa1c`): U16-Z1 must-fix (a JOHAB-declared member hides a DOCTYPE from the scan) and Z2 (two scan guards untested); FB-U16i done (see commit before this kickoff update; revision 10): declared encodings on an allow-list (UTF-8, US-ASCII, ISO-8859-1 to -16, windows-1250 to -1254, -1256, -1257 and libxml2 aliases, `[CAL]`; windows-1255 and -1258 left off because their decoders combine bytes, accepted), Z2 guards tested; its re-review audited (see commit after `060b5ca`): invariant holds, U16 fix cycle closed; U16-Z3 (two untested regex forms) added to FB-S2; U16-Z4 (Windows iconv may not know some allow-listed names) checked by the C3 CI run; spec pass 2 for specs 01, 15 and 16 committed (`ff30349`, CH-131 to CH-134); spec 03's pass 2 committed (`6f59a61`, CH-135 to CH-141; open points 9 to 13 added); spec reviews of spec 03 and of specs 01, 15, 16 audited (`cae77b1`): 5 must-fix, all spec text against correct code; fix round committed (`c093acc`, `5800bfe`, `18922f9`; CH-143 to CH-146, CH-148 to CH-154): spec 15 owns the table readings (5.4) and the Office prolog scan (6.1), spec 03 points to them; ING-181 carries the M2 exit test; zero and negative zero in the float golden table; re-review of the fix round in flight; FB-S3 done (`eed2728`, revision 11): after a UTF-8 byte order mark the declared encoding is checked against the allow-list too; FB-S2 done (see commit before this kickoff update; CH-142): `ING_GRAMMAR_MISSING` in the catalogue and ING-352, built by `codechunk.grammar_notice(language)`, the ING-333 PowerPoint threaded-comment test (fixture written from the format, not a real PowerPoint sample), U16-Z3's two prolog rows; a further hole goes to the owner, not a third patch; U16-F10: owner chose drop and count (hidden shapes, hidden slides, `veryHidden` sheets), in FB-U16a |
| 18 Word, PowerPoint and Excel | Done; hidden Word text marks `native.flags = ["hidden_text_dropped"]` on the blocks around it, which Task 27 carries to chunks; a private ING-141 table serializer in `office.py` that Task 23 replaces with its shared one, after FB-U16a commits; Task 23 also makes ING-131's tables-off case real for Office tables | U16 | See Task 17 row |
| 25 Metadata | Done; T9-2 and U4-F3 fixed in the `ingest.scope.path_rules` checker; `Metadata.failures` counts wrapper failures; Tasks 18 to 21 put front-matter and core-property keys (`version`, `project`, `tags`, `keywords`) in `ParseResult.properties` by exact name; Task 27 fills `MetadataContext` (`source_mtime_ns`, `birthtime`, root tags) | U15 | Review `docs/plans/reviews/m1-p2-u15.md`: no must-fix, 7 major; FB-U15 done (`1b4b260`); re-review `5b9fdb7`: FB-U15b `c5f543b`: U15-R1 (owner: a path-rule regex holds at most one varying repeat) and U15-R2 (a date lacking day or month gives no candidate) fixed; U15-R4 fixed in FB-U15c (alternation product capped at 4 `[CAL]`: at 16 the worst accepted case took 1.12 s on a 4,096-character path); U15-R3 fixed (`5181e73`, CH-117); spec 03 pass 1 (`9e2dec5`, CH-118 to CH-129) carries the behaviour, its spec review audited (`1bfef1d`): 6 must-fix, all to pass 2. Owner, 2026-12-18: path-rule regexes take an allow-list of plain features (backreferences, lookarounds, conditionals refused; spec review F8, third gap); FB-U15d done (`afc9d33`): allow-list, only call tags stored as manual tags (Task 27 passes the call's tags, else the stored ones), two-digit years read against the ingestion year, float golden bytes. Its measurements showed wide fixed matches after a long varying repeat still cost 2.3 s on a 4,096-character path; owner, 2026-12-18, option A: a work limit (ways times widest fixed match after a repeat that can run past 64 characters, at most 16 `[CAL]`), FB-U15e done (`f024a08`; the work limit applies after a repeat that can run past 3 characters, not 64, measured); owner, 2026-12-19: exempt a regex anchored with `^` at its start (not MULTILINE) from the work limit, timed first; done (`8f7bb1b`; `\A` counts as `^`, any multiline flag disables it, slowest accepted anchored form 0.18 s). Its re-review found two more accepted slow forms (U15-E1, E2); owner, 2026-12-19: keep the static checks and add one time budget per path for all rules, matched with `regex`; FB-U15f done (`a6af7d8`; `PATH_RULE_BUDGET_S` 1.0, count cap 16,384 and 32 cached compiles, both `[CAL]`, coordinator-confirmed; new warning `scope_rule_timeout`; CH-130); its re-review audited (`2af0bce`): U15-G1 must-fix (a large class under a count passes the size cap), G2 to G4 fixed in FB-U15g against the invariant written in the audit, G5 to pass 2; FB-U15g done (see commit after `e79ae22`; a class weighs its members, `_LENGTH_CAP` 4,096 characters, rules kept per list up to `_KEPT_BYTES` 64 MiB, both `[CAL]`, coordinator-confirmed; Task 27 says whether metadata runs on more than one thread, since the kept store has no lock); its re-review audited (`680f0d3`): U15-H1 must-fix (`re`'s parser merges duplicate class members, so an accepted rule took 4.3 GB); FB-U15h done (see commit after `acffd5e`: the size bound is taken from the rule's text, `regex` compiles only after every other check, empty capturing groups refused; slowest accepted compile 7.3 ms); its re-review audited (`009312a`): U15-J1 (wide class ranges make `re.compile` take 2 s) and J2 (deep nesting raises `RecursionError` at match time); owner, 2026-12-21: fix both and stop: FB-U15i done (see commit after `f9196d1`; `_SPAN_CAP` 262,144 and `_DEPTH_CAP` 32, both `[CAL]`, coordinator-confirmed; folded `(?i)` classes still cost up to about 67 ms per 4 KB rule at validation, bounded by the length cap, accepted); its final re-review audited (`b872f7a`): U15-K1 (a verbose-comment trick skips every `re`-based check) and K2 (the `value` template is never checked) end the cycle under the owner's decision of 2026-12-21: regex path rules leave M1 (U15-D1); FB-U15j done (`f6bc6d8`): a `regex` field is refused at write and load and skipped in the metadata step (counted `scope_rule`); the regex checks, `PATH_RULE_BUDGET_S` and the `scope_rule_timeout` warning are removed (kept at `b99a806` for M2); `Metadata.warnings` stays, always empty; the `regex` dependency is now unused by `src/` (still required by `dateparser`), its direct entry is an owner question at C3 (U15-L1, D-115); its re-review audited (see commit after `8027de8`): no must-fix, fix cycle closed. U15 closes with pass 2. Pass 2 after FB-U16c, FB-U18 and the U17 fixes: spec 01 `cell_range` (U18-F4), `SkipReason.GENERATED`, the ING-246 notice code, ING-170's missing title and author sources, ING-095 against FB-U16c's tests |
| 37 The processing fingerprint | Done; golden vectors match; `processing_fingerprint` takes `ocr_installed` and `formulas_provided` (default `False`), which Task 27 passes from the installed extras (ING-132) | U15 | — |
| 19 HTML, EPUB and XML | Done; `safe_lxml.py` the shared SEC-091 factory; HTML read from the `lxml` tree directly, not Beautiful Soup (spec 03 section 8.3 names bs4: spec text to follow, and U17 checks whether `beautifulsoup4` is still needed); new causes `resource_limit`, `too_many_attributes` (FB-U16c adds them to `CHILD_CAUSES`); hidden content in `<head>` not counted; XML one block per root child; tables-off honoured for HTML and EPUB; `formats.py`'s `epub` entry lacks `has_tables` though EPUB tables are emitted (U17 decides) | U17 | Reviewed and audited (`69134ce`): 6 must-fix; FB-U17 done (`0fad54d`; HTML revision 2, EPUB 2.1, Markdown, CSV, RTF and structured 2; `beautifulsoup4` removed; Task 21 passes `tables_enabled(options)` to `markdown.parse_text`), re-reviewed and audited (`4d821cd`): 2 must-fix (R1 answer size, R2 CSS comment time), coordinator narrowed off-screen to absolute or fixed boxes (R5); FB-U17b, the second and last round, done (HTML revision 3, EPUB 3.1, Markdown 3, RTF 3; the attribute pre-scan now follows libxml2's tokenizer, N1; `f56fc90`); its re-review found U17-S1 (CSV with tables off, 4.1 GiB from 64 KB); owner: charge each block's output size as it is made; FB-U17c done (`55890b6`; html 4, epub 4.1, rtf 4), its re-review found T1 (quadratic `vanished`) and T2 (five parsers build hundreds of times their input before any charge; N1 is one case); owner, 2026-12-19: one parse-process memory limit on every system, a small multiple of the cap plus the input, macOS by watchdog sampling, and the code parser fixed now; FB-U17d done (see commit after `048dd13`: memory limit of start plus 8 × the cap plus the input, sampled by the pool on every system; code parser streams its units, revision 2; owner, 2026-12-20: code files over `SYNTAX_MAX_BYTES` 2 MiB `[CAL]` take ING-243's fallback with warning `syntax_too_large`); its re-review audited (`4a69b62`): no must-fix; U17-Y1 (parent stalls let a child pass the limit by up to about 1 GB on macOS) stated in the docstring and spec, a watcher process for the owner at C3; Y2, Y3, Y5 fixed in FB-U17e (see commit after `6bced4d`; tests only, their faults shown in a worktree; no further re-review); Y4 deferred as U17-D3. U17's fixes are closed; its spec text goes in pass 2. Pooled tests that start the production child with `python -I -m` import the main tree, so worktree faults never reach the child: check for other such tests at P2 close. Owner, 2026-12-18: more hiding routes dropped and counted (U17-F12, option A), spec text in the second pass |
| 20 Markdown, RTF, CSV, JSON, YAML, plain text | Done; front-matter keys go in `properties` by exact name; JSON and YAML give one block per top-level key or element (YAML composed, never constructed); CSV: one `table` block per record sharing `table_id` `t1`, the cell grid on the first block only (Tasks 23 and 24 take it from there; to check in U17's review), header row assumed, delimiter sniffed; front-matter node budgets `[CAL]` (10,000 per value, 100,000 per document) not yet in spec 03; `markdown.parse_text` is the helper for Task 21's notebooks | U17 | Reviewed and audited (`69134ce`): 6 must-fix; FB-U17 done (`0fad54d`; HTML revision 2, EPUB 2.1, Markdown, CSV, RTF and structured 2; `beautifulsoup4` removed; Task 21 passes `tables_enabled(options)` to `markdown.parse_text`), re-reviewed and audited (`4d821cd`): 2 must-fix (R1 answer size, R2 CSS comment time), coordinator narrowed off-screen to absolute or fixed boxes (R5); FB-U17b, the second and last round, done (HTML revision 3, EPUB 3.1, Markdown 3, RTF 3; the attribute pre-scan now follows libxml2's tokenizer, N1; `f56fc90`); its re-review found U17-S1 (CSV with tables off, 4.1 GiB from 64 KB); owner: charge each block's output size as it is made; FB-U17c done (`55890b6`; html 4, epub 4.1, rtf 4), its re-review found T1 (quadratic `vanished`) and T2 (five parsers build hundreds of times their input before any charge; N1 is one case); owner, 2026-12-19: one parse-process memory limit on every system, a small multiple of the cap plus the input, macOS by watchdog sampling, and the code parser fixed now; FB-U17d done (see commit after `048dd13`: memory limit of start plus 8 × the cap plus the input, sampled by the pool on every system; code parser streams its units, revision 2; owner, 2026-12-20: code files over `SYNTAX_MAX_BYTES` 2 MiB `[CAL]` take ING-243's fallback with warning `syntax_too_large`); its re-review audited (`4a69b62`): no must-fix; U17-Y1 (parent stalls let a child pass the limit by up to about 1 GB on macOS) stated in the docstring and spec, a watcher process for the owner at C3; Y2, Y3, Y5 fixed in FB-U17e (see commit after `6bced4d`; tests only, their faults shown in a worktree; no further re-review); Y4 deferred as U17-D3. U17's fixes are closed; its spec text goes in pass 2. Pooled tests that start the production child with `python -I -m` import the main tree, so worktree faults never reach the child: check for other such tests at P2 close. Owner, 2026-12-18: more hiding routes dropped and counted (U17-F12, option A), spec text in the second pass |
| 22 Code parser and code chunking | Done; the parser gives one file block with one nested block per syntax-tree unit; Task 24 skips unit blocks (`nested_unit`) and passes the file block to `chunk_code` (keywords `index`, `rel_path`, `section`). Open after the second spec pass: `SkipReason.GENERATED` in `sniff.py` for ING-245 (Task 27 and 29 record it), and a notice code with a spec 03 row for ING-246's missing grammar (the parser warns `grammar_missing=<language>`). Spec 03 open point 5 (encoding choice; Latin-1 read as `mac_latin2`, cp1250, cp1006) goes to the owner at the next sweep | U18 | Reviewed and audited; FB-U18 done (`179c0d0`): unit blocks cross as `native.unit_table` and `parse_pool` rebuilds them (`codechunk.expand_units`); `decode.decode_with_codec`. Open for the owner at C3: the answer is about 2.2 times the file, so a code file over about 28 MiB still fails `answer_too_large` while ING-020 accepts 100 MiB (plan choice 4's bound, or a wire form without repeated block text) |
| 23 Tables | Done; `tables.py` (`serialize_rows`, `chunk_table`, `support_indexes`, `tables_enabled`); Office uses it (revision 3) and ING-131's tables-off is real for Office (one tab-joined paragraph per row). Open for U17/U18 fixes: Markdown, CSV, HTML, EPUB and PDF ignore the tables toggle; `html.py` must call `tables.serialize_rows`. Task 24 hand-offs in the report. `chunk_table` takes a required `mask` (FB-U18); xlsx `cell_range` is the sheet's own range (U18-F4, coordinator; spec 01 line in the second spec pass; tell the owner at C3) | U18 | Reviewed and audited; FB-U18 done (`179c0d0`), including U17-F3's bounded summary; re-review `bb759f8`: R1 (secrets in summary and grid), R2 (unbounded unit table), R3, R4 fixed in FB-U18b (`2c98b40`); its re-review found U18-S1 (cells checked in rebuilt rows leak past the line limit), which went to the owner: mask cells from the masked version text; FB-U18c done (`c187e94`); its re-review found T1 (CSV placement memory) and T2 to T6; owner, 2026-12-19: header context keeps body findings only for whole-word header keywords, linear, no cut-off; FB-U18d done (`f1be9f9`: matchers read the unmasked text, so U18-T1 needs no forward and backward passes; whole-word header context; one `SecretPlaces` per secret; the keyword list is a copy of `secret_rules.toml` held by a drift test); its re-review audited (`58a2d47`): U18-W1 and W2 must-fix (quadratic sweep, per-character places), W4 owner, 2026-12-19: header context keeps body findings only in the keyword's own column; FB-U18e done (see commit after `d88f09d`: one sweep, places kept as runs, own-column context, multi-line records read on one line; a header line with the allow marker now still keys its columns, SEC-063); its re-review audited (`04dd9be`): no must-fix; Z1 to Z5 (untested bisections, block-quoted layout, the marker keying a column, three untested guards, the marker silencing every header row) fixed in FB-U18f (see commit after `7421a98`; keyword lines also read unmarked header rows, so a keyword on a marked row still keys its column's body); its re-review audited (`20eb249`): no must-fix or should-fix; AA1, AA2 (list-indented block quotes, robust cost tests) in FB-U18g done (`b3008e4`): block-quote markers at any indent inside list items, cost tests trace the module's own code objects with floors; no further re-review; U18 closes with pass 2 |
| 21 Email and notebooks | Not started. Set `has_tables` for `eml`, `msg` and `ipynb` in `formats.py` (spec 03, CH-151) and use the `native` keys spec 03 names (`part_index`; `cell`, `cell_type`, `cell_lines`); spec 01 open point 3 (tables in an email's attachments) is settled here | U19 | — |
| 24 Structure chunker | Not started | U20 | — |
| 26 Acquisition and origin | Not started | U21 | — |
| 32 `document_list` and `staleness_check` | Not started | U22 | — |
| 27 One document and the hand-off | Not started. Store `Metadata.warnings` on the version (empty in M1, CH-130). Emit the ING-246 notice through `codechunk.grammar_notice(language)` when the code parser warns `grammar_missing=<language>` (FB-S2: nothing emits it yet). From FB-U18c and FB-U18d: mask the version text with `tables.scan_with_table_context(text, blocks, scan, wide_columns=...)`, never bare `scan`; mask with `tables.masking_findings(secrets)`, store one row per `finding`, pass `unmasked=` to `chunk_table`, and extend the stored-string test; so table header context and every-place masking apply (U18-D3). From FB-U15: `MetadataContext` requires `parser_name` and `parser_version` (pass `Parser.name`, `Parser.version`); `Metadata.manual_tags` is stored on the source and passed back as `call_tags` at the next version; file-time date candidates keep extractor `metadata@1`, so a reprocess adds no second identical file-time row | U23 | — |
| 28 Sync classification and dry run | Not started | U24 | — |
| 29 The job core | Not started | U25 | — |
| 30 End of run, expiry pass, run report | Not started | U26 | — |
| 31 Operations | Not started | U27 | — |
| 34 Every format through the job; phase completion | Not started | U28 | — |

## What is open

The repository is public; `main` tracks the remote `public`. Push at check-ins only (D-112).
Never push `private-main` or to the remote `archive`, which hold the private history. The
repository's own git identity is the account name and its noreply address; a privacy scan
reads the owner's identity with `git config --global`.

Owner points of the P2 plan (its "Owner points" section) are answered:

- Task 5's findings: the GCC runtime bundled by `pypdfium2`'s musllinux wheels is accepted (D-117); `hf-xet` stays in every install, its MPL-2.0 crates named in NOTICE (D-119, superseding D-118 after the U2 review); permissive licences of components bundled inside a wheel (Unicode-3.0, BSL-1.0, Unlicense, Apache-2.0 WITH LLVM-exception and the allow-list's) are accepted with register and NOTICE entries, Unicode-DFS-2016 and the Scintilla licence join that list (D-121, D-122); `pywin32`'s `adodbapi` (LGPL-2.1) is accepted as libiconv was (D-122); only components outside the allow-list are named (D-123); copyleft or unlisted ones still come to the owner (D-120).
- Licences: `CNRI-Python` joins the allow-list for `regex` (D-115); the native libraries
  bundled by `pypdfium2` and `Pillow` are accepted with NOTICE entries and a reviewed licence
  override for `pypdfium2` (D-116). Task 5 carries them out; a bundled component whose licence
  Task 5 reads and finds copyleft goes back to the owner.
- Re-embed: the changing transaction writes durable marks (`reembed_marks`); spec 04 5.3's
  write step writes one bounded `embed` job per space at the end of the run, classed and
  consented on its own estimate (owner, 2026-12-11; CH-054, CH-056). The `cpu-heavy` case of
  approval kind `consent` is M1, built in P3; P2 reaches it only through the `ConsentGate`
  seam (owner, 2026-12-11; CH-055). ING-352's 25-failure streak is confirmed.
- The owner has been told: P2 builds ING-006's `pick_embedder` call and ING-290's first-run
  estimate against protocols with fakes, and P3 binds the real functions (choice 6); SEC-043
  is marked `parts` (the prompt builders' calls arrive with the builders, M4 and later).

## Deferred findings

Each row is a clause of an existing requirement; the plan of the named phase takes it in. The
rows placed in P2 (R9-F9, DAT-104, Q-11, R7-N3's scan) are in the P2 plan's "Carry-forward".
Exit tests: `docs/plans/reviews/m1-p1-open-questions.md` (Q-3 to Q-22) and
`docs/plans/reviews/m1-i1-open-questions.md` (rows marked I1).

| Finding | Requirement | Phase | Outcome |
|---|---|---|---|
| W-1 (`docs/specs/reviews/p2-planning-ch056.md`): a first run's consent shows embedding time that the end-of-run `embed` job asks for again. Exit test: the first-run consent of an ingestion run shows no embedding time that the end-of-run `embed` job asks for again | ING-290 | P3, with the `estimate` binding | Placed, P3 |
| R3-F5: a derived change of `index.lexical` discards a keyword rebuild | STO-283 | P3 | Placed, P3 |
| FB2-F3: a per-key order for each restrictive key | CFG-116, CFG-118 | P3 | Placed, P3 |
| FB-12: history-off jobs per switch; `ctx.now` and `history_searchable` read together | DAT-074 | P3 | Placed, P3 |
| Snapshot-taking writers | STO-014 | P3 | Placed, P3 |
| FB3-F2: the embed job raises the `embeddings` epoch on rejected-only batches | STO-104 | P4 | Placed, P4 |
| FB7-R4-2: a coded error and hint on a damaged keyword index | MST-100 | P4 | Placed, P4 |
| Task 23: the result cache drops on `on_relocated` too | STO-153 | P4 | Placed, P4 |
| T9-1: `ingest.parsers.<format_id>` is not registered; it needs a `<format_id>` checker over the ING-100 ids. Exit test: the registry accepts `ingest.parsers.<id>` for each id of the format table and refuses another | CFG-043 | P2, Task 15 (owns `ingest/formats.py`) | Fixed (`5414a86`) |
| T9-2 (fixed in Task 25): the fields of an `ingest.scope.path_rules` entry are unnamed in ING-181; the registry checks only tables, text and a compiling `regex`. Exit test: an entry with an unknown field is refused | ING-181 | P2, Task 25 (spec 03 clarification with it) | Fixed (Task 25) |
| T9-3: `load_rules` refuses 0 for the four `ingest.secrets` numbers that CFG-102 allows. Exit test: `load_rules` accepts 0 for each | SEC-060, SEC-065, CFG-102 | P2, FB-U1c | Fixed (`c28b533`) |
| U1-F17: a per-document time budget for the secret scan (spec 15 open point 17, settled with Task 29); past it is a scan failure. Exit test: an extra rule that runs past the budget on one document dead-letters it with `ING_SCAN_FAILED`, and the run goes on | SEC-065, ING-094 | P2, Task 29 | Placed, Task 29 |
| U4-F1: the held values of the non-boolean ingest security keys are not their strictest; no P2 task refuses ingestion while one is held. Exit test: CFG-916 for the "Ingest security" group (each held key stops ingestion, sync, URL fetching, `secrets test` and the export rescan with `CFG_SETTING_HELD`), and a held key never loosens a stricter valid corpus value | CFG-116, CFG-117, CFG-118 | P3 (phase map, CH-084) | Placed, P3 |
| U4-F3: `ingest.scope.path_rules` accepts a catastrophic regex through class B `corpus_configure`. Exit test: the registry refuses `^(a+)+$` in a path rule with SEC-065's hint | ING-181, SEC-002 | P2, Task 25 (with T9-2) | Fixed (Task 25) |
| U6-F6: `has_tables` is missing for `epub`, `eml`, `msg` and `ipynb`, which go through the HTML or Markdown parser. Exit test: a table in each such format gives a version whose `has_tables` is set, so a change to `ingest.tables.*` marks it stale; spec 01 section 7.2 and spec 03 section 8.3 agree | ING (spec 03 section 8.3), DAT (spec 01 section 7.2) | P2, Tasks 19 and 21 | Placed, Tasks 19 and 21 |
| U9-R-F5: `corpus_create` forwards the notice `fix_sizing_tokenizer` returns for a named tokenizer whose file is absent, and `API_INVALID_PARAMETER` names the wire parameter `tokenizer`. Exit test: `corpus_create` with a named, absent tokenizer returns `MOD_SIZING_CHARS4` in `notices`, and with an invalid name reports `detail.parameter == "tokenizer"` | MOD-075, CFG-037 | P3, with `corpus_create` | Placed, P3 |
| FB-U7b-R4: `redact_url` leaves user-info inside a URL nested in another URL's query or fragment (`?next=https://u:pw@h`). Exit test: such a nested user-info is masked by `redact_url` | SEC-083 | P2, before the phase close | Placed, P2 close |
| FB-U7b-R5: in a log line, a `'` inside user-info ends the URL early, so a token that is the whole user-info shows. Exit test: `redact` masks a token user-info that holds a `'` | SEC-082, SEC-083 | P2, before the phase close | Placed, P2 close |
| U18-D3 (FB-U18b deviation 3): a token used as a column name is starred in the stored header cell and the summary, but the header line of the version text has no keyword on it, so the line-by-line text mask (Task 27) leaves it in clear in the first chunk. Exit test: a keyword-dependent token in a CSV or Office header cell is masked in every chunk text | SEC-060, ING-131 | P2 | Done in FB-U18c (`c187e94`), in its re-review |
| U17-D2 (FB-U17b N2): a malformed tagged scalar in Markdown front matter (`!!timestamp 2024-01-02 10:00`, `!!bool maybe`) makes PyYAML raise `AttributeError` or `KeyError`, failing the document. Exit test: each such front matter is skipped and counted, and the body is indexed | ING-131, ING-160 | P2 | Fix before P2 closes |
| U15-D1 (U15-K1, K2): regex path rules (`regex` field of `ingest.scope.path_rules`) leave M1; refused at write and load by FB-U15j. Exit test: a regex rule is validated and matched with bounded time and memory, its `value` template checked, every finding U15-R1 to U15-K2 a regression case | ING-181 (`parts`: its regex rules) | M2, with spec 08's scope work | Placed by spec pass 2 (spec 03, spec 16) |
| U17-D3 (U17-Y4): nine pooled parser tests (`test_pdf.py` two; `test_structured.py`, `test_xml.py`, `test_code.py` `grammars_load`, `test_html.py`, `test_text_formats.py`, `test_epub.py`, `test_office.py` one each) start the main tree's child with `python -I -m`, so a fault planted in a worktree never reaches it. Exit test: each starts its child through `tests/support/parse_fakes.py` by a shared fixture and fails with a ready-frame fault planted in a worktree; one test runs the real `-m` command | D-112, ING-103 | P2 | Fix before P2 closes |
| U18-D4 (FB-U18c): with tables off, the CSV parser's paragraph blocks carry `native.columns` (the header names) in clear. Exit test: a header name the version text masks is masked in every block's `native.columns`, tables on and off | SEC-071, ING-131 | P2, Tasks 24 and 27 | Fix before P2 closes |
| U8-S1b: `Path.resolve()` calls in `storage/` and `config/` raise `RuntimeError`, not `OSError`, for a symbolic-link loop on Python 3.12, so a loop reaches callers as an internal error. Exit test: each such call site, given a link loop on 3.12, raises or reports the catalogued I/O error it gives for any other unresolvable path | STO, CFG (path checks) | P2, before the phase close | Placed, P2 close |
| U11-D1: a folder root that is not in a work tree but holds repositories is read in-house on macOS and Linux without asking git (no global excludes, no tracked files, no notice). Exit test: under such a root, a repository's file that only the global excludes name is excluded, a force-added ignored tracked file is found, as git's own listing gives | ING-015 | P2, before the phase close | Placed, P2 close |
| T37-1, U15-F13: `conflicts.scope_keys` reaches neither of its readers (`IngestSettings.from_view` reads only `ingest.*` keys; the metadata step's scope keys), so a user's value never reaches the processing fingerprint or the scope hints. Exit test: with `conflicts.scope_keys` registered, `from_view` reads it and a changed value changes a version's fingerprint | ING-045, MST-126 | M2, with the `conflicts.*` keys (spec 12 section 13) | Placed, M2 planning |
| U15-F12: the processing fingerprint's `has_tables` filter reads the format's base capabilities, not the chosen parser's. Exit test: a parser extra whose capabilities add `has_tables` to a format without it puts `ingest.tables.*` in that format's `options` | ING-045 | M7, with the layout parsers | Placed, M7 planning |
| U5-R1: the cancel paths leave `approval_id` on a final job. Exit test: a job cancelled during a consent wait shows no `approval_id` | STO-164 | P3, with `settle_consent` | Placed, P3 |
| RF14-N1: a retried relocation's `previous_path` repair under a new lease | STO-155 | P5 | Placed, P5 |
| R12-F3b: a `cancel` at a requeue keeps the worker's run report | MST-093 | P5 | Placed, P5 |
| Q-4 (I1): whether `doctor` or the busy hint names a holder stopped inside a registry write (a new feature, asked of the owner then) | STO-055 | P5 planning | Placed, P5 planning |
| R10-F1: the server follows a relocation | STO-155 | P6 | Placed, P6 |
| Task 6: tool writers pass their snapshot to the cross-key check | CFG-103 | P6 | Placed, P6 |
| `check_corpus_write` class and scope checks (step 4) | CFG-251 | P6 | Placed, P6 |
| FB6-N1: a server-side holder frees `worker.lock` on a found loss | STO-195 | P6 | Placed, P6 |
| Q-18, Q-20 (I1): contribution intake (templates, `CODEOWNERS`, Dependabot version updates, a pull-request ruleset, the Code of Conduct's private route) | RDM-227 | P7 | Placed, P7 |
| Q-19 (I1): the release build replaces the README notice and sets `README_NOTICE_REQUIRED` to `False` | RDM-227 | P7 | Placed, P7 |
| Q-14 (I1): both CI workflows run `trace_check.py --milestone M1` | RDM-225 | P7 (M1 close) | Placed, P7 |
| R7-N3: re-installing the authorizer costs at most 10 % of a bulk keyword write | STO-348 | P7, with STO-340 | Placed, P7 |
| TIR-125: the follow-on steps of a delegated `prefix` job | Spec 04 open point 14 | M4 planning | Placed, M4 planning |
| R9-F5: dependents of a replaced or rewritten artifact | Spec 04 open point 12 | M5 planning, M6 at the latest | Placed, M5 planning |


## Check-ins

A check-in is a safe point to compact or start a new session from this prompt: no
sub-agent in flight, all audited, committed and pushed, `ci.yml` run on the pushed commit,
"Resume here" current, the owner told (CH-011).

| Check-in | After | Delivers |
|---|---|---|
| Check-in | After | State at the check-in |
| C1 | Waves 1 and 2; U1 to U6 | The parser packages locked with register and NOTICE entries; `scan`, `mask`, `mask_text`, the rule-set fingerprint, `injection_check`, the process, git and archive guards, the matcher; the `ingest` keys and codes and `TIR_EMBED_QUEUED`; schema additions (`reembed_marks` included), `enqueue_in`, the `needs_consent` and `deferred` starts, checkpoint detail; the block model, format table and registry |
| C2 | Waves 3 and 4; U7 to U14 | Redaction, roots and identity, the sizing tokenizer, the re-embed marks in `VectorIndex`, discovery, the parse pool, `secrets test` and STO-348's scan, chunk drafts and sentences; P3's plan written in its own session |
| C3 | Waves 5 and 6; U15 to U18 | PDF, Office, HTML, EPUB, XML and text parsers, metadata, the processing fingerprint, code chunking, tables |
| C4 | Waves 7 and 8; U19 to U24 | Email and notebooks, the chunker, acquisition and origin, listing and staleness, one document through the hand-off with its marks, sync and dry run |
| C5 | Waves 9 and 10; U25 to U27 | The `ingest`, `sync`, `document_remove` and `expiry_pass` jobs with resume, retries, run reports, the end-of-run `embed` job and the P3 seams; the operations |
| C6 | Wave 11; U28 | Completion checks done; the kickoff points to P2's close |

**Resume here:** P2 waves 0 to 6 done, U7 to U18 closed (U15 to U18 fix cycles closed; spec pass 2 for specs 01, 03, 15, 16 reviewed, re-reviewed and committed, CH-131 to CH-155), check-in C3 reached: `main` at `1166fb0` on `public`, CI run 51251975377 started by the push (lint, 4,230 passed, serial 10, Python 3.12 4,230 locally). Next: waves 7 and 8 (Tasks 21, 24, 26, 32, then 27, 28; review units U19 to U24) toward check-in C4, from wave 7, after the owner's answers at C3; P3's waves may run beside P2's from here, never mixing files. Confirm run 51251975377 is green on all six legs first (U16-Z4: the Windows iconv may not know some allow-listed encoding names). Use `--repo cptsteiny/RetrellysRAG` with every `gh` command: the default repository is the archive. Re-dispatch a stopped agent from its report and the files on disk.

## The next step

1. Implement P2 wave by wave from wave 1, stopping at each check-in.
2. At C2, stop P2 dispatches long enough to write P3's plan in its own session (Opus, high).
