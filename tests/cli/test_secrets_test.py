"""`retrellys secrets test <file>` (spec 11 PLG-269; spec 15 SEC-066).

The command scans one file with the corpus-independent rule set (the bundled rules and the
`ingest.secrets.*` values of the user layer) and prints, for each finding, the rule, the line
and the masked line. It never prints a secret value, stores nothing, opens no corpus and says
"secrets found", never "no secrets".

Every secret here is built at test time from a documented shape (a `ghp_` token, an `AKIA` key
id) with characters chosen by a hash, so no live-looking credential is committed.
"""

from __future__ import annotations

import codecs
import hashlib
import io
import json
import re
import sqlite3
import sys
from pathlib import Path

import pytest

import retrellysrag.cli.secrets as cli_secrets
from retrellysrag.cli.main import main
from retrellysrag.config.process import default_data_home
from retrellysrag.ingest.decode import decode
from retrellysrag.security.secrets import SECRETS_FOUND_SENTENCE
from tests.support.cli_entry import CliRun, run_main

UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "0123456789"
ALNUM = UPPER + UPPER.lower() + DIGITS


def gen(n: int, alphabet: str = ALNUM, seed: str = "s") -> str:
    """``n`` characters of ``alphabet``, chosen by SHA-256 of ``seed`` and a counter."""
    out: list[str] = []
    counter = 0
    while len(out) < n:
        block = hashlib.sha256(f"{seed}:{counter}".encode()).digest()
        out.extend(alphabet[b % len(alphabet)] for b in block)
        counter += 1
    return "".join(out[:n])


GH = "ghp_" + gen(36, ALNUM, "cli-gh")
AWS_ID = "AKIA" + gen(16, UPPER + DIGITS, "cli-akid")
BODY = f"# notes\nexport VALUE_A {GH} end\nnothing to see here\nkey id {AWS_ID} in use\n"
MASKED_GH_LINE = "export VALUE_A " + "*" * len(GH) + " end"
MASKED_AWS_LINE = "key id " + "*" * len(AWS_ID) + " in use"


@pytest.fixture
def no_database(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every `sqlite3.connect` the command makes, refused: the command opens no database."""
    opened: list[str] = []

    def refuse(*args: object, **kwargs: object) -> sqlite3.Connection:
        opened.append(str(args[0]) if args else "?")
        raise AssertionError("secrets test opened a database")

    monkeypatch.setattr(sqlite3, "connect", refuse)
    return opened


def _write(path: Path, text: str) -> Path:
    path.write_bytes(text.encode("utf-8"))
    return path


def _secret_windows(secret: str, width: int = 6) -> set[str]:
    return {secret[i : i + width] for i in range(len(secret) - width + 1)}


def _assert_no_secret(run: CliRun, *secrets: str) -> None:
    text = run.out + run.err
    for secret in secrets:
        leaked = [w for w in _secret_windows(secret) if w in text]
        assert leaked == [], f"part of a secret printed: {len(leaked)} windows"


def _finding_lines(out: str) -> list[str]:
    return [line for line in out.splitlines() if line.startswith("secret.")]


def _secrets(argv: list[str], data_home: Path, **kwargs: object) -> CliRun:
    return run_main(["secrets", "test", *argv], data_home, **kwargs)  # type: ignore[arg-type]


def test_prints_rule_line_and_masked_text_only__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    data_home.mkdir()
    target = _write(tmp_path / "notes.txt", BODY)
    run = _secrets([str(target)], data_home)
    assert run.code == 0, run.err
    # One row per line, in the order of the text, naming the rules found on it: the token is
    # found by its prefix rule and by the entropy rule, so its line names both.
    assert _finding_lines(run.out) == [
        f"secret.entropy, secret.vcs_token  line 2  {MASKED_GH_LINE}",
        f"secret.aws_key_id  line 4  {MASKED_AWS_LINE}",
    ]
    _assert_no_secret(run, GH, AWS_ID)
    assert "secrets found: 3" in run.out
    assert SECRETS_FOUND_SENTENCE in run.out
    assert "no secret" not in (run.out + run.err).lower()

    # JSON: one object, the same lines with their findings, no value.
    as_json = _secrets([str(target), "--json"], data_home)
    assert as_json.code == 0, as_json.err
    body = json.loads(as_json.out)
    assert body["lines"] == [
        {
            "line": 2,
            "rules": [
                {"rule": "secret.entropy", "count": 1},
                {"rule": "secret.vcs_token", "count": 1},
            ],
            "text": MASKED_GH_LINE,
        },
        {"line": 4, "rules": [{"rule": "secret.aws_key_id", "count": 1}], "text": MASKED_AWS_LINE},
    ]
    assert body["secrets_found"] == 3
    assert body["scanned_as"] == "file_text"
    assert "scanned_as_note" not in body
    assert body["summary"] == "secrets found: 3"
    assert body["note"] == SECRETS_FOUND_SENTENCE
    assert body["notices"] == []
    _assert_no_secret(as_json, GH, AWS_ID)

    # None found: the count is 0 and the output never says "no secrets".
    clean = _write(tmp_path / "clean.txt", "a plain line\nand another\n")
    for argv in ([str(clean)], [str(clean), "--json"]):
        none = _secrets(argv, data_home)
        assert none.code == 0, none.err
        assert "secrets found: 0" in none.out
        assert SECRETS_FOUND_SENTENCE in none.out
        assert _finding_lines(none.out) == []
        lowered = (none.out + none.err).lower()
        assert "no secret" not in lowered and "none found" not in lowered

    # No corpus directory, registry or other file: the data home stays empty, and no database
    # was opened (the fixture refuses every connect).
    assert list(data_home.iterdir()) == []
    assert no_database == []


def test_data_home_not_created__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    target = _write(tmp_path / "notes.txt", BODY)
    run = _secrets([str(target)], data_home)
    assert run.code == 0, run.err
    assert not data_home.exists()
    assert no_database == []


def test_allowlist_and_disabled_rules_from_configuration__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    data_home.mkdir()
    target = _write(tmp_path / "notes.txt", BODY)
    config = data_home / "config.toml"
    digest = hashlib.sha256(GH.encode("utf-8")).hexdigest()
    config.write_text(
        f'[[ingest.secrets.allowlist]]\nreason = "fixture token"\nvalue_sha256 = "{digest}"\n',
        encoding="utf-8",
    )
    run = _secrets([str(target)], data_home)
    assert run.code == 0, run.err
    assert _finding_lines(run.out) == [f"secret.aws_key_id  line 4  {MASKED_AWS_LINE}"]
    assert "secrets found: 1" in run.out
    # The dropped finding is not shown masked either: its line is not printed at all.
    assert MASKED_GH_LINE not in run.out
    assert GH not in run.out

    config.write_text('[ingest.secrets.rules]\ndisabled = ["secret.aws_key_id"]\n', "utf-8")
    run = _secrets([str(target)], data_home)
    assert run.code == 0, run.err
    assert _finding_lines(run.out) == [
        f"secret.entropy, secret.vcs_token  line 2  {MASKED_GH_LINE}"
    ]
    _assert_no_secret(run, GH, AWS_ID)
    # An allow-list entry by rule drops that rule's findings only.
    config.write_text(
        '[[ingest.secrets.allowlist]]\nreason = "fixture rule"\nrule = "secret.vcs_token"\n',
        encoding="utf-8",
    )
    run = _secrets([str(target)], data_home)
    assert _finding_lines(run.out) == [
        f"secret.entropy  line 2  {MASKED_GH_LINE}",
        f"secret.aws_key_id  line 4  {MASKED_AWS_LINE}",
    ]
    # The command wrote nothing beside the configuration file.
    assert sorted(p.name for p in data_home.iterdir()) == ["config.toml"]


def test_allowlist_path_glob_matches_the_path_as_typed__PLG_269(
    data_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_database: list[str]
) -> None:
    data_home.mkdir()
    (tmp_path / "docs").mkdir()
    _write(tmp_path / "docs" / "notes.txt", BODY)
    (data_home / "config.toml").write_text(
        "[[ingest.secrets.allowlist]]\nreason = \"fixture docs\"\npath_glob = 'docs/*'\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    run = _secrets(["docs/notes.txt"], data_home)
    assert run.code == 0, run.err
    assert _finding_lines(run.out) == []
    assert "secrets found: 0" in run.out
    # A path that does not match the glob keeps every finding.
    run = _secrets([str(tmp_path / "docs" / "notes.txt")], data_home)
    assert len(_finding_lines(run.out)) == 2
    assert "secrets found: 3" in run.out


def test_rules_option_selects_rules_in_force__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    target = _write(tmp_path / "notes.txt", BODY)
    run = _secrets([str(target), "--rules", "secret.aws_key_id"], data_home)
    assert run.code == 0, run.err
    assert _finding_lines(run.out) == [f"secret.aws_key_id  line 4  {MASKED_AWS_LINE}"]
    assert "secrets found: 1" in run.out
    both = _secrets(
        [str(target), "--rules", "secret.aws_key_id", "--rules", "secret.vcs_token"], data_home
    )
    assert len(_finding_lines(both.out)) == 2
    comma = _secrets([str(target), "--rules", "secret.aws_key_id,secret.vcs_token"], data_home)
    assert len(_finding_lines(comma.out)) == 2
    entropy = _secrets([str(target), "--rules", "secret.entropy"], data_home)
    assert entropy.code == 0, entropy.err
    assert _finding_lines(entropy.out) == [f"secret.entropy  line 2  {MASKED_GH_LINE}"]
    # A name that is no rule in force is a usage error; the typed name is not echoed.
    typed = "secret.no_such_rule_" + gen(8, ALNUM, "typed")
    bad = _secrets([str(target), "--rules", typed], data_home)
    assert bad.code == 2
    assert bad.err.startswith("error PLG_USAGE:")
    assert typed not in bad.out + bad.err
    assert bad.out == ""


def test_rules_option_refuses_a_rule_disabled_in_configuration__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    data_home.mkdir()
    target = _write(tmp_path / "notes.txt", BODY)
    (data_home / "config.toml").write_text(
        '[ingest.secrets.rules]\ndisabled = ["secret.aws_key_id"]\n', encoding="utf-8"
    )
    run = _secrets([str(target), "--rules", "secret.aws_key_id"], data_home)
    assert run.code == 2
    assert run.err.startswith("error PLG_USAGE:")


def test_missing_file_or_directory_is_usage_error_without_path__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    missing = tmp_path / ("missing-" + gen(8, ALNUM, "miss") + ".txt")
    for target in (missing, tmp_path):
        run = _secrets([str(target)], data_home)
        assert run.code == 2, run.err
        assert run.err.startswith("error PLG_USAGE:")
        assert str(target) not in run.out + run.err
        assert "secrets found" not in run.out


def test_control_characters_shown_as_escapes__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    line = f"\x1b[2J\x1b]0;title\x07 key id {AWS_ID} ‮evil​ \x85end\r\n"
    target = _write(tmp_path / "ctl.txt", line)
    run = _secrets([str(target)], data_home)
    assert run.code == 0, run.err
    printed = _finding_lines(run.out)
    assert printed == [
        "secret.aws_key_id  line 1  <U+001B>[2J<U+001B>]0;title<U+0007> key id "
        + "*" * len(AWS_ID)
        + " <U+202E>evil<U+200B> <U+0085>end"
    ]
    assert not re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f​-‏‪-‮]", run.out)
    _assert_no_secret(run, AWS_ID)


def test_line_numbers_count_lines_of_the_file__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    text = "﻿one\r\ntwo\r\n\r\n" + f"key id {AWS_ID} in use\r\n"
    target = _write(tmp_path / "crlf.txt", text)
    run = _secrets([str(target)], data_home)
    assert run.code == 0, run.err
    assert _finding_lines(run.out) == [f"secret.aws_key_id  line 4  {MASKED_AWS_LINE}"]


def test_utf16_file_with_byte_order_mark_is_read__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    target = tmp_path / "wide.txt"
    target.write_bytes(("one\n" + f"key id {AWS_ID} in use\n").encode("utf-16"))
    run = _secrets([str(target)], data_home)
    assert run.code == 0, run.err
    assert _finding_lines(run.out) == [f"secret.aws_key_id  line 2  {MASKED_AWS_LINE}"]


def test_unreadable_configuration_holds_the_allowlist_empty_with_a_notice__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    """A user file that does not parse holds every `ingest.secrets.*` key (CFG-116): no
    allow-list entry applies, every finding is shown, and the notice says why."""
    data_home.mkdir()
    target = _write(tmp_path / "notes.txt", BODY)
    (data_home / "config.toml").write_text("[[ingest.secrets.allowlist]\nbroken", "utf-8")
    run = _secrets([str(target)], data_home)
    assert run.code == 0, run.err
    assert len(_finding_lines(run.out)) == 2
    assert "secrets found: 3" in run.out
    assert "notice CFG_FILE_INVALID:" in run.err
    quiet = _secrets([str(target), "--quiet"], data_home)
    assert quiet.err == ""
    as_json = json.loads(_secrets([str(target), "--json"], data_home).out)
    assert [n["code"] for n in as_json["notices"]] == ["CFG_FILE_INVALID"]


def test_unknown_data_home_refuses_without_the_allowlist__PLG_269(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_database: list[str]
) -> None:
    """With no data home to read (the default `config.toml` does not parse, CFG-113), the
    allow-list cannot be read: the command fails `CFG_FILE_INVALID` and shows nothing."""
    target = _write(tmp_path / "notes.txt", BODY)
    fake_home = tmp_path / "fake home"
    fake_home.mkdir()
    # `Path.home()` reads the process environment (restored after the test).
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    env = {
        "HOME": str(fake_home),
        "XDG_DATA_HOME": str(fake_home / "xdg"),
        "LOCALAPPDATA": str(fake_home / "local"),
        "USERPROFILE": str(fake_home),
    }
    default_config = default_data_home(sys.platform, env, fake_home) / "config.toml"
    default_config.parent.mkdir(parents=True)
    default_config.write_text("not = [valid", encoding="utf-8")
    run = run_main(["secrets", "test", str(target)], None, env=env)
    assert run.code == 1, run.err
    assert run.err.startswith("error CFG_FILE_INVALID:")
    assert _finding_lines(run.out) == [] and "secrets found" not in run.out
    _assert_no_secret(run, GH, AWS_ID)


def test_scan_failure_is_scan_failed_error_naming_its_type__PLG_269(
    data_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_database: list[str]
) -> None:
    target = _write(tmp_path / "notes.txt", BODY)

    def broken(text: str, rules: object, *, path: str | None = None) -> list:
        # The real scan has no input that makes it fail; a recursion error stands in.
        raise RecursionError(f"maximum recursion depth exceeded near {text[:60]!r}")

    monkeypatch.setattr(cli_secrets, "scan", broken)
    run = _secrets([str(target)], data_home)
    assert run.code == 1
    assert run.err.startswith("error ING_SCAN_FAILED:")
    assert "cause: RecursionError" in run.err
    assert "secrets found" not in run.out
    _assert_no_secret(run, GH, AWS_ID)
    assert "notes" not in run.err  # no document text from the exception message
    # The hint does not send the person to the command that just failed, nor speak of a
    # document store this command never touched (MST-100, PLG-311).
    hints = [line for line in run.err.splitlines() if line.startswith("hint: ")]
    assert len(hints) == 1
    assert "secrets test" not in hints[0] and "stored" not in hints[0]
    as_json = _secrets([str(target), "--json"], data_home)
    assert as_json.code == 1
    error = json.loads(as_json.out)["error"]
    assert error["code"] == "ING_SCAN_FAILED"
    assert error["hint"] == hints[0].removeprefix("hint: ")

    def interrupted(text: str, rules: object, *, path: str | None = None) -> list:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli_secrets, "scan", interrupted)
    with pytest.raises(KeyboardInterrupt):
        _secrets([str(target)], data_home)


def test_production_command_line_has_secrets_test__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    """The command is in the production command line, not only in the fixture one."""
    target = _write(tmp_path / "notes.txt", BODY)
    out, err = io.StringIO(), io.StringIO()
    code = main(
        ["secrets", "test", str(target)],
        env={"RETRELLYSRAG_HOME": str(data_home)},
        stdin=io.StringIO(""),
        stdout=out,
        stderr=err,
    )
    assert code == 0, err.getvalue()
    assert len(_finding_lines(out.getvalue())) == 2
    assert "secrets found: 3" in out.getvalue()
    help_out = io.StringIO()
    assert main(["secrets", "test", "--help"], env={}, stdout=help_out, stderr=err) == 0
    assert help_out.getvalue().splitlines()[0] == "Command `secrets test` (spec 11 PLG-269)"


def test_rules_option_masks_the_line_with_every_rule__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    """`--rules` filters the findings shown; every line shown is masked with all rules in force,
    so another secret on a shown line is never printed (U13-F1)."""
    line = f"key id {AWS_ID} and {GH} here"
    target = _write(tmp_path / "two.txt", f"{line}\n")
    masked = "key id " + "*" * len(AWS_ID) + " and " + "*" * len(GH) + " here"
    run = _secrets([str(target), "--rules", "secret.aws_key_id"], data_home)
    assert run.code == 0, run.err
    assert _finding_lines(run.out) == [f"secret.aws_key_id  line 1  {masked}"]
    assert "secrets found: 1" in run.out
    _assert_no_secret(run, GH, AWS_ID)
    as_json = _secrets([str(target), "--rules", "secret.aws_key_id", "--json"], data_home)
    assert as_json.code == 0, as_json.err
    body = json.loads(as_json.out)
    assert body["lines"] == [
        {"line": 1, "rules": [{"rule": "secret.aws_key_id", "count": 1}], "text": masked}
    ]
    assert body["secrets_found"] == 1
    _assert_no_secret(as_json, GH, AWS_ID)


def test_line_with_two_secrets_is_masked_whole__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    """Each line shown is masked with every finding of the file, not with its own findings:
    two different secrets on one line, and a private-key block whose body line holds a finding
    of another rule beside key text that only the block's finding covers (U13-F2)."""
    b64 = ALNUM + "+/"
    key_text = gen(16, ALNUM, "pk-head")
    value = gen(24, ALNUM, "pk-value")
    body_line = gen(40, b64, "pk-body")
    block = (
        "-----BEGIN RSA PRIVATE"
        + " KEY-----\n"
        + f"{key_text} api_key={value}\n{body_line}\n"
        + "-----END RSA PRIVATE KEY-----\n"
    )
    target = _write(tmp_path / "mixed.txt", f"key id {AWS_ID} and {GH} here\n{block}")
    for argv in ([str(target)], [str(target), "--json"]):
        run = _secrets(argv, data_home)
        assert run.code == 0, run.err
        _assert_no_secret(run, GH, AWS_ID, key_text, value, body_line)
        assert "secrets found:" in run.out


def test_file_decoded_as_ingestion_decodes__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    """The file is decoded as ingestion decodes it (ING-104: a UTF-32 mark before UTF-16's),
    and `\\r\\n` and `\\r` end a line as they do in ingestion's text (ING-111) (U13-F4)."""
    text = "one\n" + f"key id {AWS_ID} in use\n"
    for codec in ("utf-32-le", "utf-32-be"):
        raw = codecs.BOM_UTF32_LE if codec == "utf-32-le" else codecs.BOM_UTF32_BE
        raw += text.encode(codec)
        assert decode(raw) == (text, 0)  # what ingestion reads
        target = tmp_path / f"{codec}.txt"
        target.write_bytes(raw)
        run = _secrets([str(target)], data_home)
        assert run.code == 0, run.err
        assert _finding_lines(run.out) == [f"secret.aws_key_id  line 2  {MASKED_AWS_LINE}"]
    # A lone carriage return ends a line, as in ingestion's extracted text.
    target = _write(tmp_path / "cr.txt", "one\rtwo\r" + f"key id {AWS_ID} in use\r")
    run = _secrets([str(target)], data_home)
    assert _finding_lines(run.out) == [f"secret.aws_key_id  line 3  {MASKED_AWS_LINE}"]


def test_line_with_many_findings_printed_once__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    """A line holding many findings is printed once, naming its rules with their counts, so the
    output is bounded by the line's length, not by findings times length (U13-F7)."""
    keys = ["AKIA" + gen(16, UPPER + DIGITS, f"many-{i}") for i in range(300)]
    line = " ".join(keys)
    target = _write(tmp_path / "minified.txt", f"{line}\n")
    run = _secrets([str(target)], data_home)
    assert run.code == 0, run.err
    masked = " ".join("*" * len(key) for key in keys)
    # Random upper-case text can hold a keyword (`KEY`), so the entropy rule may also fire on
    # some keys; the line is printed once whatever it names.
    [printed] = _finding_lines(run.out)
    assert printed.startswith("secret.aws_key_id (300)")
    assert printed.endswith(f"  line 1  {masked}")
    found = int(re.search(r"secrets found: (\d+)", run.out).group(1))  # type: ignore[union-attr]
    assert found >= 300
    assert len(run.out) < 2 * len(line)
    as_json = _secrets([str(target), "--json"], data_home)
    body = json.loads(as_json.out)
    [row] = body["lines"]
    assert row["line"] == 1 and row["text"] == masked
    assert row["rules"][0] == {"rule": "secret.aws_key_id", "count": 300}
    assert body["secrets_found"] == found == sum(r["count"] for r in row["rules"])
    assert len(as_json.out) < 2 * len(line)
    _assert_no_secret(as_json, *keys[:5])


RAW_BYTES_NOTE = (
    "scanned as raw bytes: ingestion parses this format and scans the extracted text, so its "
    "findings and line numbers can differ"
)


def test_converted_format_says_it_was_scanned_as_raw_bytes__PLG_269(
    data_home: Path, tmp_path: Path, no_database: list[str]
) -> None:
    """A file whose format ingestion converts (DAT-124: all but plain text, Markdown, code, CSV
    and structured text), known by its extension (ING-117, any case), is scanned as its raw
    bytes, and the output says so; a file-text format is not marked (spec question 3)."""
    payload = f"key id {AWS_ID} in use\n"
    for name in ("report.pdf", "REPORT.PDF", "memo.docx", "page.html", "book.epub", "a.ipynb"):
        target = _write(tmp_path / name, payload)
        run = _secrets([str(target)], data_home)
        assert run.code == 0, run.err
        assert RAW_BYTES_NOTE in run.out.splitlines(), name
        body = json.loads(_secrets([str(target), "--json"], data_home).out)
        assert body["scanned_as"] == "raw_bytes", name
        assert body["scanned_as_note"] == RAW_BYTES_NOTE
    quiet = _secrets([str(tmp_path / "report.pdf"), "--quiet"], data_home)
    assert RAW_BYTES_NOTE in quiet.out.splitlines()  # the line is part of the result (U13-R2)
    for name in (
        "notes.txt",
        "README.md",
        "main.py",
        "data.csv",
        "conf.yaml",
        "x.json",
        "noext",
        "feed.xml",
        "rows.tsv",
        "conf.yml",
        "doc.rst",
    ):
        target = _write(tmp_path / name, payload)
        run = _secrets([str(target)], data_home)
        assert run.code == 0, run.err
        assert "raw bytes" not in run.out + run.err, name
        body = json.loads(_secrets([str(target), "--json"], data_home).out)
        assert body["scanned_as"] == "file_text", name
        assert "scanned_as_note" not in body
