# Rewrite check: M1 I1 Task 4 (D-111)

Review of the rewritten clone and its evidence, `docs/plans/reports/m1-i1-publication.md`,
for Task 4 step 8 of `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`. Every claim was
checked with scripts written for this review, independent of the rewrite's own `verify.py`
and `remap.py`. The owner's strings were read at run time from git configuration and
`id -un` and never printed; only counts are recorded here. Old (private) commit hashes are
not quoted, so this file cites nothing that dangles in the public history.

Result: no must-fix. Two should-fix and three nits. Every claim in the evidence holds.

## Must-fix

None.

## Should-fix

### RC-1: the clone's object database still holds the original history

| Field | Content |
|---|---|
| Where | The clone's `.git` (objects, `FETCH_HEAD`, the reflog) |
| What | `git fsck --unreachable --no-reflogs` lists 325 unreachable commits (the 324 of the original history and the evidence commit from before its amend, which only the reflog keeps), 743 trees and 27 blobs. Of those blobs, 3 equal one of the removed files by SHA-256 (`REMOVED_HASHES`) and 5 hold an owner or third-party string. `FETCH_HEAD` names the original tip. A fetch from the working tree after the rewrite is the likely source |
| Why it matters | Not a leak by itself: no ref reaches these objects, and `git push` sends only what the pushed ref reaches; step 11's clone-back check would also see a clean repository. But the evidence's "every blob (1,702)" holds for reachable blobs only, and the clone directory is not itself publishable: a copy of it, a `--mirror` setup, or an archive of the scratch directory would carry the removed files and the owner's strings |
| Fix | Before step 11: delete `FETCH_HEAD` and `ORIG_HEAD`, `git reflog expire --expire=now --all`, `git gc --prune=now`, then check that `git cat-file --batch-all-objects --batch-check` counts the same objects as `git rev-list --objects --all`. Or keep step 11's clone-back as the gate and write "reachable" in the evidence |

### RC-2: step 13's tree check will not find equal trees

| Field | Content |
|---|---|
| Where | Plan Task 4 step 13: "Check that the tree of `private-main` equals the tree of the public commit before the remap commit" |
| What | The rewritten clone point (`a79db1a`) differs from the original tip's tree in one line of `docs/plans/reviews/m1-i1-u1-publication-readiness.md`, where a harness uid became `<uid>` (FB-U1b-R2). The evidence records this for step 7, but step 13 asks for strict equality and will fail on the same line |
| Fix | Make step 13 compare with that one exception (the one path, one line), or point it at the evidence row, so the check at the reset is not read as a fault |

## Nits

| ID | Where | What | Fix |
|---|---|---|---|
| RC-3 | Evidence, row "Cited hashes" | "The audit counted 97, the 13 more are in documents written since". Counted at the commit that added `docs/plans/reviews/m1-i1-plan-review.md` (`c0bfc17`), 98 distinct tokens resolve to commits; 12 more appear at the clone point, none dropped. The 12 are all in documents written or changed since: `docs/plans/reports/m1-p1-lessons-draft.md`, `docs/plans/reviews/m1-i1-u1-publication-readiness.md`, `docs/plans/reports/m1-i1-fb-u1b.md`, `docs/plans/reports/m1-i1-task-02.md`. The explanation holds; only the split differs (the plan review counted at a slightly different moment) | Optional: "about 97 at the plan review; the rest are in documents written since" |
| RC-4 | Evidence, owner-string row; plan step 7 "passes Task 2's scanner" | The scanner's verdict on commit messages is not stated. Run over the 326 messages, `scan_blob` reports `email` on every one, all for the agent's co-author trailer (`anthropic.com`, not in `ALLOWED_EMAIL_DOMAINS`); no user path and no other address | Add one line: the scanner over messages finds only the co-author trailer |
| RC-5 | The clone's branch `private-main` | It points at the rewritten clone point, not at the original history. Harmless, since step 11 pushes only `main`; a `git push --all` would create a misleading `private-main` branch in the public repository | Delete it in the clone before step 11, or push `main` by name only (as planned) |

## Checked and found sound

| Claim | How it was checked | Result |
|---|---|---|
| Identities | `git log --all --format='%an\|%ae\|%cn\|%ce' \| sort -u` over both refs (`main`, `private-main`); no tags or notes | One line: the account name and its noreply address. The original history had one identity |
| Removed paths | Every path in every reachable commit's tree (`ls-tree -r` per commit), and the set of all paths ever in the original versus the rewritten history | The three removed paths are in no commit; they are exactly the paths the original had and the rewrite lacks (548 versus 545); each was in 2 original commits |
| Removed contents | SHA-256 of every reachable blob (1,703 at the evidence tip) against `REMOVED_HASHES` | 0 |
| Owner's strings | Every reachable blob, every path name, every ref name, every commit message and identity, case-insensitive: address, its local part, full name, username, each name part (word-bounded), the third-party address of CH-019 | 0 in each. A name part as a bare substring occurs once, inside a common English word |
| Generic private forms | Looser scans than `scan_blob` over every blob and message: any `claude-<digits>`, Windows session folders, any `/Users/<x>`, `/home/<x>`, `-Users-<x>`, `/var/folders/` | Only placeholder names (`x`, `someone`, `runner`, `runneradmin`), `bar-Users-guide`, and the research note's `/home/<dir>/` URL. The FB-U1b-R2 scanner gap leaves nothing behind in history |
| `scan_blob` over history | Every (path, blob) pair of every commit, not only the first path `rev-list` reports | 3 findings, all `user-path` for the research note's public university URL quoted in older versions of `docs/plans/reports/m1-i1-fb-u1.md` and `docs/plans/reviews/m1-i1-u1-publication-readiness.md` (the allow entry is tied to the research note); no email finding |
| Tree equality | `ls-tree -r` of the rewritten clone point against the original tip: paths, modes, blob ids | Same paths and modes; one blob differs, by the one line of RC-2 |
| Commit structure | Original and rewritten histories in topological order, paired through `.git/filter-repo/commit-map` | 324 and 324 (326 at the evidence tip); none pruned, no merges; every parent maps; author and committer dates with time zone equal for all 324 |
| Messages | Pairwise comparison, allowing only hex tokens that map through the commit map | 322 identical; 2 differ only by filter-repo's rewrite of one abbreviated hash each, both to the right commit; no old-commit token left in any message |
| Remap commit | Bytewise split of every changed file around 7- to 40-character hex tokens, clone point against the remap commit | 60 files changed, all under `docs/`: 59 with tokens and `docs/changes.md` with the one CH-021 row added. Text outside tokens identical (no line-ending change, no CRLF file touched); no mode change. 338 occurrences, 110 distinct tokens, matching the evidence |
| Remap targets | For all 110 tokens: unique among all objects of the original repository; the replacement is the prefix of the commit-map target; subject and author date of the old commit equal those of the new one; the replacement resolves to one object at the evidence tip | All 110 hold (a sample of 20 subjects was also read by eye). None was lengthened; each token always maps to the same replacement |
| Non-hash tokens | Tokens that are not a unique prefix of an old commit | None changed |
| Missed citations | Every tracked file at the remap commit, all hex tokens 7 to 40 characters, and 4 to 6 characters under `docs/` | The only token still resolving to an old commit is the fixture in `tests/tools/test_doc_check.py`, which the plan keeps |
| Archive | `rev-list --count archive/main..private-main` in the working tree (read only) | 0 |
| Tests | `uv run pytest -q -p no:cacheprovider tests/docs tests/tools` in the clone | 463 passed, exit 0 |

## Audit

| Finding | Outcome |
|---|---|
| RC-1 | Fixed before the push: `FETCH_HEAD` and `ORIG_HEAD` removed, reflogs expired, `git gc --prune=now`; every object in the clone is now reachable (3,981 of 3,981) |
| RC-2 | Accepted: step 13's tree check allows the one known line (the harness uid in `docs/plans/reviews/m1-i1-u1-publication-readiness.md`) and checks that nothing else differs |
| RC-3 | Noted: 98 plus 12 at the commit that added the plan review; the explanation holds |
| RC-4 | Noted: the scanner's `email` kind flags the public no-reply address of the co-author trailer in commit messages; nothing else |
| RC-5 | Fixed: the clone's `private-main` branch deleted before the push; the working tree keeps the real archive branch |
