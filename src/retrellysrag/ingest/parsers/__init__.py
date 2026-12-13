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
packages installed in the environment), one entry point per format it serves, named by that
`format_id` (an extra for `pdf` and `docx` has the entry points `pdf` and `docx`, which may load
the same object). Each entry point loads a `ParserExtra`: the parser's name, the formats it
serves, the corpus switch that turns it on (for example `ingest.layout.enabled`, or
`ingest.special.ocr`) and a factory. The switch is on for the boolean `True` or for an enum
value other than `off` (so `ocr` `auto` and `force` are on, ING-152). The module an entry point
names stays light: the extra imports its library in `create`.

Choosing the parser of a format (`choose_parser`) loads only the extras that could apply:

1. A pin (`ingest.parsers.<format_id>`, ING-102) that names the base parser chooses it, and no
   extra is loaded.
2. Otherwise the entry points named by the format are loaded; those of other formats never are.
   A pin naming one of their extras chooses it, whatever the switches say.
3. Otherwise the first of them, by parser name, whose switch is on replaces the base parser
   (ING-102); its parser is built only then.
4. Otherwise the base parser.

A missing or broken optional capability is never a crash (MST-102): a pin naming no installed
parser, an entry point that fails to load or whose extra fails to build its parser (any
`Exception`: a missing package, a native library that does not load, an error at import), and an
entry point that is not a `ParserExtra` for its format are passed over with a warning naming it,
and the next choice is tried. An interrupt (`KeyboardInterrupt`, `SystemExit`) propagates. A
format with no parser at all is `ING_UNSUPPORTED_FORMAT`.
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
    switch: str  # a corpus setting read from `ParseOptions.settings`; see `_switch_on`
    create: Callable[[str], Parser]  # imports the extra's library; called only when chosen


@dataclass(frozen=True)
class ParserChoice:
    parser: Parser
    warnings: tuple[str, ...]


def _module_present(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def registry() -> Mapping[str, FormatEntry]:
    """The entries of the format table whose base parser module is installed."""
    return {fid: e for fid, e in formats.FORMATS.items() if _module_present(e.module)}


def _switch_on(value: object) -> bool:
    """An extra's switch is on for the boolean `True` or an enum value other than `off`."""
    return value is True or (isinstance(value, str) and value != "off")


def _extras_for(format_id: str, warnings: list[str]) -> list[ParserExtra]:
    """The extras of the entry points named `format_id`, by parser name. An entry point of
    another format is never loaded (U6-F1)."""
    found: list[ParserExtra] = []
    try:
        eps = list(importlib.metadata.entry_points(group=ENTRY_POINT_GROUP))
    except Exception as exc:  # a malformed `entry_points.txt` of any installed package (U6-R1)
        warnings.append(
            f"parser entry points could not be read ({type(exc).__name__}); no extra is used"
        )
        return found
    for ep in eps:
        if ep.name != format_id:
            continue
        try:
            loaded = ep.load()
        except Exception as exc:  # a missing package, a native library, an error at import
            warnings.append(
                f"parser extra {ep.value!r} for {format_id} could not be loaded "
                f"({type(exc).__name__}); it is not used"
            )
            continue
        if not isinstance(loaded, ParserExtra) or format_id not in loaded.formats:
            warnings.append(
                f"parser extra {ep.value!r} is not a parser extra for {format_id}; it is not used"
            )
            continue
        found.append(loaded)
    return sorted(found, key=lambda e: e.name)


def _build(extra: ParserExtra, format_id: str, warnings: list[str]) -> Parser | None:
    """The extra's parser, or None with a warning when it cannot be built."""
    try:
        return extra.create(format_id)
    except Exception as exc:  # the extra's library is missing or does not load
        warnings.append(
            f"parser extra {extra.name!r} for {format_id} could not be started "
            f"({type(exc).__name__}); it is not used"
        )
        return None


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
    base = _base_parser(entry)
    pin = options.pins.get(format_id)
    if pin is not None and base is not None and base.name == pin:
        return ParserChoice(base, ())
    warnings: list[str] = []
    extras = _extras_for(format_id, warnings)
    failed: set[str] = set()
    if pin is not None:
        pinned = next((extra for extra in extras if extra.name == pin), None)
        parser = None if pinned is None else _build(pinned, format_id, warnings)
        if parser is not None:
            return ParserChoice(parser, tuple(warnings))
        if pinned is not None:
            failed.add(pinned.name)
        warnings.append(
            f"the parser pinned for {format_id} ({pin!r}) is not available; "
            "the parser chosen without the pin is used"
        )
    for extra in extras:
        if extra.name in failed or not _switch_on(options.get(extra.switch)):
            continue
        parser = _build(extra, format_id, warnings)
        if parser is not None:
            return ParserChoice(parser, tuple(warnings))
    if base is None:
        raise make_error("ING_UNSUPPORTED_FORMAT", detail={"format_id": format_id})
    return ParserChoice(base, tuple(warnings))


def parser_for(format_id: str, options: ParseOptions) -> Parser:
    """The parser `choose_parser` chooses (the pin of `ingest.parsers.<format_id>`)."""
    return choose_parser(format_id, options).parser
