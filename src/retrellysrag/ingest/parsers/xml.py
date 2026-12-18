"""The XML parser (spec 03 section 8.3 "JSON, YAML, XML"; ING-103, ING-110, ING-111; spec 01
DAT-126, section 7.2, section 7.4; spec 15 SEC-091; M1 P2 Task 19).

`ParseResult.text` is the decoded file text with `\\n` endings (DAT-126): the file is decoded as
ING-104 says, and `\\r\\n` and `\\r` become `\\n`. One `paragraph` block holds each child element of
the root, from its `<` to the `>` of its end tag, as the file's own characters (markup included);
its `heading_path` is the element's name as written (`x:book`) and `native` is `{"xml_line": n}`,
the file's 1-based line of the block's first character. Text the root holds between its children
(a run that is not white space, or a CDATA section) is a block of its own with the root's name as
path. A root with no child element is one block, the root element whole. Comments, instructions
and the prolog are in `text` and in no block. No title, author or date is given: nothing in the
data names one (DAT-003).

**How the offsets are found.** `lxml` parses the text first, with the options of SEC-091
(`ingest.parsers.safe_lxml`): it is the judge of well-formedness, entity amplification, depth
(256 levels) and every other limit, and a document it refuses is `ING_PARSE_FAILED`, `detail.cause`
`malformed_xml`. It gives no character offsets, so the children are then located by one linear
scan of the accepted text (`_scan_root`): the prolog (comments, instructions, a DOCTYPE with its
internal subset), the root's start tag, and the root's content token by token, skipping comments,
CDATA sections and instructions whole and reading a start tag with its quoted values (a `>` may
stand in one). The scan does not re-judge the document; it trusts that `lxml` accepted it. It
cannot disagree with `lxml` unnoticed: the names it finds must be the root's element children as
`lxml` lists them, else the offsets are not trusted and the document is `malformed_xml`.

Entities are never expanded: `text` is the file's, so an entity reference stands as written, and
`lxml` (`resolve_entities=False`) reads no file and opens no connection for one.
"""

from __future__ import annotations

import importlib.metadata
import re
from bisect import bisect_left
from dataclasses import dataclass

from retrellysrag.ingest.blocks import Block, ParseResult
from retrellysrag.ingest.decode import decode
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.parsers import safe_lxml
from retrellysrag.model.errors import make_error

__all__ = ["XmlParser", "create_parser"]

PARSER_REVISION = "1"  # the logic of this module; lxml's version is added to it
_SURROGATES = re.compile("[\ud800-\udfff]")
_XML_WHITE = " \t\n\r"
# A start tag: its name, then anything up to `>`, quoted values whole. Possessive throughout, so a
# tag costs its own length.
_START_TAG = re.compile(r"""<([^\s/>]++)(?:[^>"']++|"[^"]*+"|'[^']*+')*+>""")
# One token of a DOCTYPE's body: plain text, a quoted string, a comment, an instruction, or one
# of its brackets.
_DOCTYPE_TOKEN = re.compile(
    r"""[^"'<\[\]>]++|"[^"]*+"|'[^']*+'|<!--.*?-->|<\?.*?\?>|[<\[\]>]""", re.DOTALL
)


@dataclass(frozen=True)
class _Scan:
    """Where the root's content lies in the text."""

    root_name: str
    root_start: int
    root_end: int  # after the `>` of the root's end tag
    children: tuple[tuple[int, int, str], ...]  # (start, end, name) of each child element
    strays: tuple[tuple[int, int], ...]  # the root's own text: runs with something in them


def _skip_doctype(text: str, i: int) -> int:
    """The index after the DOCTYPE that begins at `i`, internal subset and all."""
    i += len("<!DOCTYPE")
    inside = False
    while True:
        match = _DOCTYPE_TOKEN.match(text, i)
        assert match is not None
        token = match.group()
        i = match.end()
        if token == "[":
            inside = True
        elif token == "]":
            inside = False
        elif token == ">" and not inside:
            return i


def _skip_prolog(text: str) -> int:
    """The index of the root's `<`: past white space, comments, instructions and the DOCTYPE."""
    i = 0
    while True:
        while text[i] in _XML_WHITE:
            i += 1
        if text.startswith("<?", i):
            i = text.index("?>", i + 2) + 2
        elif text.startswith("<!--", i):
            i = text.index("-->", i + 4) + 3
        elif text.startswith("<!DOCTYPE", i):
            i = _skip_doctype(text, i)
        else:
            return i


def _element_end(text: str, i: int) -> int:
    """The index after the end tag that closes the element whose start tag ends at `i`."""
    depth = 1
    while depth:
        j = text.index("<", i)
        if text.startswith("<!--", j):
            i = text.index("-->", j + 4) + 3
        elif text.startswith("<![CDATA[", j):
            i = text.index("]]>", j + 9) + 3
        elif text.startswith("<?", j):
            i = text.index("?>", j + 2) + 2
        elif text.startswith("</", j):
            i = text.index(">", j + 2) + 1
            depth -= 1
        else:
            tag = _START_TAG.match(text, j)
            assert tag is not None
            i = tag.end()
            if not tag.group().endswith("/>"):
                depth += 1
    return i


def _trimmed(text: str, start: int, end: int) -> tuple[int, int] | None:
    """The span of `text[start:end]` without its white space, or None when nothing is left."""
    piece = text[start:end]
    kept = piece.strip(_XML_WHITE)
    if not kept:
        return None
    lead = len(piece) - len(piece.lstrip(_XML_WHITE))
    return start + lead, start + lead + len(kept)


def _scan_root(text: str) -> _Scan:
    """Locate the root element and its children in `text`, which `lxml` has accepted."""
    start = _skip_prolog(text)
    tag = _START_TAG.match(text, start)
    assert tag is not None
    name = tag.group(1)
    if tag.group().endswith("/>"):
        return _Scan(name, start, tag.end(), (), ())
    children: list[tuple[int, int, str]] = []
    strays: list[tuple[int, int]] = []
    i = tag.end()
    while True:
        j = text.index("<", i)
        if j > i and (run := _trimmed(text, i, j)) is not None:
            strays.append(run)
        if text.startswith("<!--", j):
            i = text.index("-->", j + 4) + 3
        elif text.startswith("<![CDATA[", j):
            i = text.index("]]>", j + 9) + 3
            if text[j + 9 : i - 3].strip(_XML_WHITE):
                strays.append((j, i))
        elif text.startswith("<?", j):
            i = text.index("?>", j + 2) + 2
        elif text.startswith("</", j):
            return _Scan(name, start, text.index(">", j + 2) + 1, tuple(children), tuple(strays))
        else:
            child = _START_TAG.match(text, j)
            assert child is not None
            end = child.end()
            if not child.group().endswith("/>"):
                end = _element_end(text, end)
            children.append((j, end, child.group(1)))
            i = end


def _element_names(root: object) -> list[str]:
    """The names, as written, of the element children of the `lxml` element `root`."""
    names = []
    for child in root:  # type: ignore[attr-defined]
        tag = child.tag
        if isinstance(tag, str):
            local = tag.rsplit("}", 1)[-1]
            names.append(f"{child.prefix}:{local}" if child.prefix else local)
    return names


def _blocks(text: str, root: object) -> list[Block]:
    scan = _scan_root(text)
    if _element_names(root) != [name for _, _, name in scan.children]:
        raise make_error("ING_PARSE_FAILED", detail={"cause": "malformed_xml"})
    newlines = [m.start() for m in re.finditer("\n", text)]

    def block(start: int, end: int, name: str) -> Block:
        return Block(
            kind="paragraph",
            text=text[start:end],
            heading_path=(name,),
            char_start=start,
            char_end=end,
            native={"xml_line": bisect_left(newlines, start) + 1},
        )

    if not scan.children:
        return [block(scan.root_start, scan.root_end, scan.root_name)]
    spans = [(s, e, name) for s, e, name in scan.children]
    spans += [(s, e, scan.root_name) for s, e in scan.strays]
    return [block(s, e, name) for s, e, name in sorted(spans)]


@dataclass(frozen=True)
class XmlParser:
    name: str
    version: str

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        decoded, replaced = decode(data)
        text = _SURROGATES.sub("�", decoded).replace("\r\n", "\n").replace("\r", "\n")
        root = safe_lxml.parse_xml(text.encode("utf-8"), "utf-8")
        return ParseResult(
            blocks=tuple(_blocks(text, root)),
            text=text,
            capabilities=FORMATS["xml"].capabilities,
            warnings=(f"decode_replaced={replaced}",) if replaced else (),
        )


def create_parser(format_id: str) -> XmlParser:
    if format_id != "xml":
        raise LookupError(f"the xml module has no parser for {format_id!r}")
    return XmlParser("lxml", f"{PARSER_REVISION}+{importlib.metadata.version('lxml')}")
