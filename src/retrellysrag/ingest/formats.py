"""The format table, written once (spec 03 ING-100, ING-117; plan choice 7), with the settings
types the ingestion code passes around: `IngestSettings`, `ParseOptions` and `CorpusHandle`.

`FORMATS` holds every `format_id` of ING-100, `code:<language>` once per bundled grammar
(section 12), with its extensions (ING-117, lower case; discovery matches them without regard to
case), its sniff rule, the capabilities its parser declares, the module of that parser and the
extra that provides it. The registry (`ingest.parsers`) and discovery read this table. A parser
module is imported only when a parser is chosen; a format whose module is not installed yet is
absent from `registry()` and so `unsupported_format` until its task lands.

Sniff rules (ING-021: the extension chooses, content confirms, and content wins), each read by
discovery (`ingest.sniff`):

| Rule | Content check |
|---|---|
| `magic` | The file's signature (`puremagic`) |
| `zip_members` | A zip archive whose member names are those of the format (Office, EPUB) |
| `text` | The head has no NUL byte and decodes as text |

Capabilities (ING-100) follow spec 01 section 7.2 and spec 03 section 8.3: `has_page` for page
numbers, `has_regions` for boxes, `has_char_offsets` for a parser that supplies the extracted
text with offsets into it (ING-111), `has_tables` for a parser that gives table grids (ING-140;
not PDF, ING-146), `has_headings` for heading paths.

The configuration's `<format_id>` check (CFG-043) reads `FORMAT_IDS` when it first runs, not
when the key registry loads: this module imports no parser, but the `ingest` package it belongs
to imports storage.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from retrellysrag.config.keys import canonical_key
from retrellysrag.ingest.blocks import CAPABILITY_NAMES

if TYPE_CHECKING:
    from retrellysrag.config.registry import EffectiveView
    from retrellysrag.config.resolver import ConfigSnapshot
    from retrellysrag.storage.protocols import CorpusStore

__all__ = [
    "CAPABILITIES",
    "FORMATS",
    "FORMAT_IDS",
    "PARSE_KEY_PREFIXES",
    "SNIFF_RULES",
    "CorpusHandle",
    "FormatEntry",
    "IngestSettings",
    "ParseOptions",
    "pin_key",
]

CAPABILITIES: frozenset[str] = CAPABILITY_NAMES
SNIFF_RULES: frozenset[str] = frozenset({"magic", "zip_members", "text"})

_PARSERS = "retrellysrag.ingest.parsers"


@dataclass(frozen=True)
class FormatEntry:
    """One row of the format table (ING-100)."""

    format_id: str
    extensions: tuple[str, ...]
    sniff: str | None
    module: str  # the module of the base parser; it exposes `create_parser(format_id)`
    capabilities: frozenset[str]
    extra: str | None  # the extra that provides the parser; None for the base install


def _entry(
    format_id: str,
    extensions: str,
    sniff: str,
    module: str,
    capabilities: str = "",
    extra: str | None = None,
) -> FormatEntry:
    return FormatEntry(
        format_id=format_id,
        extensions=tuple(extensions.split()),
        sniff=sniff,
        module=f"{_PARSERS}.{module}",
        capabilities=frozenset(capabilities.split()),
        extra=extra,
    )


_OFFSETS = "has_char_offsets"

# Bundled grammars (spec 03 section 12) and their extensions (ING-117).
_CODE: tuple[tuple[str, str], ...] = (
    ("python", ".py"),
    ("javascript", ".js .mjs .cjs .jsx"),
    ("typescript", ".ts"),
    ("tsx", ".tsx"),
    ("java", ".java"),
    ("c", ".c .h"),
    ("cpp", ".cc .cpp .cxx .hpp .hh"),
    ("csharp", ".cs"),
    ("go", ".go"),
    ("rust", ".rs"),
    ("ruby", ".rb"),
    ("php", ".php"),
    ("bash", ".sh .bash"),
    ("sql", ".sql"),
    ("kotlin", ".kt .kts"),
)

_TABLE: tuple[FormatEntry, ...] = (
    _entry("pdf", ".pdf", "magic", "pdf", "has_page has_regions has_headings"),
    _entry("docx", ".docx", "zip_members", "office", "has_headings has_tables"),
    _entry("pptx", ".pptx", "zip_members", "office", "has_headings has_tables"),
    _entry("xlsx", ".xlsx .xlsm", "zip_members", "office", "has_headings has_tables"),
    _entry("html", ".html .htm .xhtml", "text", "html", "has_headings has_tables"),
    _entry("markdown", ".md .markdown", "text", "markdown", f"{_OFFSETS} has_headings has_tables"),
    _entry("epub", ".epub", "zip_members", "epub", "has_headings has_tables"),
    _entry("rtf", ".rtf", "magic", "rtf", _OFFSETS),
    _entry("eml", ".eml", "text", "email"),
    _entry("msg", ".msg", "magic", "email"),
    _entry("ipynb", ".ipynb", "text", "notebook", "has_headings"),
    _entry("csv", ".csv .tsv", "text", "csv", f"{_OFFSETS} has_tables"),
    _entry("json", ".json", "text", "structured", f"{_OFFSETS} has_headings"),
    _entry("yaml", ".yaml .yml", "text", "structured", f"{_OFFSETS} has_headings"),
    _entry("xml", ".xml", "text", "xml", f"{_OFFSETS} has_headings"),
    _entry("text", ".txt .log .rst", "text", "text", _OFFSETS),
    *(_entry(f"code:{lang}", exts, "text", "code", _OFFSETS) for lang, exts in _CODE),
    # No base parser: the OCR extra provides one (ING-153); M7 adds its module.
    _entry("image", ".png .jpg .jpeg .tif .tiff .bmp", "magic", "image", "has_regions", "ocr"),
)

FORMATS: dict[str, FormatEntry] = {e.format_id: e for e in _TABLE}
FORMAT_IDS: tuple[str, ...] = tuple(FORMATS)


def pin_key(format_id: str) -> str:
    """The configuration key that pins the parser of a format (`ingest.parsers.<format_id>`)."""
    return canonical_key(("ingest", "parsers", format_id))


# --- settings ------------------------------------------------------------------------------------

# The `ingest.*` settings a parser reads: the special-object toggles, table serialization, PDF,
# OCR and notebook options, the archive limits (SEC-092) and the extras' switches. The secret-scan
# and injection settings stay in the parent.
PARSE_KEY_PREFIXES: tuple[str, ...] = (
    "ingest.special.",
    "ingest.tables.",
    "ingest.pdf.",
    "ingest.ocr.",
    "ingest.notebook.",
    "ingest.layout.",
    "ingest.limits.max_archive_",
)


def _json_scalar_or_list(value: object) -> bool:
    if value is None or isinstance(value, bool | int | float | str):
        return True
    return isinstance(value, list) and all(_json_scalar_or_list(v) for v in value)


@dataclass(frozen=True)
class ParseOptions:
    """What a parser is given: the settings it reads, by full key name, and the parser pins of
    `ingest.parsers.<format_id>` by format id. It travels to a parse child as JSON."""

    settings: Mapping[str, object] = field(default_factory=dict)
    pins: Mapping[str, str] = field(default_factory=dict)

    def get(self, key: str, default: object = None) -> object:
        return self.settings.get(key, default)

    def to_json(self) -> dict[str, object]:
        return {"settings": dict(self.settings), "pins": dict(self.pins)}

    @classmethod
    def from_json(cls, obj: object) -> ParseOptions:
        """Raises `ValueError` for a wrong shape."""
        if not isinstance(obj, dict) or set(obj) != {"settings", "pins"}:
            raise ValueError("parse options: expected an object with settings and pins")
        settings, pins = obj["settings"], obj["pins"]
        if not isinstance(settings, dict) or not all(
            isinstance(k, str) and _json_scalar_or_list(v) for k, v in settings.items()
        ):
            raise ValueError("parse options: settings must map key names to JSON values")
        if not isinstance(pins, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in pins.items()
        ):
            raise ValueError("parse options: pins must map format ids to parser names")
        return cls(settings=dict(settings), pins=dict(pins))


@dataclass(frozen=True)
class IngestSettings:
    """The effective `ingest.*` values of one corpus (spec 12's layers merged) and its parser
    pins. A key that is not registered yet (spec 12 section 13) is absent; its reader supplies
    the default."""

    values: Mapping[str, object] = field(default_factory=dict)
    pins: Mapping[str, str] = field(default_factory=dict)

    def get(self, key: str, default: object = None) -> object:
        return self.values.get(key, default)

    @classmethod
    def from_view(cls, view: EffectiveView) -> IngestSettings:
        """Read every registered `ingest.*` key and each format's pin from `view` (a
        configuration snapshot)."""
        from retrellysrag.config.registry import default_registry

        values: dict[str, object] = {}
        for spec in default_registry().keys():
            if not spec.key.startswith("ingest.") or "<" in spec.key:
                continue
            value = view.get(spec.key)
            if value is not None:
                values[spec.key] = value
        pins: dict[str, str] = {}
        for format_id in FORMAT_IDS:
            pinned = view.get(pin_key(format_id))
            if isinstance(pinned, str):
                pins[format_id] = pinned
        return cls(values=values, pins=pins)

    def parse_options(self) -> ParseOptions:
        settings = {
            k: v for k, v in self.values.items() if any(k.startswith(p) for p in PARSE_KEY_PREFIXES)
        }
        return ParseOptions(settings=settings, pins=dict(self.pins))


@dataclass(frozen=True)
class CorpusHandle:
    """An open corpus store and its effective configuration snapshot (the user layer with the
    corpus layer, CFG-003), built by the caller (plan, Interfaces)."""

    store: CorpusStore
    config: ConfigSnapshot

    def settings(self) -> IngestSettings:
        return IngestSettings.from_view(self.config)
