"""The text formats keep the file's text and its lines (M1 P2 Task 20; spec 03 ING-111, ING-103;
spec 01 DAT-126), checked once for every format that supplies its own text, and the parse
boundary of all of them in a real parse child.

Each fixture is a list of lines written with the file's own line endings. A marker word stands on
one known line, so the expected line numbers come from the fixture, not from the assembler.
"""

from __future__ import annotations

import codecs
from dataclasses import dataclass
from pathlib import Path

import pytest

from retrellysrag.ingest.assemble import assemble
from retrellysrag.ingest.blocks import ParseResult, from_json, to_json
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.parse_pool import InlineParseRunner, ParsePool
from retrellysrag.ingest.parsers import parser_for
from retrellysrag.model.errors import RagError
from tests.support.timing import PARSE_GENEROUS_TIMEOUT_S

ACCENT = "héllo \U0001f600"  # a non-ASCII and an astral character: offsets count code points


@dataclass(frozen=True)
class Fixture:
    format_id: str
    lines: tuple[str, ...]
    # marker -> the file's (first, last) line of the block that holds the marker
    where: dict[str, tuple[int, int]]


FIXTURES = [
    Fixture(
        "text",
        (f"alpha {ACCENT}", "alpha MARK_T2", "", "beta MARK_T4", "", "", "gamma MARK_T7"),
        {"MARK_T2": (1, 2), "MARK_T4": (4, 4), "MARK_T7": (7, 7)},
    ),
    Fixture(
        "markdown",
        (
            f"# Heading {ACCENT}",
            "",
            "para MARK_P3",
            "para second line",
            "",
            "- item MARK_I5",
            "",
            "```python",
            "code MARK_C8",
            "```",
            "",
            "| a | b |",
            "|---|---|",
            "| MARK_B13 | 2 |",
        ),
        {"MARK_P3": (3, 4), "MARK_I5": (6, 6), "MARK_C8": (8, 10), "MARK_B13": (12, 14)},
    ),
    Fixture(
        "csv",
        (f"name,note,{ACCENT}", "MARK_R2,1,x", '"quoted', 'MARK_R3",2,y', "MARK_R5,3,z"),
        {"MARK_R2": (2, 2), "MARK_R3": (3, 4), "MARK_R5": (5, 5)},
    ),
    Fixture(
        "json",
        (
            "{",
            f'  "a": "{ACCENT}",',
            '  "b": {',
            '    "MARK_J4": 2',
            "  },",
            '  "c": [1,',
            "   2]",
            "}",
        ),
        {"MARK_J4": (3, 5), '"a":': (2, 2), '"c":': (6, 7)},
    ),
    Fixture(
        "yaml",
        (f"a: {ACCENT}", "b:", "  MARK_Y3: 2", "c: [1,", "  2]", "d: MARK_Y6"),
        {"MARK_Y3": (2, 3), "d: MARK_Y6": (6, 6)},
    ),
]
ENDINGS = {"lf": "\n", "crlf": "\r\n", "cr": "\r"}


def _parse(format_id: str, data: bytes) -> ParseResult:
    options = ParseOptions()
    result = parser_for(format_id, options).parse(data, options)
    assert from_json(to_json(result)) == result  # the answer crosses the parse boundary (ING-101)
    return result


def _block_with(result: ParseResult, marker: str):  # type: ignore[no-untyped-def]
    held = [b for b in result.blocks if marker in b.text]
    assert len(held) == 1, (marker, [b.text for b in result.blocks])
    return held[0]


@pytest.mark.parametrize("ending", sorted(ENDINGS))
@pytest.mark.parametrize("fixture", FIXTURES, ids=lambda f: f.format_id)
def test_text_formats_keep_file_text_and_lines__ING_111__DAT_126(
    fixture: Fixture, ending: str
) -> None:
    eol = ENDINGS[ending]
    data = (eol.join(fixture.lines) + eol).encode()
    result = _parse(fixture.format_id, data)
    expected = "\n".join(fixture.lines) + "\n"
    # The extracted text is the decoded file text with `\n` endings and nothing else (ING-111).
    assert result.text == expected
    assert "has_char_offsets" in result.capabilities
    assert "has_char_offsets" in FORMATS[fixture.format_id].capabilities
    done = assemble(result)  # refuses offsets that do not hold the block's text
    assert done.text == expected
    for marker, lines in fixture.where.items():
        block = _block_with(
            ParseResult(blocks=done.blocks), marker
        )  # the assembled block, with lines
        assert (block.line_start, block.line_end) == lines, marker
        assert expected[block.char_start : block.char_end] == block.text  # type: ignore[index]
    # A block's characters are the file's characters: the accented line is intact.
    assert ACCENT in expected


@pytest.mark.parametrize("fixture", FIXTURES, ids=lambda f: f.format_id)
def test_text_formats_mixed_endings_and_bom__ING_111__DAT_126(fixture: Fixture) -> None:
    """A BOM is dropped and every ending kind in one file turns into `\\n` (ING-104, DAT-101)."""
    seps = ["\r\n", "\n", "\r"]  # a lone `\r` is never followed by a `\n` that would join it
    parts: list[str] = []
    for i, line in enumerate(fixture.lines):
        parts.append(line)
        parts.append(seps[i % 3])
    data = codecs.BOM_UTF8 + "".join(parts).encode()
    result = _parse(fixture.format_id, data)
    assert result.text == "\n".join(fixture.lines) + "\n"
    done = assemble(result)
    for marker, lines in fixture.where.items():
        block = _block_with(ParseResult(blocks=done.blocks), marker)
        assert (block.line_start, block.line_end) == lines, marker


@pytest.mark.parametrize(
    "format_id",
    [f.format_id for f in FIXTURES if f.format_id != "json"],  # empty is not JSON
)
def test_text_formats_empty_file_gives_empty_text__ING_111(format_id: str) -> None:
    result = _parse(format_id, b"")
    assert result.text == "" and result.blocks == ()
    assert assemble(result).line_count == 0


def test_malformed_text_formats_fail_or_fall_back__ING_103() -> None:
    """One malformed file per parser: the result is the document's `ING_PARSE_FAILED` or the
    documented fallback (a warning on a result), never another exception. The details are in
    each parser's own test file."""
    failing = {
        "json": b'{"a": ',
        "yaml": b"a: [1, 2\n",
        "rtf": b"not rtf at all",
    }
    for format_id, data in failing.items():
        with pytest.raises(RagError) as caught:
            _parse(format_id, data)
        assert caught.value.code == "ING_PARSE_FAILED", format_id
    bomb = "a0: &a0 [x, x, x]\n" + "".join(
        f"a{i}: &a{i} [{', '.join([f'*a{i - 1}'] * 9)}]\n" for i in range(1, 12)
    )
    assert len(_parse("yaml", bomb.encode()).blocks) == 12  # read as nodes: nothing is expanded
    fallbacks = {
        "csv": (b'a,b\n1,2,3\n"open,4\n', "csv_not_parsed"),
        "markdown": (b"---\ntitle: [unclosed\n---\n# H\n", "front_matter_unreadable"),
    }
    for format_id, (data, warning) in fallbacks.items():
        assert warning in _parse(format_id, data).warnings, format_id
    ragged = _parse("csv", b"a,b\n1,2,3\n")
    assert "csv_ragged_rows=1" in ragged.warnings
    unbalanced = _parse("rtf", b"{\\rtf1 {\\b open\\par}")
    assert unbalanced.warnings == ("rtf_unbalanced_groups",)


# --- the parse boundary: every parser loads by static import in a real child (ING-103) -------

SAMPLES: dict[str, bytes] = {
    "markdown": b"---\ntitle: T\n---\n# H\n\nbody\n\n| a | b |\n|---|---|\n| 1 | 2 |\n",
    "rtf": b"{\\rtf1\\ansi Hello\\par\\par World\\par}",
    "csv": b"a,b\n1,2\n",
    "json": b'{"a": 1, "b": [1, 2]}',
    "yaml": b"a: 1\nb: [1, 2]\n",
    "text": b"one\n\ntwo\n",
}


@pytest.mark.slow
def test_text_format_parsers_run_in_the_real_pool_child__ING_103(tmp_path: Path) -> None:
    """Each parser module is imported by the registry's static cases in the child, answers what
    the parent gets in process, and a malformed file ends only that document."""
    pool = ParsePool(workers=1, timeout_s=PARSE_GENEROUS_TIMEOUT_S, work_dir=tmp_path / "work")
    inline = InlineParseRunner()
    try:
        for format_id, data in SAMPLES.items():
            path = tmp_path / f"sample.{format_id}"
            path.write_bytes(data)
            got = pool.parse(format_id, path, ParseOptions())
            assert to_json(got) == to_json(inline.parse(format_id, path, ParseOptions())), format_id
            assert got.blocks, format_id
        bad: dict[str, bytes] = {
            "json": b'{"a": ',
            "yaml": b"a: [1, 2\n",
            "rtf": b"not rtf at all",
        }
        for format_id, data in bad.items():
            path = tmp_path / f"bad.{format_id}"
            path.write_bytes(data)
            with pytest.raises(RagError) as caught:
                pool.parse(format_id, path, ParseOptions())
            assert caught.value.code == "ING_PARSE_FAILED", format_id
        # The child is replaced and still serves the next document.
        path = tmp_path / "again.json"
        path.write_bytes(SAMPLES["json"])
        assert pool.parse("json", path, ParseOptions()).blocks
    finally:
        pool.close()


@pytest.mark.slow
def test_parser_modules_import_no_third_party_library_at_load__ING_103() -> None:
    """The parent reads a parser's name and version without loading its library: only `parse`
    imports it (the kickoff note on Task 15)."""
    import subprocess
    import sys

    from retrellysrag.ingest.parsers import markdown

    src = Path(markdown.__file__).resolve().parents[3]
    code = (
        f"import sys; sys.path.insert(0, {str(src)!r})\n"
        "import retrellysrag.ingest.parsers as p, retrellysrag.ingest.formats as f\n"
        "o = f.ParseOptions()\n"
        "for fid in ('markdown', 'rtf', 'csv', 'json', 'yaml'):\n"
        "    p.parser_for(fid, o)\n"
        "libs = ('markdown_it', 'frontmatter', 'striprtf', 'ruamel', 'yaml')\n"
        "print([m for m in libs if m in sys.modules])\n"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=120, check=False
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"


def test_every_text_format_declares_parser_name_and_version__ING_100() -> None:
    import importlib.metadata

    expected = {
        "markdown": "markdown-it-py",
        "rtf": "striprtf",
        "csv": "csv",
        "json": "json",
        "yaml": "ruamel.yaml",
    }
    for format_id, name in expected.items():
        parser = parser_for(format_id, ParseOptions())
        assert parser.name == name, format_id
        assert parser.version and parser.version == parser_for(format_id, ParseOptions()).version
        if name not in {"csv", "json"}:  # the library's version enters the fingerprint (ING-045)
            assert importlib.metadata.version(name) in parser.version, format_id
    # Markdown and its front matter: both libraries' versions mark a document stale when they move.
    md = parser_for("markdown", ParseOptions()).version
    assert importlib.metadata.version("python-frontmatter") in md
    # PyYAML reads the front matter for python-frontmatter, so its version is in it too (U17-F15).
    assert md.endswith(
        f"+{importlib.metadata.version('python-frontmatter')}+{importlib.metadata.version('pyyaml')}"
    )
