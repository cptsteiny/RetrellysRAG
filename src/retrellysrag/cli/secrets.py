"""`retrellys secrets test <file> [--rules <name>]...` (spec 11 PLG-269; spec 15 SEC-066).

The command scans one file with the corpus-independent rule set: the bundled rules and the
`ingest.secrets.*` values of the user layer (`config.toml` of the data home). It prints, for
each finding, the rule, the line and that line masked, then "secrets found: N" and the sentence
of SEC-066. It never prints a secret value, stores nothing and opens no corpus or database: it
reads the configuration file and the named file only. It never says "no secrets".

Choices within the spec, each stated where it acts:

- `--rules` names rules in force (bundled or extra, not disabled; `secret.entropy` included);
  only those run. A name that is no rule in force is a usage error. The flag is repeated or
  takes a comma-separated value, as list flags do (PLG-202).
- The file is read as text: UTF-8 (a byte-order mark dropped), or UTF-16 when it starts with
  a UTF-16 byte-order mark; bytes that do not decode become U+FFFD. Formats that need a parser
  (PDF, Office) are not parsed: the scan sees their bytes as text.
- An allow-list `path_glob` is matched against the path as typed, with `/` separators.
- A line is printed with every control, format and line-separator character but tab shown as
  `<U+XXXX>` (spec 15 SEC-194's rule for a document's text on a person's screen), so the file
  cannot redraw the terminal or hide part of a line. A line ends at `\\n`; a `\\r` before it
  is dropped.
- A file that is missing, a directory or unreadable is a usage error, as an unreadable JSON
  file is for a tool command (PLG-204); the path is not echoed.
- Error classes: an `OSError` reading the file is the usage error above (exit 2); the
  configuration service's `RagError` (a data home that cannot be determined, CFG-113) is
  printed as the error it is; any exception the scan raises is `ING_SCAN_FAILED` (exit 1)
  naming only the exception's type, never its message, which may hold document text; a
  `BaseException` that is not an `Exception` (Ctrl-C) propagates.
"""

from __future__ import annotations

import argparse
import dataclasses
import unicodedata
from pathlib import Path, PurePath
from typing import IO

from retrellysrag.cli.output import render_outcome
from retrellysrag.config.process import ProcessSettings, UsageError
from retrellysrag.config.registry import default_registry
from retrellysrag.config.service import ConfigService
from retrellysrag.engine.facade import Outcome
from retrellysrag.engine.session import Session
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.notices import Notice, NoticeLog
from retrellysrag.security.secrets import (
    SECRETS_FOUND_SENTENCE,
    RuleSet,
    ScanFinding,
    load_rules,
    mask,
    rules_in_force,
    scan,
)

__all__ = ["TITLE", "WORDS", "configure", "run"]

WORDS = ("secrets", "test")
TITLE = "Command `secrets test` (spec 11 PLG-269)"

# The `ingest.secrets.*` keys `load_rules` reads; `mode` is not one (the command always shows).
_KEYS = (
    "ingest.secrets.allowlist",
    "ingest.secrets.rules.disabled",
    "ingest.secrets.rules.extra",
    "ingest.secrets.entropy.min_length",
    "ingest.secrets.entropy.base64_min",
    "ingest.secrets.entropy.hex_min",
    "ingest.secrets.max_line_chars",
)
_SHOWN_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})
_UTF16_MARKS = (b"\xff\xfe", b"\xfe\xff")


def configure(parser: argparse.ArgumentParser) -> None:
    """Add the command's own arguments."""
    parser.add_argument("file", metavar="file", help="the file to scan")
    parser.add_argument(
        "--rules",
        action="append",
        metavar="NAME",
        default=None,
        help="run only this rule; repeat the flag or give a comma-separated value",
    )


def _rule_set(settings: ProcessSettings) -> tuple[RuleSet, list[Notice]]:
    """The rule set of the user layer and the configuration notices (CFG-355)."""
    service = ConfigService(
        settings.config_path,
        default_registry(),
        NoticeLog(),
        data_home_known=settings.data_home is not None,
        wrong_layer_keys=settings.wrong_layer_keys,
    )
    snapshot = service.snapshot()
    rules = load_rules({key: snapshot.get(key) for key in _KEYS})
    return rules, service.pending_notices()


def _select(rules: RuleSet, names: list[str] | None) -> RuleSet:
    """``rules`` running only the rules ``names`` gives; a name not in force is a usage error."""
    if not names:
        return rules
    wanted = {name for part in names for name in part.split(",") if name != ""}
    in_force = set(rules_in_force(rules))
    if not wanted or not wanted <= in_force:
        # The typed names are not carried: the usage error holds no typed text (PLG-204).
        raise UsageError(detail={"reason": "`--rules` names a rule that is not in force"})
    return dataclasses.replace(rules, disabled=rules.disabled | (in_force - wanted))


def _read(path: str) -> str:
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise UsageError(
            detail={"reason": "the file is missing, a directory or cannot be read"}
        ) from exc
    if raw.startswith(_UTF16_MARKS):
        return raw.decode("utf-16", errors="replace")
    return raw.decode("utf-8-sig", errors="replace")


def _printable(line: str) -> str:
    """``line`` with each control, format and line-separator character but tab shown as
    `<U+XXXX>` (SEC-194)."""
    return "".join(
        f"<U+{ord(ch):04X}>" if ch != "\t" and unicodedata.category(ch) in _SHOWN_CATEGORIES else ch
        for ch in line
    )


def _rows(text: str, findings: list[ScanFinding]) -> list[dict[str, object]]:
    """One row per finding: rule, line number (from 1) and the masked line."""
    masked = mask(text, findings).split("\n")
    rows: list[dict[str, object]] = []
    for finding in findings:
        index = text.count("\n", 0, finding.start)
        line = masked[index].removesuffix("\r")
        rows.append({"rule": finding.rule_id, "line": index + 1, "text": _printable(line)})
    return rows


def _fail(
    error: RagError,
    notices: list[Notice],
    *,
    as_json: bool,
    quiet: bool,
    out: IO[str],
    err: IO[str],
) -> int:
    outcome = Outcome(False, None, error, tuple(notices))
    return render_outcome(outcome, Session(), as_json=as_json, quiet=quiet, out=out, err=err)


def run(args: argparse.Namespace, settings: ProcessSettings, out: IO[str], err: IO[str]) -> int:
    """Run the command; return its exit status (PLG-300). Raises `UsageError` (exit 2)."""
    as_json = settings.output == "json"
    quiet = bool(args.quiet)
    notices: list[Notice] = list(settings.notices)
    try:
        rules, config_notices = _rule_set(settings)
    except RagError as error:
        return _fail(error, notices, as_json=as_json, quiet=quiet, out=out, err=err)
    notices.extend(config_notices)
    rules = _select(rules, args.rules)
    text = _read(args.file)
    try:
        findings = scan(text, rules, path=PurePath(args.file).as_posix())
    except Exception as exc:  # noqa: BLE001 - the scan's boundary (ING-094's class)
        error = make_error("ING_SCAN_FAILED", detail={"cause": type(exc).__name__})
        code = _fail(error, notices, as_json=as_json, quiet=quiet, out=out, err=err)
        if not as_json:
            err.write(f"cause: {type(exc).__name__}\n")
        return code

    rows = _rows(text, findings)
    summary = f"secrets found: {len(rows)}"
    if as_json:
        result = {
            "findings": rows,
            "secrets_found": len(rows),
            "summary": summary,
            "note": SECRETS_FOUND_SENTENCE,
        }
        outcome = Outcome(True, result, None, tuple(notices))
        return render_outcome(outcome, Session(), as_json=True, quiet=quiet, out=out, err=err)
    if not quiet:
        for notice in Session().notices.admit(notices):
            err.write(f"notice {notice.code}: {' '.join(notice.message.split())}\n")
    for row in rows:
        out.write(f"{row['rule']}  line {row['line']}  {row['text']}\n")
    out.write(f"{summary}\n{SECRETS_FOUND_SENTENCE}\n")
    return 0
