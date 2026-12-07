# M0 lessons and carry-forward

M0 (Foundation) closed on 2026-11-29 at commit 21814c3. This file holds what the
milestone taught and what it hands to M1. The evidence is in
`docs/plans/reviews/m0-reconciliation-inventory.md` (96 items, R-1 to R-96) and
`docs/plans/reviews/m0-audit.md`.

## 1. What went wrong, and the rule that now prevents it

| Pattern (inventory rows) | Rule now in force | Where |
|---|---|---|
| Check-then-act concurrency defects were found only by adversarial review, never by task tests; each needed a spec revision and two or three fix rounds (R-60, R-64, R-65) | Review every unit adversarially before connected work continues; concurrency units get Opus at high effort | `start-milestone` section 5, CLAUDE.md rule 11 |
| Errors mapped to the wrong class at a boundary: a busy registry or a full disk failed a job for good; corruption was retried each tick (R-62, R-65, R-67) | Every boundary that catches errors states which error means retry, pause, fail or halt, and tests each | `implementer.md` step 5; plan template (section 3 of the skill) |
| Tests that passed with the requirement broken; code written before tests on four tasks (R-19, R-71, R-72, R-75) | The report quotes the red run; tests of existing code are shown to fail on the old code in a scratch worktree | `implementer.md`, `code-reviewer.md`, `.claude/rules/testing.md` |
| Windows and CI exposed what local macOS runs hid (R-32, R-53, R-91, R-92) | Platform traps listed; no platform skips under the harness paths; CI on three systems is the gate | `.claude/rules/testing.md` |
| Guard scans needed several tightening rounds (R-25, R-26, R-74) | Scans are heuristics; a new launcher or environment read updates the scan with a planted-file test | `.claude/rules/testing.md` |
| Spec text lagged behaviour chosen while coding (R-6 to R-18) | Reconciled in specs 00, 02, 12 and 16 on 2026-11-29; implementers state each deviation with the spec text it reads | spec changes of 2026-11-29; `implementer.md` report |
| Deferrals without a requirement or milestone (R-1, R-2, R-48, R-50) | Deferred work gets an ID and a milestone: STO-344 to STO-346 added; CFG-057 placed in parts; the register gate is enforced by `register_check.py` | STO-344 to STO-346 (spec 02); spec 16 |
| Range-level placement hid partly delivered requirements (R-2, R-36) | A plan checks placement clause by clause and marks `parts` where a clause needs later work | `start-milestone` section 3 |
| Parallel agents in one tree made whole-suite results unreliable; one reviewer stashed the tree (R-20, R-94, R-96) | Disjoint file sets per wave; agents run their own tests; the coordinator runs the whole suite before each commit; no stash, reset or clean | `implementer.md`, `.claude/rules/testing.md` |
| Decision-adjacent encodings needed owner rulings before they froze (R-3, R-4) | D-104 (occurrence always present) and D-105 (held keys read the last parsed snapshot) | decision log |
| Sessions and agents stopped at usage limits; one reviewer waited on a permission prompt unseen | Every agent writes to a file; after a limit, resume each stopped agent with SendMessage; tell the owner at once when an agent waits on a permission prompt | kickoff prompts |

## 2. Carry-forward checklist for M1 planning

Each item must appear in an M1 phase plan (task, test or explicit note). Items with
an ID are already placed in M1 by spec 16.

| Item | Source | Placement |
|---|---|---|
| Windows first-open retry; stalled-holder release; file writes after a lost lease | STO-341, STO-342, STO-343 | M1 |
| Relative data-home paths; epoch guard sees trigger and cascade changes (the keyword-index triggers are the first); query-log open never waits long on `migrate.lock` | STO-344, STO-345, STO-346 (new, 2026-11-29) | M1 |
| First-party runtime wheel hashed in the lock | PLG-168 | M1 |
| DAT-003 producer clause; STO-255 rebuild job and lexical "unavailable" | `parts` in spec 16 | M1 |
| `RETRELLYSRAG_DEFAULT_PROVIDER` validation | CFG-057 `parts` | M4 |
| `corpus_delete` of an external (registered) corpus takes the unregister route and approval; the storage primitive `delete_corpus` removes the directory and must not be reached for an external corpus by any other path | COR-041, D-054; inventory R-5 | M1 |
| `lxml` wheels bundle libiconv (LGPL-2.1): owner decision before `lxml` becomes a dependency (accept with a note, optional extra, or avoid) | SEC-302 register entry; research `docs/research/supply-chain/2026-11-register-release-history.md` | M1 planning, ask the owner |
| Every new dependency gets a register entry with its release history read before it is added (the check fails otherwise) | SEC-302, `register_check.py` | every phase |
| The first optional extra: CI must install and licence-scan it (`--all-extras` or per-package entries) | inventory R-56 | the phase that adds the first extra |
| Freeze `0001_base.sql` scripts at the first release; table rebuilds declare `-- foreign_keys: off`; a comment naming `chunk_fts` forces a `-- rebuilds:` header | STO-251; inventory R-29 | M1 migrations; release phase |
| `retrellys worker` handles `SIGBREAK` on Windows | inventory R-53 | the phase with the worker command |
| The worker reaches the store's connection through `store._connection()`; give the WAL checkpoint a public method | inventory R-54 | M1 storage work |
| `OsLock` is not reentrant and does not exclude two threads of one process | inventory R-30; spec 02 section 18 | note in the storage tasks |
| A test sends a raw request through a private `mcp` attribute; revisit on an `mcp` upgrade | inventory R-24, `tests/api/test_server.py` | the phase that upgrades `mcp` |
| The CI-workflow check does not constrain `with:` keys on `uses:` steps | inventory R-25 | tooling task in any phase |
| `data.check.sample_pct` has no user (spec 02 open point 13): define a sampled check level or remove the key | inventory R-51 | the phase with `doctor` |
| Leftover `*.tmp` files at the data home's top level, in `logs/` and at a corpus directory's top level are reported but nothing removes them (one source: spec 12's `config.toml` temporary file) | spec 02 open point 15 | the phase with `doctor` |
| Sync-folder rule: the prefix and equality lists of STO-013 are now in code; confirm on the owner's machines that business OneDrive folders are refused | STO-013, commit 79f1e38 | release phase manual checks |
| Error codes named by specs 12 and 13 but missing from the catalogue (`OPS_APPROVAL_PENDING`, `OPS_JOB_NOT_FOUND`, `OPS_JOB_FINAL`, `CFG_SETTING_HELD`) | OPS-014, OPS-015, OPS-080, CFG-119 | M1 |
| Manual checks on the owner's machines: real cloud-sync folders on Windows and macOS, exFAT and FUSE names, virus-scanner sharing errors | spec 02 open point 10; inventory R-57 | release phase, ask the owner |
| Platform skips outside the harness paths (directory fsync, open-file limit, exec bit, root) | inventory R-27 | review when touched |

## 3. Process facts worth knowing

- Local run on Python 3.12 without rebuilding `.venv`: `uv run --isolated --python 3.12 pytest`.
- The full suite took about three minutes locally at the end of M0 (1,116 tests);
  CI takes about five minutes per leg.
- The plan's requirement map has one task number per row (RDM-203 checks it).
- The trace check counts only collectable `test_*` functions; a helper or a skipped
  test does not count.
