"""The one place the HTML, EPUB and XML parsers build an `lxml` parser (spec 15 SEC-091; spec 03
ING-103; M1 P2 Task 19).

`lxml` is imported inside each function, never at module level: the parent reads a parser's name
and version without loading it (`ingest.parsers`).

**XML** (`xml_parser`, `parse_xml`): `resolve_entities=False` (an entity reference stays a node:
no external file is read and nothing expands), `no_network=True`, `load_dtd=False` and
`huge_tree=False` (libxml2's limits stay: 256 levels, a 10 MB text node, an amplification factor
for entities). A document that breaks a limit raises `XMLSyntaxError`, which is `ING_PARSE_FAILED`
with `detail.cause` `malformed_xml`; so is a billion-laughs file (libxml2 stops it at its
amplification factor even with entities unresolved).

**HTML** (`html_parser`, `parse_html`): `HTMLParser` takes `no_network=True` and `huge_tree=False`
(it has no entity or DTD option: it never loads a DTD or an external entity, and an internal
subset is not read). It recovers from bad markup by design, so two things the XML parser would
refuse are refused here:

- libxml2 answers a limit (nesting past 255 levels, a text node past 10 MB) by stopping the parse
  and keeping the tree so far, which would be a silently cut document. A parse whose error log
  holds `ERR_RESOURCE_LIMIT` is `ING_PARSE_FAILED`, `detail.cause` `resource_limit`.
- libxml2's HTML parser takes time quadratic in the attributes of one tag (measured: 10,000
  attributes 0.07 s, 100,000 attributes 14 s, so a megabyte-sized tag would outlast the parse
  limit). A start tag with more than `MAX_ATTRIBUTES` attributes is refused before `lxml` sees the
  page: `detail.cause` `too_many_attributes`. The check is a linear scan with possessive
  quantifiers, one attempt per `<` that opens a tag. It reads attributes as HTML does (a name, then
  an optional `=` value in quotes or bare, with or without white space between them); a form it
  counts differently from libxml2 only lets a hostile tag through to the parse limit
  (`ING_PARSE_TIMEOUT`), never past it.

`MAX_ATTRIBUTES` (1,000 `[CAL]`) is far above any page (a tag with 100 attributes is already
unusual) and costs the HTML parser under a millisecond.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from retrellysrag.model.errors import RagError, make_error

if TYPE_CHECKING:
    from lxml.etree import _Element as Element

__all__ = [
    "MAX_ATTRIBUTES",
    "html_parser",
    "lxml_version",
    "parse_html",
    "parse_xml",
    "xml_parser",
]

MAX_ATTRIBUTES = 1000  # [CAL] ING-103: the most attributes one start tag may have

# `<name` then at least MAX_ATTRIBUTES+1 attribute-like items. Every quantifier is possessive, so
# the match never backtracks into an item and one attempt costs the length of its tag.
_ATTRIBUTE_BOMB = re.compile(
    r"""<[A-Za-z][^\s/>]*+(?:\s*+[^\s"'<>/=]++(?:\s*+=\s*+(?:"[^"]*+"|'[^']*+'|[^\s"'<>]*+))?+)"""
    + f"{{{MAX_ATTRIBUTES + 1}}}"
)


def _failed(cause: str) -> RagError:
    return make_error("ING_PARSE_FAILED", detail={"cause": cause})


def lxml_version() -> str:
    """The installed `lxml`'s version, which enters the parsers' versions (ING-045)."""
    import importlib.metadata

    return importlib.metadata.version("lxml")


def xml_parser(encoding: str | None = None) -> object:
    """An XML parser with the options of SEC-091. `encoding` overrides the document's own
    declaration (the parsers decode first, as ING-104 says)."""
    from lxml import etree

    return etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        huge_tree=False,
        encoding=encoding,
    )


def html_parser() -> object:
    """An HTML parser with the options of SEC-091 that `HTMLParser` has, for UTF-8 bytes."""
    from lxml import etree

    return etree.HTMLParser(no_network=True, huge_tree=False, encoding="utf-8")


def parse_xml(data: bytes, encoding: str | None = None) -> Element:
    """The root of the well-formed XML in `data`. Any document `lxml` refuses (malformed, too deep,
    a text node too long, an entity expansion too large) is `ING_PARSE_FAILED`, `malformed_xml`;
    any other exception propagates."""
    from lxml import etree

    try:
        return etree.fromstring(data, xml_parser(encoding))  # type: ignore[arg-type]
    except etree.XMLSyntaxError:
        raise _failed("malformed_xml") from None


def parse_html(text: str) -> Element | None:
    """The root of the HTML in `text`, or None when it holds no markup or text at all. See the
    module docstring for the two refusals."""
    from lxml import etree

    if _ATTRIBUTE_BOMB.search(text) is not None:
        raise _failed("too_many_attributes")
    parser = html_parser()
    try:
        root = etree.fromstring(text.encode("utf-8", "replace"), parser)  # type: ignore[arg-type]
    except etree.XMLSyntaxError:
        raise _failed("malformed_xml") from None
    for entry in parser.error_log:  # type: ignore[attr-defined]
        if entry.type == etree.ErrorTypes.ERR_RESOURCE_LIMIT:
            raise _failed("resource_limit")
    return root
