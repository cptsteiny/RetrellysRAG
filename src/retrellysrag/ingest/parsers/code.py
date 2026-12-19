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
  small multiple of the file (U18-F1). The units are:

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
built from it by `ingest.codechunk`); nothing is ever downloaded. A file whose error nodes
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
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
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
    UNIT_DEFINITION,
    UNIT_PRELUDE,
    UNIT_STATEMENT,
    WARNING_BYTES_UNAVAILABLE,
    WARNING_GENERATED,
    UnitRow,
    grammar_warning,
    unit_table,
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
        self._norm_starts = [0]
        self._raw_starts = [0]
        self._bytes = [bom]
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


@dataclass
class _Unit:
    kind: str
    start: int
    end: int
    symbol: str | None
    signature: tuple[int, int] | None = None
    children: list[_Unit] = field(default_factory=list)


@dataclass
class _Member:
    node: Any
    start: int  # characters, extended over the tokens after it
    end: int


class _Builder:
    def __init__(self, text: str, language: str, chars: _Chars) -> None:
        self.text = text
        self.definitions = _DEFINITIONS.get(language, frozenset())
        self.chars = chars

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

    def members(self, container: Any, *, delimited: bool) -> list[_Member]:
        """The named children of `container`, each extended over the tokens that follow it (a
        `;`); a delimited body's last token (its closing delimiter) is left out, and so is a
        token before the first named child (in the root, `root_units` makes it a statement).
        A child of no width or of whitespace alone (an empty command, a missing node) is no
        member."""
        out: list[_Member] = []
        children = container.children
        for i, child in enumerate(children):
            s, e = self.trimmed(child)
            if s == e:
                continue
            if child.is_named:
                out.append(_Member(child, s, e))
            elif out and not (delimited and i == len(children) - 1):
                out[-1].end = e
        return out

    def _starts_line(self, start: int) -> bool:
        line = self.text.rfind("\n", 0, start) + 1
        return not self.text[line:start].strip()

    def _lead(self, member: _Member) -> bool:
        kind = member.node.type
        return ("comment" in kind or kind in _LEADS) and self._starts_line(member.start)

    def units(self, members: Sequence[_Member], path: str | None, depth: int) -> list[_Unit]:
        """The units of one container's members (step 2): leads join the definition below."""
        out: list[_Unit] = []
        pending: list[_Member] = []
        for m in members:
            if self._lead(m):
                pending.append(m)
                continue
            inner = self.definition(m.node) if depth < MAX_NESTING else None
            leads: list[_Member] = []
            if inner is not None and pending:
                row = m.node.start_point.row
                k = len(pending)
                while k > 0 and pending[k - 1].node.end_point.row >= row - 1:
                    row = pending[k - 1].node.start_point.row
                    k -= 1
                leads = pending[k:]
                pending = pending[:k]
            out.extend(_Unit(UNIT_STATEMENT, p.start, p.end, path) for p in pending)
            pending = []
            start = leads[0].start if leads else m.start
            if inner is None:
                out.append(_Unit(UNIT_STATEMENT, start, m.end, path))
            else:
                out.append(self.definition_unit(m, inner, start, path, depth))
        out.extend(_Unit(UNIT_STATEMENT, p.start, p.end, path) for p in pending)
        return out

    def definition_unit(
        self, member: _Member, inner: Any, start: int, path: str | None, depth: int
    ) -> _Unit:
        name = self.name(inner)
        symbol = name if path is None else (path if name is None else f"{path}.{name}")
        sig_start = self.span(inner)[0] if member.node.type == "decorated_definition" else None
        if sig_start is None:
            sig_start = member.start
        body = self.body(inner)
        children: list[_Unit] = []
        if body is not None:
            children = self.units(self.members(body, delimited=True), symbol, depth + 1)
        if children:
            sig_end = children[0].start
        else:
            line_end = self.text.find("\n", sig_start, member.end)
            sig_end = member.end if line_end < 0 else line_end
        sig_end = sig_start + len(self.text[sig_start:sig_end].rstrip())
        signature = (sig_start, sig_end) if sig_end > sig_start else None
        return _Unit(UNIT_DEFINITION, start, member.end, symbol, signature, children)

    def root_units(self, root: Any) -> list[_Unit]:
        """The root's units, tiling the text (U18-F6): text outside every unit that is not
        whitespace (a leading token no member takes, Ruby's `__END__` and the data after it)
        is a statement of its own, so every character but whitespace is in a root unit."""
        units: list[_Unit] = []
        at = 0
        for unit in [*self.units(self.members(root, delimited=False), None, 0), None]:
            stop = len(self.text) if unit is None else unit.start
            s, e = at, stop
            while s < e and self.text[s].isspace():
                s += 1
            while e > s and self.text[e - 1].isspace():
                e -= 1
            if s < e:
                units.append(_Unit(UNIT_STATEMENT, s, e, None))
            if unit is not None:
                units.append(unit)
                at = max(at, unit.end)
        first = next((i for i, u in enumerate(units) if u.kind == UNIT_DEFINITION), len(units))
        if first == 0:
            return units
        members = units[:first]
        prelude = _Unit(UNIT_PRELUDE, members[0].start, members[-1].end, None)
        if len(members) > 1:
            prelude.children = members
        return [prelude, *units[first:]]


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


# --- the parser ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class CodeParser:
    language: str
    name: str = "code"
    version: str = "1"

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
        units: list[_Unit] = []
        if max(len(line) for line in text.split("\n")) > GENERATED_LINE_CHARS:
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
            else:
                native[NATIVE_GRAMMAR] = "ok"
                encoded = text.encode("utf-8")
                parser = tree_sitter.Parser(tree_sitter.Language(grammar()))
                root = parser.parse(encoded).root_node
                native[NATIVE_ERROR_FRACTION] = _error_fraction(root, len(encoded))
                units = _Builder(text, self.language, _Chars(text)).root_units(root)
        byte_map = None if codec is None else _ByteMap(raw, codec, bom)
        rows: list[UnitRow] = []
        stack = list(reversed(units))
        while stack:
            unit = stack.pop()
            rows.append(
                UnitRow(
                    unit.kind,
                    unit.start,
                    unit.end,
                    unit.symbol,
                    unit.signature,
                    None if byte_map is None else byte_map.byte_of(unit.start),
                    None if byte_map is None else byte_map.byte_of(unit.end),
                )
            )
            stack.extend(reversed(unit.children))
        native[NATIVE_UNITS] = len(rows)
        if rows:
            native[NATIVE_UNIT_TABLE] = unit_table(rows)  # the parent rebuilds the unit blocks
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
