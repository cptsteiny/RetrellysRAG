"""The XML parser (M1 P2 Task 19; spec 03 section 8.3 "JSON, YAML, XML", ING-103, ING-111; spec 01
DAT-003, DAT-126, section 7.2; spec 15 SEC-091).

Each fixture is a list of lines written with the file's own line ending, so the expected line of
a block comes from the fixture, not from the parser.
"""

from __future__ import annotations

import codecs
from pathlib import Path

import pytest

from retrellysrag.ingest.assemble import assemble
from retrellysrag.ingest.blocks import ParseResult, from_json, to_json
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.parse_pool import ParsePool
from retrellysrag.ingest.parsers import parser_for
from retrellysrag.model.errors import RagError
from tests.support.timing import PARSE_GENEROUS_TIMEOUT_S

ENDINGS = {"lf": "\n", "crlf": "\r\n", "cr": "\r"}


def _parse(data: bytes | str, **settings: object) -> ParseResult:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    options = ParseOptions(settings=settings)
    result = parser_for("xml", options).parse(raw, options)
    assert from_json(to_json(result)) == result
    return result


def _fails(data: bytes | str) -> RagError:
    with pytest.raises(RagError) as caught:
        _parse(data)
    assert caught.value.code == "ING_PARSE_FAILED"
    return caught.value


def _cause(error: RagError) -> object:
    assert error.detail is not None
    return error.detail["cause"]


# Lines of a file whose prolog and root hold every form that can hide a `<` or a `>`: a comment,
# a CDATA section, a processing instruction, an entity declaration and an attribute value.
LINES = (
    '<?xml version="1.0" encoding="utf-8"?>',  # 1
    "<!-- prolog <fake id='prolog-comment'/> -->",  # 2
    "<!DOCTYPE catalog [",  # 3
    '  <!ENTITY note "a > b <c/>">',  # 4
    "  <!-- inside the subset <fake/> -->",  # 5
    "]>",  # 6
    "<?pi <fake id='pi'/> ?>",  # 7
    '<catalog xmlns:x="urn:x" title="a > b">',  # 8
    "  <!-- <book id='in-comment'/> -->",  # 9
    '  <book id="1" note="x > y">',  # 10
    "    <title>First &amp; &note;</title>",  # 11
    "  </book>",  # 12
    "  <![CDATA[ stray <book id='cdata'/> ]]>",  # 13
    "  <x:book id='2'",  # 14
    '          flag="1">Multi',  # 15
    "line<!-- </x:book> --><![CDATA[</x:book>]]><?p </x:book> ?></x:book>",  # 16
    "  <empty/>",  # 17
    '  <book id="3"><book id="nested"/></book>',  # 18
    "  trailing words",  # 19
    "</catalog>",  # 20
)
# (heading_path, a marker the block holds, first line, last line) in file order.
BLOCKS = [
    (("book",), 'id="1"', 10, 12),
    (("catalog",), "id='cdata'", 13, 13),
    (("x:book",), "id='2'", 14, 16),
    (("empty",), "<empty/>", 17, 17),
    (("book",), 'id="3"', 18, 18),
    (("catalog",), "trailing words", 19, 19),
]


def _file(ending: str) -> str:
    return ending.join(LINES) + ending


@pytest.mark.parametrize("ending", sorted(ENDINGS))
def test_xml_blocks_per_root_child_with_line__DAT_126(ending: str) -> None:
    raw = _file(ENDINGS[ending])
    result = _parse(raw)
    # The extracted text is the decoded file text with `\n` endings (ING-111, DAT-126).
    assert result.text == "\n".join(LINES) + "\n"
    assert result.capabilities == FORMATS["xml"].capabilities
    assert [b.heading_path for b in result.blocks] == [path for path, *_ in BLOCKS]
    done = assemble(result)
    assert done.text == result.text
    for block, (_, marker, first, last) in zip(done.blocks, BLOCKS, strict=True):
        assert marker in block.text
        # The block is the file's own characters, and its lines are the file's lines.
        assert done.text[block.char_start : block.char_end] == block.text
        assert (block.line_start, block.line_end) == (first, last)
        assert block.native == {"xml_line": first}
        assert block.kind == "paragraph"
        assert block.page_start is None
    # A block is a whole child element (or a run of the root's own text), nothing of a comment,
    # an instruction or the prolog.
    texts = [b.text for b in done.blocks]
    assert texts[0].startswith('<book id="1"') and texts[0].endswith("</book>")
    assert texts[2] == (
        "<x:book id='2'\n          flag=\"1\">Multi\n"
        "line<!-- </x:book> --><![CDATA[</x:book>]]><?p </x:book> ?></x:book>"
    )
    assert texts[3] == "<empty/>"
    assert texts[4] == '<book id="3"><book id="nested"/></book>'
    assert texts[5] == "trailing words"
    joined = "\n".join(texts)
    for absent in ("prolog-comment", "id='pi'", "in-comment", "<fake"):
        assert absent not in joined
    # No title, author or date: nothing in the data names one (DAT-003).
    assert (result.title, result.author, result.date_candidates) == (None, None, ())


def test_xml_blocks_are_the_roots_element_children_in_order__DAT_126() -> None:
    """The blocks and the element children `lxml` finds in the same file agree, on documents
    whose comments, CDATA, instructions and quoted `>` could mislead a scan."""
    from lxml import etree

    documents = [
        "<r><a/><b>x</b><c><d/></c></r>",
        '<r a=">"><a b="&lt;>"/><!-- <z/> --><b>x</b></r>',
        "<r><![CDATA[<a/>]]><a/>text<?pi <a/>?><b/></r>",
        '<!DOCTYPE r [<!ENTITY e "<a/>"><!-- <a/> -->]><r><a>&e;</a><b/></r>',
        "<r\n  xmlns:p='urn:p'><p:a\n/><p:b q='1'>t</p:b></r>",
        "<r>\n<a>1</a>\n<a>2</a>\n<a>3</a>\n</r>",
        "<r><a><a><a/></a></a><a/></r>",
        "<r><a x='1'/><a x=\"2\"/></r>",
    ]
    for doc in documents:
        root = etree.fromstring(doc.encode("utf-8"))
        names = []
        for child in root:
            if isinstance(child.tag, str):
                names.append(
                    f"{child.prefix}:{etree.QName(child).localname}" if child.prefix else child.tag
                )
        result = _parse(doc)
        got = [b.heading_path[0] for b in result.blocks if b.heading_path != (root.tag,)]
        assert got == names, doc
        for block in result.blocks:
            assert block.char_start is not None and block.char_end is not None
            assert result.text is not None
            assert result.text[block.char_start : block.char_end] == block.text


def test_xml_root_without_element_children_is_one_block__DAT_126() -> None:
    for doc, text in [("<r>just words</r>", "<r>just words</r>"), ("<r/>", "<r/>")]:
        result = _parse(doc)
        assert [(b.heading_path, b.text) for b in result.blocks] == [(("r",), text)]
        assert result.blocks[0].native == {"xml_line": 1}
    assert _parse("<r>\n  \n</r>\n").blocks[0].text == "<r>\n  \n</r>"


def test_xml_a_scan_that_disagrees_with_the_parser_is_a_failure__DAT_126(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The offsets come from a scan of the text that the parser has already accepted; a scan
    that finds a different number of children than `lxml` did is not trusted."""
    from retrellysrag.ingest.parsers import xml

    doc = "<r><a/><b/><c/></r>"
    assert len(_parse(doc).blocks) == 3
    real = xml._scan_root

    def lossy(text: str) -> object:
        scan = real(text)
        return type(scan)(**{**scan.__dict__, "children": scan.children[:-1]})

    monkeypatch.setattr(xml, "_scan_root", lossy)
    assert _cause(_fails(doc)) == "malformed_xml"


def test_xml_bytes_decode_as_ingestion_decodes__ING_111() -> None:
    doc = '<?xml version="1.0" encoding="UTF-8"?>\n<r>\n<a>naïve café ☕</a>\n</r>\n'
    expect = doc
    for data in (
        codecs.BOM_UTF8 + doc.encode("utf-8"),
        doc.encode("utf-16"),
        doc.replace("UTF-8", "UTF-16").encode("utf-16"),
    ):
        result = _parse(data)
        assert result.text is not None
        assert result.text.replace("UTF-16", "UTF-8") == expect
        assert [b.text for b in result.blocks] == ["<a>naïve café ☕</a>"]
        assert result.blocks[0].native == {"xml_line": 3}


def test_xml_lone_surrogate_from_a_decoder_is_replaced__ING_111(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from retrellysrag.ingest.parsers import xml

    monkeypatch.setattr(xml, "decode", lambda data: ("<r><a>a\ud800b</a></r>", 0))
    result = _parse("<r/>")
    assert result.text == "<r><a>a\ufffdb</a></r>"
    assert [b.text for b in result.blocks] == ["<a>a\ufffdb</a>"]


# --- SEC-091 -------------------------------------------------------------------------------------


def test_xml_billion_laughs_and_external_entity_inert__SEC_091(tmp_path: Path) -> None:
    # The file an entity names is not well-formed XML on its own: were it read and parsed as the
    # entity's content, the document would fail. It stays unread, and the output is the input.
    secret = tmp_path / "secret.txt"
    secret.write_text("FILE-MARKER-XYZ <unclosed", encoding="utf-8")
    xxe = (
        f'<!DOCTYPE r [<!ENTITY xxe SYSTEM "{secret.as_uri()}">]><r><a>start &xxe; end</a><b/></r>'
    )
    assert "SYSTEM" in xxe
    result = _parse(xxe)
    assert result.text == xxe
    assert "FILE-MARKER-XYZ" not in "".join(b.text for b in result.blocks)
    assert [b.heading_path for b in result.blocks] == [("a",), ("b",)]
    missing = xxe.replace(secret.as_uri(), (tmp_path / "absent.txt").as_uri())
    assert [b.heading_path for b in _parse(missing).blocks] == [("a",), ("b",)]
    # Nested entities: ten levels of ten references are 10**10 characters.
    levels = '<!ENTITY l0 "AAAAAAAAAA">' + "".join(
        f'<!ENTITY l{i} "{f"&l{i - 1};" * 10}">' for i in range(1, 10)
    )
    laughs = f"<!DOCTYPE r [{levels}]><r><a>&l9;</a></r>"
    try:
        result = _parse(laughs)
    except RagError as error:
        assert error.code == "ING_PARSE_FAILED"
    else:
        assert result.text == laughs  # inert: no expansion beyond the input


# --- ING-103: damaged and hostile inputs ----------------------------------------------------------


def test_malformed_xml_is_a_parse_failure__ING_103() -> None:
    cases = {
        "truncated": b"<r><a>text</a><b",
        "mismatched": b"<r><a>text</b></r>",
        "two roots": b"<r/><s/>",
        "empty": b"",
        "blank": b"  \n",
        "undefined entity": b"<r><a>&nbsp;</a></r>",
        "text only": b"just text",
        "control character": b"<r>\x01</r>",
        "unclosed comment": b"<r><!-- never closed</r>",
    }
    for name, data in cases.items():
        assert _cause(_fails(data)) == "malformed_xml", name


def test_xml_deep_nesting_and_many_attributes_are_bounded__ING_103() -> None:
    deep = "<r>" + "<a>" * 200 + "x" + "</a>" * 200 + "</r>"
    assert [b.heading_path for b in _parse(deep).blocks] == [("a",)]
    # libxml2 stops at 256 levels without the huge-tree option, and so does the parse.
    too_deep = "<r>" + "<a>" * 300 + "x" + "</a>" * 300 + "</r>"
    assert _cause(_fails(too_deep)) == "malformed_xml"
    many = "<r><a " + " ".join(f'k{i}="1"' for i in range(100_000)) + "/></r>"
    assert len(_parse(many).blocks) == 1
    wide = "<r>" + "<a/>" * 10_000 + "</r>"
    assert len(_parse(wide).blocks) == 10_000


@pytest.mark.slow
def test_xml_parses_in_the_real_pool_child__ING_103(tmp_path: Path) -> None:
    good = tmp_path / "data.xml"
    good.write_text(_file("\n"), encoding="utf-8")
    levels = '<!ENTITY l0 "AAAAAAAAAA">' + "".join(
        f'<!ENTITY l{i} "{f"&l{i - 1};" * 10}">' for i in range(1, 10)
    )
    bomb = tmp_path / "laughs.xml"
    bomb.write_text(f"<!DOCTYPE r [{levels}]><r><a>&l9;</a></r>", encoding="utf-8")
    pool = ParsePool(workers=1, timeout_s=PARSE_GENEROUS_TIMEOUT_S, work_dir=tmp_path / "work")
    try:
        got = pool.parse("xml", good, ParseOptions())
        assert to_json(got) == to_json(_parse(_file("\n")))
        try:
            result = pool.parse("xml", bomb, ParseOptions())
        except RagError as error:
            assert error.code == "ING_PARSE_FAILED"
        else:
            assert result.text is not None and len(result.text) < 1000
        assert pool.parse("xml", good, ParseOptions()).blocks == got.blocks
    finally:
        pool.close()
