"""The format table and the parser registry (M1 P2 Task 15; spec 03 section 8.1, ING-100 to
ING-102, ING-105; plan choice 7: the format table is written once)."""

from __future__ import annotations

import ast
import codecs
import importlib.metadata
import importlib.util
import json
import math
import os
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from retrellysrag.config.registry import default_registry
from retrellysrag.config.service import ConfigService
from retrellysrag.ingest import formats as formats_module
from retrellysrag.ingest.assemble import assemble
from retrellysrag.ingest.blocks import (
    Block,
    Figure,
    ParseResult,
    RawDate,
    Region,
    TableCell,
    TableGrid,
    from_json,
    to_json,
)
from retrellysrag.ingest.formats import (
    CAPABILITIES,
    FORMATS,
    IngestSettings,
    ParseOptions,
)
from retrellysrag.ingest.parsers import (
    ENTRY_POINT_GROUP,
    Parser,
    ParserExtra,
    choose_parser,
    parser_for,
    registry,
)
from retrellysrag.model.errors import RagError
from retrellysrag.model.notices import NoticeLog
from tests.support.config_fixtures import write_config
from tests.support.procs import stop
from tests.support.spec_tables import REPO_ROOT, ingest_extensions, ingest_format_ids

# --- ING-100: the format table ------------------------------------------------------------------


def test_registry_covers_every_format_id__ING_100() -> None:
    ids = ingest_format_ids()
    assert len(ids) == 32 and "text" in ids and "code:kotlin" in ids  # the parse is not vacuous
    assert sorted(FORMATS) == sorted(ids)
    extensions = ingest_extensions()
    for format_id, entry in FORMATS.items():
        assert entry.format_id == format_id
        # An entry declares extensions (ING-117, lower case), sniff rule, capabilities, the
        # module of its parser and the providing extra.
        assert list(entry.extensions) == [e.lower() for e in extensions[format_id]], format_id
        assert isinstance(entry.capabilities, frozenset), format_id
        assert entry.capabilities <= CAPABILITIES, format_id
        assert entry.module.startswith("retrellysrag.ingest.parsers."), format_id
        assert entry.sniff is None or entry.sniff in formats_module.SNIFF_RULES, format_id
    # Only image files need an extra in M1 (ING-153: the OCR extra).
    assert {f for f, e in FORMATS.items() if e.extra is not None} == {"image"}
    assert FORMATS["image"].extra == "ocr"
    # No extension belongs to two formats.
    seen = [ext for entry in FORMATS.values() for ext in entry.extensions]
    assert len(seen) == len(set(seen))
    # Capabilities the spec ties to formats (spec 01 section 7.2; spec 03 section 9.2).
    assert {"has_page", "has_regions"} <= FORMATS["pdf"].capabilities
    assert "has_tables" not in FORMATS["pdf"].capabilities  # ING-146
    assert "has_page" not in FORMATS["docx"].capabilities  # DAT-120
    assert (
        "has_tables" in FORMATS["csv"].capabilities and "has_tables" in FORMATS["xlsx"].capabilities
    )
    for fmt in ("text", "markdown", "csv", "json", "yaml", "xml", "code:python"):
        assert "has_char_offsets" in FORMATS[fmt].capabilities, fmt  # ING-111


def test_registry_holds_formats_whose_parser_module_exists__ING_100(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    available = registry()
    assert "text" in available
    for format_id, entry in FORMATS.items():
        present = importlib.util.find_spec(entry.module) is not None
        assert (format_id in available) == present, format_id
    assert "image" not in available  # no base parser: the OCR extra provides one (ING-153)
    # A format whose module is absent is unsupported until its task lands (choice 7).
    absent = replace(FORMATS["text"], module="retrellysrag.ingest.parsers.no_such_module")
    monkeypatch.setitem(formats_module.FORMATS, "text", absent)
    assert "text" not in registry()
    with pytest.raises(RagError) as exc:
        parser_for("text", ParseOptions())
    assert exc.value.code == "ING_UNSUPPORTED_FORMAT"


def test_every_table_module_has_a_static_import__ING_100__SEC_305() -> None:
    """SEC-305's scan allows no import by computed name outside `engine/`, so the registry
    imports each parser module of the format table with a static `from . import <name>`; every
    module the table names has one, and the loader imports nothing else. That no import by
    computed name remains is the SEC-305 scan's (`tests/tools/test_supply_chain.py`)."""
    path = REPO_ROOT / "src" / "retrellysrag" / "ingest" / "parsers" / "__init__.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    loader = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "_load_module"
    )
    imported = {
        alias.name
        for node in ast.walk(loader)
        if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module is None
        for alias in node.names
    }
    named = {entry.module.rsplit(".", 1)[1] for entry in FORMATS.values()}
    assert named == imported


def test_unknown_format_is_unsupported__ING_100() -> None:
    for bad in ("docx2", "PDF", "code:cobol", ""):
        with pytest.raises(RagError) as exc:
            parser_for(bad, ParseOptions())
        assert exc.value.code == "ING_UNSUPPORTED_FORMAT", bad


# --- ING-101: one protocol, own types only ------------------------------------------------------

# The libraries the parsers wrap (spec 03 section 8.3; plan Task 15). Each is imported under
# `ingest/parsers/` only, except the four wrapped once in their own `ingest/` module (MST-041).
PARSER_LIBRARIES = (
    "pypdfium2",
    "pypdf",
    "docx",
    "pptx",
    "openpyxl",
    "lxml",
    "markdown_it",
    "frontmatter",
    "striprtf",
    "oxmsg",
    "nbformat",
    "ruamel",
    "tree_sitter",  # and every `tree_sitter_*` grammar
    "charset_normalizer",
    "puremagic",
    "py3langid",
    "dateparser",
)
WRAPPERS = {
    "charset_normalizer": "decode.py",
    "puremagic": "sniff.py",
    "py3langid": "metadata.py",
    "dateparser": "metadata.py",
}
INGEST_DIR = Path("src") / "retrellysrag" / "ingest"


def _library(module: str) -> str | None:
    top = module.split(".")[0]
    if top.startswith("tree_sitter"):
        return "tree_sitter"
    return top if top in PARSER_LIBRARIES else None


def parser_library_imports(root: Path) -> list[tuple[str, str]]:
    """(file, library) for each import of a parser library in `ingest/` outside
    `ingest/parsers/` and outside the library's one wrapper module, under ``root`` (the
    repository root; paths are walked relative to it).

    Seen: `import x`, `import x.y as z`, `from x import y`, `from x.y import z`, at any depth
    (inside a function, a class or an `if TYPE_CHECKING:` block). Known limits, each tested in
    `test_import_scan_forms_and_limits__ING_101`: a dynamic import (`importlib.import_module`,
    `__import__`) is not seen; a relative import (`from . import docx`) is the project's own
    module and is not counted.
    """
    found: list[tuple[str, str]] = []
    base = root / INGEST_DIR
    for path in sorted(base.rglob("*.py")):
        rel = path.relative_to(base)
        if rel.parts[0] == "parsers":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(rel))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            for name in names:
                lib = _library(name)
                if lib is not None and WRAPPERS.get(lib) != rel.as_posix():
                    found.append((rel.as_posix(), lib))
    return found


def _plant(root: Path, rel: str, text: str) -> None:
    path = root / INGEST_DIR / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_import_scan_forms_and_limits__ING_101(tmp_path: Path) -> None:
    forms = {
        "a.py": "import pypdf\n",
        "b.py": "import docx.shared as shared\n",
        "c.py": "from markdown_it import MarkdownIt\n",
        "d.py": "from lxml.etree import XMLParser\n",
        "e.py": "def f():\n    import tree_sitter_python\n",
        "f.py": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import openpyxl\n",
        "g.py": "class C:\n    from ruamel.yaml import YAML\n",
        "h.py": "import charset_normalizer\n",  # a wrapped library outside its wrapper
        "sub/i.py": "import nbformat\n",
    }
    for rel, text in forms.items():
        _plant(tmp_path, rel, text)
    assert parser_library_imports(tmp_path) == [
        ("a.py", "pypdf"),
        ("b.py", "docx"),
        ("c.py", "markdown_it"),
        ("d.py", "lxml"),
        ("e.py", "tree_sitter"),
        ("f.py", "openpyxl"),
        ("g.py", "ruamel"),
        ("h.py", "charset_normalizer"),
        ("sub/i.py", "nbformat"),
    ]
    other = tmp_path / "other"
    allowed = {
        "parsers/pdf.py": "import pypdfium2\n",  # parser modules may import their library
        "decode.py": "import charset_normalizer\n",  # the one wrapper of each wrapped library
        "sniff.py": "import puremagic\n",
        "metadata.py": "import py3langid\nimport dateparser\n",
        "rel.py": "from . import docx\nfrom .parsers import pdf\n",  # the project's own modules
        "dyn.py": "import importlib\nimportlib.import_module('pypdf')\n__import__('lxml')\n",
    }
    for rel, text in allowed.items():
        _plant(other, rel, text)
    # The dynamic imports in `dyn.py` are the scan's stated limit: not seen.
    assert parser_library_imports(other) == []


def test_parser_protocol_returns_only_own_types__ING_101() -> None:
    # Outside `ingest/parsers/`, no ingestion module imports a parser library (each wrapped
    # library only in its one wrapper module).
    assert parser_library_imports(REPO_ROOT) == []
    # Every field of a result survives the JSON round trip, which carries only JSON types.
    region = Region(
        page=2,
        x0=1.0,
        y0=2.5,
        x1=30.0,
        y1=40.0,
        coord_origin="bottom_left",
        unit="pt",
        page_width=612.0,
        page_height=792.0,
        char_start=0,
        char_end=4,
    )
    grid = TableGrid(
        rows=2,
        columns=2,
        header_rows=1,
        caption="Prices",
        cells=(
            TableCell(row=0, column=0, text="a", is_header=True),
            TableCell(row=0, column=1, text="b", is_header=True, box=(1.0, 2.0, 3.0, 4.0)),
            TableCell(row=1, column=0, text="1", col_span=2),
        ),
    )
    result = ParseResult(
        blocks=(
            Block(
                kind="heading",
                text="Intro",
                level=1,
                heading_path=(),
                heading_path_source="heuristic",
                page_start=2,
                page_end=2,
                page_label="ii",
                regions=(region,),
                source_kind="text_layer",
            ),
            Block(
                kind="table",
                text="| a | b |\n| 1 | 1 |",
                table_id="t1",
                table=grid,
                heading_path=("Intro",),
                native={"sheet": "S", "range": [1, 2], "x": None},
            ),
            Block(
                kind="figure",
                text="",
                figure_id="f1",
                figure=Figure(
                    caption="c", alt_text="alt", page=2, box=(0.0, 0.0, 1.0, 1.0), image_ref="img1"
                ),
                ocr_confidence=0.75,
                source_kind="ocr",
            ),
            Block(
                kind="code",
                text="def f(): pass",
                symbol_path="f",
                byte_start=3,
                byte_end=16,
                code_language="python",
                char_start=0,
                char_end=13,
            ),
        ),
        text=None,
        title="T",
        author="A",
        date_candidates=(RawDate(kind="embedded_created", raw_text="D:2020", found_in="pdf_info"),),
        page_count=3,
        properties={"producer": "x", "n": 2, "nested": {"k": [True, 1.5]}},
        capabilities=frozenset({"has_page", "has_regions"}),
        warnings=("w1",),
        parse_status="partial",
    )
    wire = to_json(result)
    text = json.dumps(wire, allow_nan=False, sort_keys=True)
    assert from_json(json.loads(text)) == result
    assert from_json(to_json(ParseResult(blocks=()))) == ParseResult(blocks=())

    # A value of a type the protocol does not hold is refused, never passed through.
    class Foreign:
        pass

    for bad_result in (
        replace(result, properties={"obj": Foreign()}),
        replace(result, properties={"nan": math.nan}),
        replace(result, properties={1: "non-text key"}),
        replace(result, blocks=(Block(kind="paragraph", text="x", native={"o": Foreign()}),)),
    ):
        with pytest.raises(ValueError):
            to_json(bad_result)
    # A wrong shape is refused.
    for bad in _wrong_shapes(wire):
        with pytest.raises(ValueError):
            from_json(bad)


class _ReversedSet(frozenset[str]):
    """A set that iterates in reverse name order, standing for a hash seed that does."""

    def __iter__(self) -> Iterator[str]:
        return iter(sorted(super().__iter__(), reverse=True))


def test_capabilities_are_written_in_name_order__ING_105() -> None:
    """The wire form lists capabilities by name, never in set order (which follows the hash
    seed), so the same parse gives the same bytes (U6-F5 d)."""
    names = _ReversedSet({"has_page", "has_regions", "has_headings", "has_char_offsets"})
    assert list(names) != sorted(names)  # the stand-in iterates out of order
    wire = to_json(ParseResult(blocks=(), capabilities=names))
    assert wire["capabilities"] == sorted(names)


def test_block_carries_heading_path_source__DAT_123__ING_114() -> None:
    """A heading path from the PDF font-size heuristic is marked `heuristic` on the block
    (ING-114 (6), DAT-123), and the mark crosses the parse boundary; unset it is null."""
    plain = to_json(ParseResult(blocks=(Block(kind="paragraph", text="x"),)))
    blocks = plain["blocks"]
    assert isinstance(blocks, list) and blocks[0]["heading_path_source"] is None
    marked = json.loads(json.dumps(plain))
    marked["blocks"][0]["heading_path_source"] = "heuristic"
    back = from_json(marked)
    assert back.blocks[0].heading_path_source == "heuristic"
    assert to_json(back) == marked
    assert from_json(plain).blocks[0].heading_path_source is None
    for bad in ("outline", "", 1, ["heuristic"]):
        wrong = json.loads(json.dumps(plain))
        wrong["blocks"][0]["heading_path_source"] = bad
        with pytest.raises(ValueError):
            from_json(wrong)
    dropped = json.loads(json.dumps(plain))
    del dropped["blocks"][0]["heading_path_source"]
    with pytest.raises(ValueError):
        from_json(dropped)


def _wrong_shapes(wire: dict) -> Iterator[object]:  # type: ignore[type-arg]
    def with_(path: tuple[object, ...], value: object, *, drop: bool = False) -> dict:  # type: ignore[type-arg]
        doc = json.loads(json.dumps(wire))
        node = doc
        for step in path[:-1]:
            node = node[step]
        if drop:
            del node[path[-1]]
        else:
            node[path[-1]] = value
        return doc

    yield "not an object"
    yield [wire]
    yield None
    yield with_(("extra_key",), 1)
    yield with_(("blocks",), None, drop=True)
    yield with_(("blocks",), "x")
    yield with_(("parse_status",), "great")
    yield with_(("capabilities",), ["has_magic"])
    yield with_(("capabilities",), "has_page")
    yield with_(("warnings",), [1])
    yield with_(("page_count",), True)  # a boolean is not an integer
    yield with_(("page_count",), 1.5)
    yield with_(("title",), 5)
    yield with_(("date_candidates", 0, "raw_text"), None)
    yield with_(("date_candidates", 0, "extra"), "x")
    yield with_(("blocks", 0, "kind"), "sidebar")
    yield with_(("blocks", 0, "source_kind"), "guess")
    yield with_(("blocks", 0, "level"), "1")
    yield with_(("blocks", 0, "heading_path"), [1])
    yield with_(("blocks", 0, "regions", 0, "x0"), "1")
    yield with_(("blocks", 0, "regions", 0, "page"), None, drop=True)
    yield with_(("blocks", 1, "table", "cells", 0, "row"), -1 + 0.5)
    yield with_(("blocks", 1, "table", "cells", 1, "box"), [1, 2, 3])
    yield with_(("blocks", 1, "native"), ["not", "an", "object"])
    yield with_(("blocks", 2, "figure", "box"), "box")
    yield with_(("blocks", 2, "ocr_confidence"), "high")
    yield with_(("blocks", 3, "char_start"), "0")
    yield with_(("blocks", 3, "byte_end"), False)


# --- ING-102: pins and extras --------------------------------------------------------------------


@dataclass(frozen=True)
class _FakeParser:
    name: str
    version: str = "9"

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        return ParseResult(blocks=(), text="", warnings=(self.name,))


@dataclass(frozen=True)
class _FakeEntryPoint:
    """An entry point of `retrellysrag.parsers`: its name is the format id it serves. Each
    `load()` call is recorded in `loads`."""

    name: str
    loaded: object
    group: str = ENTRY_POINT_GROUP
    value: str = "fake_extra:EXTRA"
    loads: list[str] = field(default_factory=list, compare=False)

    def load(self) -> object:
        self.loads.append(self.name)
        if isinstance(self.loaded, BaseException):
            raise self.loaded
        return self.loaded


LAYOUT = "ingest.layout.enabled"


def _extra(name: str, formats: frozenset[str], switch: str = LAYOUT) -> ParserExtra:
    return ParserExtra(
        name=name, formats=formats, switch=switch, create=lambda fid: _FakeParser(name)
    )


def _install(monkeypatch: pytest.MonkeyPatch, *eps: _FakeEntryPoint) -> list[str]:
    groups: list[str] = []

    def entry_points(*, group: str) -> list[_FakeEntryPoint]:
        groups.append(group)
        return [ep for ep in eps if ep.group == group]

    monkeypatch.setattr(importlib.metadata, "entry_points", entry_points)
    return groups


def _opts(*, switch: bool = False, pins: dict[str, str] | None = None) -> ParseOptions:
    return ParseOptions(settings={LAYOUT: switch}, pins=pins or {})


def test_pinned_parser_and_entry_point_extra__ING_102(monkeypatch: pytest.MonkeyPatch) -> None:
    base = parser_for("text", ParseOptions())
    assert base.name == "text"
    groups = _install(
        monkeypatch,
        _FakeEntryPoint("text", _extra("fancy-text", frozenset({"text"}))),
        _FakeEntryPoint("pdf", _extra("aa-pdf-layout", frozenset({"pdf"}))),
        _FakeEntryPoint("text", _extra("x", frozenset({"text"})), group="other.group"),
    )
    # An extra for the format replaces the base parser only while its corpus switch is on.
    assert parser_for("text", _opts(switch=False)).name == "text"
    assert parser_for("text", _opts(switch=True)).name == "fancy-text"
    assert groups and set(groups) == {ENTRY_POINT_GROUP}
    # An extra for another format is never used for this one, though its name sorts first and
    # its switch is the same.
    assert parser_for("text", _opts(switch=True)).name != "aa-pdf-layout"
    # A pin names the parser of a format (`ingest.parsers.<format_id>`): it wins over the
    # switch, either way.
    assert parser_for("text", _opts(switch=True, pins={"text": "text"})).name == "text"
    assert parser_for("text", _opts(switch=False, pins={"text": "fancy-text"})).name == (
        "fancy-text"
    )
    # A pin for another format leaves this one alone.
    assert parser_for("text", _opts(switch=False, pins={"pdf": "fancy-text"})).name == "text"
    # A pin that names no installed parser degrades to the unpinned choice and says so
    # (MST-102); the parser the pin would have chosen is not invented.
    choice = choose_parser("text", _opts(switch=False, pins={"text": "missing-parser"}))
    assert choice.parser.name == "text"
    assert any("missing-parser" in w for w in choice.warnings)
    assert choose_parser("text", _opts()).warnings == ()
    # The pin and the switch reach a parse child: the options survive their JSON form.
    opts = _opts(switch=True, pins={"text": "fancy-text", "code:python": "p"})
    wire = json.loads(json.dumps(opts.to_json()))
    assert ParseOptions.from_json(wire) == opts
    for bad in (
        "x",
        {"settings": {}},
        {"settings": [], "pins": {}},
        {"settings": {}, "pins": {"a": 1}},
    ):
        with pytest.raises(ValueError):
            ParseOptions.from_json(bad)


def test_pins_and_switches_come_from_the_settings__ING_102() -> None:
    class View:
        def __init__(self, values: dict[str, object]) -> None:
            self.values = values

        def get(self, key: str) -> object:
            return self.values.get(key)

    view = View(
        {
            "ingest.parsers.text": "fancy-text",
            'ingest.parsers."code:python"': "py-alt",
            "ingest.special.tables": False,
            "ingest.tables.wide_columns": 7,
            "ingest.secrets.mode": "mask",
        }
    )
    settings = IngestSettings.from_view(view)
    assert settings.get("ingest.tables.wide_columns") == 7
    assert settings.get("ingest.secrets.mode") == "mask"
    assert settings.pins == {"text": "fancy-text", "code:python": "py-alt"}
    options = settings.parse_options()
    assert options.pins == {"text": "fancy-text", "code:python": "py-alt"}
    assert options.get("ingest.special.tables") is False
    assert options.get("ingest.tables.wide_columns") == 7
    # The secret-scan settings stay in the parent: a parse child never receives them.
    assert all(not k.startswith("ingest.secrets.") for k in options.settings)


def test_pins_from_a_real_configuration_snapshot__ING_102__CFG_043(data_home: Path) -> None:
    """`from_view` reads a real snapshot: the pattern key `ingest.parsers.<format_id>` is never
    asked for itself (a snapshot refuses it), only each format's pin (U6-F5 a)."""
    write_config(
        data_home,
        '[ingest.parsers]\ntext = "fancy-text"\n"code:python" = "py-alt"\n'
        "[ingest.tables]\nwide_columns = 9\n",
    )
    snap = ConfigService(data_home / "config.toml", default_registry(), NoticeLog()).snapshot()
    settings = IngestSettings.from_view(snap)
    assert settings.pins == {"text": "fancy-text", "code:python": "py-alt"}
    assert settings.get("ingest.tables.wide_columns") == 9
    assert all("<" not in key for key in settings.values)


def test_extra_that_fails_to_load_degrades__ING_102__MST_102(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Any failure to load an extra that could apply (an import error, a native library that
    does not load, an error at import) and an entry point that is not a parser extra degrade to
    the next choice with a warning naming the entry point (MST-102)."""
    for error in (
        ModuleNotFoundError("No module named 'fancy'"),
        OSError("[WinError 126] the native library did not load"),
        RuntimeError("an error at import"),
    ):
        _install(
            monkeypatch,
            _FakeEntryPoint("text", error, value="broken_extra:EXTRA"),
            _FakeEntryPoint("text", object(), value="wrong_extra:EXTRA"),
        )
        choice = choose_parser("text", _opts(switch=True))
        assert choice.parser.name == "text", error
        assert len(choice.warnings) == 2, error
        assert any("broken_extra:EXTRA" in w for w in choice.warnings), error
        assert any("wrong_extra:EXTRA" in w for w in choice.warnings), error
    # A broken extra degrades to the next extra for the format whose switch is on, not
    # straight to the base parser.
    _install(
        monkeypatch,
        _FakeEntryPoint("text", OSError("no DLL"), value="broken_extra:EXTRA"),
        _FakeEntryPoint("text", _extra("zz-text", frozenset({"text"})), value="good:EXTRA"),
    )
    choice = choose_parser("text", _opts(switch=True))
    assert choice.parser.name == "zz-text"
    assert len(choice.warnings) == 1 and "broken_extra:EXTRA" in choice.warnings[0]
    # An interrupt is not a load failure: it propagates.
    _install(monkeypatch, _FakeEntryPoint("text", KeyboardInterrupt(), value="k:EXTRA"))
    with pytest.raises(KeyboardInterrupt):
        choose_parser("text", _opts(switch=True))


def _failing_extra(name: str, formats: frozenset[str], error: Exception) -> ParserExtra:
    def create(format_id: str) -> Parser:
        raise error

    return ParserExtra(name=name, formats=formats, switch=LAYOUT, create=create)


def test_extra_whose_parser_fails_to_build_degrades__ING_102__MST_102(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An extra whose parser cannot be built (its library imported in `create` fails) is
    passed over with a warning: the next extra whose switch is on, else the base parser. A
    pinned extra that fails the same way degrades to the unpinned choice."""
    for error in (OSError("no DLL"), RuntimeError("an error at import")):
        _install(
            monkeypatch,
            _FakeEntryPoint("text", _failing_extra("aa-broken", frozenset({"text"}), error)),
            _FakeEntryPoint("text", _extra("bb-good", frozenset({"text"}))),
        )
        choice = choose_parser("text", _opts(switch=True))
        assert choice.parser.name == "bb-good", error
        assert len(choice.warnings) == 1 and "aa-broken" in choice.warnings[0], error
        pinned = choose_parser("text", _opts(switch=False, pins={"text": "aa-broken"}))
        assert pinned.parser.name == "text", error
        assert any("aa-broken" in w for w in pinned.warnings), error
        # With the switch on, the unpinned choice does not try the failed extra a second time.
        pinned = choose_parser("text", _opts(switch=True, pins={"text": "aa-broken"}))
        assert pinned.parser.name == "bb-good", error
        assert len(pinned.warnings) == 2, (error, pinned.warnings)
        _install(
            monkeypatch,
            _FakeEntryPoint("text", _failing_extra("aa-broken", frozenset({"text"}), error)),
        )
        alone = choose_parser("text", _opts(switch=True))
        assert alone.parser.name == "text", error
        assert len(alone.warnings) == 1 and "aa-broken" in alone.warnings[0], error


def test_only_extras_that_could_apply_are_loaded__ING_102__MST_102(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An extra for another format, broken at import, never touches this format: it is not
    loaded, whatever its switch says, and adds no warning (U6-F1). A pin of the base parser
    loads no extra at all."""
    for error in (OSError("[WinError 126] torch DLL"), RuntimeError("an error at import")):
        other = _FakeEntryPoint("pdf", error, value="layout_extra:PDF")
        _install(monkeypatch, other)
        for switch in (False, True):
            for pins in ({}, {"text": "text"}):
                choice = choose_parser("text", _opts(switch=switch, pins=pins))
                assert choice.parser.name == "text", (error, switch, pins)
                assert choice.warnings == (), (error, switch, pins)
        assert other.loads == [], error
        # The base parser pinned: an extra for the format itself, broken at import, is not
        # loaded either, though its switch is on.
        own = _FakeEntryPoint("text", error, value="text_extra:TEXT")
        _install(monkeypatch, own)
        choice = choose_parser("text", _opts(switch=True, pins={"text": "text"}))
        assert (choice.parser.name, choice.warnings) == ("text", ())
        assert own.loads == [], error
        # Unpinned, the extra for the format is loaded, fails and degrades with a warning.
        choice = choose_parser("text", _opts(switch=True))
        assert choice.parser.name == "text"
        assert len(choice.warnings) == 1 and "text_extra:TEXT" in choice.warnings[0]
        assert own.loads == ["text"], error


def test_entry_point_whose_extra_does_not_serve_its_format_is_skipped__ING_102(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An entry point is named by the format it serves; one whose extra does not list that
    format is a misregistration, passed over with a warning."""
    _install(
        monkeypatch,
        _FakeEntryPoint("text", _extra("pdf-only", frozenset({"pdf"})), value="mis:REG"),
    )
    choice = choose_parser("text", _opts(switch=True))
    assert choice.parser.name == "text"
    assert len(choice.warnings) == 1 and "mis:REG" in choice.warnings[0]


def test_extras_for_one_format_are_tried_in_name_order__ING_102(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two extras for one format with their switches on: the first by name replaces the base
    parser, whatever order the environment lists them in (U6-F5 b)."""
    for order in (("bb-second", "aa-first"), ("aa-first", "bb-second")):
        _install(
            monkeypatch,
            *(_FakeEntryPoint("text", _extra(n, frozenset({"text"}))) for n in order),
        )
        assert parser_for("text", _opts(switch=True)).name == "aa-first", order


OCR = "ingest.special.ocr"


def test_switch_is_on_for_true_or_an_enum_value_other_than_off__ING_102__ING_152(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An extra's switch is on for the boolean `True` or for an enum value other than `off`:
    the OCR extra (`ingest.special.ocr`: `auto`, `off`, `force`) serves images under `auto` and
    `force` (ING-152). `image` has no base parser, so with the switch off it is unsupported."""
    _install(
        monkeypatch,
        _FakeEntryPoint("image", _extra("ocr", frozenset({"image"}), switch=OCR)),
        _FakeEntryPoint("text", _extra("fancy-text", frozenset({"text"}))),
    )
    for value in ("auto", "force"):
        assert parser_for("image", ParseOptions(settings={OCR: value})).name == "ocr", value
    for value in ("off", None, False, 1):
        with pytest.raises(RagError) as exc:
            parser_for("image", ParseOptions(settings={OCR: value}))
        assert exc.value.code == "ING_UNSUPPORTED_FORMAT", value
    with pytest.raises(RagError):
        parser_for("image", ParseOptions())  # the switch absent is off
    # A boolean switch: `True` is on; `False` and a truthy non-boolean are not.
    assert parser_for("text", ParseOptions(settings={LAYOUT: True})).name == "fancy-text"
    for value in (False, 1, "off"):
        assert parser_for("text", ParseOptions(settings={LAYOUT: value})).name == "text", value


# --- ING-105: deterministic extraction -----------------------------------------------------------

# One fixture per format with a parser so far; each parser task adds its own formats' fixtures.
FIXTURES: dict[str, tuple[str, bytes]] = {
    "text_paragraphs": ("text", b"alpha beta\ngamma\n\n\ndelta\r\nepsilon\r\rzeta\n"),
    "text_latin1": (
        "text",
        ("Grüße aus München! Die Straße führt über die Brücke.\n\n" * 6).encode("latin-1"),
    ),
    "text_utf16": ("text", codecs.BOM_UTF16_LE + "one\n\ntwo \U0001f600\n".encode("utf-16-le")),
    "text_undecodable": ("text", codecs.BOM_UTF8 + b"bad \xff\xfe bytes\n\nmore"),
}

_CHILD = """
import json, sys
from retrellysrag.ingest.assemble import assemble
from retrellysrag.ingest.blocks import to_json
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.ingest.parsers import parser_for
spec = json.loads(open(sys.argv[1], encoding="utf-8").read())
out = {}
for name, (format_id, path) in sorted(spec.items()):
    data = open(path, "rb").read()
    parser = parser_for(format_id, ParseOptions())
    result = parser.parse(data, ParseOptions())
    out[name] = {"parser": [parser.name, parser.version], "result": to_json(result),
                 "text": assemble(result).text}
sys.stdout.write(json.dumps(out, sort_keys=True, ensure_ascii=True))
"""


def _in_process(spec: dict[str, tuple[str, str]]) -> dict[str, object]:
    out: dict[str, object] = {}
    for name, (format_id, path) in sorted(spec.items()):
        parser = parser_for(format_id, ParseOptions())
        result = parser.parse(Path(path).read_bytes(), ParseOptions())
        out[name] = {
            "parser": [parser.name, parser.version],
            "result": to_json(result),
            "text": assemble(result).text,
        }
    return json.loads(json.dumps(out, sort_keys=True, ensure_ascii=True))


@pytest.mark.slow
def test_same_bytes_same_result__ING_105(tmp_path: Path) -> None:
    assert {fmt for fmt, _ in FIXTURES.values()} <= set(registry())
    spec: dict[str, tuple[str, str]] = {}
    for name, (format_id, data) in FIXTURES.items():
        path = tmp_path / f"{name}.bin"
        path.write_bytes(data)
        spec[name] = (format_id, str(path))
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    outputs: list[str] = []
    for seed in ("1", "2"):
        env = dict(os.environ, PYTHONHASHSEED=seed, PYTHONUTF8="1")
        proc = subprocess.Popen(
            [sys.executable, "-c", _CHILD, str(spec_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=env,
            cwd=str(tmp_path),
        )
        try:
            out, err = proc.communicate(timeout=120)
        finally:
            # On a timeout or any failure, the tree goes: on Windows the venv's python is a
            # launcher whose child is the real interpreter (.claude/rules/testing.md).
            stop(proc)
        assert proc.returncode == 0, err
        outputs.append(out)
    assert outputs[0] == outputs[1]
    assert json.loads(outputs[0]) == _in_process(spec)


@pytest.mark.parametrize("error", [TypeError("bad entry_points.txt"), OSError("unreadable")])
def test_unreadable_entry_point_metadata_degrades_to_the_base_parser__ING_102__MST_102(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """A malformed `entry_points.txt` of any installed package makes `entry_points()` raise;
    the base parser is still chosen, with a warning (U6-R1)."""

    def entry_points(*, group: str) -> list[_FakeEntryPoint]:
        raise error

    monkeypatch.setattr(importlib.metadata, "entry_points", entry_points)
    choice = choose_parser("text", _opts(switch=True))
    assert choice.parser.name == "text"
    assert any("entry point" in w for w in choice.warnings)
