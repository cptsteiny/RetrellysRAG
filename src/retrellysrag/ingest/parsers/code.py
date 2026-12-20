"""The code parser: `code:<language>` (spec 03 sections 8.3 and 12; ING-111, ING-113, ING-242,
ING-243, ING-245, ING-246; spec 01 DAT-103).

It runs in the parse child (ING-103) and imports `tree-sitter` and the grammar inside `parse`,
by a static import per bundled grammar (SEC-305). It returns:

* `text`: the decoded file (`ingest.decode`, ING-104) with `\\r\\n` and `\\r` turned into `\\n`,
  so line numbers are the file's (ING-111). Secrets are masked later, on this text (DAT-126).
* One **file block**: kind `code`, the whole text, the byte range of the file after its
  byte-order mark, `code_language`, and `native` with the language, the source `encoding` (the
  codec whose bytes the byte offsets count, or None), `units` (the number of unit blocks),
  `error_fraction` (the share of the file's bytes under error nodes, None when not parsed),
  `grammar` (`ok`, `missing`, or None when not tried) and `generated` (ING-245).
* One **unit block** per syntax-tree unit, after the file block and nested in it, in document
  order with each parent before its children (spec 03 section 12, step 2). The parser sends
  them as the file block's `native.unit_table` (`codechunk.unit_table`), offsets and no text,
  and the parent rebuilds the blocks (`codechunk.expand_units`), so the answer stays within a
  small multiple of the file (U18-F1). The table is written row by row while a cursor walks
  the syntax tree (`codechunk.UnitTableWriter`): no unit, member or child list of the whole
  file is built, so the parse holds the tree, the text and the table's columns (U17-T2). The
  units are:

  - at the root, the root's children: a **prelude** (the imports and statements before the
    first definition, its members as statement blocks when it has two or more), each
    **definition**, and each other **statement**. The root units tile the text: text outside
    every root unit that is not whitespace (a Java `;` before the first class, which no
    member takes; Ruby's `__END__` and its data, under no node) is a statement of its own
    (U18-F6). A unit's edges are never whitespace;
  - inside a definition, the members of its body (a class's methods, a function's statements)
    by the same rule, without a prelude, down to `MAX_NESTING` definitions deep
    (`codechunk.MAX_NESTING`, so the units nest at most `MAX_NESTING` + 1 deep, the bound
    `expand_units` holds the table to; U18-R2).

  Comments and decorators directly above a definition belong to it: a run of comment,
  decorator or attribute nodes, each starting its own line, the last ending on the line before
  the definition (or on its line) with no blank line inside the run. A token after a member
  (a `;` after a C `struct`) joins the member before it; a body's own closing delimiter does
  not. A unit block carries `symbol_path` (the names of the enclosing
  definitions and its own, joined by `.`; a statement takes its definition's, a prelude none),
  its exact byte range, and `native` with the language, `unit` (`prelude`, `definition` or
  `statement`) and, for a definition, `signature`: the character range from the definition's
  start (after its comments and decorators) through the opening of its body, that is up to the
  first member, without trailing whitespace; with no member, its first line.

Byte offsets (ING-113, DAT-103) count bytes of the original file in its encoding: the
byte-order mark, the `\\r\\n` folded into `\\n` and a multi-byte encoding are allowed for. The
codec is the one `ingest.decode.decode_with_codec` decoded the file with (the byte-order mark's,
else UTF-8, else `charset-normalizer`'s guess, the detector run once), and it is used only when
it decodes the bytes to exactly the decoded text and encodes that text back to exactly the
bytes; the byte of an offset is then the bytes of the lines before it plus its line's characters
before it, each encoded alone. A stateful 7-bit encoding (ISO-2022, UTF-7) is valid UTF-8 and so
is read as UTF-8 (ING-104), and a codec that writes a byte-order mark of its own fails the round
trip. Otherwise (a file whose undecodable bytes became U+FFFD) the unit blocks get no byte range
rather than a wrong one, `encoding` is None so no chunk edge inside the file is mapped either
(U18-F2), and the warning is `byte_offsets_unavailable`; the file block's range is exact in
every case.

The fallback cases leave the unit blocks out (ING-243, ING-246): a file with a line over
`GENERATED_LINE_CHARS` characters is not parsed and is flagged `generated`, with the warning
`generated`, for the caller to skip it (ING-245); a language with no grammar, or a grammar that
cannot be imported, gives the warning `grammar_missing=<language>` (the notice of ING-246 is
built from it by `ingest.codechunk`); nothing is ever downloaded. A file of more than
`SYNTAX_MAX_BYTES` (2 MiB `[CAL]`) bytes is not parsed with its grammar, whose tree would take
up to some 550 bytes a byte (owner, U17-T2): `grammar` and `error_fraction` stay null and the
warning is `syntax_too_large`; the grammar check comes first, so a missing grammar is still
reported. A file whose error nodes
cover too much of it keeps its units: `ingest.code.max_error_fraction` is the chunker's to apply
(`ingest.codechunk.chunk_code`), from `error_fraction`.

Errors: `ImportError` from a grammar or from `tree_sitter` means the grammar is missing. Any
other exception propagates, and the parse child answers `ING_PARSE_FAILED` (the document fails,
Task 16's boundary).
"""

from __future__ import annotations

import codecs
import re
from array import array
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any, Final

from retrellysrag.ingest.blocks import Block, ParseResult
from retrellysrag.ingest.codechunk import (
    GENERATED_LINE_CHARS,
    MAX_NESTING,
    NATIVE_ENCODING,
    NATIVE_ERROR_FRACTION,
    NATIVE_GENERATED,
    NATIVE_GRAMMAR,
    NATIVE_LANGUAGE,
    NATIVE_UNIT_TABLE,
    NATIVE_UNITS,
    SYNTAX_MAX_BYTES,
    UNIT_DEFINITION,
    UNIT_PRELUDE,
    UNIT_STATEMENT,
    WARNING_BYTES_UNAVAILABLE,
    WARNING_GENERATED,
    WARNING_SYNTAX_TOO_LARGE,
    UnitTableWriter,
    grammar_warning,
)
from retrellysrag.ingest.decode import decode_with_codec
from retrellysrag.ingest.formats import ParseOptions

__all__ = ["BUNDLED_LANGUAGES", "MAX_NESTING", "CodeParser", "create_parser"]

# The bundled grammars of spec 03 section 12, in the order of ING-117.
BUNDLED_LANGUAGES: Final = (
    "python", "javascript", "typescript", "tsx", "java", "c", "cpp", "csharp", "go", "rust",
    "ruby", "php", "bash", "sql", "kotlin",
)  # fmt: skip

_JS: Final = frozenset(
    {"function_declaration", "generator_function_declaration", "class_declaration",
     "method_definition"}
)  # fmt: skip
_TS: Final = _JS | {
    "abstract_class_declaration", "interface_declaration", "enum_declaration", "internal_module",
    "module",
}  # fmt: skip
_C: Final = frozenset({"function_definition", "struct_specifier", "union_specifier",
                       "enum_specifier"})  # fmt: skip
# The node types that are definitions (spec 03 section 12, step 3: function, method, class,
# interface, struct, impl), per language.
_DEFINITIONS: Final[dict[str, frozenset[str]]] = {
    "python": frozenset({"function_definition", "class_definition"}),
    "javascript": _JS,
    "typescript": _TS,
    "tsx": _TS,
    "java": frozenset({"class_declaration", "interface_declaration", "enum_declaration",
                       "record_declaration", "annotation_type_declaration", "method_declaration",
                       "constructor_declaration"}),
    "c": _C,
    "cpp": _C | {"class_specifier", "namespace_definition"},
    "csharp": frozenset({"class_declaration", "interface_declaration", "struct_declaration",
                         "record_declaration", "enum_declaration", "method_declaration",
                         "constructor_declaration", "namespace_declaration"}),
    "go": frozenset({"function_declaration", "method_declaration", "type_declaration"}),
    "rust": frozenset({"function_item", "impl_item", "struct_item", "trait_item", "enum_item",
                       "mod_item", "union_item"}),
    "ruby": frozenset({"method", "singleton_method", "class", "module", "singleton_class"}),
    "php": frozenset({"function_definition", "class_declaration", "method_declaration",
                      "interface_declaration", "trait_declaration", "enum_declaration"}),
    "bash": frozenset({"function_definition"}),
    "sql": frozenset(),
    "kotlin": frozenset({"function_declaration", "class_declaration", "object_declaration",
                         "companion_object"}),
}  # fmt: skip
# Nodes that wrap one definition: the field that holds it (None: its first named child that is
# a definition). The wrapper is the unit; the definition gives the name and the body.
_WRAPPERS: Final[dict[str, str | None]] = {
    "decorated_definition": "definition",  # Python: decorators, then the definition
    "export_statement": "declaration",  # JavaScript, TypeScript
    "template_declaration": None,  # C++
    "expression_statement": None,  # TypeScript: `namespace N { ... }`
}
# Body nodes found when a definition has no `body` field, and bodies that only wrap a list.
_BODIES: Final = frozenset(
    {"class_body", "function_body", "enum_class_body", "block", "declaration_list",
     "field_declaration_list", "statement_block", "compound_statement", "body_statement",
     "interface_body", "enum_body", "interface_type"}
)  # fmt: skip
_LISTS: Final = frozenset({"statement_list", "block", "statements"})
_LEADS: Final = frozenset({"decorator", "attribute_item"})  # with every `*comment*` node

# UTF-32 LE's mark begins with UTF-16 LE's, so the longer marks are tried first.
_BOMS: Final = (
    codecs.BOM_UTF32_LE,
    codecs.BOM_UTF32_BE,
    codecs.BOM_UTF8,
    codecs.BOM_UTF16_LE,
    codecs.BOM_UTF16_BE,
)
_BREAK = re.compile(r"\r\n|\r|\n")


def _grammar(language: str) -> Callable[[], object] | None:
    """The grammar's language function, or None when the language has no bundled grammar.
    Raises `ImportError` when the grammar's module cannot be imported. A static import per
    grammar (SEC-305: no import by computed name outside `engine/`)."""
    match language:
        case "python":
            import tree_sitter_python as g

            return g.language
        case "javascript":
            import tree_sitter_javascript as g

            return g.language
        case "typescript":
            import tree_sitter_typescript as g

            return g.language_typescript
        case "tsx":
            import tree_sitter_typescript as g

            return g.language_tsx
        case "java":
            import tree_sitter_java as g

            return g.language
        case "c":
            import tree_sitter_c as g

            return g.language
        case "cpp":
            import tree_sitter_cpp as g

            return g.language
        case "csharp":
            import tree_sitter_c_sharp as g

            return g.language
        case "go":
            import tree_sitter_go as g

            return g.language
        case "rust":
            import tree_sitter_rust as g

            return g.language
        case "ruby":
            import tree_sitter_ruby as g

            return g.language
        case "php":
            import tree_sitter_php as g

            return g.language_php
        case "bash":
            import tree_sitter_bash as g

            return g.language
        case "sql":
            import tree_sitter_sql as g

            return g.language
        case "kotlin":
            import tree_sitter_kotlin as g

            return g.language
    return None


# --- bytes of the original file ------------------------------------------------------------------


def _bom_length(data: bytes) -> int:
    return next((len(bom) for bom in _BOMS if data.startswith(bom)), 0)


def _source_codec(data: bytes, raw: str, bom: int, codec: str) -> str | None:
    """The codec whose bytes the offsets count: `codec`, the one `ingest.decode` chose, when it
    decodes the body to exactly `raw` and encodes `raw` back to exactly the body. None when it
    does not (see the module docstring)."""
    body = data[bom:]
    try:
        name = codecs.lookup(codec).name
        if body.decode(codec, errors="replace") == raw and raw.encode(codec) == body:
            return name
    except (UnicodeError, LookupError):
        pass
    return None


class _ByteMap:
    """The original byte of each offset of the normalized text: the bytes of the lines before
    it (each with its own line break, one or two characters in the file) and of its own line's
    characters before it, in `codec`."""

    def __init__(self, raw: str, codec: str, bom: int) -> None:
        self._raw = raw
        self._codec = codec
        self._norm_starts = array("q", [0])  # arrays, not lists of ints: 8 bytes a line (U17-T2)
        self._raw_starts = array("q", [0])
        self._bytes = array("q", [bom])
        pos_raw = pos_norm = 0
        at = bom
        for m in _BREAK.finditer(raw):
            at += len(raw[pos_raw : m.end()].encode(codec))
            pos_norm += m.start() - pos_raw + 1
            pos_raw = m.end()
            self._norm_starts.append(pos_norm)
            self._raw_starts.append(pos_raw)
            self._bytes.append(at)

    def byte_of(self, offset: int) -> int:
        line = bisect_right(self._norm_starts, offset) - 1
        start = self._raw_starts[line]
        column = offset - self._norm_starts[line]
        return self._bytes[line] + len(self._raw[start : start + column].encode(self._codec))


class _Chars:
    """The character of each byte offset of the text's UTF-8 (what `tree-sitter` counts)."""

    def __init__(self, text: str) -> None:
        self._ascii = text.isascii()
        if not self._ascii:
            ends = array("q", [0])
            total = 0
            for ch in text:
                total += len(ch.encode("utf-8"))
                ends.append(total)
            self._ends = ends

    def of(self, byte: int) -> int:
        return byte if self._ascii else bisect_left(self._ends, byte)


# --- units ---------------------------------------------------------------------------------------


@dataclass(slots=True)
class _Event:
    """One unit of a container, as `units` finds it: a statement (`inner` None) or a definition
    (`member` and `inner` set: its row and its members are written by `write`)."""

    start: int
    end: int
    member: _Member | None = None
    inner: Any = None


@dataclass
class _Member:
    node: Any
    start: int  # characters, extended over the tokens after it
    end: int


class _Builder:
    """Writes the units of a syntax tree as rows of a unit table, in document order with each
    parent before its children, while it walks the tree: no unit, member or child list of the
    whole file is held, only the table's columns, one container's open run of comments and the
    root's statements before its first definition (as two arrays of offsets) (U17-T2)."""

    def __init__(
        self,
        text: str,
        language: str,
        chars: _Chars,
        writer: UnitTableWriter,
        byte_map: _ByteMap | None,
    ) -> None:
        self.text = text
        self.definitions = _DEFINITIONS.get(language, frozenset())
        self.chars = chars
        self.writer = writer
        self.byte_map = byte_map

    def row(
        self,
        kind: str,
        start: int,
        end: int,
        symbol: str | None,
        signature: tuple[int, int] | None = None,
    ) -> None:
        bm = self.byte_map
        self.writer.add(
            kind,
            start,
            end,
            symbol,
            signature,
            None if bm is None else bm.byte_of(start),
            None if bm is None else bm.byte_of(end),
        )

    def span(self, node: Any) -> tuple[int, int]:
        return self.chars.of(node.start_byte), self.chars.of(node.end_byte)

    def definition(self, node: Any) -> Any | None:
        """The definition `node` is or wraps, else None."""
        if node.type in self.definitions:
            return node
        if node.type not in _WRAPPERS:
            return None
        name = _WRAPPERS[node.type]
        inner = node.child_by_field_name(name) if name else None
        if inner is None and name is None:
            inner = next((c for c in node.named_children if c.type in self.definitions), None)
        return inner if inner is not None and inner.type in self.definitions else None

    def name(self, node: Any) -> str | None:
        if node.type == "impl_item":
            found = node.child_by_field_name("type")
        else:
            found = node.child_by_field_name("name")
        if found is None:
            declarator = node.child_by_field_name("declarator")  # C and C++ functions
            while declarator is not None:
                inner = declarator.child_by_field_name("declarator")
                if inner is None:
                    break
                declarator = inner
            found = declarator
        if found is None:
            spec = next((c for c in node.named_children if c.type == "type_spec"), None)
            found = spec.child_by_field_name("name") if spec is not None else None
        if found is None:
            return None
        s, e = self.span(found)
        return " ".join(self.text[s:e].split()) or None

    def body(self, node: Any) -> Any | None:
        found = node.child_by_field_name("body")
        if found is None:
            queue = list(node.named_children)
            for _ in range(3):  # Go: type_declaration > type_spec > struct_type > fields
                found = next((c for c in queue if c.type in _BODIES), None)
                if found is not None:
                    break
                queue = [g for c in queue for g in c.named_children]
        while found is not None:
            named = found.named_children
            if len(named) == 1 and named[0].type in _LISTS and named[0].type != found.type:
                found = named[0]
            else:
                break
        return found

    def trimmed(self, node: Any) -> tuple[int, int]:
        """The node's character span without whitespace at its edges (a C `#include` node holds
        its line break; a chunk has no whitespace at its edges, DAT-010)."""
        s, e = self.span(node)
        while s < e and self.text[s].isspace():
            s += 1
        while e > s and self.text[e - 1].isspace():
            e -= 1
        return s, e

    def members(self, container: Any, *, delimited: bool) -> Iterator[_Member]:
        """The named children of `container`, each extended over the tokens that follow it (a
        `;`); a delimited body's last token (its closing delimiter) is left out, and so is a
        token before the first named child (in the root, `write_root` makes it a statement).
        A child of no width or of whitespace alone (an empty command, a missing node) is no
        member. Read with a cursor, one child at a time: a member is given once the next named
        child or the end shows where it stops, so no list of the children is built (U17-T2)."""
        cursor = container.walk()
        if not cursor.goto_first_child():
            return
        held: _Member | None = None
        token_end: int | None = None  # a token after `held`, applied once a child follows it
        while True:
            child = cursor.node
            if held is not None and token_end is not None:  # that token was not the last child
                held.end = token_end
                token_end = None
            s, e = self.trimmed(child)
            if s != e:
                if child.is_named:
                    if held is not None:
                        yield held
                    held = _Member(child, s, e)
                elif held is not None:
                    token_end = e
            if not cursor.goto_next_sibling():
                break
        if held is None:
            return
        if token_end is not None and not delimited:
            held.end = token_end
        yield held

    def _starts_line(self, start: int) -> bool:
        line = self.text.rfind("\n", 0, start) + 1
        return not self.text[line:start].strip()

    def _lead(self, member: _Member) -> bool:
        kind = member.node.type
        return ("comment" in kind or kind in _LEADS) and self._starts_line(member.start)

    def units(self, members: Iterator[_Member], depth: int) -> Iterator[_Event]:
        """The units of one container's members (step 2): leads join the definition below.
        Leads are held as one run whose lines touch; a lead after a gap ends the run before it,
        whose leads can then join no definition and are statements."""
        starts: array[int] = array("q")  # the open run of leads
        ends: array[int] = array("q")
        last_row = -2  # the end row of the run's last lead

        def run() -> Iterator[_Event]:
            for s, e in zip(starts, ends, strict=True):
                yield _Event(s, e)

        for m in members:
            if self._lead(m):
                if starts and last_row < m.node.start_point.row - 1:
                    yield from run()
                    del starts[:], ends[:]
                starts.append(m.start)
                ends.append(m.end)
                last_row = m.node.end_point.row
                continue
            inner = self.definition(m.node) if depth < MAX_NESTING else None
            start = m.start
            if inner is not None and starts and last_row >= m.node.start_point.row - 1:
                start = starts[0]
            else:
                yield from run()
            del starts[:], ends[:]
            if inner is None:
                yield _Event(start, m.end)
            else:
                yield _Event(start, m.end, m, inner)
        yield from run()

    def write(self, events: Iterator[_Event], path: str | None, depth: int) -> None:
        """Write one container's units, each definition followed by its own."""
        for event in events:
            if event.inner is None:
                self.row(UNIT_STATEMENT, event.start, event.end, path)
            else:
                self.write_definition(event, path, depth)

    def write_definition(self, event: _Event, path: str | None, depth: int) -> None:
        member, inner = event.member, event.inner
        assert member is not None
        name = self.name(inner)
        symbol = name if path is None else (path if name is None else f"{path}.{name}")
        sig_start = self.span(inner)[0] if member.node.type == "decorated_definition" else None
        if sig_start is None:
            sig_start = member.start
        body = self.body(inner)
        # The signature runs up to the first member of the body, where the first unit starts.
        first = None if body is None else next(self.members(body, delimited=True), None)
        if first is not None:
            sig_end = first.start
        else:
            line_end = self.text.find("\n", sig_start, member.end)
            sig_end = member.end if line_end < 0 else line_end
        sig_end = sig_start + len(self.text[sig_start:sig_end].rstrip())
        signature = (sig_start, sig_end) if sig_end > sig_start else None
        self.row(UNIT_DEFINITION, event.start, member.end, symbol, signature)
        if first is not None:
            members = self.members(body, delimited=True)
            self.write(self.units(members, depth + 1), symbol, depth + 1)

    def write_root(self, root: Any) -> None:
        """The root's units, tiling the text (U18-F6): text outside every unit that is not
        whitespace (a leading token no member takes, Ruby's `__END__` and the data after it)
        is a statement of its own, so every character but whitespace is in a root unit. The
        statements before the first definition are the prelude: they are held (as offsets)
        until that definition or the end, then written after the prelude's row, when there
        are two or more."""
        text = self.text
        starts: array[int] = array("q")  # the prelude's statements
        ends: array[int] = array("q")
        defined = False

        def statement(s: int, e: int) -> None:
            if defined:
                self.row(UNIT_STATEMENT, s, e, None)
            else:
                starts.append(s)
                ends.append(e)

        def prelude() -> None:
            if not starts:
                return
            self.row(UNIT_PRELUDE, starts[0], ends[-1], None)
            if len(starts) > 1:
                for s, e in zip(starts, ends, strict=True):
                    self.row(UNIT_STATEMENT, s, e, None)
            del starts[:], ends[:]

        at = 0
        events = self.units(self.members(root, delimited=False), 0)
        while True:
            event = next(events, None)
            stop = len(text) if event is None else event.start
            s, e = at, stop
            while s < e and text[s].isspace():
                s += 1
            while e > s and text[e - 1].isspace():
                e -= 1
            if s < e:
                statement(s, e)
            if event is None:
                break
            if event.inner is None:
                statement(event.start, event.end)
            else:
                if not defined:
                    prelude()
                    defined = True
                self.write_definition(event, None, 0)
            at = max(at, event.end)
        prelude()


def _error_fraction(root: Any, total: int) -> float:
    """The share of the bytes under error nodes (spec 03 section 12, step 1)."""
    if total == 0:
        return 0.0
    covered = 0
    stack = [root]
    while stack:
        node = stack.pop()
        if node.is_error:
            covered += node.end_byte - node.start_byte
            continue
        if node.has_error:
            stack.extend(node.children)
    return covered / total


def _has_long_line(text: str) -> bool:
    """Whether a line of `text` is over `GENERATED_LINE_CHARS` characters (ING-245), found
    without a list of the lines."""
    at = 0
    while True:
        stop = text.find("\n", at)
        if (len(text) if stop < 0 else stop) - at > GENERATED_LINE_CHARS:
            return True
        if stop < 0:
            return False
        at = stop + 1


def _write_units(
    tree_sitter: Any,
    grammar: Callable[[], object],
    text: str,
    language: str,
    writer: UnitTableWriter,
    byte_map: _ByteMap | None,
) -> float:
    """Parse `text` with `grammar`, write its units to `writer` and give the error fraction. The
    tree is freed when this returns, before the file block is made."""
    encoded = text.encode("utf-8")
    parser = tree_sitter.Parser(tree_sitter.Language(grammar()))
    root = parser.parse(encoded).root_node
    fraction = _error_fraction(root, len(encoded))
    _Builder(text, language, _Chars(text), writer, byte_map).write_root(root)
    return fraction


# --- the parser ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class CodeParser:
    language: str
    name: str = "code"
    version: str = "2"  # 2: files over SYNTAX_MAX_BYTES take the fallback (U17-T2)

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        raw, replaced, decoded_as = decode_with_codec(data)
        text = raw.replace("\r\n", "\n").replace("\r", "\n")
        warnings: list[str] = [f"decode_replaced={replaced}"] if replaced else []
        if not text:
            return ParseResult(blocks=(), text=text, capabilities=frozenset({"has_char_offsets"}))
        bom = _bom_length(data)
        codec = _source_codec(data, raw, bom, decoded_as)
        if codec is None:
            warnings.append(WARNING_BYTES_UNAVAILABLE)
        native: dict[str, object] = {
            NATIVE_LANGUAGE: self.language,
            NATIVE_ENCODING: codec,
            NATIVE_UNITS: 0,
            NATIVE_ERROR_FRACTION: None,
            NATIVE_GRAMMAR: None,
            NATIVE_GENERATED: False,
        }
        writer = UnitTableWriter()
        if _has_long_line(text):
            native[NATIVE_GENERATED] = True  # ING-245: not parsed; the caller skips the file
            warnings.append(WARNING_GENERATED)
        else:
            try:
                import tree_sitter

                grammar = _grammar(self.language)
            except ImportError:
                grammar = None
            if grammar is None:
                native[NATIVE_GRAMMAR] = "missing"  # ING-246: the fallback, nothing downloaded
                warnings.append(grammar_warning(self.language))
            elif len(data) > SYNTAX_MAX_BYTES:  # the fallback: its tree is too large (U17-T2)
                warnings.append(WARNING_SYNTAX_TOO_LARGE)
            else:
                native[NATIVE_GRAMMAR] = "ok"
                byte_map = None if codec is None else _ByteMap(raw, codec, bom)
                native[NATIVE_ERROR_FRACTION] = _write_units(
                    tree_sitter, grammar, text, self.language, writer, byte_map
                )
        native[NATIVE_UNITS] = len(writer)
        if len(writer):
            native[NATIVE_UNIT_TABLE] = writer.table()  # the parent rebuilds the unit blocks
        blocks = [
            Block(
                "code",
                text,
                char_start=0,
                char_end=len(text),
                byte_start=bom,
                byte_end=len(data),
                code_language=self.language,
                native=native,
            )
        ]
        return ParseResult(
            blocks=tuple(blocks),
            text=text,
            capabilities=frozenset({"has_char_offsets"}),
            warnings=tuple(warnings),
        )


def create_parser(format_id: str) -> CodeParser:
    return CodeParser(format_id.partition(":")[2])
