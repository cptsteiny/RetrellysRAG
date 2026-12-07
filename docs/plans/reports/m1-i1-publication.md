# M1 I1 Task 4: history rewrite evidence

Record of the rewrite of the repository's history into the public repository (D-111). No
personal string is written here: the owner's name, address and username were read from git
configuration and the system at run time, inside the scripts, and never printed.

| | |
|---|---|
| Clone point | The last commit of the private history, U1's audit and kickoff update (its rewritten counterpart is `a79db1a`) |
| Tool | `git-filter-repo` 2.47.0 (MIT), run once through `uvx`, pinned |
| Archive | The original history pushed to the private repository first; a local branch `private-main` keeps it; nothing missing (`rev-list --count` 0) |
| Where | A fresh `git clone --no-local` in a scratch directory outside the working tree |

## What the rewrite did

| Step | Detail |
|---|---|
| Removed paths | `docs/research/benchmarks/fed.txt`, `docdoc.py`, `b_base.py` (`--invert-paths`), from every commit |
| Identities | A mailmap maps the one author and committer identity of the history to the GitHub account name and its noreply address |
| Text | Replace rules for the owner's address, full name, family name and username (bare and in the path forms `/Users/`, `-Users-`, `--Users-`, `/home/`, `C:\Users\`); the third-party address removed from `docs/plans/reports/public-readiness-audit.md` in CH-019 (U1-F2); and generic forms in older versions of records: the former machine's account folder `user`, the agent harness's session folders (hex ids, numeric uid), and two `/home/<dir>/` example folders outside the research note's URL |
| Hashes | One commit, "Commit hashes remapped to the public history (CH-021)": 110 distinct abbreviated hashes, 338 occurrences in 59 files under `docs/`, each replaced by the new commit's prefix of the same length, lengthened until unique. Files outside `docs/` untouched |

## Checks

| Check | Result |
|---|---|
| `git log --all -- <each removed path>` | Empty |
| `git log --all --format='%an\|%ae\|%cn\|%ce' \| sort -u` | One line: the account name and its noreply address |
| Owner's strings (address, its local part, full name, family name, username) and the third-party address, in every blob (1,702), every commit message and every identity | 0 |
| `scan_blob` of `tests/docs/test_publishable.py` over every blob | 3 findings, all older versions of two records quoting the research note's public university URL (a staff home page under `/home/<dir>/`); no private data |
| Tree of the rewritten clone point against the original | Equal except one line of `docs/plans/reviews/m1-i1-u1-publication-readiness.md`, where a harness uid became `<uid>` (the gap FB-U1b-R2 names) |
| Cited hashes | Every token that resolved to a commit before (110) resolves now; the audit counted 97, the 13 more are in documents written since (the P1 close, wave 1 and its reviews) |
| Commit count | Original 324; after the remap 325; final 327 with this record and the rewrite check |
| `uv run pytest -q tests/docs tests/tools` in the clone | 463 passed, exit 0 |
