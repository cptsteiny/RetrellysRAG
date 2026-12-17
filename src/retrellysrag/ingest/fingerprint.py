"""The processing fingerprint of a source version (spec 03 section 4, ING-045, MST-126, D-114).

The fingerprint is the full lowercase hex SHA-256 of the UTF-8 bytes of the compact JSON array
`["processing", parser_name, parser_version, toggles, options, chunker_version, sizing_tokenizer,
secret_rules_fingerprint, injection_rules_version]`, written by `model.ids.canonical_json` (keys
sorted, no spaces, non-ASCII written as itself; D-101): no second encoder exists. The secret rules
fingerprint is `RuleSet.fingerprint()`, which encodes `security.secrets.secret_rules_array` with the
same encoder (`ingest` imports `security`, never the reverse).

`options` holds the settings of spec 03's `options` table that apply to the version's format. The
table is `OPTIONS` below, and a test compares it with the spec's table: a change to it is a change
to D-114's encoding. Each value is written in the JSON type the table gives it, so a float key
configured as `2` is written `2.0`. A key that spec 12 section 13 has not registered yet is read at
its default, so registering it later changes no fingerprint. The table's `git_file` row never
applies in M1: git roots are M7, so `ingest.git.max_history_commits` is in no version's options.

`IngestSettings.from_view` reads the `ingest.*` keys only. `conflicts.scope_keys` is not one, so
until that reader also takes it the key enters at its default (spec 12 section 13).

Error boundary: nothing is caught. A setting of the wrong JSON type is a `TypeError` naming the
key (never the value), an option key outside the table a `ValueError`, a format outside the format
table a `KeyError`; each is a programming or configuration error that the configuration layer has
already refused, and none is retried.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from dataclasses import dataclass

from retrellysrag.ingest.formats import FORMATS, IngestSettings
from retrellysrag.ingest.parsers import Parser
from retrellysrag.model.ids import canonical_json
from retrellysrag.security.injection import injection_rules_version
from retrellysrag.security.secrets import RuleSet

__all__ = [
    "OPTIONS",
    "TOGGLE_KEYS",
    "OptionKey",
    "options_for",
    "processing_array",
    "processing_fingerprint",
    "toggles_for",
]

JSON_TYPES = ("string", "integer", "float", "boolean", "list")


@dataclass(frozen=True)
class OptionKey:
    """One key of spec 03's `options` table. `applies_to` holds `all`, `format:<format_id>`,
    `capability:<name>` or `source:<kind>` entries; a version takes the key when any one holds."""

    key: str
    json_type: str
    applies_to: tuple[str, ...]
    default: object


_ALL = ("all",)
_TABLES = ("capability:has_tables",)
_PDF = ("format:pdf",)
_OCR = ("format:pdf", "format:image")
_SCOPE_KEYS = ["project", "product", "version", "as_of", "environment", "platform", "jurisdiction"]


def _k(key: str, json_type: str, applies_to: tuple[str, ...], default: object) -> OptionKey:
    return OptionKey(key, json_type, applies_to, default)


# Spec 03 section 4, in the table's order.
OPTIONS: tuple[OptionKey, ...] = (
    _k("ingest.secrets.mode", "string", _ALL, "mask"),
    _k("ingest.secrets.entropy.min_length", "integer", _ALL, 20),
    _k("ingest.secrets.entropy.base64_min", "float", _ALL, 4.0),
    _k("ingest.secrets.entropy.hex_min", "float", _ALL, 3.0),
    _k("ingest.secrets.max_line_chars", "integer", _ALL, 100000),
    _k("ingest.injection.mode", "string", _ALL, "flag"),
    _k("ingest.injection.allow_paths", "list", _ALL, []),
    _k("ingest.tables.wide_columns", "integer", _TABLES, 12),
    _k("ingest.tables.summary_rows", "integer", _TABLES, 3),
    _k("ingest.pdf.strip_running_headers", "boolean", _PDF, True),
    _k("ingest.pdf.heading_size_ratio", "float", _PDF, 1.15),
    _k("ingest.ocr.min_chars_per_page", "integer", _PDF, 20),
    _k("ingest.ocr.engine", "string", _OCR, "rapidocr"),
    _k("ingest.ocr.min_confidence", "float", _OCR, 0.5),
    _k("ingest.notebook.include_outputs", "boolean", ("format:ipynb",), False),
    _k("ingest.dates.body_scan_chars", "integer", _ALL, 20000),
    _k("ingest.dates.body_max_candidates", "integer", _ALL, 10),
    _k("ingest.git.max_history_commits", "integer", ("source:git_file",), 20000),
    _k("ingest.language.detect", "boolean", _ALL, True),
    _k("ingest.scope.path_rules", "list", _ALL, []),
    _k("ingest.scope.metadata_keys", "list", _ALL, []),
    _k("ingest.scope.use_git_tag", "boolean", _ALL, True),
    _k("conflicts.scope_keys", "list", _ALL, _SCOPE_KEYS),
    _k("ingest.tags.path_rules", "list", _ALL, []),
)

_BY_KEY: dict[str, OptionKey] = {o.key: o for o in OPTIONS}

# The special-object toggles of spec 03 section 4 (`toggles`), in the spec's order.
TOGGLE_KEYS: tuple[str, ...] = (
    "ingest.special.tables",
    "ingest.special.figures_extract",
    "ingest.special.figures_describe",
    "ingest.special.ocr",
    "ingest.special.formulas",
)


def _json_form(value: object) -> object:
    """A configured value in its JSON form: a mapping as a dict, a sequence as a list, in the
    configured order; a scalar as itself."""
    if isinstance(value, Mapping):
        return {str(k): _json_form(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_json_form(v) for v in value]
    return value


def _convert(option: OptionKey, value: object) -> object:
    """`value` in the JSON type of the table. Raises `TypeError` naming the key."""
    wrong = TypeError(f"option {option.key}: expected a {option.json_type}")
    match option.json_type:
        case "string":
            if not isinstance(value, str):
                raise wrong
            return value
        case "boolean":
            if not isinstance(value, bool):
                raise wrong
            return value
        case "integer":
            if isinstance(value, bool) or not isinstance(value, int):
                raise wrong
            return value
        case "float":
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise wrong
            number = float(value)
            if not math.isfinite(number):
                raise wrong
            return number
        case "list":
            if not isinstance(value, list | tuple):
                raise wrong
            return _json_form(value)
    raise AssertionError(option.json_type)  # a table row with a type outside JSON_TYPES


def _applies(option: OptionKey, format_id: str, capabilities: frozenset[str]) -> bool:
    for rule in option.applies_to:
        kind, _, name = rule.partition(":")
        if rule == "all":
            return True
        if (
            (kind == "format" and name == format_id)
            or (kind == "capability" and name in capabilities)
            # `source:git_file`: M1 has no such source (git roots are M7).
        ):
            return True
    return False


def options_for(format_id: str, capabilities: frozenset[str], settings: IngestSettings) -> dict:
    """The `options` object of a version of `format_id`: every key of `OPTIONS` that applies to
    it, read from `settings` or at its default, each converted to the table's JSON type."""
    out: dict[str, object] = {}
    for option in OPTIONS:
        if _applies(option, format_id, capabilities):
            out[option.key] = _convert(option, settings.get(option.key, option.default))
    return out


def toggles_for(
    settings: IngestSettings, *, ocr_installed: bool, formulas_provided: bool
) -> dict[str, str]:
    """The `toggles` object: each special-object toggle resolved to a string (spec 03 section 4).

    `tables`, `figures_extract` and `figures_describe` are `"on"` or `"off"`. `ocr` is `"off"`
    when set `off` or when the OCR extra is not installed, `"force"` for `force`, else `"on"`;
    `formulas` is `"off"` when set `off` or when no parser provides formulas, else `"on"`
    (ING-132: such a toggle has no effect, so installing the extra changes the fingerprint)."""
    out: dict[str, str] = {}
    for key, default in (
        ("ingest.special.tables", True),
        ("ingest.special.figures_extract", False),
        ("ingest.special.figures_describe", False),
    ):
        value = settings.get(key, default)
        if not isinstance(value, bool):
            raise TypeError(f"toggle {key}: expected a boolean")
        out[key] = "on" if value else "off"
    ocr = settings.get("ingest.special.ocr", "auto")
    if ocr not in ("auto", "off", "force"):
        raise TypeError("toggle ingest.special.ocr: expected auto, off or force")
    out["ingest.special.ocr"] = (
        "off" if ocr == "off" or not ocr_installed else ("force" if ocr == "force" else "on")
    )
    formulas = settings.get("ingest.special.formulas", "auto")
    if formulas not in ("auto", "on", "off"):
        raise TypeError("toggle ingest.special.formulas: expected auto, on or off")
    out["ingest.special.formulas"] = "off" if formulas == "off" or not formulas_provided else "on"
    return out


def processing_array(
    *,
    parser_name: str,
    parser_version: str,
    toggles: Mapping[str, str],
    options: Mapping[str, object],
    chunker_version: str,
    sizing_tokenizer: str,
    secret_rules_fingerprint: str,
    injection_rules_version: str,
) -> list:
    """D-114's array. Each `options` value is converted to its table type, so a float key given
    as `2` is written `2.0`; a key outside the table is a `ValueError`."""
    typed: dict[str, object] = {}
    for key, value in options.items():
        option = _BY_KEY.get(key)
        if option is None:
            raise ValueError(f"option {key} is not in the options table")
        typed[key] = _convert(option, value)
    return [
        "processing",
        parser_name,
        parser_version,
        dict(toggles),
        typed,
        chunker_version,
        sizing_tokenizer,
        secret_rules_fingerprint,
        injection_rules_version,
    ]


def processing_fingerprint(
    parser: Parser,
    format_id: str,
    settings: IngestSettings,
    *,
    chunker_version: str,
    sizing_tokenizer: str,
    rules: RuleSet,
    ocr_installed: bool = False,
    formulas_provided: bool = False,
) -> str:
    """The processing fingerprint of a version of `format_id` made by `parser` (D-114).

    `ocr_installed` and `formulas_provided` say whether the `[ocr]` extra and a formula-providing
    parser are installed; the caller knows (ING-132), and each defaults to false, as in M1."""
    array = processing_array(
        parser_name=parser.name,
        parser_version=parser.version,
        toggles=toggles_for(
            settings, ocr_installed=ocr_installed, formulas_provided=formulas_provided
        ),
        options=options_for(format_id, FORMATS[format_id].capabilities, settings),
        chunker_version=chunker_version,
        sizing_tokenizer=sizing_tokenizer,
        secret_rules_fingerprint=rules.fingerprint(),
        injection_rules_version=injection_rules_version(),
    )
    return hashlib.sha256(canonical_json(array).encode("utf-8")).hexdigest()
