# M1 P2 Task 1: review fixes, writer B (specs 02, 04, 15, 16 and the phase map)

Fixes for `docs/specs/reviews/02-04-12-13-15-16-p2-planning-clarifications.md` (M1 to M4,
S1 to S13), the batch stage events of the other review (M-3), the owner's re-embed contract
("hold, then release at the end of the run") and the coordinator's rule on a user's resume
of a held job. Files edited: `docs/specs/02-storage.md`, `docs/specs/04-retrieval-tiers.md`,
`docs/specs/15-security-and-privacy.md`, `docs/specs/16-roadmap.md`,
`docs/plans/2026-11-29-m1-phases.md`. Nothing committed.

## Findings and changes

| Finding | Change (requirement IDs) |
|---|---|
| M1 (re-embed job `free` whatever its estimate) | Owner's contract written in. Spec 04 section 5.3 gains a "Re-embed job" table: parameters, which spaces, writer (keeps the last job id per space in memory; none after a resume), written held through `enqueue_in` (`paused`, `deferred`, `free`, no estimate), coalescing through `append_in` while held and at most 5,000 `[CAL]` ids (a code constant bounding the parameter, not a setting), the release at the end of the run (total = ids of every held re-embed job of the corpus for the space, earlier failed or cancelled runs included, plus wanting chunks; estimate through MOD-064/MOD-066; class `free` at most 5 minutes `[CAL]`, else `cpu-heavy` through TIR-007: notice within `cpu_heavy_ask_minutes`, `consent` above it, cancelled on `refused` per D-058), and "the old vector keeps serving". TIR-061 rewritten: one class for the jobs released together, from their total. TIR-028 `embed` row notes the held start. TIR-125 writes or extends the held job, released at the end of the owning `prefix` job. Spec 04 section 15 M1 row updated |
| M1, cost class stored? | Yes: `jobs.cost_class` and `estimate_json` are stored columns (spec 02 section 12). Stated in the Re-embed job table and in STO-160's new `release_in`, which sets them at the release |
| M2 (consent pause optional) | STO-160: "Every enqueue form (`enqueue`, `enqueue_in`) starts a job whose cost class needs consent `paused` with `pause_reason = 'consent'` ...; a caller may also start any job `paused` with `deferred` (ING-290, OPS-015, TIR-063); when both apply the reason is `consent`." Test clause added: a consent-needing job through either form is `paused` with `consent` even when `deferred` was asked |
| M3 (spec 16 parts) | Row `STO 160-168` now lists the M1 parts of STO-160, STO-162, STO-164, STO-166, STO-167 and STO-168. Row `STO 033-072` adds STO-055's busy hold; row `STO 170-281` adds STO-191's busy hold, STO-288's `STO_DB_READONLY` and STO-197's fence on `append_in`/`release_in`. Section 11.2 adds STO-055, STO-160, STO-162, STO-164, STO-167, STO-168, STO-191, STO-288 |
| M4 (SEC-093 execution paths) | SEC-093: fixed arguments add `-c log.showSignature=false`, `-c protocol.allow=never`; environment adds `GIT_NO_LAZY_FETCH=1`; every `log` call adds `--no-ext-diff --no-textconv`. In M1 only `ls-files` and `config --get` run; every other ING-081 command (`rev-parse`, `log`, `status`, `describe`) is refused before a process starts until M7. M1 test extended (gpg, textconv, promisor `core.sshCommand`, the flags on every call; refusals). M7 exit test added. New spec 15 open point 16 (`status` and clean/process filters; owner M7 planning, git roots). Spec 15 section 22 (M1, M7 rows), spec 16 row `SEC 001-111`, section 11.2 and M7 "Delivers", phase map 5.2 updated |
| S1 (`append_in` not a holder write) | STO-160: `append_in` and `release_in` run only inside a fenced transaction of the lease holder (STO-197) and are not STO-053 writes. STO-197's list of lease-carrying writes names them |
| S2 (how the run knows its job) | Re-embed job table, row "Writer": id kept in memory per space; after a resume a new job |
| S3 (TIR-026 names `embed` for reembed) | TIR-026 names `embed` only for chunks wanting a vector; a delta whose only reason is `reembed` names none. Section 2.5 text adjusted. TIR-063 tests adjusted |
| S4 (cap has no home) | Stated as a constant of the code bounding the parameter's size, not a setting (table row "Parameters"; the TIR-063 test lowers it) |
| S5 (`rules_fingerprint`) | `ingest_skips.rules_fingerprint` is the `secret_rules_fingerprint` of spec 03 section 4 in force when the secret was found (SEC-064) |
| S6 (return value, id type) | `enqueue_in` returns the new `job_id`; `ids` are JSON scalars compared by value (integers for `reembed_chunk_ids`); `append_in` appends only to a job still `paused` with `deferred` (the earlier `queued` condition replaced). The plan's `append_in` signature is the coordinator's |
| S7 (`config` criterion) | SEC-093: `--get` plus at most `--null`, `--type=<t>` or `--path`, and one name; anything else refused; tests with `config user.name x`, `config --get --edit`, `config --unset` |
| S8 (open point 15 facts) | Open point 15 removed: its answer (hold and release; the cap bounds parameter size only) is in the body. "Numbers used" line now says 1 to 8, 10, 11, 13 and 15 |
| S9 (`0002_m1.sql` amended after D-111) | Kept the in-place amendment (the P2 plan's choice 2 and Task 10 already say so). STO-251 now says a database built from an earlier state of the script, in tests or from the public `main`, is refused with `STO_MIGRATION_FAILED` and must be rebuilt, which a pre-release repository accepts; spec 02 "Ingestion records" row "Schema" names `0002_m1.sql` and cites it |
| S10 (phase map 5.1) | STO-160, STO-162, STO-167 moved from 5.1 to the section 5 table with phase P2, plus STO-168 and STO-197 (P2). For consistency with spec 16, section 5 also gains rows for the M1 parts already delivered in P1: STO-055 and STO-191 (busy hold), STO-164, STO-288. SEC-093 placed in 5.2 (its M7 clause) |
| S12 (spec 04 interface table) | Row added: a job written held, extended and released in a fenced transaction, met by STO-160 (`enqueue_in`, `append_in`, `release_in`) |
| S13 (TIR-063 readability) | Coalescing and parameters moved to the Re-embed job table; TIR-063 keeps trigger, durability, the refused-vector exception, the dense-off case and tests |
| Other review M-3 (batch stage events) | STO-162: a detail may hold per-unit records for the run report (ING-295); new `unit_details(job_id, key_prefix)`; details of earlier runs stay readable; checkpoints of a succeeding job are deleted in the report's transaction after the report is built; test added. STO-168: the final-state transaction reads the unit details before deleting any checkpoint, so the report covers every batch across runs. Section 18 `JobQueue` and section 21 list `unit_details`, `release_in` |
| Coordinator: user's resume of a held job | STO-160 and the Re-embed job table: a user's `resume` before the release queues it at once (the user's action stands in for the notice); the release skips it and does not count its ids. Test clauses in STO-160 and TIR-063 |
| Coordinator: `doc_check decisions` on spec 04 | D-058 and D-092 added to spec 04's header ("observes ... D-058, D-092 (the release of re-embed jobs, 5.3)"). The check passes |
| SEC-064 | Its fingerprint is the `secret_rules_fingerprint` of spec 03 section 4, which spec 03 defines |
| SEC-301 (CH-052) | `CNRI-Python` on the allow-list (D-115); `pypdfium2` and `Pillow` added to the bundled-library list (D-116); a package with no SPDX expression and no classifier passes only through a reviewed per-package override in `supply-chain/policy.toml` naming the version checked (today `pypdfium2`), else fails as unknown; `regex` named with its CNRI part in register and NOTICE. Header lists D-115, D-116. Spec 15 section 22 M1 row, spec 16 row `SEC 300-305` and 11.2, phase map section 5 SEC-301 row follow |

## Not applied, or applied differently

- The phase map has no "Last changed" header row (no plan has one), so I did not add one;
  its history goes through the CH row.
- S11 (CH rows) and S12's kickoff line and spec 03 section 22 are outside my files. The kickoff
  `docs/prompts/kickoff-m1-tier1-end-to-end.md` line 124 still cites spec 04 open point 13.
- The plan's `append_in` signature (`ids: Sequence[str]`) and `GIT_READ_COMMANDS` (which lists
  `rev-parse`, `log`, `status`, `describe`) are the coordinator's to align: M1 now refuses every
  command but `ls-files` and `config --get`, and the plan needs `release_in` and `unit_details`.
- `rev-parse` and `describe` are refused in M1 too: the brief said only `ls-files` and
  `config --get` run in M1, and nothing in M1 calls the others.
- New spec 04 open point 16 (owner M1 P3 planning, with spec 13): (a) one consent over several
  jobs vs OPS-032's "an approval covers only the job and estimate shown"; (b) a cancelled or
  refused re-embed job leaves stale vectors serving and nothing lists them again; (c) a release
  queues a re-embed job a user paused after an earlier release (no stored mark of the hold).
- The refusal outcome (held jobs cancelled on `refused`, D-058) is my reading of TIR-007 for
  jobs that already exist; ING-251 (other writer) does not mention it, nor the user's resume.

## Proposed change rows

| CH | Files | Change | Why |
|---|---|---|---|
| CH-051 | `docs/specs/02-storage.md`, `docs/specs/04-retrieval-tiers.md`, `docs/specs/15-security-and-privacy.md` (SEC-064, SEC-093, section 22, open point 16), `docs/specs/16-roadmap.md`, `docs/plans/2026-11-29-m1-phases.md` | Re-embed jobs are written held (`paused`, `deferred`) in the committing transaction, extended while held up to 5,000 `[CAL]` ids (a code constant), and released at the end of the run with one class from the space's total (free up to 5 minutes, else `cpu-heavy` through TIR-007); a user's resume of a held job queues it and the release skips it; new spec 04 section 5.3 "Re-embed job" table; TIR-026 names no `embed` for `reembed` alone; TIR-061, TIR-063, TIR-125 follow. Spec 04 open point 15 (size of a re-embed job against the `cpu-heavy` line) settled: hold and release; the cap bounds parameter size only; new open point 16. STO-160: consent start mandatory through both enqueue forms, `consent` wins over `deferred`; `enqueue_in` returns `job_id`; `append_in` appends only to held jobs, ids compared by value; new `release_in` sets the stored `cost_class` and `estimate_json`; both holder-only fenced writes (STO-197). STO-162 `unit_details`, checkpoints deleted after the report; STO-168 report built from unit details (ING-295). STO-251: amending `0002_m1.sql` before the release means a database built earlier must be rebuilt. `ingest_skips.rules_fingerprint` and SEC-064 cite spec 03's `secret_rules_fingerprint`. SEC-093: `log.showSignature=false`, `protocol.allow=never`, `GIT_NO_LAZY_FETCH=1`, `--no-ext-diff --no-textconv`; only `ls-files` and `config --get` in M1, the rest refused until M7 with an exit test; strict `config` form; spec 15 open point 16. Spec 16 rows and 11.2 list every M1 part of STO-055, 160, 162, 164, 167, 168, 191, 288 and SEC-093's M7 part; phase map 5, 5.1, 5.2 follow | Spec review `docs/specs/reviews/02-04-12-13-15-16-p2-planning-clarifications.md` M1 to M4, S1 to S10, S12 (spec 04 table), S13; review `docs/specs/reviews/03-01-p2-planning-clarifications.md` M-3; owner, 2026-12-10 (hold, then release at the end of the run); coordinator (a user's resume of a held job) |
| CH-052 | `docs/specs/15-security-and-privacy.md` (SEC-301, header, section 22), `docs/specs/16-roadmap.md` (row `SEC 300-305`, 11.2), `docs/plans/2026-11-29-m1-phases.md` (section 5, SEC-301) | SEC-301: `CNRI-Python` on the allow-list; `pypdfium2` and `Pillow` among the dependencies whose wheels bundle libraries under other licences; a package declaring no SPDX expression and no classifier passes only through a reviewed per-package override in `supply-chain/policy.toml` naming the version checked (today `pypdfium2`), else fails as unknown; `regex` named with its CNRI part | D-115, D-116 |

Other files citing removed spec 04 open point 15: `docs/plans/2026-12-10-m1-p2-ingestion.md`
line 112 says it is settled (correct as written). No other living document cites it.

## Checks

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1,893 defined, 0 duplicates, 0 undefined, 396 ranges, 0 problems |
| `uv run python tools/doc_check.py decisions` | 0 | no problem (spec 04 header now lists D-058, D-092) |
| `uv run python tools/doc_check.py open-items` | 0 | lists spec 04 points 9, 12, 14, 16 and spec 15 point 16 among the open items |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210` (the P2 plan is still `Draft, in plan review`), the expected failure |
