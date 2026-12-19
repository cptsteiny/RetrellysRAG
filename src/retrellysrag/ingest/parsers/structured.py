"""The JSON and YAML parsers (spec 03 section 8.3 "JSON, YAML, XML"; ING-103, ING-110, ING-111;
spec 01 DAT-126, section 7.2, section 7.4).

`ParseResult.text` is the decoded file text with `\\n` endings (DAT-126). One `paragraph` block
holds each top-level key of a mapping (from the key's first character to the end of its value),
each element of an array or sequence, or a root scalar, as the file's own characters; its
`heading_path` is the key as text (empty for an element, a root scalar, or a YAML key that is not
text). `native` is `{"json_pointer": ...}` (RFC 6901) for JSON, and for YAML `{"yaml_mark":
{"line", "column"}, "yaml_document": n}`, the 1-based position of the block's first character in
the file (lines and columns count the file's `\\n` and code points, not YAML's own line breaks)
and the 0-based document of a multi-document file. No title, author or date is given: nothing in
the data names one (DAT-003).

**JSON** is scanned with `json.JSONDecoder.raw_decode`, which builds each value of the document
once; the top level is walked here, so the offsets are exact. Numbers and the constants `NaN`
and `Infinity` are kept as their text, never built: JSON allows any number of digits, and
Python refuses an integer string past 4,300 digits (U17-F14). **YAML** is *composed*, never
constructed: `ruamel.yaml` (pure Python, the safe loader) yields nodes with marks, and no value
is built, so a tag is never run and an alias bomb (nine levels of nine aliases hold 387 million
values) costs the size of the file. A value that is an alias has the marks of the node it names,
so the block of `key: *name` takes its end from the text after the key.

**Errors.** `ING_PARSE_FAILED` with `detail.cause` from an allow-list: `malformed_json`
(`json.JSONDecodeError`, and an empty file, with `detail.line` and `detail.column`),
`malformed_yaml` (`ruamel.yaml.error.YAMLError`) and `too_deep` (`RecursionError` from either
library on nesting beyond the interpreter's limit). The message never holds the file's text. Any
other exception keeps its own type, and the parse child then answers `ING_PARSE_FAILED` without
its text (ING-103). An empty YAML file, or one of comments, has no block.
"""

from __future__ import annotations

import importlib.metadata
import re
from bisect import bisect_right
from dataclasses import dataclass
from typing import Any

from retrellysrag.ingest.blocks import Block, ParseResult
from retrellysrag.ingest.decode import decode
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.model.errors import RagError, make_error

__all__ = ["StructuredParser", "create_parser"]

PARSER_REVISION = "2"
_JSON_WS = " \t\n\r"
_SURROGATES = re.compile("[\ud800-\udfff]")
_BLANK_OR_COMMENT = re.compile(r"(?:[ \t\n]|#[^\n]*)*")


def _failed(cause: str, **detail: object) -> RagError:
    return make_error("ING_PARSE_FAILED", detail={"cause": cause, **detail})


def _clean(value: str) -> str:
    return _SURROGATES.sub("�", value)


def _block(text: str, start: int, end: int, path: tuple[str, ...], native: dict[str, Any]) -> Block:
    return Block(
        kind="paragraph",
        text=text[start:end],
        heading_path=path,
        char_start=start,
        char_end=end,
        native=native,
    )


# --- JSON --------------------------------------------------------------------------------------


def _json_blocks(text: str) -> list[Block]:
    import json

    # Only the offsets are needed: a number is never built (U17-F14).
    decoder = json.JSONDecoder(parse_int=str, parse_float=str, parse_constant=str)

    def bad(pos: int) -> RagError:
        error = json.JSONDecodeError("invalid JSON", text, min(pos, len(text)))
        return _failed("malformed_json", line=error.lineno, column=error.colno)

    def skip(i: int) -> int:
        while i < len(text) and text[i] in _JSON_WS:
            i += 1
        return i

    def value(i: int) -> int:
        try:
            return decoder.raw_decode(text, i)[1]
        except json.JSONDecodeError as exc:
            raise bad(exc.pos) from None

    blocks: list[Block] = []
    i = skip(0)
    if i >= len(text):
        raise bad(0)
    opener = text[i]
    if opener == "{":
        i = skip(i + 1)
        if i < len(text) and text[i] == "}":
            i += 1
        else:
            while True:
                if i >= len(text) or text[i] != '"':
                    raise bad(i)
                key_start = i
                try:
                    key, i = decoder.raw_decode(text, i)
                except json.JSONDecodeError as exc:
                    raise bad(exc.pos) from None
                i = skip(i)
                if i >= len(text) or text[i] != ":":
                    raise bad(i)
                end = value(skip(i + 1))
                pointer = "/" + key.replace("~", "~0").replace("/", "~1")
                blocks.append(
                    _block(text, key_start, end, (_clean(key),), {"json_pointer": _clean(pointer)})
                )
                i = skip(end)
                if i < len(text) and text[i] == ",":
                    i = skip(i + 1)
                    continue
                if i < len(text) and text[i] == "}":
                    i += 1
                    break
                raise bad(i)
    elif opener == "[":
        i = skip(i + 1)
        if i < len(text) and text[i] == "]":
            i += 1
        else:
            index = 0
            while True:
                end = value(i)
                blocks.append(_block(text, i, end, (), {"json_pointer": f"/{index}"}))
                index += 1
                i = skip(end)
                if i < len(text) and text[i] == ",":
                    i = skip(i + 1)
                    continue
                if i < len(text) and text[i] == "]":
                    i += 1
                    break
                raise bad(i)
    else:
        end = value(i)
        blocks.append(_block(text, i, end, (), {"json_pointer": ""}))
        i = end
    if skip(i) != len(text):
        raise bad(skip(i))
    return blocks


# --- YAML --------------------------------------------------------------------------------------


def _yaml_blocks(text: str) -> list[Block]:
    from ruamel.yaml import YAML
    from ruamel.yaml.nodes import MappingNode, ScalarNode, SequenceNode

    newlines = [i for i, ch in enumerate(text) if ch == "\n"]

    def mark(offset: int, document: int) -> dict[str, Any]:
        before = bisect_right(newlines, offset - 1)
        line_start = newlines[before - 1] + 1 if before else 0
        return {
            "yaml_mark": {"line": before + 1, "column": offset - line_start + 1},
            "yaml_document": document,
        }

    def line_end(offset: int) -> int:
        found = text.find("\n", offset)
        return len(text) if found < 0 else found

    blocks: list[Block] = []
    yaml = YAML(typ="safe", pure=True)
    for document, root in enumerate(n for n in yaml.compose_all(text) if n is not None):
        cursor = root.start_mark.index

        def add(
            start: int,
            end: int,
            path: tuple[str, ...],
            document: int = document,
        ) -> None:
            nonlocal cursor
            end = start + len(text[start:end].rstrip())
            if end > start:
                blocks.append(_block(text, start, end, path, mark(start, document)))
                cursor = end

        def after_blank(offset: int) -> int:
            return _BLANK_OR_COMMENT.match(text, offset).end()  # type: ignore[union-attr]

        if isinstance(root, MappingNode):
            for key, value in root.value:
                path = (_clean(key.value),) if isinstance(key, ScalarNode) else ()
                if isinstance(key, ScalarNode) and key.start_mark.index >= cursor:
                    start = key.start_mark.index
                else:  # an alias used as the key: its marks are those of its anchor
                    start = after_blank(cursor)
                    path = ()
                if value.start_mark.index >= start and value.end_mark.index >= key.end_mark.index:
                    end = max(value.end_mark.index, key.end_mark.index)
                else:  # an alias value: the marks are those of its anchor, before this key
                    end = line_end(start)
                add(start, end, path)
        elif isinstance(root, SequenceNode):
            for item in root.value:
                if item.start_mark.index >= cursor:
                    add(item.start_mark.index, item.end_mark.index, ())
                else:  # an alias item
                    start = after_blank(cursor)
                    add(start, line_end(start), ())
        else:
            add(root.start_mark.index, root.end_mark.index, ())
    return blocks


# --- the parser --------------------------------------------------------------------------------


def _library_version(dist: str) -> str:
    try:
        return importlib.metadata.version(dist)
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


@dataclass(frozen=True)
class StructuredParser:
    format_id: str
    name: str
    version: str

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        decoded, replaced = decode(data)
        text = decoded.replace("\r\n", "\n").replace("\r", "\n")
        try:
            if self.format_id == "json":
                blocks = _json_blocks(text)
            else:
                from ruamel.yaml.error import YAMLError

                try:
                    blocks = _yaml_blocks(text)
                except YAMLError:
                    raise _failed("malformed_yaml") from None
        except RecursionError:
            raise _failed("too_deep") from None
        return ParseResult(
            blocks=tuple(blocks),
            text=text,
            capabilities=FORMATS[self.format_id].capabilities,
            warnings=(f"decode_replaced={replaced}",) if replaced else (),
        )


def create_parser(format_id: str) -> StructuredParser:
    if format_id == "json":
        return StructuredParser("json", "json", PARSER_REVISION)
    if format_id == "yaml":
        return StructuredParser(
            "yaml", "ruamel.yaml", f"{PARSER_REVISION}+{_library_version('ruamel.yaml')}"
        )
    raise LookupError(f"the structured module has no parser for {format_id!r}")
