# M0 review R2: tool layer, approval, CLI and configuration

Adversarial review of M0 Tasks 5, 8 to 10 and 21 to 25. Scope: `src/retrellysrag/engine/`,
`mcp/`, `cli/`, `config/`, `model/errors.py`, `model/notices.py`, the `codes.py` modules, and
their tests. Safety and privacy come first.

Method: read the decision log (D-038, D-054, D-055, D-057, D-061, D-062, D-070, D-072,
D-102), the cited requirements of specs 10, 11, 12 and 15, and master sections 11 to 13. Each
finding below was checked with a probe test in `tests/_review_r2/`, run alone with
`uv run pytest -q tests/_review_r2 -s`. The probes were deleted afterwards.

Count: 0 blocker, 3 major, 5 minor (one of the minor findings is unverified).

---

## R2-F1: The approval screen goes to standard output, so `--json` at a terminal writes more than one object

- **Severity:** major
- **Status:** confirmed
- **Requirement:** PLG-310 ("`--json` writes exactly one JSON object to standard output ...
  Nothing else is written to standard output in that mode; diagnostics go to standard error").
  Also PLG-313 and SEC-194: the person who answers the prompt must see the screen.
- **Where:** `src/retrellysrag/cli/terminal.py:63` (`self._stdout.write(screen + "\n")`) and
  `src/retrellysrag/cli/main.py:110`, which builds `TerminalConfirmer(inp, out)` with `out` as
  the command's standard output.
- **Scenario:** A person runs `retrellys --json <gated command>` at a terminal and answers `y`.
  Standard output then holds the two screen lines followed by the JSON result. A script that
  pipes stdout through `jq` fails here, but this exact case cannot occur in practice:
  `available()` needs stdout to be a terminal. The same split matters in a second way. The
  screen goes to stdout, while the prompt is written to, and the answer read from, the
  controlling terminal (`/dev/tty`, `CONIN$`). When those are different devices, the person
  sees `Approve? [y/N]` without the screen.
- **Evidence:** The probe ran `main(["--json", "test", "gate", "t1"])` with stdin and stdout
  faked as terminals and the device faked to answer `y`. Exit 0, and stdout was
  `'RetrellysRAG asks for approval: t_gate\nWrite the marker for t1\n{"target":"t1","done":true,"notices":[]}\n'`.
  `json.loads(stdout)` raises. No existing test covers this: `test_output_modes__PLG_310` uses
  pipes, and `test_only_y_or_yes_approves__PLG_313` checks that the screen does reach stdout.
- **Suggested fix:** Write the screen and the prompt to the same terminal device: the writer
  from `_open_device()`, falling back to standard error and never to standard output. Add a test
  that runs `--json` with a fake terminal and checks that stdout parses as one object.

## R2-F2: After `config.toml` breaks, a restrictive key the person never set flips to its held value instead of the last valid value

- **Severity:** major. CFG-116 to CFG-119 are M1 requirements, but the M0 code already does
  this and contradicts D-070 (1). It must be fixed before the M1 restrictive keys land.
- **Status:** confirmed
- **Requirement:** D-070 (1): "A running process keeps the last valid values of the
  restrictive keys when `config.toml` later becomes unreadable." CFG-118: "the held value of
  CFG-116 applies only where the process has no valid value, which is a process that starts with
  a broken file."
- **Where:** `src/retrellysrag/config/resolver.py:69-71`. While a key is held, the resolver
  returns `self._kept[canonical]` when the kept layer holds the key, and otherwise
  `spec.held_value`. `src/retrellysrag/config/service.py:146` keeps only the keys the file
  stated, not the effective values.
- **Scenario:** In M1, a session runs with a valid `config.toml` that does not set
  `privacy.network.offline`, so the effective value is the default `false`. An editor saves the
  file half-written. The next snapshot returns `offline = true`, the held value, so cloud calls
  stop in the middle of the session. The same happens with `access.corpora.<id>.visible_to`, and
  `search` starts to refuse (CFG-119). This is the disruption D-070 chose to avoid. A key the
  person did set explicitly keeps its last value correctly.
- **Evidence:** The probe used the test key `test.restrictive` (default `false`, held value
  `true`). With a valid file that does not set the key, `get` returned `False`. After the file
  was replaced with `this is [ not toml`, `get` returned `True` with source `default`. With
  `restrictive = false` written in the file and then the file broken, `get` stayed `False`.
- **Suggested fix:** On each successful load, keep the effective value of every restrictive key,
  explicit or default, and apply it while the key is held. Use `held_value` only when no load
  has ever succeeded. Add a test for the case of a key absent from the last valid file.

## R2-F3: A huge integer for a `number` parameter gives `API_INTERNAL_ERROR` instead of `API_INVALID_PARAMETER`

- **Severity:** major. API-013 is not met for one input class, and API-013 is not really tested
  for `number`.
- **Status:** confirmed
- **Requirement:** API-013: "a wrong JSON type, a value outside a stated range ... returns
  `API_INVALID_PARAMETER` with `detail.parameter` and `detail.expected`."
- **Where:** `src/retrellysrag/mcp/validate.py:113`. `math.isfinite(value)` raises
  `OverflowError` for an `int` above about 1e308. The exception leaves `validate_schema`, and
  `Engine.call` turns it into `API_INTERNAL_ERROR` with the hint "Run `retrellys doctor`".
- **Scenario:** An agent sends `{"x": 1e400}` written as an integer literal. Python's JSON
  parser reads arbitrarily large integers. The caller gets a non-retryable internal error with
  a misleading hint instead of the expected range, and the server logs a false internal fault.
  Every M1 `number` parameter, `Usd` for example, is exposed. No fixture tool has a `number`
  parameter, so no test reaches this line.
- **Evidence:** The probe built a tool with `ParamSpec("x", "number", "no", minimum=0,
  maximum=10)`. `engine.call("t_num", {"x": 10**400}, ...)` gave `API_INTERNAL_ERROR`, while
  `{"x": 11}` gave `API_INVALID_PARAMETER`.
- **Suggested fix:** Guard the `number` branch: convert with `float(value)` inside a
  `try`/`except OverflowError` and raise `_Invalid` on failure. Add a `number` parameter to a
  fixture tool and a test with `10**400`.

## R2-F4: The MCP server's usage error echoes the raw command line, paths included, to standard error

- **Severity:** minor
- **Status:** confirmed
- **Requirement:** API-034 and PLG-311 ("A message holds no document text, path or secret").
  The CLI parser in the same milestone avoids this on purpose (`cli/parser.py`, `CliParser.error`:
  "The argparse message can hold what the person typed (a query, a path), so it is not
  carried").
- **Where:** `src/retrellysrag/mcp/server.py:107-108` (`UsageError(detail={"argument":
  message[:200]})`) and `_report_usage` (`server.py:121-125`), which prints `err.detail` on the
  same line as the message.
- **Scenario:** A host configuration holds a mistyped flag before a path, for example
  `--data-hom /Users/<name>/Private/notes`. The server prints
  `error PLG_USAGE: The command line is not valid. ({'argument': 'unrecognized arguments:
  --data-hom /Users/<name>/Private/notes'})` to standard error, and hosts keep that in their MCP
  logs.
- **Evidence:** The probe ran `mcp_server.main(["--bogus", "/Users/someone/Private
  Notes/query about salaries"], env={})`. It returned 2, and standard error contained the whole
  path.
- **Suggested fix:** Do what `CliParser.error` does: carry only the parser's usage line, or the
  flag name for an unrecognised argument, never the values.

## R2-F5: `API_TOOL_NOT_ENABLED` for a `work` tool tells the user to enable `admin`, which does not enable it

- **Severity:** minor
- **Status:** confirmed
- **Requirement:** D-072 (tools in the `work` toolset are enabled through `work`, not `admin`)
  and API-034 ("`hint` names the next call or command"). API-112 still names only `admin`, so
  the spec lags D-072 here as well.
- **Where:** `src/retrellysrag/mcp/codes.py:28`, a fixed hint, and `server.py`, where
  `call_tool` builds the error with `tool=name` only.
- **Scenario:** In M4, a default session calls `work_next`. The hint says "Enable the `admin`
  toolset". The user adds `admin`, restarts, and `work_next` is still not enabled. They have
  also exposed about 30 admin tools, destructive ones included, which is the outcome D-072 was
  meant to prevent.
- **Evidence:** The probe called `make_error("API_TOOL_NOT_ENABLED", tool="t_work").hint`,
  which returns "Enable the `admin` toolset in the agent's server configuration, or use the CLI".
- **Suggested fix:** Put the needed toolset in the message or hint
  (`make_error(..., toolset=tool.toolset)`), and update API-112's hint text through the
  `change-decision` route if the spec wording must change.

## R2-F6: `write_user` writes `data.home` into a redirected data home's `config.toml`, where it can never apply

- **Severity:** minor. M0 has no production caller of `write_user`. In M1, `retrellys config set
  data.home` would hit this.
- **Status:** confirmed
- **Requirement:** CFG-053 (`data.home` is read only from the file at the default location)
  and CFG-251 step 3 (a key not writable in this scope gives `CFG_KEY_NOT_WRITABLE`).
- **Where:** `src/retrellysrag/config/service.py:210`. `_check_writable` ignores
  `self._wrong_layer`. `service.py:318`: `_check_result` re-parses without `wrong_layer_keys`,
  so the result check passes.
- **Scenario:** With `RETRELLYSRAG_HOME` set, the CLI writes `data.home`. The write reports
  success (`old=None`, `new=<path>`), but every later load ignores the key with
  `CFG_KEY_IGNORED wrong_layer`. The person believes they moved the data home, and they did not.
- **Evidence:** The probe used `ConfigService(path, default_registry(), NoticeLog(),
  wrong_layer_keys={"data.home"})`. `write_user("data.home", ..., actor="cli")` returned a
  `WriteResult` and wrote `[data]\nhome = "..."`. The next snapshot listed `("data.home",
  "wrong_layer")` as ignored.
- **Suggested fix:** In `_check_writable`, refuse a key in `self._wrong_layer` with
  `CFG_KEY_NOT_WRITABLE`, `detail.reason = "scope"`.

## R2-F7: The engine passes reserved result fields set by a handler, `approval` included, straight to the caller

- **Severity:** minor. No M0 production handler exists, but the guard was clearly intended:
  `RESERVED_FIELDS` is defined and never used.
- **Status:** confirmed
- **Requirement:** API-031: the reserved fields `next_cursor` (paged tools only), `job_id`,
  `job`, `approval` and `content_notice` have engine-defined meaning, and "every other field is
  listed in the tool's block". MST-133 and API-098: approval comes only from the engine's gate.
- **Where:** `src/retrellysrag/engine/facade.py:208`. `_checked` refuses only `notices`.
  `RESERVED_FIELDS` (`facade.py:50`) is exported and referenced nowhere.
- **Scenario:** An M1 handler that copies a stored object, or an owner's dry-run preview, into
  its result with a key `approval` sends `{"approval": {"status": "approved", ...}}` to the
  agent on a call the gate never approved. Likewise a non-paged tool can emit `next_cursor`.
- **Evidence:** The probe used a handler returning `{"approval": {"status": "approved", "via":
  "preconfigured"}, "job_id": "x", "content_notice": "y", "next_cursor": "z"}`. The wire text
  carried all four fields unchanged, with `ok` true.
- **Suggested fix:** In `_checked`, reject any `RESERVED_FIELDS` key the engine did not set,
  allowing `next_cursor` only when `tool.paged`. Let only the engine, or a sanctioned
  handler-context API, set `approval`, `job` and `job_id`.

## R2-F8: Ctrl-C at the approval prompt ends the CLI with a traceback and exit 130, not exit 3

- **Severity:** minor
- **Status:** confirmed
- **Requirement:** PLG-300: exit 3 when "an approval or consent was needed and not given:
  pending, declined ...". PLG-311: errors print as `error <CODE>: ...` lines, and messages hold
  no path.
- **Where:** `src/retrellysrag/cli/terminal.py:75`, which catches only `OSError`,
  `UnicodeDecodeError` and `ValueError`. `Engine.call` catches `Exception` only, and
  `cli/main.py` has no `KeyboardInterrupt` handler.
- **Scenario:** A person presses Ctrl-C at `Approve? [y/N]`. The action does not run, which is
  correct. But the process dies with a Python traceback that holds the install paths, including
  the user's home directory, and the shell sees 130. A wrapper script that treats 3 as "not
  approved" sees an unexpected code.
- **Evidence:** The probe faked a device whose `readline` raises `KeyboardInterrupt`.
  `cli_main.main([... "test", "gate", "t9"])` raised `KeyboardInterrupt` out of `main`, and no
  `.done` file was written.
- **Suggested fix:** Treat `KeyboardInterrupt` and `EOFError` during `confirm` as a decline
  (`OPS_CONSENT_DECLINED`, exit 3), and give `entry()` a top-level `KeyboardInterrupt` handler
  that prints no traceback.

## R2-F9: On Windows, `available()` may count `NUL` as a terminal

- **Severity:** minor
- **Status:** unverified
- **Requirement:** PLG-313 and SEC-197: without an interactive terminal, record a pending
  approval and exit 3 with `OPS_APPROVAL_NEEDS_TERMINAL`.
- **Where:** `src/retrellysrag/cli/terminal.py` (`_is_tty`, `available()`), which relies on
  `stream.isatty()`.
- **Scenario:** On Windows, the C runtime `_isatty` reports any character device as a
  terminal, and redirection to `NUL` has long been reported to make `isatty()` true. An agent
  that runs `retrellys <gated> <NUL >NUL` gets `available() == True`. The screen then goes to
  `NUL`, unseen, and the prompt goes to `CONOUT$`. If the agent's process shares the user's
  console, the user sees a bare `Approve? [y/N]` with no screen. Otherwise `CONIN$` fails, the
  read falls back to `NUL`, and the result is `OPS_CONSENT_DECLINED` with no pending approval
  recorded. Neither case runs the action without a person, but both break PLG-313's pending
  path, and the first shows a prompt with no screen.
- **What would settle it:** On Windows with Python 3.12 and 3.13, run
  `python -c "import sys; print(sys.stdin.isatty(), sys.stdout.isatty())" <NUL >NUL`. If it
  prints `True True`, also check `GetConsoleMode` on the handle (as `msvcrt.get_osfhandle` plus
  `ctypes` does) in `_is_tty`.

---

## Checked and sound

- **No approval bypass found.**
  - `Engine._gate` runs after validation, access and owner checks, and before the handler.
  - Any exception in `summary`, `available()`, `confirm()` or the approval store becomes
    `API_INTERNAL_ERROR` without the handler running.
  - The MCP context passes no confirmer, so an MCP call always takes the pending path.
  - The CLI has no `--yes`, `-y`, `--force-approve`, `--assume-yes` or `--non-interactive`,
    and `allow_abbrev=False` on every subparser.
  - No variable or file answers yes (`main()` reads none). The `confirmer` and `approvals`
    arguments of `main` are test hooks that `entry()` never passes.
  - Only `y` or `yes` approves.
  - `is_gated_call` reads dry-run flags from validated parameters, so `"true"` as a string
    cannot skip the gate.
- **Validation order (API-017).** Schema, then corpus resolution, then owner checks. A schema
  error message names no corpus, and the test would fail if the order changed. Unknown tools:
  `-32602` at the MCP layer. A disabled catalog tool gives `API_TOOL_NOT_ENABLED` and never
  reaches the engine.
- **Toolsets (API-111, API-112, CFG-055, CFG-057).** Only `query`, `admin` and `work` are
  accepted. An empty value counts as unset. The CLI never reads `RETRELLYSRAG_TOOLSETS` or
  `CLAUDE_PLUGIN_OPTION_*`, and the server never reads `RETRELLYSRAG_FORMAT`. A usage error
  writes nothing to stdout.
- **Environment (CFG-050 to CFG-052).** Only the allowed `RETRELLYSRAG_*` names are read, plus
  `LOCALAPPDATA` and `XDG_DATA_HOME` for STO-010. Offline fails closed on an invalid value, and
  notices name the variable, not the value. The AST scan also catches unlisted
  `RETRELLYSRAG_*` string literals.
- **Cursor (API-070).** A cursor bound to another tool or other parameters, a wrong version
  byte, damaged base64 or a length over 512 gives `API_CURSOR_INVALID`. The position is not
  signed, which the module states. API-070 asks for no integrity, so forging a position is not a
  finding.
- **Configuration writes (CFG-045 to CFG-047, CFG-111).**
  - Lock, then re-read, then a temporary file in the same directory, then fsync and an atomic
    rename. The temporary file is removed on any failure.
  - A result that does not parse or round-trip is refused.
  - Comments, key order and unknown keys survived these shapes: dotted root keys, inline
    tables, out-of-order tables, arrays of tables and BOM with CRLF.
  - Writes are refused while the file does not parse.
  - One cosmetic gap: a file with mixed line endings is normalised to its majority ending.
- **Fail-closed at start (CFG-112, CFG-113, CFG-351, D-062).**
  - An unparseable or unreadable file at start gives held values.
  - An unparseable file at the default location with no override gives `data_home=None`:
    every tool returns `CFG_FILE_INVALID` and nothing is created.
  - A missing file is an empty layer.
- **Logging and messages (CFG-354, STO-289, API-034, MST-100).**
  - Config logs carry key, layer, reason, actor and outcome; no values or paths.
  - The engine logs only the tool name and the exception type.
  - Messages are cut to 300 characters on the wire.
  - Every catalog error has the four fields and a known prefix.
  - CLI usage errors carry no typed text.
  - Exit codes: retryable 4, approval codes 3, `PLG_USAGE` 2, else 1. `--json` failures and
    usage errors print one object.
- **Notices (MST-083, API-036, CFG-355).** Once per session per key, `key_extra` is never on
  the wire, and the settings and config notices ride on both successes and failures.
- **Out of M0 scope.** The approval screen is not yet sanitised for control characters: the
  probe showed `\x1b[2J` passing through `t_gate`'s summary. SEC-194 is M1 (spec 15 section 22)
  and belongs on the M1 checklist. A repeated pending call records a new row each time, where
  API-184 wants the same id; that is STO-032 and M1, per D-102 (a).
