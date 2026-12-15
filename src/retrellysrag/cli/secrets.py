"""`retrellys secrets test <file> [--rules <name>]...` (spec 11 PLG-269; spec 15 SEC-066).

The command scans one file with the corpus-independent rule set: the bundled rules and the
`ingest.secrets.*` values of the user layer (`config.toml` of the data home). It prints, for
each line holding a finding, the rules found on it, the line number and the line masked, then
"secrets found: N" (the number of findings) and the sentence of SEC-066. It never prints a
secret value, stores nothing and opens no corpus or database: it reads the configuration file
and the named file only. It never says "no secrets".

Choices within the spec, each stated where it acts:

- `--rules` names rules in force (bundled or extra, not disabled; `secret.entropy` included).
  It filters the findings shown, never the rule set: the scan runs with every rule in force and
  every line shown is masked with all of its findings, so no other secret on a shown line
  prints. A name that is no rule in force is a usage error. The flag is repeated or takes a
  comma-separated value, as list flags do (PLG-202).
- The file is decoded as ingestion decodes it (`ingest.decode`, ING-104), and `\\r\\n` and
  `\\r` become `\\n` as in ingestion's extracted text (ING-111), so line numbers are the file's.
- A format that ingestion converts (DAT-124: all but plain text, Markdown, code, CSV and
  structured text), known by its extension (ING-117, any case, through `ingest.formats`), is
  not parsed: the scan sees its raw bytes, and the output says so (`scanned_as`). Content is not
  sniffed, so a converted file under a file-text extension, or under none, is not marked.
- An allow-list `path_glob` is matched against the path as typed, with `/` separators.
- Each line holding a shown finding is printed once, naming its rules with their counts, so the
  output grows with the file, not with findings times line length.
- A line is printed with every control, format and line-separator character but tab shown as
  `<U+XXXX>` (spec 15 SEC-194's rule for a document's text on a person's screen), so the file
  cannot redraw the terminal or hide part of a line.
- A file that is missing, a directory or unreadable is a usage error, as an unreadable JSON
  file is for a tool command (PLG-204); the path is not echoed.
- Error classes: an `OSError` reading the file is the usage error above (exit 2); the
  configuration service's `RagError` (a data home that cannot be determined, CFG-113) is
  printed as the error it is; any exception the scan raises is `ING_SCAN_FAILED` (exit 1)
  naming only the exception's type, never its message, which may hold document text, with a
  hint of its own (the catalogue's hint, written for ingestion, names this command); a
  `BaseException` that is not an `Exception` (Ctrl-C) propagates.
"""

from __future__ import annotations

import argparse
import unicodedata
from pathlib import Path, PurePath
from typing import IO, cast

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
# The formats whose extracted text is the decoded file text (ING-111, DAT-124); `code:*` too.
_FILE_TEXT_FORMATS = frozenset({"text", "markdown", "csv", "json", "yaml", "xml"})
_RAW_BYTES_NOTE = (
    "scanned as raw bytes: ingestion parses this format and scans the extracted text, so its "
    "findings and line numbers can differ"
)
_SCAN_FAILED_HINT = (
    "Check the patterns of `ingest.secrets.rules.extra` and `ingest.secrets.allowlist` in "
    "`config.toml`; if the failure stays, report it with the cause shown"
)


def configure(parser: argparse.ArgumentParser) -> None:
    """Add the command's own arguments."""
    parser.add_argument("file", metavar="file", help="the file to scan")
    parser.add_argument(
        "--rules",
        action="append",
        metavar="NAME",
        default=None,
        help="show only the findings of this rule; repeat the flag or give a comma-separated value",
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


def _shown(rules: RuleSet, names: list[str] | None) -> frozenset[str] | None:
    """The rule ids whose findings are shown, or None for all; a name not in force is a usage
    error. The scan still runs with every rule in force (U13-F1)."""
    if not names:
        return None
    wanted = frozenset(name for part in names for name in part.split(",") if name != "")
    if not wanted or not wanted <= set(rules_in_force(rules)):
        # The typed names are not carried: the usage error holds no typed text (PLG-204).
        raise UsageError(detail={"reason": "`--rules` names a rule that is not in force"})
    return wanted


def _read(path: str) -> str:
    """The text ingestion scans for a file-text format: ING-104's decoding, then ING-111's line
    ends."""
    # Imported here: the CLI's other commands do not load the `ingest` package, which its
    # `__init__` makes the larger share of this import (U13-R1).
    from retrellysrag.ingest.decode import decode

    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise UsageError(
            detail={"reason": "the file is missing, a directory or cannot be read"}
        ) from exc
    text, _replaced = decode(raw)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _converted(path: str) -> bool:
    """True when the file's extension (ING-117, any case) names a format ingestion converts."""
    from retrellysrag.ingest.formats import FORMATS

    suffix = PurePath(path).suffix.lower()
    for entry in FORMATS.values():
        if suffix in entry.extensions:
            fid = entry.format_id
            return fid not in _FILE_TEXT_FORMATS and not fid.startswith("code:")
    return False


def _printable(line: str) -> str:
    """``line`` with each control, format and line-separator character but tab shown as
    `<U+XXXX>` (SEC-194)."""
    return "".join(
        f"<U+{ord(ch):04X}>" if ch != "\t" and unicodedata.category(ch) in _SHOWN_CATEGORIES else ch
        for ch in line
    )


def _rows(
    text: str, findings: list[ScanFinding], shown: frozenset[str] | None
) -> tuple[list[dict[str, object]], int]:
    """One row per line holding a shown finding: line number (from 1), its rules with their
    counts in the order first found, and the line masked with every finding of the file; and
    the number of shown findings. Line numbers are counted in one pass over the text."""
    masked = mask(text, findings).split("\n")
    by_line: dict[int, dict[str, int]] = {}
    count = 0
    index = position = 0
    for finding in sorted(findings, key=lambda f: f.start):
        index += text.count("\n", position, finding.start)
        position = finding.start
        if shown is not None and finding.rule_id not in shown:
            continue
        counts = by_line.setdefault(index, {})
        counts[finding.rule_id] = counts.get(finding.rule_id, 0) + 1
        count += 1
    rows: list[dict[str, object]] = [
        {
            "line": index + 1,
            "rules": [{"rule": rule, "count": n} for rule, n in counts.items()],
            "text": _printable(masked[index]),
        }
        for index, counts in by_line.items()
    ]
    return rows, count


def _rules_label(rules: object) -> str:
    """A row's rules for the human form: `rule` once, `rule (n)` for n findings."""
    entries = cast("list[dict[str, object]]", rules)
    return ", ".join(
        str(r["rule"]) if r["count"] == 1 else f"{r['rule']} ({r['count']})" for r in entries
    )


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
    shown = _shown(rules, args.rules)
    text = _read(args.file)
    try:
        findings = scan(text, rules, path=PurePath(args.file).as_posix())
    except Exception as exc:  # noqa: BLE001 - the scan's boundary (ING-094's class)
        error = make_error("ING_SCAN_FAILED", detail={"cause": type(exc).__name__})
        error.hint = _SCAN_FAILED_HINT
        code = _fail(error, notices, as_json=as_json, quiet=quiet, out=out, err=err)
        if not as_json:
            err.write(f"cause: {type(exc).__name__}\n")
        return code

    rows, found = _rows(text, findings, shown)
    raw_bytes = _converted(args.file)
    summary = f"secrets found: {found}"
    if as_json:
        result: dict[str, object] = {
            "lines": rows,
            "secrets_found": found,
            "summary": summary,
            "note": SECRETS_FOUND_SENTENCE,
            "scanned_as": "raw_bytes" if raw_bytes else "file_text",
        }
        if raw_bytes:
            result["scanned_as_note"] = _RAW_BYTES_NOTE
        outcome = Outcome(True, result, None, tuple(notices))
        return render_outcome(outcome, Session(), as_json=True, quiet=quiet, out=out, err=err)
    if not quiet:
        for notice in Session().notices.admit(notices):
            err.write(f"notice {notice.code}: {' '.join(notice.message.split())}\n")
    for row in rows:
        out.write(f"{_rules_label(row['rules'])}  line {row['line']}  {row['text']}\n")
    out.write(f"{summary}\n{SECRETS_FOUND_SENTENCE}\n")
    if raw_bytes:
        out.write(f"{_RAW_BYTES_NOTE}\n")
    return 0
