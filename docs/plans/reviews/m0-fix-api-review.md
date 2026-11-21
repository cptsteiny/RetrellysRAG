# M0 review of the fix unit "API, CLI and configuration"

Re-review of commit 9f46be3 ("M0 review fix unit: API, CLI and configuration"). It set out
to fix R2-F1 to R2-F9 (`m0-r2-api-approval-config.md`) and R3-F10, R3-F14, R3-F16 and R3-F17
(`m0-r3-test-quality.md`), as the audit (`m0-audit.md`) assigned. The implementer's report is
`docs/plans/reports/m0-review-fix-api.md`.

Method:

- Read every changed file in full, the cited requirements (API-012, API-013, API-031, API-034,
  API-062, API-111, API-112, PLG-300, PLG-310, PLG-311, PLG-313, SEC-194, SEC-197, CFG-032,
  CFG-053, CFG-110, CFG-112, CFG-116 to CFG-119, CFG-123, CFG-251, CFG-351) and D-054, D-062,
  D-070 and D-072.
- Ran the commit's tests against the source of the previous commit (old `src/` with the new
  `tests/`, in a scratch copy) to check that each new test fails on the old code.
- Ran two mutants of the new code in a scratch copy.
- Probes in `tests/_review_fix_api/`, run alone and deleted afterwards. Scratch copies deleted.

Count: 0 blocker, 1 major, 4 minor. Two of the minor findings are spec gaps for the owner.

---

## FIXAPI-F1: A held restrictive key takes the user's stated value or a recomputed default, not its last effective value

| Field | Content |
|---|---|
| ID | FIXAPI-F1 |
| Severity | major. Latent: M0 has no production restrictive key, but this fix is what M1's restrictive keys (spec 12 table above CFG-116) will rely on, and R2-F2 was rated major for the same reason. |
| Status | confirmed (probe) |
| Requirement | D-070 (1): "A running process keeps the last valid values of the restrictive keys". CFG-118. The module's own contract (`resolver.py:7-9`): "it takes the effective value it had at the last valid user layer". |
| Where | `src/retrellysrag/config/resolver.py:46` (`values = dict(layer.values)`: the stated user values are kept, not effective values); `resolver.py:99-100` (a kept value is returned without the table merge of lines 108-109); `resolver.py:103-105` (a kept default is recomputed with `default_for(canonical, self)` against the current, broken snapshot). |
| Scenario | (a) A restrictive `table` key, default `{a: 0, b: 0}`. The valid file sets only `a = 5`, so the effective value is `{a: 5, b: 0}`. The file breaks mid-session and the key now reads `{a: 5}`: leaf `b` is gone. A consumer that reads a missing leaf as "no rule" gets a looser value. (b) A restrictive key whose default is derived from a non-restrictive key (CFG-014). The valid file sets the non-restrictive key, so the derived default is strict (`True`). The file breaks: the non-restrictive key is now absent (CFG-112), the default is recomputed, and the restrictive key turns `False` (looser) mid-session. That is the outcome D-070 and CFG-112 exist to prevent. Spec 12's restrictive groups include tables and patterns (`privacy.network.hosts.*`, `budgets.*`, `privacy.network.provider_locality.<name>`), so both shapes are plausible in M1. |
| Evidence | Probe with a registry holding `probe.caps` (restrictive table, default and held value `{a: 0, b: 0}`) and `probe.strict` (restrictive bool, `Derived` from non-restrictive `probe.base`, held value true). (a) printed `before {'a': 5, 'b': 0} after {'a': 5}`. (b) printed `before True after False`. The commit's tests use only `test.restrictive`, a plain bool with a constant default, so neither shape is exercised. |
| Suggested fix | Keep the last valid `ConfigSnapshot` itself (it already knows tables, derived defaults and patterns). While a key is held, resolve it through that snapshot, which chains to its own kept snapshot when the key was held there too. Use `held_value` only when no load has succeeded or the key was never valid. Add tests for a restrictive table key and a restrictive derived key in `tests/support/test_keys.py`. |

## FIXAPI-F2: No test pins that a value removed from a valid file stops being kept

| Field | Content |
|---|---|
| ID | FIXAPI-F2 |
| Severity | minor (test quality) |
| Status | confirmed (mutant) |
| Requirement | CFG-118, D-070 (1): the last *valid* value. Once a valid file drops a key, the key's last valid value is its default. |
| Where | `tests/config/test_resolver.py` (the three R2-F2 tests added at the end of the file); the behaviour lives in `src/retrellysrag/config/resolver.py:46`. |
| Scenario | The mutant `values = {**self.values, **layer.values}` in `KeptValues.after_load` keeps every key that any earlier valid file stated. Suppose a person sets a restrictive cap loose, later removes it in a valid file (back to a strict default), and then the file breaks. Under the mutant the old loose value comes back. The current code is correct: a probe printed the default after "set, remove, break". But no test would catch the regression. |
| Evidence | With the mutant applied in a scratch copy, `tests/config` gave 159 passed and 0 failed. |
| Suggested fix | Add a test: valid file with `restrictive = true`, then a valid file without it, then a broken file; assert `get` is the default (`False`). Ideally use a key whose default is the stricter value, so the test shows the safety direction. |

## FIXAPI-F3: With no terminal device, the screen goes to standard error even when it is not a terminal, while the answer is read from the terminal

| Field | Content |
|---|---|
| ID | FIXAPI-F3 |
| Severity | minor (narrow; it regresses the old behaviour in one case) |
| Status | confirmed (probe) |
| Requirement | SEC-194 ("What a person sees"): the person who approves must see the screen. PLG-313. |
| Where | `src/retrellysrag/cli/terminal.py:98-100` (fallback writer `self._stderr`); `terminal.py:89-91` (`available()` checks only stdin and stdout). |
| Scenario | Standard input and output are a terminal, standard error is redirected (`2>log`), and `/dev/tty` (or `CONIN$`/`CONOUT$`) cannot be opened. For example, a pty handed to a child without making it the controlling terminal, as some harnesses do. The screen and the prompt go to the log file, and the answer is read from the terminal. Anyone at the terminal sees nothing, and a `y` typed there approves an action whose screen they never saw. Before the fix, the screen went to stdout, which was a terminal. |
| Evidence | Probe: `_open_device` patched to `None`, stdin a tty answering `y`, stdout a tty, stderr not a tty. `available()` was true and `confirm` returned `True`. stdout was `''` and the non-terminal stderr held `'THE SCREEN\nApprove? [y/N] '`. |
| Suggested fix | In the fallback, ask only when standard error is also a terminal. Otherwise return "not available", so the engine records a pending approval and exits 3 with `OPS_APPROVAL_NEEDS_TERMINAL`. The simplest form: `available()` requires a terminal device that opens, or stdin, stdout and stderr all terminals. |

## FIXAPI-F4: Spec gap. An interrupt outside the prompt exits 130, which PLG-300 does not list, with no error line and no JSON object

| Field | Content |
|---|---|
| ID | FIXAPI-F4 |
| Severity | minor (spec gap for the owner; the code's choice is reasonable) |
| Status | confirmed (reading) |
| Requirement | PLG-300 lists the exit codes 0 to 5 and nothing else. PLG-310: `--json` "writes exactly one JSON object to standard output". PLG-311: a failure prints `error <CODE>: ...`. |
| Where | `src/retrellysrag/cli/main.py:128-132`. |
| Scenario | `retrellys --json <long command> \| jq` and the person presses Ctrl-C outside an approval prompt. The process exits 130 with an empty stdout and no `error` line. A wrapper written against PLG-300 sees a code the spec does not define, and PLG-310's "exactly one object" is not met. At the prompt the behaviour is right: exit 3 with `OPS_CONSENT_DECLINED`, as R2-F8 asked. A probe under a real pseudo-terminal on macOS sent `\x03` at `Approve? [y/N]` and got exit 3, `error OPS_CONSENT_DECLINED`, no traceback and no marker file. |
| Evidence | The PLG-300, PLG-310 and PLG-311 texts against `main.py:131`. |
| Suggested fix | The owner adds to PLG-300: "130: interrupted by the user (Ctrl-C) outside an approval prompt; nothing further is written, `--json` included". This follows the shell convention and keeps it out of 1, which means "the operation failed". Alternatively, map an interrupt to 1 with an `error` line. Either way, PLG-310 should name the exception. |

## FIXAPI-F5: Spec gap. API-112 still names only `admin`; the error catalog's default hint does too

| Field | Content |
|---|---|
| ID | FIXAPI-F5 |
| Severity | minor |
| Status | confirmed (reading) |
| Requirement | D-072 (binding; it supersedes D-038's two toolsets) against API-112 ("with the hint to enable `admin`"). API-111 and API-185 already name `work`. |
| Where | `docs/specs/10-mcp-api.md:226` (API-112); `src/retrellysrag/mcp/codes.py:28` (the fixed hint "Enable the `admin` toolset ..."), overridden only at `src/retrellysrag/mcp/server.py:86-91`. |
| Scenario | The code at the one current call site follows D-072, and the test covers both `work` and `admin`. A second call site of `make_error("API_TOOL_NOT_ENABLED")`, a conformance check written from API-112's text, or a `retrellys doctor` explanation would still say `admin` for `work_next`. That is the outcome R2-F5 described: about 30 admin tools enabled, and `work_next` still off. |
| Evidence | The texts above. This is a real spec gap but needs no new decision: D-072 already governs, and only the spec text is behind. |
| Suggested fix | Revise API-112 to "with the hint to enable the toolset that holds the tool (`admin` or `work`, D-072) ...". In code, put a `{toolset}` placeholder in the catalog's hint, so no call site can give the wrong one. |

---

## Each fixed finding, and whether its test fails on the old code

The old `src/` was run with the new `tests/`. The interrupt tests were run separately, because a `KeyboardInterrupt` escaping old `main()` aborts the pytest session. That abort is itself the failure.

| Finding | Fixed | New test fails on old code | Notes |
|---|---|---|---|
| R2-F1 | yes | yes (`test_json_at_terminal_writes_one_object`, `test_screen_never_goes_to_standard_output`, changed `test_only_y_or_yes_approves`) | With `--json`, nothing but the result reaches stdout, on the device path and the fallback path alike. Screen and prompt share one writer. See F3 for the fallback. |
| R2-F2 | partly | yes (all three resolver tests, and the running-process unreadable test) | Bool keys with constant defaults are right. A broken file at start always gives the held value (`KeptValues()` has `loaded=False`, and `after_load` returns `self` for an unparsed layer), and a value removed from a valid file stops being kept. Tables and derived defaults are not right (F1), and the removal is untested (F2). |
| R2-F3 | yes | yes | `float()` inside `try`/`except OverflowError`. Both bounded and unbounded `number` are covered. |
| R2-F4 | yes | yes | Only the usage line is carried. The toolset errors in `config/process.py` carry the flag or variable name, never the value. `allow_abbrev=False` is tested, and no launcher passes an abbreviated flag. |
| R2-F5 | yes (code) | yes | Spec text gap: F5. |
| R2-F6 | yes | yes | `detail.reason = layer` is defensible under CFG-251. An unset is refused too, so a stray `data.home` in a redirected home must be removed by hand. The hint says so ("edit the configuration file by hand"). |
| R2-F7 | yes | yes (all 7 cases) | `notices` is always set by `outcome_to_wire`, and `next_cursor` is defaulted only for paged tools. The check runs after the handler, so a faulty gated handler has already acted when `API_INTERNAL_ERROR` is returned. That is a programming-error guard, not an approval bypass. |
| R2-F8 | yes | yes (session abort on old code) | Real-pty Ctrl-C probe on macOS: exit 3 with `OPS_CONSENT_DECLINED`. `KeyboardInterrupt` during the trailing newline write escapes `confirm`: no action, exit 130. |
| R2-F9 | yes (reasoning) | the patched test fails on old code; `test_null_device_is_not_a_terminal` discriminates only on Windows | Not run on Windows (see below). |
| R3-F10 | yes | n/a (test only) | Mutant that drops `estimate_only` from `_DRY_FLAGS`: `test_dry_flags_ask_nothing_at_a_terminal[--estimate-only]` fails. |
| R3-F14 | yes | yes (4 names) | Matches amended API-012. A name longer than 100 characters is cut before the separator check, so any separator past the cut is never shown. |
| R3-F16 | yes | yes (running-process case) | Each test proves its patch took effect (`scalar == 5`), so neither can pass vacuously. |
| R3-F17 | partly, as the spec allows | n/a | See open points. |

## Open points for the owner

| Point | Real spec gap? |
|---|---|
| API-112 names only `admin` | Yes, a text lag behind binding D-072. Revise spec 10 (F5); no new decision needed. |
| PLG-300 has no exit 130 | Yes. PLG-300, PLG-310 and PLG-311 say nothing about an interrupt outside the prompt (F4). |
| R3-F17's secret-write half deferred to CFG-123 | No. CFG-032's own text gives the scan of every other value to CFG-123 "from M1". Spec 16 places CFG-123 to CFG-349 in M1, and M0 has no `credential_ref` key. The deferral already has a requirement and a milestone. |

## Checked and found sound

- **No approval bypass.** A `confirm` that raises an `Exception` becomes `API_INTERNAL_ERROR` before the handler runs. A `KeyboardInterrupt` or `EOFError` inside the read is a decline. A `KeyboardInterrupt` elsewhere in `confirm` escapes the engine with no action, and `entry()` exits 130. Only `y` and `yes` approve. No flag, variable or file answers.
- **`--json` stdout.** Neither path writes the screen, the prompt or the trailing newline to stdout. `render_outcome` writes one object through `outcome_to_wire`.
- **Same device.** With a terminal device, the screen, the prompt and the answer share `/dev/tty` (or `CONIN$`/`CONOUT$`), even when stdin and stdout belong to another terminal. The split case is the fallback only (F3).
- **Windows `GetConsoleMode`.** It succeeds on console input and output handles, which are what a classic console, Windows Terminal and VS Code (all ConPTY) give the process. A pipe (mintty without winpty) already fails `isatty()`. `msvcrt` and `ctypes` are imported only on Windows, and any error counts as "not a console". Not run on Windows here. The Windows CI run of PLG-905 (pywinpty, a real ConPTY answering `y`) will show whether a real console still approves. That run is owed before M0 closes.
- **`KeptValues` at start (D-062).** A broken or unreadable file at start gives the held value, and so does a key invalid at every successful load. A missing file at start is a valid empty layer (CFG-351), so its defaults are the last valid values. This is spec behaviour, not a defect.
- **Lint and tests.** `uv run ruff check` passes. `tests/api tests/cli tests/config tests/model` gave 374 passed and 1 failed. The failure, `test_storage_codes_match_spec_table__STO_287`, comes from the uncommitted spec 02 edit in the working tree, outside this unit.
