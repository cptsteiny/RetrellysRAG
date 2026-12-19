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
- libxml2's HTML parser takes time quadratic in the attributes of one start tag (measured: 10,000
  attributes 0.07 s, 100,000 attributes 14 s, so a megabyte-sized tag would outlast the parse
  limit; an end tag's attributes cost nothing). Before `lxml` sees the page, one linear scan
  (`check_start_tags`) reads it as libxml2 2.14's tokenizer does (HTML5's, with libxml2's choice
  of raw-text elements), and refuses a start tag with more than `MAX_ATTRIBUTES` attributes
  (`detail.cause` `too_many_attributes`), and, as a backstop that no unforeseen separator
  escapes, one with more than `MAX_START_TAG_CHARS` characters after its `<` outside its quoted
  values. The scan must never read text as a tag nor a tag as text, or a quote in that text
  would hide a real tag (U17-R3). It reads:

  * a start or end tag: a name runs to HTML5 white space (tab, line feed, form feed, carriage
    return, space; not a vertical tab or a no-break space), `/` or `>`; an attribute name runs to
    white space, `/`, `>` or `=` (a quote or a `<` is part of a name, and a name may start with
    `=`); `/` and white space separate attributes; a value follows `=` in quotes (a quote left
    open runs to the end of the page) or bare up to white space or `>`. End tags are read the
    same way (their quoted values hide what they hold) and not counted;
  * a comment from `<!--` to `-->` or `--!>`, or `<!-->` and `<!--->` at once; a doctype, a
    CDATA section, `<?...` and `</` followed by neither a letter nor `>` to the first `>`;
  * after a start tag not closed by `/>`, the body of `script`, `style`, `xmp`, `iframe`,
    `noembed`, `noframes`, `textarea` and `title` as text up to `</name` (any case) and white
    space, `/` or `>`; a `script` body by HTML5's escape states (`<!--`, an inner `<script>`
    and `-->`); everything after `plaintext` as text.

  Every quantifier is possessive and the scan never enters a tag twice, so its cost is linear
  in the page.

`MAX_ATTRIBUTES` (1,000 `[CAL]`) is far above any page (a tag with 100 attributes is already
unusual) and costs the HTML parser under a millisecond. `MAX_START_TAG_CHARS` (16,384 `[CAL]`)
holds about 8,000 one-letter attributes at most (about 0.04 s in the parser); a bare (unquoted)
value longer than that, such as an unquoted `data:` URI, is refused with it (U17-F8).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from retrellysrag.model.errors import RagError, make_error

if TYPE_CHECKING:
    from lxml.etree import _Element as Element

__all__ = [
    "MAX_ATTRIBUTES",
    "MAX_START_TAG_CHARS",
    "check_start_tags",
    "html_parser",
    "lxml_version",
    "parse_html",
    "parse_xml",
    "xml_parser",
]

MAX_ATTRIBUTES = 1000  # [CAL] ING-103: the most attributes one start tag may have
# [CAL] ING-103 (U17-F8): the most characters a start tag may have after its `<`, outside its
# quoted values (the backstop of the attribute count).
MAX_START_TAG_CHARS = 16_384

_WS = "\t\n\f\r "  # HTML5's white space; Python's `\s` holds more
_SEP = rf"[{_WS}/]"
# A start tag as libxml2 2.14's tokenizer reads it (module docstring).
_OPEN = rf"<[A-Za-z][^{_WS}/>]*+"
_NAME = rf"(?:=[^{_WS}/>=]*+|[^{_WS}/>=]++)"
_VALUE = rf"""(?:[{_WS}]*+=[{_WS}]*+(?:"[^"]*+(?:"|\Z)|'[^']*+(?:'|\Z)|[^{_WS}>]*+))?+"""
_ITEM = rf"{_SEP}*+{_NAME}{_VALUE}"
_ITEMS = rf"(?:{_ITEM})*+"
# More than MAX_ATTRIBUTES items.
_TOO_MANY = rf"{_OPEN}(?:{_ITEM}){{{MAX_ATTRIBUTES + 1}}}"
# More than MAX_START_TAG_CHARS characters outside quoted values: each unit is one character,
# after any quoted values (`="..."`, which count nothing).
_UNIT = rf"""(?:=[{_WS}]*+(?:"[^"]*+"|'[^']*+'))*+(?:[^>=]|=(?![{_WS}]*+["']))"""
_TOO_LONG = rf"<[A-Za-z]{_UNIT}{{{MAX_START_TAG_CHARS}}}"
_OVER_LIMITS = re.compile(rf"{_TOO_MANY}|{_TOO_LONG}")


def _ascii_any_case(word: str) -> str:
    """`word` matched in any ASCII case (`re.IGNORECASE` would also match `ſ` for `s`)."""
    return "".join(f"[{c.lower()}{c.upper()}]" for c in word)


# The elements whose body libxml2 2.14 reads as text (checked in every context, foreign content
# included); `plaintext` has no end.
_RAW_TEXT = ("script", "style", "xmp", "iframe", "noembed", "noframes", "textarea", "title")
_RAW_NAME = "|".join(_ascii_any_case(name) for name in (*_RAW_TEXT, "plaintext"))
_RAW_OPEN = rf"<(?:{_RAW_NAME})(?![^{_WS}/>])"
_RAW_START = re.compile(_RAW_OPEN)
_RAW_TAG = re.compile(rf"{_OPEN}{_ITEMS}(?P<tail>{_SEP}*+)(?P<close>>?)")
_RAW_END = {name: re.compile(rf"</{_ascii_any_case(name)}(?=[{_WS}/>])") for name in _RAW_TEXT}
# The page up to the first start tag that breaks a limit or opens a raw-text element: text, a
# `<` that opens nothing, a comment, a doctype or bogus comment, an end tag, or a start tag
# within the limits.
_COMMENT = r"<!--(?:>|->|(?:[^-]++|-(?!-!?>))*+(?:--!?>)?+)"
_BOGUS = r"<(?:!(?!--)|\?|/(?![A-Za-z>]))[^>]*+>?"
_END_TAG = rf"</(?:>|[A-Za-z][^{_WS}/>]*+{_ITEMS}{_SEP}*+>?)"
_START_TAG = rf"(?!{_RAW_OPEN})(?!{_TOO_MANY})(?!{_TOO_LONG}){_OPEN}{_ITEMS}{_SEP}*+>?"
_PLAIN = re.compile(rf"(?:[^<]++|<(?![A-Za-z!/?])|{_COMMENT}|{_BOGUS}|{_END_TAG}|{_START_TAG})*+")
_DELIMITERS = frozenset(_WS + "/>")
_SCRIPT_STEP = re.compile(r"[-<]")
_DASHES = re.compile(r"-++")
_LETTERS = re.compile(r"[A-Za-z]*+")


def _failed(cause: str) -> RagError:
    return make_error("ING_PARSE_FAILED", detail={"cause": cause})


def lxml_version() -> str:
    """The installed `lxml`'s version, which enters the parsers' versions (ING-045), or
    `unknown` when its package record cannot be read (ING-105)."""
    import importlib.metadata

    try:
        return importlib.metadata.version("lxml")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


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


def _letters(text: str, at: int) -> tuple[str, bool, int]:
    """The ASCII letters from `at` in lower case, whether a delimiter (white space, `/`, `>`)
    follows them, and where they end."""
    end = _LETTERS.match(text, at).end()  # type: ignore[union-attr]
    return text[at:end].lower(), end < len(text) and text[end] in _DELIMITERS, end


def _script_end(text: str, pos: int) -> int:
    """Where the `script` body that starts at `pos` ends (the `<` of its `</script`), or the
    end of the page: HTML5's script data states, the escaped and double-escaped ones included."""
    n = len(text)
    escaped = double = False
    while True:
        if not escaped:  # script data: `</script` ends it, `<!--` escapes it
            at = text.find("<", pos)
            if at < 0:
                return n
            if text.startswith("</", at):
                name, delimited, _ = _letters(text, at + 2)
                if name == "script" and delimited:
                    return at
                pos = at + 2
            elif text.startswith("<!--", at):
                escaped, pos = True, at + 2  # at the dashes: `-->` returns to script data
            else:
                pos = at + 1
            continue
        step = _SCRIPT_STEP.search(text, pos)
        if step is None:
            return n
        at = step.start()
        if text[at] == "-":  # two dashes or more, then `>`: back to script data
            end = _DASHES.match(text, at).end()  # type: ignore[union-attr]
            if end - at >= 2 and end < n and text[end] == ">":
                escaped = double = False
                end += 1
            pos = end
            continue
        if text.startswith("</", at):
            name, delimited, end = _letters(text, at + 2)
            if name == "script" and delimited and not double:
                return at  # the escaped body's end tag
            if name == "script" and delimited:
                double = False  # the inner script's end tag: escaped again
            pos = end + 1 if delimited else max(end, at + 2)
            continue
        name, delimited, end = _letters(text, at + 1)
        if not double and name and delimited:
            double = name == "script"  # an inner `<script>` double-escapes the body
            pos = end + 1
        else:
            pos = max(end, at + 1)


def check_start_tags(text: str) -> None:
    """Refuse a page with a start tag past `MAX_ATTRIBUTES` attributes or `MAX_START_TAG_CHARS`
    characters, reading the page as libxml2's tokenizer does (module docstring); linear in the
    page. Raises `RagError` `ING_PARSE_FAILED`, `too_many_attributes`."""
    n = len(text)
    pos = 0
    while True:
        pos = _PLAIN.match(text, pos).end()  # type: ignore[union-attr]
        if pos >= n:
            return
        # A start tag the plain pass did not take: over a limit, or a raw-text element.
        if _OVER_LIMITS.match(text, pos) or not _RAW_START.match(text, pos):
            raise _failed("too_many_attributes")
        tag = _RAW_TAG.match(text, pos)
        assert tag is not None  # `<` and a letter always open a tag
        name = _letters(text, pos + 1)[0]
        pos = tag.end()
        if not tag["close"] or tag["tail"].endswith("/"):
            continue  # no body: the tag runs to the end of the page, or `/>` closed it
        if name == "plaintext":
            return
        if name == "script":
            pos = _script_end(text, pos)
        else:
            end = _RAW_END[name].search(text, pos)
            pos = n if end is None else end.start()


def parse_html(text: str) -> Element | None:
    """The root of the HTML in `text`, or None when it holds no markup or text at all. See the
    module docstring for the two refusals."""
    from lxml import etree

    check_start_tags(text)
    parser = html_parser()
    try:
        root = etree.fromstring(text.encode("utf-8", "replace"), parser)  # type: ignore[arg-type]
    except etree.XMLSyntaxError:
        raise _failed("malformed_xml") from None
    for entry in parser.error_log:  # type: ignore[attr-defined]
        if entry.type == etree.ErrorTypes.ERR_RESOURCE_LIMIT:
            raise _failed("resource_limit")
    return root
