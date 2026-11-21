# M0 Task 26: plugin launcher and the `runtime/` lock

Status: done, not committed (as instructed).

## Files

- `plugin/bin/retrellys` (POSIX shell, mode 0755), `plugin/bin/_data_home.py` (stdlib only)
- `plugin/runtime/pyproject.toml`, `plugin/runtime/uv.lock`
- `tests/plugin/__init__.py`, `tests/plugin/test_launcher.py`, `tests/plugin/fake_uv.py`
- `plugin/runtime/wheels/` is created locally and git-ignored (not part of the change).

## Lock form: the plan's fallback was needed

- `uv lock --project plugin/runtime` accepts the path source `{ path = "../..", editable = false }`.
- Installing it does not work: `uv pip install --no-build --no-deps .` into a throwaway venv fails
  with "Building source distributions is disabled, but attempted to build `retrellysrag`"
  (uv allows only editable sources under `--no-build`). The venv was removed.
- So the runtime project uses the fallback: `[tool.uv] find-links = ["wheels"]`, with the wheel built by
  `uv build --wheel --out-dir plugin/runtime/wheels`. The lock records the package as
  `source = { registry = "wheels" }` with a path entry and no hash, so changing the source
  does not make the lock stale. Every third-party package has hashes and wheels.
- `uv sync` of the runtime project was not run. The root `uv.lock` is unchanged.
- Caveat for M1: with the wheel form, `uv lock --check` needs the wheel to exist, so a
  lock check on a clean checkout must build it first. M1 replaces it with the PyPI release (D-047).

## Requirement IDs covered by passing tests

PLG-032 (command line, version pin, extras, hashes, uv search, exit code, mode),
PLG-033 (environment directory order, empty counts as unset, exported variable, cache fallback),
STO-010, STO-011 (`_data_home.py` agrees with `resolve_process_settings(role="cli")` on 13 cases:
default, variable, empty variable, redirect, BOM, empty and missing key, variable over redirect,
XDG absolute, relative and empty, unparseable file with and without the variable), CFG-113 (unknown
data home: one stderr line, exit 1, nothing built), audit T4 (minimal PATH, standard locations,
no uv: one line, exit 1, nothing on stdout).

## Commands and results

- `uv run pytest -q tests/plugin`: 31 passed, 1 deselected (exit 0)
- `uv run ruff check tests/plugin plugin`: all checks passed (exit 0)
- `uv run ruff format --check tests/plugin plugin`: 4 files already formatted (exit 0)
- `uv run pytest -q` (whole suite): collection error in `tests/storage/test_maintenance.py`
  (`cannot import name 'limits'`), another implementer's in-progress Task 20 file. Not mine.

## Not run

- `test_launcher_end_to_end__PLG_032__PLG_033` (`slow`, `network`) is written and deselected by the
  default markers. It builds the wheel, then needs Task 24's CLI entry and a real environment.
- Windows (Git Bash) is untested here. Handled in the code: `uv.exe`, `cygpath -m` for the plugin
  path, UTF-8 bytes from `_data_home.py`, shebang-free fake uv wrapper. The executable-bit test skips
  on Windows (no mode bit).

## Notes

- The no-uv test runs a copy of the launcher with its one `system_dirs=` line emptied, because
  `/opt/homebrew/bin` or `/usr/local/bin` may hold a real uv on a developer machine. The test asserts
  that line exists, so renaming it fails the test.
- Hook handling (PLG-147) and the environment record (PLG-037) are M1 and not done.
