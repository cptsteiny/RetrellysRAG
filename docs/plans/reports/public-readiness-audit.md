# Public-readiness audit

Audited 2026-12-06 at HEAD fc20d5c (305 commits, 519 tracked files, .git 6.1 MB). Read-only: git log/grep/ls-files/rev-list/cat-file, `gh repo view`, `gh api` GET. Nothing was changed except this file.

## Verdict

Not ready yet, but close. The tree and history hold no secrets and no real email addresses in file contents. Four things need action first: a possible copyright problem in `docs/research/benchmarks/`, the commit-metadata exposure, the missing governance files, and one leaked local path. Decision D-047 already plans to go public after M1 and says the owner is asked first (`docs/plans/2026-11-29-m1-phases.md:41,236`). Going public earlier needs the owner's explicit go-ahead.

## 1. Secrets

- Current tree: `git grep` for `BEGIN ... PRIVATE KEY`, `ghp_`, `AKIA...`, `sk-...`, and `api_key/secret/password/token = <12+ chars>` found nothing real.
- Full history: `git log --all -p | grep -E ...` with the same patterns matched only the documented AWS example key `AKIAIOSFODNN7EXAMPLE`, inside spec text about SEC-061 (a spec table row, in three diff hunks). That is a placeholder.
- `git log --all --name-only | grep -iE '(^|/)\.env|\.pem$|\.key$'` returned nothing.
- `git log --all --diff-filter=D --name-only` returned nothing. No file was ever added then deleted, so history holds no removed secret files.
- `.claude/settings.json` is tracked. It holds only tool permissions. `.claude/settings.local.json` is in `.gitignore`.

## 2. Personal data

File contents:
- The only real username leak is `docs/plans/reviews/m1-p1-r11-originals-purge.md:29`: a scratchpad path under `/private/tmp/claude-<uid>/-Users-<user>-AIAgents-RetrellysRAG/...`. It was added in one commit (a4125e3). CLAUDE.md rule 10 forbids this.
- Other `/Users/...` hits are placeholders (`/Users/<name>`, `/Users/someone`) in `tests/api/test_server.py:171-173`, `tests/api/test_validate.py:305` and `docs/plans/reviews/m0-r2-api-approval-config.md:103-107`. They are fine.
- `docs/research/benchmarks/fed.txt:95` has `author-address-removed@example.org`. It comes from a copied paper (see section 3).
- No email addresses, machine names or hostnames of the owner were found. Benchmark logs show timings only.

Commit metadata, from `git log --all --format='%an|%ae|%cn|%ce' | sort -u`: one identity, `<owner>|noreply@users.noreply.github.com`, as author and committer on all 305 commits. The GitHub owner is `cptsteiny`, and the remote is `https://github.com/cptsteiny/RetrellysRAG.git`. Making the repo public exposes the real name and the Gmail address in every commit. Every commit also carries a `Co-Authored-By` trailer (260 for "Claude Opus 5.5", 45 for "Claude Fable 5.2"). That is fine, but it shows AI-assisted development.

Options:
- Accept the exposure. This is zero effort.
- Switch to the GitHub noreply address (`<id>+cptsteiny@users.noreply.github.com`) for new commits and enable "Block command line pushes that expose my email". This protects only future commits.
- Rewrite history (`git filter-repo` or `git rebase`) to replace the email and the path. This is destructive, changes every hash and breaks the commit hashes cited in the docs (for example `d8976a7`, `c00f8f5`). CLAUDE.md rule 9 forbids it unless asked. It is the owner's decision alone.
- Alternative to a rewrite: publish a fresh squashed repo and keep this one private. This loses history and the `docs/changes.md` provenance.

## 3. Third-party material

- `docs/reference/` does not exist in the tree, although CLAUDE.md lists it. There is no owner-supplied material to worry about. CLAUDE.md should drop the row or the directory should be added.
- **Copyright risk: `docs/research/benchmarks/fed.txt`** (231 KB, 4,514 lines, added in c00f8f5). It is the full text of Shokouhi and Si, "Federated Search", Foundations and Trends in Information Retrieval 5(1), 2011 (copyright 2011 by the authors). Republishing it is not a quotation, so remove it or replace it with a link and a hash. It is a benchmark input, and the benchmark logs can still cite it.
- **Vendored code: `docs/research/benchmarks/docdoc.py`** (253 KB) **and `b_base.py`** (17 KB). They are copies of Docling's `docling_core` modules ("Models for the Docling Document data type"). Docling is MIT-licensed, which permits this only if the MIT notice is kept. Neither file has a licence header, and `NOTICE` does not credit Docling. Either delete them (they are benchmark scaffolding) or add the MIT notice to `NOTICE`.
- `docs/research/*.md`: no checked review for long verbatim quotations. A spot check showed citations and short excerpts. Skim for large copied blocks.
- `NOTICE` is short, with no third-party attributions. It states the patent screening and the IP notice (US20250131289A1). Apache-2.0 needs no per-file headers. `src/` files have no copyright headers, which is fine. Add a NOTICE entry for every bundled third-party file you keep.
- The NOTICE paragraph naming a pending Microsoft patent and "elevated risk" is public disclosure of a legal assessment. Confirm the owner is happy to publish it.
- Test fixtures (`tests/storage/fixtures/*.sql`) are project-authored. No binary fixtures or media files are tracked.

## 4. Size and junk

- `.git` is 6.1 MB. The largest blobs are revisions of `docs/plans/2026-11-29-m1-p1-storage-core.md` (about 390 KB each, many revisions). That is fine.
- No `.pyc`, `__pycache__`, `.DS_Store`, `.db`, `.whl`, `.zip`, `.pdf` or image files are tracked (`git ls-files | grep ...` returned nothing). `.venv`, `.pytest_cache` and `.ruff_cache` exist on disk but are ignored.
- `docs/research/benchmarks/pip1.err`, `run.log` (39 KB) and an empty `bench_us1m.log` are tracked scratch output. This is untidy but harmless.

## 5. Community and governance files

| Item | State |
|---|---|
| LICENSE (Apache-2.0), NOTICE | Present. GitHub detects `apache-2.0`. |
| README.md | 54 lines. It describes the project and has a status table. It has no install or usage section, no quickstart, and does not say that the project is pre-release and was built with AI agents. |
| CONTRIBUTING | Missing |
| SECURITY.md | Missing. The project handles file ingestion and ships an MCP server, so a vulnerability-reporting route matters. |
| CODE_OF_CONDUCT | Missing |
| Issue and PR templates | Missing (`.github/` holds only `workflows/ci.yml`) |
| CODEOWNERS | Missing |
| Dependabot / Renovate | Missing. A `supply-chain/` register and an advisory-audit CI step exist, so this is partly covered. |
| `.gitignore` | Good: caches, venvs, local settings, data homes, wheels. |

## 6. GitHub settings (via `gh api` GET)

- `visibility: private`; default branch `main`; `allow_forking: true`.
- Branch protection on `main`: none (404 "Branch not protected"). Rulesets: none (`[]`).
- Actions: enabled, `allowed_actions: all`, `sha_pinning_required: false`. Default workflow token is `read`; Actions cannot approve PR reviews. The fork-PR approval policy cannot be read while the repo is private (HTTP 422).
- `security_and_analysis` returned `null`: secret scanning, push protection and Dependabot status are not visible and are probably off. They are free for public repos.
- Workflow `.github/workflows/ci.yml`:
  - Triggers are `push`, `pull_request` and `workflow_dispatch`. There is no `pull_request_target`, no self-hosted runner, and no `secrets.*` use.
  - Top-level `permissions: contents: read`.
  - Both actions are pinned by commit SHA (`actions/checkout@3d3c42e5...`, `astral-sh/setup-uv@68559e99...`).
  - `${{ matrix.* }}` in `run:` comes from a fixed matrix, not from user input.
  - Verdict: safe for a public repo. Fork PRs run with a read-only token and no secrets.
- Public repos get free Actions minutes. D-049 expects the larger 4 vCPU/16 GB runners once public, and the minutes problem recorded on 2026-12-04 goes away.
- The `.claude/` directory (agents, skills, rules, `settings.json` permissions) will be public. It contains a broad allow-list, but that only affects whoever clones and runs Claude Code in the repo. Review `settings.json` before publishing.

## 7. Internal-only reading

`docs/prompts/` (kickoffs, `process-audit-2026-12.md`, `macos-move-audit.md`), `docs/plans/reports/` (about 80 agent reports), `docs/plans/reviews/`, `WORKFLOW.md` (an "owner's manual") and `docs/decisions/decision-log.md` are process chatter written for the owner and the agents. They are not harmful and show how the project works. They do reference `/private/tmp` scratch paths and sub-agent session details, and they bulk the repo (docs/plans is 2.2 MB). The owner may find them noisy. They are fine to publish once the path in section 2 is cleaned. Moving them to an archive directory is optional.

## Must do before public

| # | Action | Effort |
|---|---|---|
| 1 | Owner decision on commit metadata: accept the real name and Gmail address, or switch to a noreply address (future commits only), or rewrite history. A rewrite is destructive, so only on the owner's explicit say-so. | 5 min to decide; 1 to 2 h if rewriting |
| 2 | Remove `docs/research/benchmarks/fed.txt` (copyrighted full text). If history must be clean too, this needs a rewrite. If not, accept that it stays in history. | 5 min, plus rewrite cost |
| 3 | Resolve `docdoc.py` and `b_base.py`: delete, or keep and credit Docling (MIT) in `NOTICE` with its licence text. | 15 min |
| 4 | Redact the `/Users/<user>/...` path in `docs/plans/reviews/m1-p1-r11-originals-purge.md:29` (a records file, so a corrective edit; history still has it from a4125e3). | 5 min |
| 5 | Add `SECURITY.md` (private reporting via GitHub Security Advisories), `CONTRIBUTING.md`, and a short `CODE_OF_CONDUCT.md`. | 1 h |
| 6 | Strengthen README for outsiders: install and use, "pre-release" notice, how the repo is developed. Fix the `docs/reference/` row in CLAUDE.md. | 1 h |
| 7 | Owner's explicit go-ahead (D-047, M1 P7 says the owner is asked first), and after the flip, first CI run to confirm green. | n/a |

## Should do soon after

| Action | Effort |
|---|---|
| Turn on secret scanning, push protection and Dependabot alerts and updates, and add a `dependabot.yml` for `github-actions` and `uv`. | 20 min |
| Add a ruleset on `main`: require PR and CI, block force-push and deletion. | 15 min |
| Set Actions to "require approval for all outside collaborators" and `sha_pinning_required: true`. | 10 min |
| Add issue and PR templates, and `CODEOWNERS`. | 30 min |
| Tidy `docs/research/benchmarks` scratch (`pip1.err`, `run.log`, empty logs), and skim `docs/research/*.md` for long quotations. | 30 min |
| Decide whether to publish the NOTICE patent-risk paragraph as written. | 10 min |

## Fine as is

- Apache-2.0 LICENSE, `.gitignore`, `.gitattributes`.
- No secrets, no key files, no removed files in history; `.git` is small with no binaries.
- CI workflow: SHA-pinned actions, read-only token, no secret use, no risky triggers.
- Placeholder paths in tests and specs. The AWS example key.
- Process documentation and agent reports. They are harmless once the one path is fixed.
- The `Co-Authored-By` trailers.
