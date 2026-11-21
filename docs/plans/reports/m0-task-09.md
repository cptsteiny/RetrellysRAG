# M0 Task 9: User layer, resolver and writes

## Files

Created (source): `src/retrellysrag/config/userfile.py`, `config/resolver.py`, `config/service.py`.
Created (tests): `tests/config/test_userfile.py`, `tests/config/test_resolver.py`,
`tests/config/test_takes_effect.py`, `tests/support/config_fixtures.py` (extra test-only keys
`test.merge`, `test.deflist`, `test.corpus_only`; helpers), `tests/support/config_proc.py`
(child process for CFG-911). No existing file changed.

## Design

- `userfile.py`: `IgnoredKey`, `LoadedLayer`, `parse_user_bytes`, `load_user_file`. `tomllib`
  read, BOM stripped, a missing file is an empty layer, any other read or parse failure is
  an unparseable layer (`parse_ok` false). Keys are found by walking the document against
  `registry.lookup`; every value goes through `registry.validate(..., "user")`, then keys with
  an owner validator are re-checked against the file's own valid values (CFG-103).
- `resolver.py`: `ConfigSnapshot` (`get`, `source`, `held`). Scalars and lists replace, tables
  merge per leaf, derived defaults via `default_for`. Values are deep-copied on read. A
  restrictive key that is held takes the last valid value the process read (CFG-118, D-070),
  else its held value.
- `service.py`: `ConfigService`. `snapshot()` makes one `os.stat` (size, mtime_ns, inode) and
  reads again only on change. `write_user` / `unset_user`: validate first (nothing created on
  failure), thread lock plus `config.toml.lock` (5 s), re-read, validate again, edit with
  `tomlkit`, check the result parses and holds the value (CFG-047), temp file `config.toml.<hex>.tmp`,
  flush, `fsync_file`, `replace_with_retry`, `fsync_dir`. BOM and CRLF are kept. Logging per CFG-354.

## Tests and IDs (all pass)

CFG-001, 007, 008, 010 to 013, 030, 031, 032, 045, 046 (two tests), 047, 110 (two tests), 111,
112, 113, 120, 121, 350, 351 (unreadable and missing), 353, 354, 355, 900, 901, 911, 912, 919
(job part). Child-process tests: CFG-911 (write by another process, kill before the rename,
two concurrent writers).

## xfail marks left (strict)

- `test_takes_effect_connection__CFG_919` (Task 12 removes the mark; body uses `storage.sqlite.connect`).
- `test_takes_effect_restart_worker__CFG_919` (Task 19; the body ends in an explicit failure and
  Task 19 must replace it with a real worker-loop check, then remove the mark).

## Deviations from the plan

- The plan names one `test_takes_effect_points__CFG_919` marked xfail for all three parts. I split
  it so each later task can remove its own mark: `test_takes_effect_points__CFG_919` is the job part
  and passes now; the connection and worker parts are the two xfail tests above.
- `ConfigService` and `load_user_file` take an extra keyword `wrong_layer_keys` (default empty). It
  is the seam for CFG-053: Task 10 passes `{"data.home"}` when the data home is a redirect. The
  wrong-layer test uses it for `data.home`, and `test.corpus_only` for a registry-level wrong layer.
- `write_user` refuses class L and T keys unless `actor == "cli"` (so `data.home` from any other
  actor is `CFG_KEY_NOT_WRITABLE`, detail reason `class`, owner `cli`), and class F, V and P (P:
  `unset_user` by `cli` allowed). Spec 12 section 8 gives these rules; the plan only fixes the
  `data.home` case.
- Notices: `pending_notices()` drains what was admitted since the last call.

## Open issues

- A write whose path crosses a scalar (for example `data = 5` in the file) is refused as
  `CFG_FILE_INVALID`; the code's text says "cannot be parsed", which is only roughly right.
- "Stricter of held value and another layer's valid value" (CFG-116) is not computed generically:
  with two layers (M0) a held key takes the kept user value or the held value. Revisit with
  corpus and project layers in M1.
- CFG-353's timing bound (5 ms) is asserted on the mean of 1,000 warm snapshots; it runs in well under 1 ms locally.

## Commands run

- `uv run pytest -q`: 349 passed, 1 deselected, 2 xfailed
- `uv run ruff check`: All checks passed!
- `uv run ruff format --check`: 88 files already formatted
