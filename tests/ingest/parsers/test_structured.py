"""The JSON and YAML parsers (M1 P2 Task 20; spec 03 section 8.3 "JSON, YAML, XML", ING-103,
ING-110, ING-111; spec 01 DAT-126, section 7.2, section 7.4).

One block per top-level key (a mapping), per element (an array or a sequence), or one for a
root scalar; the block holds the file's own characters, from the key to the end of its value, and
its `heading_path` is the key. `native` names the JSON pointer of the block, or the mark (line and
column in the file) and document number of a YAML block.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from retrellysrag.ingest.assemble import assemble
from retrellysrag.ingest.blocks import ParseResult, from_json, to_json
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.ingest.parse_pool import ParsePool
from retrellysrag.ingest.parsers import parser_for
from retrellysrag.model.errors import RagError
from tests.support.timing import PARSE_GENEROUS_TIMEOUT_S

U = "\\" + "u"  # a backslash and `u`, kept apart so no tool reads the pair as an escape


def _parse(format_id: str, data: str | bytes) -> ParseResult:
    raw = data.encode() if isinstance(data, str) else data
    options = ParseOptions()
    result = parser_for(format_id, options).parse(raw, options)
    assert from_json(to_json(result)) == result
    # The parse child writes UTF-8 without escapes (`parse_child._encode`): every text encodes.
    json.dumps(to_json(result), ensure_ascii=False).encode("utf-8")
    done = assemble(result)  # every block's offsets hold its text
    assert done.text == result.text
    return result


def _fails(format_id: str, data: str | bytes) -> RagError:
    with pytest.raises(RagError) as caught:
        _parse(format_id, data)
    assert caught.value.code == "ING_PARSE_FAILED"
    return caught.value


def _cause(error: RagError) -> object:
    assert error.detail is not None
    return error.detail["cause"]


JSON_DOC = (
    "{\n"
    '  "name": "Ada",\n'
    '  "tags": ["x", "y"],\n'
    '  "nested": {"k": [1, 2, {"z": null}]},\n'
    '  "a/b": 1,\n'
    '  "m~n": 2,\n'
    '  "empty": {},\n'
    '  "' + U + '00e9\U0001f600": "u"\n'
    "}\n"
)


def test_json_yaml_blocks_per_key_with_pointer_and_mark__DAT_126() -> None:
    result = _parse("json", JSON_DOC)
    assert result.text == JSON_DOC
    assert [(b.kind, b.text, b.heading_path) for b in result.blocks] == [
        ("paragraph", '"name": "Ada"', ("name",)),
        ("paragraph", '"tags": ["x", "y"]', ("tags",)),
        ("paragraph", '"nested": {"k": [1, 2, {"z": null}]}', ("nested",)),
        ("paragraph", '"a/b": 1', ("a/b",)),
        ("paragraph", '"m~n": 2', ("m~n",)),
        ("paragraph", '"empty": {}', ("empty",)),
        ("paragraph", '"' + U + '00e9\U0001f600": "u"', ("\u00e9\U0001f600",)),
    ]
    # RFC 6901: `~` is `~0` and `/` is `~1`.
    assert [b.native for b in result.blocks] == [
        {"json_pointer": "/name"},
        {"json_pointer": "/tags"},
        {"json_pointer": "/nested"},
        {"json_pointer": "/a~1b"},
        {"json_pointer": "/m~0n"},
        {"json_pointer": "/empty"},
        {"json_pointer": "/\u00e9\U0001f600"},
    ]
    for block in result.blocks:
        assert result.text[block.char_start : block.char_end] == block.text  # type: ignore[index]
        assert block.source_kind == "native_structure" and block.level is None
    done = assemble(result)
    assert [(b.line_start, b.line_end) for b in done.blocks] == [(i, i) for i in range(2, 9)]
    assert result.capabilities == {"has_char_offsets", "has_headings"}
    assert result.warnings == () and result.parse_status == "ok"
    # Nothing in the data names a title, an author or a date (DAT-003).
    assert result.title is None and result.author is None and result.date_candidates == ()
    assert dict(result.properties) == {}


def test_json_array_elements_and_scalars__DAT_126() -> None:
    result = _parse("json", ' [ {"a":1} ,\n 2, "s" , [3] ]\n')
    assert [(b.text, b.heading_path, b.native) for b in result.blocks] == [
        ('{"a":1}', (), {"json_pointer": "/0"}),
        ("2", (), {"json_pointer": "/1"}),
        ('"s"', (), {"json_pointer": "/2"}),
        ("[3]", (), {"json_pointer": "/3"}),
    ]
    scalar = _parse("json", "  42 \n")
    assert [(b.text, b.native) for b in scalar.blocks] == [("42", {"json_pointer": ""})]
    for doc in ("{}", " [ ] ", "{ }\n"):
        empty = _parse("json", doc)
        assert empty.blocks == () and empty.text == doc.replace("\r\n", "\n")


def test_json_duplicate_keys_each_have_a_block__DAT_126() -> None:
    result = _parse("json", '{"a": 1, "a": 2}')
    assert [b.text for b in result.blocks] == ['"a": 1', '"a": 2']
    assert [b.native for b in result.blocks] == [{"json_pointer": "/a"}] * 2


@pytest.mark.parametrize(
    "data",
    [
        "",
        "   \n",
        '{"a": }',
        '{"a": 1,}',
        '{"a" 1}',
        '{"a"x 5}',
        '{"a": 1',
        "[1, 2",
        '{"a": 1} x',
        "{'a': 1}",
        "nul",
        '{1: "a"}',
        '["a",]',
        '{"a": 1}{"b": 2}',
    ],
)
def test_invalid_json_is_a_parse_failure__ING_103(data: str) -> None:
    error = _fails("json", data)
    assert _cause(error) == "malformed_json"
    assert error.detail is not None
    assert isinstance(error.detail["line"], int) and isinstance(error.detail["column"], int)
    if data.strip():
        assert data not in str(error)  # the message never carries the file's text


def test_json_nesting_beyond_the_recursion_limit_is_a_parse_failure__ING_103() -> None:
    error = _fails("json", "[" * 100_000 + "]" * 100_000)
    assert _cause(error) == "too_deep"
    error = _fails("json", '{"a": ' + "[" * 100_000 + "]" * 100_000 + "}")
    assert _cause(error) == "too_deep"


# --- YAML ------------------------------------------------------------------------------------

YAML_DOC = """# a comment
name: Ada
tags:
  - x
  - y
nested:
  k: [1, 2]
empty:
block: |
  line one
  line two

"quoted key": 'v'
base: &b {x: 1}
use: *b
"""


def test_yaml_blocks_per_key_with_mark__DAT_126() -> None:
    result = _parse("yaml", YAML_DOC)
    assert result.text == YAML_DOC
    assert [(b.kind, b.text, b.heading_path) for b in result.blocks] == [
        ("paragraph", "name: Ada", ("name",)),
        ("paragraph", "tags:\n  - x\n  - y", ("tags",)),
        ("paragraph", "nested:\n  k: [1, 2]", ("nested",)),
        ("paragraph", "empty:", ("empty",)),
        ("paragraph", "block: |\n  line one\n  line two", ("block",)),
        ("paragraph", "\"quoted key\": 'v'", ("quoted key",)),
        ("paragraph", "base: &b {x: 1}", ("base",)),
        ("paragraph", "use: *b", ("use",)),
    ]
    assert [b.native for b in result.blocks] == [
        {"yaml_mark": {"line": line, "column": 1}, "yaml_document": 0}
        for line in (2, 3, 6, 8, 9, 13, 14, 15)
    ]
    for block in result.blocks:
        assert result.text[block.char_start : block.char_end] == block.text  # type: ignore[index]
    done = assemble(result)
    assert [(b.line_start, b.line_end) for b in done.blocks] == [
        (2, 2),
        (3, 5),
        (6, 7),
        (8, 8),
        (9, 11),
        (13, 13),
        (14, 14),
        (15, 15),
    ]
    assert [b.native["yaml_mark"]["line"] for b in done.blocks] == [  # type: ignore[index]
        b.line_start for b in done.blocks
    ]
    assert result.capabilities == {"has_char_offsets", "has_headings"}
    assert result.title is None and result.author is None and dict(result.properties) == {}


def test_yaml_marks_count_the_files_lines_and_code_points__DAT_126() -> None:
    """A line separator YAML 1.1 knows (U+0085, U+2028) is not a line of the file (DAT-101), and
    an astral character is one code point."""
    text = "a: \U0001f600\u2028x\nb: \u0085y\nc: 2\n"
    result = _parse("yaml", text)
    assert [(b.heading_path, b.native["yaml_mark"]) for b in result.blocks] == [  # type: ignore[index]
        (("a",), {"line": 1, "column": 1}),
        (("b",), {"line": 2, "column": 1}),
        (("c",), {"line": 3, "column": 1}),
    ]
    c = result.blocks[2]
    assert text[c.char_start : c.char_end] == "c: 2"
    assert assemble(result).blocks[2].line_start == 3


def test_yaml_documents_sequences_and_scalars__DAT_126() -> None:
    multi = _parse("yaml", "a: 1\n---\nb: 2\nc: 3\n...\n---\n- one\n- k: v\n---\njust text\n")
    assert [
        (b.text, b.heading_path, b.native["yaml_document"], b.native["yaml_mark"]["line"])  # type: ignore[index]
        for b in multi.blocks
    ] == [
        ("a: 1", ("a",), 0, 1),
        ("b: 2", ("b",), 1, 3),
        ("c: 3", ("c",), 1, 4),
        ("one", (), 2, 7),
        ("k: v", (), 2, 8),
        ("just text", (), 3, 10),
    ]
    only_comments = _parse("yaml", "# nothing here\n\n")
    assert only_comments.blocks == () and only_comments.text == "# nothing here\n\n"
    assert _parse("yaml", "").blocks == ()
    assert _parse("yaml", "{}\n").blocks == ()


def test_yaml_complex_key_has_a_block_without_a_key_path__DAT_126() -> None:
    result = _parse("yaml", "? [a, b]\n: v\nplain: 1\n")
    assert [b.heading_path for b in result.blocks] == [(), ("plain",)]


def test_yaml_alias_items_and_keys_keep_exact_offsets__DAT_126() -> None:
    """A node an alias names has the marks of its anchor, before the alias: the block is read
    from the file's text after the previous block, never from the anchor's place."""
    seq = _parse("yaml", "- &b {x: 1}\n- *b\n- *b   \n- tail\n")
    assert [b.text for b in seq.blocks] == ["&b {x: 1}", "- *b", "- *b", "tail"]
    assert [b.native["yaml_mark"]["line"] for b in seq.blocks] == [1, 2, 3, 4]  # type: ignore[index]
    keyed = _parse("yaml", "&k key: 1\n*k : 2\nlast: 3\n")
    assert [(b.text, b.heading_path) for b in keyed.blocks] == [
        ("&k key: 1", ("key",)),
        ("*k : 2", ()),
        ("last: 3", ("last",)),
    ]


def test_yaml_alias_after_a_comment_starts_at_the_alias__DAT_126() -> None:
    """A comment line between the previous block and an alias item or key is not part of the
    alias's block: the block starts at the alias (U17-F5 h)."""
    seq = _parse("yaml", "- &b one\n# a note\n  # another\n- *b\n")
    assert [b.text for b in seq.blocks] == ["&b one", "- *b"]
    assert seq.blocks[1].native["yaml_mark"] == {"line": 4, "column": 1}
    keyed = _parse("yaml", "&k key: 1\n# about the alias key\n*k : 2\n")
    assert [(b.text, b.heading_path) for b in keyed.blocks] == [
        ("&k key: 1", ("key",)),
        ("*k : 2", ()),
    ]


def test_json_huge_number_is_read__ING_103() -> None:
    """JSON allows any number of digits: a number past Python's integer-string limit is read
    (no number is built), never a `ValueError` (U17-F14)."""
    digits = "7" * 5000
    for data, pointer in (
        (f'{{"a": {digits}, "b": [-{digits}.5e{digits}]}}', ["/a", "/b"]),
        (f"[{digits}, 1]", ["/0", "/1"]),
        (digits, [""]),
    ):
        result = _parse("json", data)
        assert [b.native["json_pointer"] for b in result.blocks] == pointer
    assert _parse("json", f'{{"a": {digits}}}').blocks[0].text == f'"a": {digits}'


def test_yaml_tags_are_never_constructed__SEC_305() -> None:
    """A tag that would run code in a loader that builds objects is only text here."""
    text = "x: !!python/object/apply:os.system [echo hi]\ny: !!python/name:os.getcwd ''\nz: 1\n"
    result = _parse("yaml", text)
    assert [b.text for b in result.blocks] == [
        "x: !!python/object/apply:os.system [echo hi]",
        "y: !!python/name:os.getcwd ''",
        "z: 1",
    ]


@pytest.mark.parametrize(
    "data",
    [
        "a: [1, 2\n",
        "a: *undefined\n",
        "a: b: c\n",
        "a:\n\t- x\n",
        "a: \x07\n",
        "a: 1\n  b: 2\n",
        "---\na: 1\n---\n[\n",
        "a: &x 1\nc: [*x, *y]\n",
        "%YAML 9.9\n---\na: 1\n",
    ],
)
def test_invalid_yaml_is_a_parse_failure__ING_103(data: str) -> None:
    assert _cause(_fails("yaml", data)) == "malformed_yaml"


def test_yaml_nesting_beyond_the_recursion_limit_is_a_parse_failure__ING_103() -> None:
    error = _fails("yaml", "a: " + "[" * 100_000 + "]" * 100_000 + "\n")
    assert _cause(error) == "too_deep"


def _bomb(levels: int) -> str:
    lines = ["a0: &a0 [x, x, x, x, x, x, x, x, x]"]
    for i in range(1, levels):
        lines.append(f"a{i}: &a{i} [{', '.join([f'*a{i - 1}'] * 9)}]")
    return "\n".join(lines) + "\n"


def test_yaml_alias_bomb_is_read_without_expansion__ING_103() -> None:
    """Twelve levels of nine aliases hold 9**12 values if copied. The parser reads the document's
    nodes and never builds its values, so the answer stays the size of the file."""
    text = _bomb(12)
    started = time.monotonic()
    result = _parse("yaml", text)
    assert time.monotonic() - started < 10
    assert [b.heading_path for b in result.blocks] == [(f"a{i}",) for i in range(12)]
    assert sum(len(b.text) for b in result.blocks) < len(text)
    assert len(json.dumps(to_json(result))) < 100_000


def test_yaml_values_are_never_constructed__ING_103(monkeypatch: pytest.MonkeyPatch) -> None:
    """The safety rests on one fact: no node becomes a Python value (a tag is not run, an alias is
    not copied). A constructor that is called at all is a fault."""
    from ruamel.yaml.constructor import BaseConstructor

    def refuse(*args: object, **kwargs: object) -> object:
        raise AssertionError("a YAML value was constructed")

    monkeypatch.setattr(BaseConstructor, "construct_object", refuse)
    monkeypatch.setattr(BaseConstructor, "construct_document", refuse)
    result = _parse("yaml", _bomb(12) + "t: !!python/object/apply:os.system [echo hi]\n")
    assert len(result.blocks) == 13


@pytest.mark.slow
def test_alias_bomb_and_hostile_files_stay_inside_the_child__ING_103(tmp_path: Path) -> None:
    """The bomb, a deeply nested file and a file the library refuses each end as a result or as
    that document's failure in the real parse child; the child serves the next file."""
    pool = ParsePool(workers=1, timeout_s=PARSE_GENEROUS_TIMEOUT_S, work_dir=tmp_path / "work")
    try:
        bomb = tmp_path / "bomb.yaml"
        bomb.write_text(_bomb(12))
        got = pool.parse("yaml", bomb, ParseOptions())
        assert len(got.blocks) == 12
        for name, body in (
            ("deep.yaml", "a: " + "[" * 100_000 + "]" * 100_000 + "\n"),
            ("deep.json", "[" * 100_000 + "]" * 100_000),
            ("bad.yaml", "a: *undefined\n"),
        ):
            path = tmp_path / name
            path.write_text(body)
            with pytest.raises(RagError) as caught:
                pool.parse(name.rsplit(".", 1)[1], path, ParseOptions())
            assert caught.value.code == "ING_PARSE_FAILED", name
        again = tmp_path / "ok.yaml"
        again.write_text("a: 1\n")
        assert pool.parse("yaml", again, ParseOptions()).blocks
    finally:
        pool.close()


def test_unlisted_library_error_is_not_swallowed__ING_103(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each classifier maps an allow-list of what its library raises for a damaged file; any other
    error keeps its own type (the parse child then answers `ING_PARSE_FAILED`)."""
    from ruamel.yaml import YAML

    class Unexpected(RuntimeError):
        pass

    def boom(*args: object, **kwargs: object) -> object:
        raise Unexpected("unlisted")

    monkeypatch.setattr(json.JSONDecoder, "raw_decode", boom)
    with pytest.raises(Unexpected):
        _parse("json", '{"a": 1}')
    monkeypatch.setattr(YAML, "compose_all", boom)
    with pytest.raises(Unexpected):
        _parse("yaml", "a: 1\n")


def test_structured_parsers_are_deterministic__ING_105() -> None:
    assert to_json(_parse("json", JSON_DOC)) == to_json(_parse("json", JSON_DOC))
    assert to_json(_parse("yaml", YAML_DOC)) == to_json(_parse("yaml", YAML_DOC))


def test_lone_surrogates_in_keys_are_replaced__ING_101() -> None:
    """A key's escape can make a lone surrogate, which cannot be written as UTF-8; the block's
    text is the file's characters (the escape as written), so it holds none."""
    escape = "\\" + "ud800"
    for format_id, text in (
        ("json", '{"k' + escape + '": 1}'),
        ("yaml", '"k' + escape + '": 1\n'),
    ):
        result = _parse(format_id, text)
        assert result.blocks[0].heading_path == ("k\ufffd",), format_id
        assert result.blocks[0].text == '"k' + escape + '": 1', format_id
