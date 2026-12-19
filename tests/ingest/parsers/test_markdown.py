"""The Markdown parser (M1 P2 Task 20; spec 03 section 8.3 "Markdown", ING-110, ING-111,
ING-140, ING-170, ING-181, ING-183, section 10.1; spec 01 DAT-003, DAT-126).

Block texts are the file's own characters: the assembler refuses offsets that do not slice to a
block's text, so a table block carries the file's lines, not a rendering.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from typing import Any

import pytest

from retrellysrag.ingest.assemble import assemble
from retrellysrag.ingest.blocks import Block, ParseResult, RawDate, from_json, to_json
from retrellysrag.ingest.formats import IngestSettings, ParseOptions
from retrellysrag.ingest.metadata import MetadataContext, extract_metadata
from retrellysrag.ingest.parsers import parser_for

DOC = """---
title: Release notes
author: Ada Example
date: 2021-03-12
created: "March 3, 2020"
version: 2.1
project: Apollo
tags: [alpha, Beta]
keywords: one, two
---
# Top

Intro paragraph
continues here.

## Sub *emph*

- first item
  continued
- second item

  second paragraph of item
  - nested item

1. one
2. two

```python
print("hi")
```

| name | qty |
|:-----|----:|
| a \\| b | 1 |
| c | 2 |

> quoted text

Setext Heading
--------------

    indented code

<div>raw html</div>

Tail paragraph.
"""


def _parse(text: str | bytes, **settings: object) -> ParseResult:
    data = text.encode() if isinstance(text, str) else text
    options = ParseOptions(settings=settings)
    result = parser_for("markdown", options).parse(data, options)
    assert from_json(to_json(result)) == result  # JSON values only (ING-101)
    # The parse child writes UTF-8 without escapes (`parse_child._encode`): every text encodes.
    json.dumps(to_json(result), ensure_ascii=False).encode("utf-8")
    done = assemble(result)  # every block's offsets hold its text (ING-110)
    assert done.text == result.text
    return result


def _shape(result: ParseResult) -> list[tuple[str, str, int | None, tuple[str, ...] | None]]:
    return [(b.kind, b.text, b.level, b.heading_path) for b in result.blocks]


def _kinds(result: ParseResult, kind: str) -> list[Block]:
    return [b for b in result.blocks if b.kind == kind]


def test_markdown_front_matter_code_and_pipe_tables__ING_110() -> None:
    result = _parse(DOC)
    assert result.text == DOC  # DAT-126: the file's text
    fm = result.blocks[0]
    # Front matter is one block holding the file's lines, fences included, and flagged.
    assert fm.native == {"front_matter": True}
    assert fm.text == DOC[: DOC.index("keywords: one, two\n---") + len("keywords: one, two\n---")]
    assert fm.char_start == 0 and fm.heading_path == ()
    assert [b.native.get("front_matter") for b in result.blocks[1:]] == [None] * (
        len(result.blocks) - 1
    )
    top, sub = ("Top",), ("Top", "Sub *emph*")
    assert _shape(result)[1:] == [
        ("heading", "Top", 1, top),
        ("paragraph", "Intro paragraph\ncontinues here.", None, top),
        ("heading", "Sub *emph*", 2, sub),
        ("list_item", "- first item\n  continued", None, sub),
        ("list_item", "- second item", None, sub),
        ("paragraph", "second paragraph of item", None, sub),
        ("list_item", "- nested item", None, sub),
        ("list_item", "1. one", None, sub),
        ("list_item", "2. two", None, sub),
        ("code", '```python\nprint("hi")\n```', None, sub),
        ("table", "| name | qty |\n|:-----|----:|\n| a \\| b | 1 |\n| c | 2 |", None, sub),
        ("paragraph", "> quoted text", None, sub),
        ("heading", "Setext Heading", 2, ("Top", "Setext Heading")),
        ("code", "    indented code", None, ("Top", "Setext Heading")),
        ("paragraph", "<div>raw html</div>", None, ("Top", "Setext Heading")),
        ("paragraph", "Tail paragraph.", None, ("Top", "Setext Heading")),
    ]
    code = _kinds(result, "code")
    assert [b.code_language for b in code] == ["python", None]
    assert {b.source_kind for b in result.blocks} == {"native_structure"}
    assert {"has_char_offsets", "has_headings", "has_tables"} == set(result.capabilities)
    assert result.parse_status == "ok" and result.warnings == ()


def test_markdown_pipe_table_is_a_table_with_a_cell_grid__ING_140() -> None:
    result = _parse(DOC)
    (table,) = _kinds(result, "table")
    assert table.table_id == "t1" and table.table is not None
    grid = table.table
    assert (grid.rows, grid.columns, grid.header_rows) == (3, 2, 1)
    assert [(c.row, c.column, c.text, c.is_header) for c in grid.cells] == [
        (0, 0, "name", True),
        (0, 1, "qty", True),
        (1, 0, "a | b", False),  # the escaped pipe is a pipe
        (1, 1, "1", False),
        (2, 0, "c", False),
        (2, 1, "2", False),
    ]
    assert all(c.row_span == 1 and c.col_span == 1 for c in grid.cells)


def test_markdown_tables_off_reads_rows_as_paragraphs__ING_131() -> None:
    """With `ingest.special.tables` off, each row line of a pipe table is a `paragraph` block at
    its file offsets (the delimiter row is in the text and in no block): no `table_id`, no grid,
    and `has_tables` is not among the capabilities used (U17-F6). The text is the file's."""
    from retrellysrag.ingest.parsers.markdown import parse_text

    text = "# T\n\n| a | b |\n|---|---|\n| 1 | 2 |\n|  3 |\n\nafter\n"
    on = _parse(text)
    assert [b.kind for b in on.blocks] == ["heading", "table", "paragraph"]
    off = _parse(text, **{"ingest.special.tables": False})
    assert off.text == text == on.text
    assert [(b.kind, b.text) for b in off.blocks] == [
        ("heading", "T"),
        ("paragraph", "| a | b |"),
        ("paragraph", "| 1 | 2 |"),
        ("paragraph", "|  3 |"),
        ("paragraph", "after"),
    ]
    assert all(b.table_id is None and b.table is None for b in off.blocks)
    assert all(b.heading_path == ("T",) for b in off.blocks)
    assert "has_tables" not in off.capabilities
    assert off.capabilities == on.capabilities - {"has_tables"}
    assert _parse(text, **{"ingest.special.tables": True}).blocks == on.blocks
    # The notebook parser's entry takes the flag too.
    assert parse_text(text, tables=False).blocks == off.blocks
    assert parse_text(text).blocks == on.blocks


def test_markdown_tables_number_in_reading_order_and_rows_pad__ING_112__ING_140() -> None:
    text = "| a | b |\n|---|---|\n| 1 |\n\ntext\n\n| c |\n|---|\n| 3 |\n"
    result = _parse(text)
    first, second = _kinds(result, "table")
    assert (first.table_id, second.table_id) == ("t1", "t2")
    assert first.table is not None and first.table.columns == 2
    # A short row has the empty cell the table syntax defines for it.
    assert [(c.row, c.column, c.text) for c in first.table.cells if c.row == 1] == [
        (1, 0, "1"),
        (1, 1, ""),
    ]
    assert second.table is not None and second.table.rows == 2


def test_markdown_headings_text_is_the_heading_content__ING_170() -> None:
    text = "# Title #\n\n##   Spaced   \n\nBody\n\n> ### In quote\n\nTwo\nlines\n===\n\n#\n"
    result = _parse(text)
    heads = [(b.text, b.level, b.heading_path) for b in _kinds(result, "heading")]
    assert heads == [
        ("Title", 1, ("Title",)),
        ("Spaced", 2, ("Title", "Spaced")),
        ("In quote", 3, ("Title", "Spaced", "In quote")),
        ("Two\nlines", 1, ("Two\nlines",)),
    ]
    for b in _kinds(result, "heading"):
        assert result.text[b.char_start : b.char_end] == b.text  # type: ignore[index]


def test_markdown_without_front_matter_or_headings__ING_110() -> None:
    result = _parse("Just text.\n\n---\n\nAfter a rule.\n")
    assert [(b.kind, b.text, b.heading_path) for b in result.blocks] == [
        ("paragraph", "Just text.", ()),
        ("paragraph", "After a rule.", ()),
    ]
    assert result.title is None and result.author is None and dict(result.properties) == {}
    assert not any(b.native.get("front_matter") for b in result.blocks)
    empty = _parse("")
    assert (empty.text, empty.blocks) == ("", ())


def test_markdown_unclosed_fence_runs_to_the_end_of_the_file__ING_110() -> None:
    result = _parse("intro\n\n```sh\nls -l\nrm x\n")
    assert [(b.kind, b.text, b.code_language) for b in result.blocks] == [
        ("paragraph", "intro", None),
        ("code", "```sh\nls -l\nrm x", "sh"),
    ]


# --- DAT-003: every supplied field -----------------------------------------------------------


def test_front_matter_supplies_title_author_dates_tags__DAT_003() -> None:
    result = _parse(DOC)
    assert result.title == "Release notes"  # ING-170 source 3
    assert result.author == "Ada Example"  # ING-170, author source 3
    # Dates: the `date`, `created`, `updated` and `modified` keys, as written (section 10.1).
    assert result.date_candidates == (
        RawDate(kind="frontmatter", raw_text="2021-03-12", found_in="date"),
        RawDate(kind="frontmatter", raw_text="March 3, 2020", found_in="created"),
    )
    # Every key is a property by its exact name; metadata reads `version`, `project`, `tags`
    # and `keywords` from there (ING-181, ING-183).
    props = dict(result.properties)
    assert props["title"] == "Release notes" and props["author"] == "Ada Example"
    assert props["version"] == 2.1 and props["project"] == "Apollo"
    assert props["tags"] == ["alpha", "Beta"] and props["keywords"] == "one, two"
    assert props["date"] == "2021-03-12"  # a date is text, whatever the YAML library made of it
    assert props["created"] == "March 3, 2020"


def test_front_matter_feeds_the_metadata_step__DAT_003__ING_170__ING_181__ING_183() -> None:
    result = _parse(DOC)
    parser = parser_for("markdown", ParseOptions())
    ctx = MetadataContext(
        rel_path="notes/release.md",
        format_id="markdown",
        settings=IngestSettings(),
        ingested_at=datetime(2026, 12, 1, tzinfo=UTC),
        parser_name=parser.name,
        parser_version=parser.version,
    )
    meta = extract_metadata(result, result.text or "", ctx)
    assert meta.title == "Release notes" and meta.author == "Ada Example"
    assert meta.scope_hints["version"].value == "2.1"
    assert meta.scope_hints["version"].origin == "metadata"
    assert meta.scope_hints["project"].value == "Apollo"
    assert meta.tags == ("alpha", "beta", "one", "two")
    kinds = {(c.kind, c.found_in, c.value) for c in meta.date_candidates if c.kind == "frontmatter"}
    assert kinds == {
        ("frontmatter", "date", "2021-03-12"),
        ("frontmatter", "created", "2020-03-03"),
    }
    # The first non-empty line is read after the front matter block (ING-170 source 7).
    plain = _parse("---\nversion: 1\n---\nFirst real line\n")
    meta = extract_metadata(plain, plain.text or "", ctx)
    assert meta.title == "First real line"


def test_empty_front_matter_is_a_block_with_no_properties__DAT_003() -> None:
    result = _parse("---\n---\nbody\n")
    assert result.blocks[0].native == {"front_matter": True} and result.blocks[0].text == "---\n---"
    assert dict(result.properties) == {} and result.warnings == ()
    assert result.title is None


@pytest.mark.parametrize(
    ("front", "expected"),
    [
        ("title: Plain", "Plain"),
        ("title:   spaced   out  ", "spaced   out"),  # collapsing is the metadata step's
        ("title: 2024", "2024"),
        ("title:", None),
        ("title: [a, b]", None),
        ("title: true", None),  # a boolean is not a title
        ("other: x", None),
    ],
)
def test_front_matter_title_is_given_only_when_it_is_text_or_a_number__DAT_003(
    front: str, expected: str | None
) -> None:
    result = _parse(f"---\n{front}\n---\nbody\n")
    assert result.title == expected


def test_front_matter_author_forms__DAT_003() -> None:
    assert _parse("---\nauthor: Ada\n---\nx\n").author == "Ada"
    assert _parse("---\nauthor: [Ada, Bo]\n---\nx\n").author == "Ada, Bo"
    assert _parse("---\nauthor: 7\n---\nx\n").author is None  # not a name: never guessed
    assert _parse("---\nauthor:\n---\nx\n").author is None


def test_front_matter_dates_keep_their_source_text__ING_160() -> None:
    text = (
        "---\n"
        "date: 2021-03-12 10:30:00\n"
        "updated: '12 Mar 2021'  # as the author wrote it\n"
        "modified: 2022-01-02\n"
        "created: 20210312\n"  # a number is not a date text
        "published: 2020-01-01\n"  # not one of the four keys
        "---\n"
        "x\n"
    )
    result = _parse(text)
    assert [(d.kind, d.found_in, d.raw_text) for d in result.date_candidates] == [
        ("frontmatter", "date", "2021-03-12 10:30:00"),
        ("frontmatter", "updated", "12 Mar 2021"),
        ("frontmatter", "modified", "2022-01-02"),
    ]


def test_front_matter_date_raw_text_is_linear_and_from_the_kept_key__ING_160__ING_103() -> None:
    """The raw text of a front matter date is the YAML scalar the kept key holds, read from
    the library's own marks (U17-F4): a long run of blanks inside a timestamp costs linear time,
    and of two `date:` keys the later one (the value YAML keeps) gives the text."""
    blanks = " " * 40_000
    long_line = f"---\ndate: 2024-01-02{blanks}10:00:00\n---\nx\n"
    started = time.monotonic()
    result = _parse(long_line)
    assert time.monotonic() - started < 2.0  # quadratic before: 11.6 s on a laptop
    (candidate,) = result.date_candidates
    assert candidate.raw_text == f"2024-01-02{blanks}10:00:00"
    duplicated = f"---\ndate: a{' ' * 20_000}b\ndate: 2024-01-02  # kept\n---\nx\n"
    started = time.monotonic()
    again = _parse(duplicated)
    assert time.monotonic() - started < 2.0
    assert [(d.found_in, d.raw_text) for d in again.date_candidates] == [("date", "2024-01-02")]
    quoted_first = "---\ncreated: 2020-05-06\ncreated: '2021-07-08'\n---\nx\n"
    assert [d.raw_text for d in _parse(quoted_first).date_candidates] == ["2021-07-08"]


def test_front_matter_date_raw_text_leaves_out_anchor_and_tag__ING_160__DAT_003() -> None:
    """U17-R4: the raw text of a front matter date is the scalar as written, without the
    anchor or tag that may stand before it (the metadata step reads neither), and an alias gives
    the text of the value it names. Of two `date:` keys the text is the one YAML keeps, a later
    quoted or tagged value included (U17-R6 R-e)."""
    forms = {
        "date: &d 2024-01-02": "2024-01-02",
        "date: !!timestamp 2024-01-02": "2024-01-02",
        "date: &d !!timestamp 2024-01-02": "2024-01-02",
        "date: !!timestamp &d 2024-01-02": "2024-01-02",
        "base: &d 2023-05-06\ndate: *d": "2023-05-06",
        "date: &d\n  2024-01-02": "2024-01-02",
        "date: 1999-12-31\ndate: !!timestamp '2024-01-02'": "2024-01-02",
        'date: 1999-12-31\ndate: !!timestamp "2024-01-02"': "2024-01-02",
        "date: 1999-12-31\ndate: !!timestamp 2024-01-02 10:00:00": "2024-01-02 10:00:00",
    }
    for front, raw in forms.items():
        found = [
            (d.found_in, d.raw_text) for d in _parse(f"---\n{front}\n---\nx\n").date_candidates
        ]
        assert found == [("date", raw)], front


def test_front_matter_nesting_past_the_depth_limit_is_dropped__ING_103() -> None:
    """A front matter value nested deeper than `_MAX_DEPTH` (8) is dropped and counted; one at
    the limit is kept (U17-F5 g)."""
    at_limit = "[" * 8 + "1" + "]" * 8  # the scalar at depth 8
    too_deep = "[" * 9 + "1" + "]" * 9
    result = _parse(f"---\nkept: {at_limit}\ndeep: {too_deep}\ntitle: T\n---\nx\n")
    props = dict(result.properties)
    assert "kept" in props and "deep" not in props and props["title"] == "T"
    assert "front_matter_dropped=1" in result.warnings


# --- malformed and hostile front matter: a documented fallback, never a failure (ING-103) ----


def test_unclosed_front_matter_is_not_front_matter__ING_103() -> None:
    text = "---\ntitle: Not closed\n\nBody here.\n"
    result = _parse(text)
    assert not any(b.native.get("front_matter") for b in result.blocks)
    assert result.title is None and dict(result.properties) == {}
    assert result.text == text


@pytest.mark.parametrize(
    "front",
    ["title: [unclosed", "a: b: c", "- just\n- a list", "plain scalar", "\ttab: 1"],
)
def test_unreadable_front_matter_keeps_its_block_and_reports__ING_103__DAT_003(front: str) -> None:
    result = _parse(f"---\n{front}\n---\n# Heading\n")
    fm = result.blocks[0]
    assert fm.native == {"front_matter": True} and fm.text.startswith("---\n")
    assert result.title is None and result.author is None
    assert dict(result.properties) == {} and result.date_candidates == ()
    assert result.warnings == ("front_matter_unreadable",)
    assert [b.text for b in result.blocks[1:]] == ["Heading"]


def test_front_matter_alias_bomb_is_bounded__ING_103() -> None:
    """Nine levels of nine aliases would hold 387 million values if copied: the properties are
    JSON values, so a value that cannot be copied within a budget is dropped, and the document
    is still parsed (the front matter block is the file's text)."""
    lines = ["a0: &a0 [x, x, x, x, x, x, x, x, x]"]
    for i in range(1, 9):
        lines.append(f"a{i}: &a{i} [{', '.join([f'*a{i - 1}'] * 9)}]")
    lines.append("title: Survives")
    text = "---\n" + "\n".join(lines) + "\n---\n# Body\n"
    started = time.monotonic()
    result = _parse(text)
    assert time.monotonic() - started < 10
    props = dict(result.properties)
    assert props["title"] == "Survives" and result.title == "Survives"
    # The budget of one value is 10,000 nodes: a3 (7,381 nodes) is kept, a4 (66,430) is not.
    assert "a3" in props and all(f"a{i}" not in props for i in range(4, 9))
    assert any(w.startswith("front_matter_dropped=") for w in result.warnings)
    assert len(str(to_json(result))) < 2_000_000
    assert result.blocks[0].native == {"front_matter": True}


def test_front_matter_total_budget_is_bounded__ING_103() -> None:
    """Many values that each fit their own budget still share one: the first ones are kept, the
    rest dropped and counted, whatever the size of the file."""
    lines = ["a0: &a0 [x, x, x, x, x, x, x, x, x]"]
    for i in range(1, 4):
        lines.append(f"a{i}: &a{i} [{', '.join([f'*a{i - 1}'] * 9)}]")
    lines += [f"k{n}: *a3" for n in range(40)]
    result = _parse("---\n" + "\n".join(lines) + "\n---\nbody\n")
    props = dict(result.properties)
    kept = [n for n in range(40) if f"k{n}" in props]
    assert 5 <= len(kept) < 20 and kept == list(range(len(kept)))  # the first ones, in order
    assert f"front_matter_dropped={40 - len(kept)}" in result.warnings


def test_front_matter_values_are_json_safe__ING_101() -> None:
    text = (
        "---\n"
        "when: 2021-03-12\n"
        "at: 2021-03-12 10:30:00\n"
        "nan: .nan\n"
        "inf: -.inf\n"
        "bin: !!binary aGVsbG8=\n"
        "set: !!set {a, b}\n"
        "num: 12\n"
        "flag: true\n"
        "nothing: ~\n"
        "nested: {k: [1, 2, {z: 3}]}\n"
        "7: seven\n"
        "---\n"
        "x\n"
    )
    result = _parse(text)  # `to_json` inside raises for a value that is not JSON
    props = dict(result.properties)
    assert props["when"] == "2021-03-12" and props["at"] == "2021-03-12T10:30:00"
    assert props["num"] == 12 and props["flag"] is True and props["nothing"] is None
    assert props["nested"] == {"k": [1, 2, {"z": 3}]}
    assert props["7"] == "seven"
    for dropped in ("nan", "inf", "bin", "set"):
        assert dropped not in props
    assert "front_matter_dropped=4" in result.warnings


# --- line endings, encodings, determinism ----------------------------------------------------


def test_markdown_crlf_front_matter_and_blocks__DAT_126() -> None:
    text = "---\r\ntitle: T\r\n---\r\n# H\r\n\r\npara one\r\npara two\r\n"
    result = _parse(text)
    assert result.text == "---\ntitle: T\n---\n# H\n\npara one\npara two\n"
    assert result.title == "T"
    assert [b.text for b in result.blocks][1:] == ["H", "para one\npara two"]
    done = assemble(result)
    assert [(b.line_start, b.line_end) for b in done.blocks] == [(1, 3), (4, 4), (6, 7)]


def test_markdown_decodes_like_every_text_format__ING_104() -> None:
    result = _parse(b"\xef\xbb\xbf# Caf\xc3\xa9 \xff\n")  # a BOM, then a byte UTF-8 lacks
    assert result.text == "# Caf" + chr(0xE9) + " " + chr(0xFFFD) + "\n"  # the BOM is dropped
    assert result.warnings == ("decode_replaced=1",)


def test_markdown_is_deterministic__ING_105() -> None:
    assert to_json(_parse(DOC)) == to_json(_parse(DOC))


def test_markdown_nesting_beyond_the_library_limit_is_text__ING_103() -> None:
    """markdown-it stops at its nesting limit and leaves the rest as text: no exception."""
    text = ">" * 200 + " deep\n\n" + "- a\n" + "".join("  " * i + "- n\n" for i in range(1, 80))
    result = _parse(text)
    assert result.blocks and result.text == text


def test_markdown_a_block_of_each_kind_has_offsets__ING_110() -> None:
    result = _parse(DOC)
    for block in result.blocks:
        assert result.text[block.char_start : block.char_end] == block.text  # type: ignore[index]
        assert block.char_start is not None and block.char_end is not None
    starts = [b.char_start for b in result.blocks]
    assert starts == sorted(starts)  # document order


def test_unlisted_library_error_is_not_swallowed__ING_103(monkeypatch: pytest.MonkeyPatch) -> None:
    """Front matter reading maps an allow-list of what the YAML library raises for a bad
    document; any other error keeps its own type (the parse child answers `ING_PARSE_FAILED`)."""
    from frontmatter.default_handlers import YAMLHandler

    class Unexpected(RuntimeError):
        pass

    def boom(self: Any, fm: str, **kwargs: object) -> object:
        raise Unexpected("unlisted")

    monkeypatch.setattr(YAMLHandler, "load", boom)
    with pytest.raises(Unexpected):
        _parse("---\ntitle: T\n---\nx\n")
