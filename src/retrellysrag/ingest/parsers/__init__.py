"""The parser registry (spec 03 section 8.1, ING-100 to ING-102).

Every parser implements `Parser`: `parse(bytes, options) -> ParseResult`, with a `name` and a
`version` that enter the processing fingerprint (spec 03 section 4). A base parser lives in the
module its format-table entry names (`ingest.formats.FORMATS`), which exposes
`create_parser(format_id) -> Parser`; `_load_module` imports it with a static import, one case
per module of the table (SEC-305 allows no import by computed name outside `engine/`). The
parent imports that module to read the name and version; parsing runs in a parse child
(ING-103), so a parser module imports its third-party library inside `parse`, not at module
level.

An extra registers through the entry-point group `retrellysrag.parsers` (ING-101; SEC-305: only
packages installed in the environment). Each entry point loads a `ParserExtra`: the parser's
name, the formats it serves, the boolean corpus switch that turns it on (for example
`ingest.layout.enabled`) and a factory.

Choosing the parser of a format (`choose_parser`):

1. A pin (`ingest.parsers.<format_id>`, ING-102) that names the base parser or an installed
   extra for the format chooses it, whatever the switches say.
2. Otherwise the first extra for the format, by name, whose switch is on replaces the base
   parser (ING-102).
3. Otherwise the base parser.

A missing optional capability is never a crash (MST-102): a pin naming no installed parser, an
extra whose package cannot be imported (`ImportError`) and an entry point that is not a
`ParserExtra` are passed over with a warning. Any other error while loading an extra is a defect
and propagates. A format with no parser at all is `ING_UNSUPPORTED_FORMAT`.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from types import ModuleType
from typing import Protocol

from retrellysrag.ingest import formats
from retrellysrag.ingest.blocks import ParseResult
from retrellysrag.ingest.formats import FormatEntry, ParseOptions
from retrellysrag.model.errors import make_error

__all__ = [
    "ENTRY_POINT_GROUP",
    "Parser",
    "ParserChoice",
    "ParserExtra",
    "choose_parser",
    "parser_for",
    "registry",
]

ENTRY_POINT_GROUP = "retrellysrag.parsers"


class Parser(Protocol):
    name: str
    version: str

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult: ...


@dataclass(frozen=True)
class ParserExtra:
    """What an extra's entry point loads."""

    name: str
    formats: Collection[str]
    switch: str  # a boolean corpus setting, read from `ParseOptions.settings`
    create: Callable[[str], Parser]


@dataclass(frozen=True)
class ParserChoice:
    parser: Parser
    warnings: tuple[str, ...]


def _module_present(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def registry() -> Mapping[str, FormatEntry]:
    """The entries of the format table whose base parser module is installed."""
    return {fid: e for fid, e in formats.FORMATS.items() if _module_present(e.module)}


def _extras_for(format_id: str, warnings: list[str]) -> list[ParserExtra]:
    found: list[ParserExtra] = []
    for ep in importlib.metadata.entry_points(group=ENTRY_POINT_GROUP):
        try:
            loaded = ep.load()
        except ImportError as exc:  # the extra's package or a dependency is missing
            warnings.append(
                f"parser extra {ep.name!r} could not be loaded ({type(exc).__name__}); "
                "it is not used"
            )
            continue
        if not isinstance(loaded, ParserExtra):
            warnings.append(f"parser extra {ep.name!r} is not a parser extra; it is not used")
            continue
        if format_id in loaded.formats:
            found.append(loaded)
    return sorted(found, key=lambda e: e.name)


def _load_module(module: str) -> ModuleType:
    """The parser module the format table names, by a static import (SEC-305: no import by
    computed name outside `engine/`). A module whose task has not landed is never asked for:
    `_base_parser` checks that it is installed first."""
    match module.rsplit(".", 1)[1]:
        case "pdf":
            from . import pdf as loaded
        case "office":
            from . import office as loaded
        case "html":
            from . import html as loaded
        case "markdown":
            from . import markdown as loaded
        case "epub":
            from . import epub as loaded
        case "rtf":
            from . import rtf as loaded
        case "email":
            from . import email as loaded
        case "notebook":
            from . import notebook as loaded
        case "csv":
            from . import csv as loaded
        case "structured":
            from . import structured as loaded
        case "xml":
            from . import xml as loaded
        case "text":
            from . import text as loaded
        case "code":
            from . import code as loaded
        case "image":
            from . import image as loaded
        case other:
            raise LookupError(f"no parser module {other!r} in the format table")
    return loaded


def _base_parser(entry: FormatEntry) -> Parser | None:
    if not _module_present(entry.module):
        return None
    return _load_module(entry.module).create_parser(entry.format_id)  # type: ignore[no-any-return]


def choose_parser(format_id: str, options: ParseOptions) -> ParserChoice:
    """The parser of `format_id` under `options` (pins and switches), with the warnings of the
    choice. Raises `ING_UNSUPPORTED_FORMAT` when the format has no parser."""
    entry = formats.FORMATS.get(format_id)
    if entry is None:
        raise make_error("ING_UNSUPPORTED_FORMAT", detail={"format_id": format_id})
    warnings: list[str] = []
    extras = _extras_for(format_id, warnings)
    base = _base_parser(entry)
    pin = options.pins.get(format_id)
    if pin is not None:
        if base is not None and base.name == pin:
            return ParserChoice(base, tuple(warnings))
        for extra in extras:
            if extra.name == pin:
                return ParserChoice(extra.create(format_id), tuple(warnings))
        warnings.append(
            f"the parser pinned for {format_id} ({pin!r}) is not installed; "
            "the parser chosen without the pin is used"
        )
    for extra in extras:
        if options.get(extra.switch) is True:
            return ParserChoice(extra.create(format_id), tuple(warnings))
    if base is None:
        raise make_error("ING_UNSUPPORTED_FORMAT", detail={"format_id": format_id})
    return ParserChoice(base, tuple(warnings))


def parser_for(format_id: str, options: ParseOptions) -> Parser:
    """The parser `choose_parser` chooses (the pin of `ingest.parsers.<format_id>`)."""
    return choose_parser(format_id, options).parser
