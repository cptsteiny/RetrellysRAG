"""The record types of spec 01 (M1 P1 Task 5; STO-320).

The field lists and the enumerations are parsed from the spec files, so the dataclasses and the
spec cannot drift apart.
"""

from __future__ import annotations

import dataclasses
import re
import types
import typing
from collections.abc import Callable
from pathlib import Path

import pytest

from retrellysrag.model import data
from tests.support.spec_tables import SPECS, STORAGE_SPEC, code_names, section_lines

DATA_SPEC = SPECS / "01-data-model-and-provenance.md"

# --- reading the spec tables ------------------------------------------------------------------


def _tables(path: Path, heading: str) -> list[list[list[str]]]:
    """Every table of a section, each as its rows of cells (header and separator removed)."""
    tables: list[list[list[str]]] = []
    current: list[list[str]] | None = None
    for line in section_lines(path, heading):
        if not line.startswith("|"):
            current = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if current is None:  # the header row of a new table
            current = []
            tables.append(current)
            continue
        if all(re.fullmatch(r":?-+:?", c) for c in cells):
            continue
        current.append(cells)
    return tables


def _no_parens(text: str) -> str:
    """The text with every parenthesised part removed (enum values and notes live there)."""
    previous = None
    while previous != text:
        previous = text
        text = re.sub(r"\([^()]*\)", "", text)
    return text


def _entities(heading: str) -> dict[str, list[list[str]]]:
    """Rows of the first table of a section grouped by entity (the first column; an empty
    first cell continues the entity above)."""
    groups: dict[str, list[list[str]]] = {}
    name = ""
    for row in _tables(DATA_SPEC, heading)[0]:
        if row[0]:
            name = row[0]
        groups.setdefault(name, []).append(row)
    return groups


def _fields(rows: list[list[str]], column: int = 1) -> list[str]:
    return [name for row in rows for name in code_names(_no_parens(row[column]))]


def _cell(rows: list[list[str]], field: str, column: int) -> str:
    for row in rows:
        if field in code_names(_no_parens(row[1])):
            return row[column]
    raise AssertionError(f"no row for {field}")


def _spec_02_row(table: str) -> list[str]:
    for line in section_lines(STORAGE_SPEC, "## 5. "):
        if line.startswith(f"| `{table}` |"):
            return [c.strip() for c in line.strip().strip("|").split("|")]
    raise AssertionError(f"spec 02 section 5 has no row for {table}")


def _box(names: list[str], text: str) -> list[str]:
    """Expand a spec 02 "box" (`x0` to `y1`, or the bare word) into its four corners."""
    if re.search(r"\bbox\b", text):
        at = names.index("x0") if "x0" in names else len(names)
        names = [n for n in names if n not in ("x0", "y1")]
        names[at:at] = ["x0", "y0", "x1", "y1"]
    return names


_SECTIONS = {
    "2.1": "### 2.1 ",
    "2.2": "### 2.2 ",
    "2.3": "### 2.3 ",
    "3": "## 3. ",
    "4": "## 4. ",
    "8.1": "### 8.1 ",
}

# class -> (spec 01 section, entity name, or None for a section with one entity)
SPEC_01_CLASSES: dict[str, tuple[str, str | None]] = {
    "Source": ("2.1", "source"),
    "SourceVersion": ("2.1", "source version"),
    "ExtractedText": ("2.2", "extracted text"),
    "SecretFinding": ("2.2", "secret finding"),
    "LedgerEvent": ("2.2", "ledger event"),
    "Chunk": ("2.3", "chunk"),
    "ChunkPlacement": ("2.3", "chunk placement"),
    "ChunkRegion": ("2.3", "chunk region"),
    "DateCandidate": ("3", None),
    "OriginRecord": ("4", None),
    "Generator": ("8.1", "generator"),
    "DerivationLink": ("8.1", "derivation link"),
    "DerivedArtifact": ("8.1", "derived artifact"),
}

# class -> (spec 02 section 5 table, the physical additions in field order)
PHYSICAL_ADDITIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "Source": ("sources", ("removed_by_user",)),
    "SourceVersion": ("source_versions", ("ingest_state",)),
    "ExtractedText": ("extracted_texts", ()),
    "SecretFinding": ("secret_findings", ()),
    "LedgerEvent": ("ledger_events", ()),
    "Chunk": ("chunks", ("indexed", "token_count", "chunk_seq")),
    "ChunkPlacement": ("chunk_placements", ()),
    "ChunkRegion": ("chunk_regions", ("ordinal",)),
    "DateCandidate": ("date_candidates", ()),
    "OriginRecord": ("origin_records", ()),
    "Generator": ("derived_artifacts", ()),
    "DerivationLink": ("derivation_links", ()),
    "DerivedArtifact": ("derived_artifacts", ("artifact_seq",)),
}

RECORD_CLASSES = (*SPEC_01_CLASSES, "TableRecord", "TableCell", "DocumentCommit")


def _spec_fields(class_name: str) -> list[str]:
    section, entity = SPEC_01_CLASSES[class_name]
    if entity is None:
        rows = _tables(DATA_SPEC, _SECTIONS[section])[0]
        return _fields(rows, 0 if section == "3" else 1)
    return _fields(_entities(_SECTIONS[section])[entity])


def _field_names(cls: type) -> list[str]:
    return [f.name for f in dataclasses.fields(cls)]


# --- field lists ------------------------------------------------------------------------------


def test_record_fields_equal_spec_tables__STO_320() -> None:
    for class_name in SPEC_01_CLASSES:
        cls = getattr(data, class_name)
        table, additions = PHYSICAL_ADDITIONS[class_name]
        expected = _spec_fields(class_name) + list(additions)
        assert _field_names(cls) == expected, class_name
        row = " ".join(_spec_02_row(table))
        for name in additions:
            assert f"`{name}`" in row, f"{name} is not in the spec 02 row of {table}"

    # The section 4 parse saw all four groups, and section 3 all eleven fields.
    assert len(_spec_fields("DateCandidate")) == 11
    assert {"origin_id", "fs_path", "os_meta_kind", "fetch_final_url", "vcs_dirty"} <= set(
        _spec_fields("OriginRecord")
    )

    # Tables and cells: the key, then the physical additions of their spec 02 rows.
    tables = _spec_02_row("tables")
    key = code_names(tables[1])
    physical = _box(code_names(_no_parens(tables[3])), tables[3])
    assert key == ["source_version_id", "table_id"]
    assert _field_names(data.TableRecord) == key + physical
    cells = _spec_02_row("table_cells")
    key = code_names(cells[1])
    physical = _box(code_names(_no_parens(cells[3].split(". FK")[0])), cells[3])
    assert key == ["source_version_id", "table_id", "row_idx", "col_idx"]
    assert _field_names(data.TableCell) == key + physical


def test_the_field_parse_is_not_vacuous__STO_320() -> None:
    """The parser finds the fields a planted change would break."""
    assert _spec_fields("SourceVersion")[0] == "source_version_id"
    assert _spec_fields("SourceVersion")[-1] == "searchable"
    assert len(_spec_fields("SourceVersion")) == 26
    assert _spec_fields("ChunkRegion")[:3] == ["chunk_id", "source_version_id", "region_no"]
    assert _box(["page", "x0", "y1", "unit"], "box `x0` to `y1`") == [
        "page",
        "x0",
        "y0",
        "x1",
        "y1",
        "unit",
    ]
    assert _box(["page"], "`page`, box") == ["page", "x0", "y0", "x1", "y1"]


def test_document_commit_fields__STO_320() -> None:
    assert _field_names(data.DocumentCommit) == [
        "source",
        "version",
        "text",
        "chunks",
        "placements",
        "regions",
        "tables",
        "cells",
        "secret_findings",
        "date_candidates",
        "origin",
        "artifacts",
    ]


# --- frozen and typed -------------------------------------------------------------------------

ALLOWED_MODULES = frozenset({"builtins", "typing", "collections.abc", "retrellysrag.model.data"})


def _foreign_types(tp: object) -> list[str]:
    """Types reachable from an annotation whose module is not an allowed one."""
    origin = typing.get_origin(tp)
    if origin is typing.Literal:
        return []
    if origin is typing.Union or origin is types.UnionType:
        return [bad for arg in typing.get_args(tp) for bad in _foreign_types(arg)]
    if origin is not None:
        own = _foreign_types(origin)
        return own + [
            bad for arg in typing.get_args(tp) if arg is not Ellipsis for bad in _foreign_types(arg)
        ]
    if tp is type(None) or tp is typing.Any:
        return []
    module = getattr(tp, "__module__", None)
    if module in ALLOWED_MODULES:
        return []
    return [f"{module}.{getattr(tp, '__qualname__', tp)}"]


def test_records_frozen_and_typed__STO_320() -> None:
    for class_name in RECORD_CLASSES:
        cls = getattr(data, class_name)
        assert dataclasses.is_dataclass(cls), class_name
        params = cls.__dataclass_params__  # type: ignore[attr-defined]
        assert params.frozen, class_name
        hints = typing.get_type_hints(cls)
        for field in dataclasses.fields(cls):
            assert field.name in hints, f"{class_name}.{field.name} has no annotation"
            assert _foreign_types(hints[field.name]) == [], f"{class_name}.{field.name}"
    # A record cannot be changed after construction.
    chunk = _chunk()
    with pytest.raises(dataclasses.FrozenInstanceError):
        chunk.text = "other"  # type: ignore[misc]
    # The type check refuses a type from another module.
    from pathlib import Path as PlantedPath

    assert _foreign_types(PlantedPath) != []
    assert _foreign_types(list[PlantedPath] | None) != []
    assert _foreign_types(tuple[str, ...]) == []


# --- enumerations -----------------------------------------------------------------------------


def _row(section: str, entity: str | None, field: str, column: int = 3) -> str:
    if entity is None:
        rows = _tables(DATA_SPEC, _SECTIONS[section])[0]
        return _cell_by_first(rows, field, column)
    return _cell(_entities(_SECTIONS[section])[entity], field, column)


def _cell_by_first(rows: list[list[str]], field: str, column: int) -> str:
    for row in rows:
        if field in code_names(_no_parens(row[0])):
            return row[column]
    raise AssertionError(f"no row for {field}")


def _values(text: str) -> list[str]:
    seen: list[str] = []
    for name in code_names(_no_parens(text)):
        if name not in seen:
            seen.append(name)
    return seen


def _first_sentence(text: str) -> str:
    return text.split(". ")[0]


def _paren_after(text: str, marker: str) -> str:
    """The parenthesised text that follows ``marker``, up to its first semicolon."""
    inner = text.split(marker, 1)[1].split("(", 1)[1].split(")", 1)[0]
    return inner.split(";")[0]


def _section_3_kinds() -> str:
    return _cell_by_first(_tables(DATA_SPEC, "## 3. ")[0], "kind", 2)


def _origin_group(field: str) -> str:
    rows = _tables(DATA_SPEC, "## 4. ")[0]
    for row in rows:
        if f"`{field}`" in row[1]:
            return row[1]
    raise AssertionError(field)


ENUMS: dict[str, Callable[[], list[str]]] = {
    "SourceStatus": lambda: _values(_row("2.1", "source", "status").split(";")[0]),
    "UriKind": lambda: _values(_row("2.1", "source", "uri_kind")),
    "VersionStatus": lambda: _values(_row("2.1", "source version", "status")),
    "ParseStatus": lambda: _values(_first_sentence(_row("2.1", "source version", "parse_status"))),
    "OriginalState": lambda: _values(_row("2.1", "source version", "original_state")),
    "SecretScanMode": lambda: code_names(
        _paren_after(_row("2.1", "source version", "secret_scan_mode"), "processed")
    ),
    "LedgerKind": lambda: _values(_row("2.2", "ledger event", "kind")),
    "BlockType": lambda: _values(_first_sentence(_row("2.3", "chunk", "block_type"))),
    "CoordOrigin": lambda: _values(_row("2.3", "chunk region", "coord_origin").split(";")[0]),
    "Unit": lambda: _values(_row("2.3", "chunk region", "coord_origin").split(";")[1]),
    "DateKind": lambda: _values(_first_sentence(_section_3_kinds())),
    "DatePrecision": lambda: _values(_cell_by_first(_tables(DATA_SPEC, "## 3. ")[0], "value", 2)),
    "OsMetaKind": lambda: code_names(_paren_after(_origin_group("os_meta_kind"), "os_meta_kind")),
    "VcsKind": lambda: code_names(_paren_after(_origin_group("vcs_kind"), "vcs_kind")),
    "ArtifactKind": lambda: _values(_first_sentence(_row("8.1", "derived artifact", "kind"))),
    "ArtifactStatus": lambda: _values(_row("8.1", "derived artifact", "status")),
    "GeneratorKind": lambda: _values(_row("8.1", "generator", "generator_kind")),
    "InputKind": lambda: _values(_row("8.1", "derivation link", "artifact_id").split(" is ")[1]),
    "LinkRole": lambda: _values(_row("8.1", "derivation link", "role")),
    "IngestState": lambda: code_names(
        _paren_after(" ".join(_spec_02_row("source_versions")), "`ingest_state`").split(":")[1]
    ),
    "HeaderKind": lambda: code_names(
        _paren_after(" ".join(_spec_02_row("table_cells")), "`header_kind`")
    ),
}


def test_literals_equal_spec_enums__STO_320() -> None:
    for name, read in ENUMS.items():
        literal = getattr(data, name)
        assert typing.get_origin(literal) is typing.Literal, name
        assert list(typing.get_args(literal)) == read(), name
    # Spot checks that the parse reads the right cells.
    assert "no_text" in typing.get_args(data.ParseStatus)
    assert len(typing.get_args(data.DateKind)) == 10
    assert "skip" not in typing.get_args(data.SecretScanMode)
    assert "list_item" not in typing.get_args(data.BlockType)
    assert "discovered" not in typing.get_args(data.IngestState)


# --- literal fields are checked at construction -----------------------------------------------

SECRET_LOOKING = "planted-value-zq81"


def _chunk(**changes: object) -> data.Chunk:
    base = dict(
        chunk_id="c1",
        source_id="s1",
        text="body",
        text_sha256="0" * 64,
        heading_path=("A", "B"),
        occurrence=0,
        block_type="paragraph",
        index_header=None,
        chunker_name="chunker",
        chunker_version="1",
    )
    base.update(changes)
    return data.Chunk(**base)  # type: ignore[arg-type]


def _version(**changes: object) -> data.SourceVersion:
    base = dict(
        source_version_id="v1",
        source_id="s1",
        content_sha256="0" * 64,
        size_bytes=3,
        source_modified_at=None,
        source_mtime_ns=None,
        status="current",
        ingested_at="2026-11-30T00:00:00.000Z",
        superseded_at=None,
        removed_at=None,
        expired_at=None,
        replaced_by=None,
        parser_name="plain",
        parser_version="1",
        extracted_text_sha256="0" * 64,
        processing_fingerprint="fp",
        parse_status=None,
        doc_properties=None,
        scope_hints=None,
        page_count=None,
        language=None,
        original_state="stored",
        original_has_secret=False,
        secret_scan_mode=None,
        secret_rules_version=None,
        searchable=True,
        ingest_state="recorded",
    )
    base.update(changes)
    return data.SourceVersion(**base)  # type: ignore[arg-type]


def test_literal_fields_checked_at_construction__STO_320() -> None:
    assert _chunk().indexed is False and _chunk().chunk_seq is None
    with pytest.raises(ValueError) as exc:
        _chunk(block_type=SECRET_LOOKING)
    assert "block_type" in str(exc.value)
    assert SECRET_LOOKING not in str(exc.value)
    # An optional literal takes None or one of its values, and nothing else.
    assert _version(parse_status=None).parse_status is None
    assert _version(parse_status="no_text").parse_status == "no_text"
    with pytest.raises(ValueError) as exc:
        _version(parse_status=SECRET_LOOKING)
    assert "parse_status" in str(exc.value) and SECRET_LOOKING not in str(exc.value)
    with pytest.raises(ValueError):
        _version(status=None)  # a required literal is never None
    with pytest.raises(ValueError):
        _version(ingest_state="discovered")
    # A literal inside a nested record is checked by that record.
    with pytest.raises(ValueError) as exc:
        data.Generator(
            generator_kind=SECRET_LOOKING,  # type: ignore[arg-type]
            provider=None,
            model=None,
            model_version=None,
            prompt_sha256=None,
            parameters={},
            code_version="1",
            generator_fingerprint="0" * 64,
        )
    assert "generator_kind" in str(exc.value) and SECRET_LOOKING not in str(exc.value)
