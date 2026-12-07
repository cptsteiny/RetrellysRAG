# M1 I1 Task 1: clean the tree for publication

Plan: `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`, Task 1. Change row: CH-017.

## Archive (step 1)

Copied with `cp -p` to the directory `research-benchmarks/` inside the archive directory
beside the repository (not tracked; outside the repository's tree, so git cannot see it).
Size and SHA-256 of each copy equal the original:

| File | Bytes | SHA-256 (copy equals original) |
|---|---|---|
| `fed.txt` | 231349 | `22f605c509f93d8ad93ab420e9302421301b8dc1fa0dc2dab74f64df41539314` |
| `docdoc.py` | 253469 | `62d755d33afe74ffa632086d0bdd43083227a70f7124e063d1b829d0f9e3fc1f` |
| `b_base.py` | 17062 | `b0481e0ccd905201250ced5185ac9ddcbc07fa7b4fb2254e443e90877f6bf82f` |

## Files removed (steps 2 and 3)

| File | Why |
|---|---|
| `docs/research/benchmarks/fed.txt` | Third-party copyrighted monograph text (Shokouhi and Si, 2011); also held a third-party address |
| `docs/research/benchmarks/docdoc.py`, `b_base.py` | Third-party (Docling, MIT) source copies; large, not ours to redistribute |
| `docs/research/benchmarks/bench_us1m.log` | Empty; cited only by the plan and the audit, not by any research document |

Citation check: no script or log in `docs/research/benchmarks/` names the three archived
files (grep for their names over the tree finds only plan, review, audit and decision-log
text). They are needed only to re-run a benchmark on the same sample inputs; the new
`docs/research/benchmarks/README.md` says so, lists each with its source and says it is kept
outside the repository.

Scratch logs kept, not removed: `run.log`, `pip1.log` and `pip1.err` are cited by
`docs/research/03-models.md` as the evidence for its measurements; `setup_doc.log` is the
output of `setup_doc.sh`. Instead of deleting them, the harness session path and the local
user directory in them were replaced (see the scan below), which keeps the measurements.

Assumption: the Docling copy's header names no package version (the module has a schema
handling note for 1.11.0); the README says so rather than inventing a version. The plan asked
for "the version read from the copy's header".

## Scan (step 4)

Scanned every tracked file (`git ls-files`, plus the new README) for the owner's name, address
and username (read from git configuration and the shell at run time, never printed or written),
the first-name and surname parts, `/Users/x/`, `/home/x/`, `C:\Users\x\`, `-Users-x-` and
`--Users-x-` forms, and any email address.

| Check | Hits before | Action | Hits after |
|---|---|---|---|
| Owner name, address, username (whole and in parts) | 0 | none | 0 |
| `/Users/` or `/home/` paths with a real user | 0 (`/Users/someone/` in two M0 reviews and a university survey URL with a `/home/<dir>/` path are placeholders and a third-party link) | none | 0 |
| `C:\Users\<user>\` and `c--Users-<user>-` (`<user>` is the literal generic account name `user`, not the owner's) in `docs/research/03-models.md` (5 lines) and 5 benchmark logs (`run.log` 30 lines, `pip1.err`, `bench_docling.log`, `bench_vec_100k.log`, `bench_vec_1m.log`) | 6 files | Replaced the harness scratchpad path by `<scratchpad>`, `C:\Users\<user>\` by `%USERPROFILE%\`, the dashed project folder by `<project-dir>` | 0 (two remaining matches are the pattern descriptions in the plan and spec 16) |
| Email addresses | 3 | One noreply address in the audit report (allowed, a noreply form); one third-party address of a paper author in the audit report, quoted as the finding about the removed `fed.txt` (a cited source, allowed; the Task 2 allow-list names `docs/plans/reports/public-readiness-audit.md` for it); `n@pytest.mark.skip` in `tests/tools/test_trace_check.py` (a false positive) | 0 personal |

Records re-checked: `docs/plans/reviews/m1-p1-r11-originals-purge.md` and
`docs/plans/reports/public-readiness-audit.md` hold no owner string, path or personal address.

## Quotations (step 5)

Skimmed all of `docs/research/*.md` and `docs/research/supply-chain/*.md`: no blockquotes; a
search for quoted passages over 200 characters found only long table cells with several short
quotes each, and one 220-character policy sentence with its source link
(`docs/research/06-claude-code-platform.md`). None is a long verbatim passage. Shortened: none.

## Tests and checks (step 6)

| Command | Result |
|---|---|
| `timeout 900 uv run pytest -q -p no:cacheprovider tests/docs tests/tools` | 334 passed, exit 0 |
| `uv run python tools/spec_check.py` | no duplicates, 0 undefined, 0 range problems, exit 0 |
| `uv run python tools/doc_check.py decisions` | exit 0 |

Not run: the full suite and 3.12 (the coordinator runs them). This task changes no code.

## Deviations

None. The plan's "Docling version read from the copy's header" is not possible (no version in
the header); stated above.
