# Kickoff: plan milestone M0 (Foundation)

Use this prompt to start a new session. The specification (`docs/specs/`, 17 files)
was approved by the owner on 2026-11-20, after every owner question was settled
(D-045 to D-100; the record is `docs/prompts/kickoff-owner-questions.md`). This
session writes the implementation plan for M0, gets the owner's approval, and writes
the implementation kickoff. No implementation work starts before the plan is
approved (CLAUDE.md rule 2).

## Start here

1. Read `CLAUDE.md`, `docs/README.md`, `docs/specs/README.md` (every file `approved`)
   and the whole of `docs/decisions/decision-log.md` (D-001 to D-102; the next
   entry is D-103).
2. Run `git status`, `git log --oneline -10` and `uv --version`.
3. Read `docs/specs/16-roadmap.md` section 3 (M0) and the requirement map (section 11): M0 holds
   218 requirement IDs. Read `docs/prompts/macos-move-audit.md` section 4 (items T2
   to T6 belong in the M0 plan).
4. Tell the owner in a few lines what M0 delivers and what this session will produce.
5. Run the `start-milestone` skill for M0. Its step 2 passes at once: every spec is
   approved.

## What M0 delivers

The skeleton every later milestone stands on, with nothing that searches yet
(spec 16 section 3): the process model, jobs and the worker lease, errors,
migrations, the index epoch, identifiers, the data home and registry, the base
corpus tables, the originals store, configuration (key registry, validation,
layers), the MCP API layer and its conformance harness on test-only tools, the CLI
skeleton, the plugin launcher and `runtime/` lock, the parity test, and the
supply-chain checks. Its exit tests are RDM-100 to RDM-105.

## Decisions of the owner-questions session that shape M0

| Decision | What it means for M0 |
|---|---|
| D-044 | One private GitHub remote with CI on Windows, macOS and Linux. The remote does not exist yet: creating it, `gh auth login` and every push are asked for first. |
| D-045 | Licence scan (SEC-301, RDM-104): allow-list MIT, MIT-0, MIT-CMU, Apache-2.0, BSD, 0BSD, ISC, PSF, Zlib, CC0; SPDX expressions; MPL-2.0 only for the owner-approved list (`certifi`, `tqdm`). |
| D-048 | macOS means Apple Silicon, macOS 14 or later; the M0 plan sets the minimum from the wheel tags (research 09, section 5). |
| D-049 | A private repository's hosted runners are 2 vCPU, 8 GB (Linux, Windows) and 3 vCPU, 7 GB (macOS): they test function, not baseline speed. |
| D-050 | STO-163: a machine-wide limit on `cpu-heavy` jobs, held by slot lock files in the data home. |
| D-051 | STO-100: float16 vectors in SQLite, normalized in float32 first; a non-finite or zero vector is never stored. |
| D-052 | STO-012 and STO-013: the macOS sync-folder and file-system rules, verified on a real Mac in M0 (spec 02 open point 10). |
| D-054, D-055 | MST-134 and the API approval rules: destructive actions are never pre-approved; the harness tests the gated-action paths with test-only tools. |
| D-092 | `budgets.consent.cpu_heavy_ask_minutes`: the consent function of spec 13 section 4 asks first for long `cpu-heavy` work. |

## Machine and approvals

Ask first, with time and disk, before any of these (CLAUDE.md rule 8):

| Item | Why | Size |
|---|---|---|
| `uv python install 3.12` | Test both supported Pythons (MST-051) | about 100 MB |
| `gh auth login`, creating the private remote, the first push | D-044 CI | none |
| The dependency set of M0 (`uv sync`) | Skeleton and tests | measure and state it |

No model, dataset or benchmark is needed in M0.

## The plan

- Use the `superpowers:writing-plans` skill. Save as
  `docs/plans/YYYY-MM-DD-m0-foundation.md`.
- List every M0 requirement ID with the task that implements it and the test that
  verifies it (RDM-100). The map in spec 16 is the source of the list; the spec
  check script prints the count per milestone.
- Tasks small enough for one `implementer` sub-agent each, test first, each test
  named with its requirement ID (CLAUDE.md rule 3).
- Name every new dependency with its licence, checked under D-045.
- Include the macOS audit's items T2 to T6 (durability with `F_FULLFSYNC`, the
  open-file limit, finding `uv` from a minimal PATH, spaces in paths, runner size)
  and spec 02 open point 10's platform tests.
- End with the checks that prove M0 complete (RDM-100 to RDM-105).
- Ask the owner to approve the plan. Then write
  `docs/prompts/kickoff-m0-foundation.md` for the implementation sessions
  (start-milestone step 4).

## Rules that bite hardest

- Decisions are binding (rule 1): a finding that conflicts with the log goes to
  the owner through the `change-decision` skill.
- Sub-agents: at most two in flight; every agent writes its output to a file in
  the repository and returns a short summary.
- Commit locally at each checkpoint; never push without asking (D-044).
- No personal names, email addresses or local user paths in committed files.

## The spec checks

After any change to a spec, save the script of spec 16 section 11.1 to a scratch
file and run it from the repository root with
`uv run --no-project --python 3.13 <file>`. Last result, 2026-11-20: 1,870 IDs,
no duplicates, `undefined: 0`; 392 ranges, `problems: 0`; M0 218, M1 1,002.

## State

| Step | Status |
|---|---|
| Specification approved | done, 2026-11-20 |
| M0 plan written | done, 2026-11-20: `docs/plans/2026-11-20-m0-foundation.md` (28 tasks, 218 IDs mapped); four owner points at approval |
| M0 plan approved by the owner | done, 2026-11-20, with D-101 and D-102; specs 00, 02, 10, 12 back in review for those edits |
| `kickoff-m0-foundation.md` written | not started |
