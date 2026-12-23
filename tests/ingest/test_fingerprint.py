"""The processing fingerprint (M1 P2 Task 37; spec 03 section 4, ING-045, MST-126, D-114).

The golden vectors are written out here from spec 03's text, so a change to the bytes of the
encoding (a float written without `.0`, ASCII escapes, unsorted keys) fails a test.
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
from collections.abc import Mapping
from typing import Any

import pytest

from retrellysrag.config.registry import default_registry
from retrellysrag.ingest import fingerprint as fp
from retrellysrag.ingest.fingerprint import (
    OPTIONS,
    options_for,
    processing_array,
    processing_fingerprint,
    toggles_for,
)
from retrellysrag.ingest.formats import FORMATS, IngestSettings, ParseOptions
from retrellysrag.model.ids import canonical_json
from retrellysrag.security.injection import injection_rules_version
from retrellysrag.security.secrets import AllowEntry, ExtraRule, RuleSet, secret_rules_array
from tests.support.spec_tables import (
    INGEST_SPEC,
    SPECS,
    code_names,
    section_lines,
    table_rows,
)

SECRET_RULES_JSON = (
    '["secret_rules","1",[{"path_glob":"docs/Straße/*","regex":null,"rule":null,'
    '"value_sha256":null}],["secret.entropy","secret.jwt"],[]]'
)
SECRET_RULES_SHA = "92f1f935e32df2a30e6525029ac3bf85663706d77d432098c40df01bfb588442"
SIZING = "tok@" + "0" * 64


def processing_json(ratio: str) -> str:
    return (
        '["processing","pypdfium2","4.30.0",{"ingest.special.figures_describe":"off",'
        '"ingest.special.figures_extract":"off","ingest.special.formulas":"off",'
        '"ingest.special.ocr":"off","ingest.special.tables":"on"},'
        f'{{"ingest.pdf.heading_size_ratio":{ratio},"ingest.secrets.mode":"mask",'
        '"ingest.tags.path_rules":[]},"1.0+0a1b2c3d",'
        f'"{SIZING}","{SECRET_RULES_SHA}","1"]'
    )


PROCESSING_SHA = "d48c2124496acd8057962a36ebb741629b0ca1b79c911619307a51469b60cbaa"
WHOLE_FLOAT_SHA = "5445c6d036bb5d15f6b2183fc66e66a67d7e9b46acbe4a81f238dfc7fc46768a"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def golden_rules(*, reason: str = "fixture", disabled: tuple[str, ...] = ()) -> RuleSet:
    return RuleSet(
        version="1",
        allowlist=(
            AllowEntry(
                reason=reason,
                rule=None,
                path_glob="docs/Straße/*",
                value_sha256=None,
                regex=None,
            ),
        ),
        disabled=frozenset(disabled or ("secret.jwt", "secret.entropy")),
        extra=(),
    )


def golden_array(rules: RuleSet, ratio: object = 1.15) -> list[Any]:
    return processing_array(
        parser_name="pypdfium2",
        parser_version="4.30.0",
        toggles={
            "ingest.special.tables": "on",
            "ingest.special.figures_extract": "off",
            "ingest.special.figures_describe": "off",
            "ingest.special.ocr": "off",
            "ingest.special.formulas": "off",
        },
        options={
            "ingest.pdf.heading_size_ratio": ratio,
            "ingest.secrets.mode": "mask",
            "ingest.tags.path_rules": [],
        },
        chunker_version="1.0+0a1b2c3d",
        sizing_tokenizer=SIZING,
        secret_rules_fingerprint=rules.fingerprint(),
        injection_rules_version="1",
    )


def encode(array: object) -> bytes:
    return canonical_json(array).encode("utf-8")


def test_golden_vectors__ING_045__MST_126() -> None:
    rules = golden_rules()
    # The secret_rules array and its hash.
    assert encode(secret_rules_array(rules)) == SECRET_RULES_JSON.encode("utf-8")
    assert sha(SECRET_RULES_JSON) == SECRET_RULES_SHA
    assert rules.fingerprint() == SECRET_RULES_SHA
    # The processing array and its hash.
    assert encode(golden_array(rules)) == processing_json("1.15").encode("utf-8")
    assert sha(canonical_json(golden_array(rules))) == PROCESSING_SHA
    # A whole float configured as the integer 2 is written 2.0.
    assert encode(golden_array(rules, ratio=2)) == processing_json("2.0").encode("utf-8")
    assert sha(canonical_json(golden_array(rules, ratio=2))) == WHOLE_FLOAT_SHA
    # The reason of an allow-list entry and the order of `disabled` change neither value.
    other = golden_rules(reason="another reason", disabled=("secret.entropy", "secret.jwt"))
    assert other.fingerprint() == SECRET_RULES_SHA
    assert sha(canonical_json(golden_array(other))) == PROCESSING_SHA


# Floats a key accepts but no default holds, with the bytes Python's `repr` writes (what
# `json.dumps` gives) and the hash of the processing array that holds them (spec 03 review F4):
# exponent form from 1e16 up and below 1e-4, with a two-digit exponent at least; zero and
# negative zero positional (spec 03 pass 2 review F2).
EXPONENT_FLOATS = (
    (1e16, "1e+16", "dfa63e7bbc00258823c861faebc14bf8c259978257e13f0e873a7eba81ccc489"),
    (10**16, "1e+16", "dfa63e7bbc00258823c861faebc14bf8c259978257e13f0e873a7eba81ccc489"),
    (0.00001, "1e-05", "0b9585f1e2fe637e5e37955d8a6af1c6106a83ff27399cf9da1f9429d45331ea"),
    (0.0001, "0.0001", "be696e25cef4586de5b6d86bd0811cdb55295d3be335379c0e87fde4644d6759"),
    (
        9999999999999998.0,
        "9999999999999998.0",
        "72321c78d8c15dc9b1eab5936d718252635d4b5158569f6baa493b2e2d772ff0",
    ),
    (0.0, "0.0", "7dc7747e79a05858d9b93226e8ce125b1029f950c004c1942531dad2f1889deb"),
    (-0.0, "-0.0", "49ce4426d4ae94b360831e5ea05cb426812f90acb3ae69a1519926ac021fc19c"),
)


@pytest.mark.parametrize(("ratio", "written", "digest"), EXPONENT_FLOATS)
def test_golden_vectors_of_configured_floats_at_the_exponent_edges__ING_045__MST_126(
    ratio: object, written: str, digest: str
) -> None:
    """D-114's bytes are fixed for every value a float key accepts, not only for defaults: a
    configured `1e16` (`ingest.pdf.heading_size_ratio` has no maximum) is written `1e+16`, and
    `0.00001` (`ingest.ocr.min_confidence`, the entropy keys) `1e-05`; just inside each edge the
    form is positional (spec 03 section 4; the spec review's F4)."""
    rules = golden_rules()
    assert encode(golden_array(rules, ratio=ratio)) == processing_json(written).encode("utf-8")
    assert sha(processing_json(written)) == digest
    assert sha(canonical_json(golden_array(rules, ratio=ratio))) == digest


def test_disabled_rules_are_sorted_by_code_point_in_the_bytes__ING_045() -> None:
    """A frozenset iterates in an order that varies by process; the bytes must not (eight ids
    make a sorted iteration by chance about one in forty thousand)."""
    ids = [f"secret.rule_{c}" for c in "hgfedcba"] + ["secret.Z", "secret.\u00e9"]
    rules = RuleSet(version="1", allowlist=(), disabled=frozenset(ids), extra=())
    assert secret_rules_array(rules)[3] == sorted(ids)
    assert encode(secret_rules_array(rules)).startswith(b'["secret_rules","1",[],["secret.Z",')


# --- the options table --------------------------------------------------------------------------


def spec_options_table() -> list[tuple[str, str, tuple[str, ...]]]:
    """Spec 03 section 4's `options` table: (key, JSON type, applies to) in key order."""
    lines = section_lines(INGEST_SPEC, "## 4. ")
    start = next(i for i, line in enumerate(lines) if line.startswith("| `options` key"))
    end = start
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    out: list[tuple[str, str, tuple[str, ...]]] = []
    for key_cell, type_cell, applies_cell, _changes in table_rows(lines[start:end]):
        key_groups = [code_names(group) for group in key_cell.split(";")]
        type_groups = [[t.strip() for t in group.split(",")] for group in type_cell.split(";")]
        assert len(key_groups) == len(type_groups), key_cell
        if "has_tables" in applies_cell:
            applies: tuple[str, ...] = ("capability:has_tables",)
        elif "`git_file`" in applies_cell:
            applies = ("source:git_file",)
        elif applies_cell == "all":
            applies = ("all",)
        else:
            applies = tuple(f"format:{name}" for name in code_names(applies_cell))
        for names, types in zip(key_groups, type_groups, strict=True):
            assert len(names) == len(types), key_cell
            first = names[0]
            for name, json_type in zip(names, types, strict=True):
                key = name if not name.startswith(".") else first.rsplit(".", 1)[0] + name
                out.append((key, json_type, applies))
    return out


def test_options_table_matches_spec__MST_126() -> None:
    rows = spec_options_table()
    assert len(rows) == 24
    assert [(o.key, o.json_type, o.applies_to) for o in OPTIONS] == rows
    # Keys are unique and every key a registered setting also has the type the table gives it.
    assert len({o.key for o in OPTIONS}) == len(OPTIONS)
    registry = default_registry()
    type_of = {"string": {"enum", "text"}, "integer": {"int"}, "float": {"number"}}
    type_of.update({"boolean": {"bool"}, "list": {"list"}})
    for option in OPTIONS:
        spec = registry.lookup(option.key)
        if spec is not None:
            assert spec.type in type_of[option.json_type], option.key


def spec_08_scope_keys() -> list[str]:
    path = SPECS / "08-conflict-resolution.md"
    row = next(
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("| `conflicts.scope_keys` |")
    )
    return [name.strip() for name in row.split("|")[3].split(",")]


def spec_12_default_cell(first_key: str) -> list[str]:
    path = SPECS / "12-configuration.md"
    row = next(
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith(f"| `{first_key}`")
    )
    return [c.strip().strip("`") for c in row.split("|")[3].split(",")]


def test_defaults_match_the_registry_and_spec_12__ING_045() -> None:
    """A key's default in the table is the registry's while it is registered, and spec 12's (or
    spec 08's, for `conflicts.scope_keys`) while it is not (spec 12 section 13)."""
    registry = default_registry()
    unregistered = []
    for option in OPTIONS:
        spec = registry.lookup(option.key)
        if spec is None:
            unregistered.append(option.key)
            continue
        assert option.default == spec.default, option.key
        assert type(option.default) is type(spec.default), option.key
    assert unregistered == [
        "ingest.ocr.engine",
        "ingest.ocr.min_confidence",
        "conflicts.scope_keys",
    ]
    by_key = {o.key: o for o in OPTIONS}
    engine, _min_chars, min_confidence = spec_12_default_cell("ingest.ocr.engine")
    assert by_key["ingest.ocr.engine"].default == engine
    assert by_key["ingest.ocr.min_confidence"].default == float(min_confidence)
    assert by_key["conflicts.scope_keys"].default == spec_08_scope_keys()
    assert by_key["ingest.git.max_history_commits"].default == int(
        spec_12_default_cell("ingest.git.max_history_commits")[0]
    )


def test_float_defaults_are_below_1e16__ING_045__MST_126() -> None:
    """Spec 03 section 4 writes a float "in the shortest form that reads back as the same float,
    with `.0` for a whole value". That rule is unambiguous below 1e16 only: from there Python
    writes an exponent (`1e+16`) and another reading writes `10000000000000000.0` (U15-F14).
    Every float default of the table, and the registry's where the key is registered, stays
    below it, and each is written in positional form with a decimal point."""
    registry = default_registry()
    floats = [o for o in OPTIONS if o.json_type == "float"]
    assert {o.key for o in floats} == {
        "ingest.secrets.entropy.base64_min",
        "ingest.secrets.entropy.hex_min",
        "ingest.pdf.heading_size_ratio",
        "ingest.ocr.min_confidence",
    }
    for option in floats:
        spec = registry.lookup(option.key)
        defaults = [option.default] + ([] if spec is None else [spec.default])
        for default in defaults:
            assert isinstance(default, float), option.key
            assert abs(default) < 1e16, option.key
            written = canonical_json([default])[1:-1]
            assert re.fullmatch(r"-?\d+\.\d+", written), (option.key, written)
            assert float(written) == default, option.key


# --- options_for --------------------------------------------------------------------------------

UNREGISTERED_DEFAULTS = {
    "ingest.ocr.engine": "rapidocr",
    "ingest.ocr.min_confidence": 0.5,
    "conflicts.scope_keys": [
        "project",
        "product",
        "version",
        "as_of",
        "environment",
        "platform",
        "jurisdiction",
    ],
}


def caps(format_id: str) -> frozenset[str]:
    return FORMATS[format_id].capabilities


def opts(format_id: str, **values: object) -> dict[str, object]:
    settings = IngestSettings(values={k.replace("__", "."): v for k, v in values.items()})
    return options_for(format_id, caps(format_id), settings)


def test_options_present_at_default_and_only_for_their_formats__ING_045() -> None:
    always = {
        "ingest.secrets.mode": "mask",
        "ingest.secrets.entropy.min_length": 20,
        "ingest.secrets.entropy.base64_min": 4.0,
        "ingest.secrets.entropy.hex_min": 3.0,
        "ingest.secrets.max_line_chars": 100000,
        "ingest.injection.mode": "flag",
        "ingest.injection.allow_paths": [],
        "ingest.dates.body_scan_chars": 20000,
        "ingest.dates.body_max_candidates": 10,
        "ingest.language.detect": True,
        "ingest.scope.path_rules": [],
        "ingest.scope.metadata_keys": [],
        "ingest.scope.use_git_tag": True,
        "conflicts.scope_keys": UNREGISTERED_DEFAULTS["conflicts.scope_keys"],
        "ingest.tags.path_rules": [],
    }
    tables = {"ingest.tables.wide_columns": 12, "ingest.tables.summary_rows": 3}
    pdf = {"ingest.pdf.strip_running_headers": True, "ingest.pdf.heading_size_ratio": 1.15}
    ocr_pages = {"ingest.ocr.min_chars_per_page": 20}
    ocr = {"ingest.ocr.engine": "rapidocr", "ingest.ocr.min_confidence": 0.5}
    # An empty settings object: every key at its default, registered or not.
    assert opts("docx") == {**always, **tables}
    assert opts("pdf") == {**always, **pdf, **ocr_pages, **ocr}
    assert opts("image") == {**always, **ocr}
    assert opts("ipynb") == {**always, "ingest.notebook.include_outputs": False}
    assert opts("text") == always
    assert opts("code:python") == always
    for format_id, entry in FORMATS.items():
        got = opts(format_id)
        assert ("ingest.tables.wide_columns" in got) == ("has_tables" in entry.capabilities)
        assert ("ingest.pdf.heading_size_ratio" in got) == (format_id == "pdf")
        assert ("ingest.ocr.min_chars_per_page" in got) == (format_id == "pdf")
        assert ("ingest.ocr.engine" in got) == (format_id in {"pdf", "image"})
        assert ("ingest.notebook.include_outputs" in got) == (format_id == "ipynb")
        # M1 has no `git_file` source: the history key is in no version's options.
        assert "ingest.git.max_history_commits" not in got
    # Registering the unregistered keys later changes no fingerprint: the registered default
    # given explicitly is the same as the key absent.
    explicit = {k: v for k, v in UNREGISTERED_DEFAULTS.items()}
    full = IngestSettings(values=explicit)
    assert options_for("pdf", caps("pdf"), full) == opts("pdf")


def test_option_values_are_read_from_the_settings_in_their_json_type__MST_126() -> None:
    got = opts(
        "pdf",
        ingest__pdf__heading_size_ratio=2,
        ingest__secrets__entropy__base64_min=5,
        ingest__ocr__min_confidence=1,
        ingest__tags__path_rules=({"glob": "a/*", "tags": ["x"]},),
    )
    assert type(got["ingest.pdf.heading_size_ratio"]) is float
    assert got["ingest.pdf.heading_size_ratio"] == 2.0
    assert type(got["ingest.secrets.entropy.base64_min"]) is float
    assert type(got["ingest.ocr.min_confidence"]) is float
    assert type(got["ingest.ocr.min_chars_per_page"]) is int
    assert got["ingest.tags.path_rules"] == [{"glob": "a/*", "tags": ["x"]}]
    assert type(got["ingest.tags.path_rules"]) is list
    # The float form reaches the bytes.
    assert b'"ingest.pdf.heading_size_ratio":2.0,' in encode(got)
    # An integer key stays an integer; a boolean is not an integer.
    assert encode({"k": opts("pdf")["ingest.ocr.min_chars_per_page"]}) == b'{"k":20}'
    with pytest.raises(TypeError, match="ingest.ocr.min_chars_per_page"):
        opts("pdf", ingest__ocr__min_chars_per_page=True)
    with pytest.raises(TypeError, match="ingest.pdf.heading_size_ratio"):
        opts("pdf", ingest__pdf__heading_size_ratio="1.15")
    with pytest.raises(TypeError, match="ingest.secrets.mode"):
        opts("docx", ingest__secrets__mode=1)
    with pytest.raises(TypeError, match="ingest.language.detect"):
        opts("docx", ingest__language__detect="yes")
    with pytest.raises(TypeError, match="ingest.scope.metadata_keys"):
        opts("docx", ingest__scope__metadata_keys="a")
    with pytest.raises(TypeError, match="ingest.pdf.heading_size_ratio"):
        opts("pdf", ingest__pdf__heading_size_ratio=float("nan"))


def test_processing_array_converts_and_refuses_unknown_option_keys__MST_126() -> None:
    array = golden_array(golden_rules(), ratio=2)
    assert type(array[4]["ingest.pdf.heading_size_ratio"]) is float
    with pytest.raises(ValueError, match="ingest.unknown"):
        processing_array(
            parser_name="p",
            parser_version="1",
            toggles={},
            options={"ingest.unknown": 1},
            chunker_version="c",
            sizing_tokenizer="chars4",
            secret_rules_fingerprint="0" * 64,
            injection_rules_version="1",
        )


# --- toggles ------------------------------------------------------------------------------------

TOGGLE_KEYS = (
    "ingest.special.tables",
    "ingest.special.figures_extract",
    "ingest.special.figures_describe",
    "ingest.special.ocr",
    "ingest.special.formulas",
)


def toggles(*, ocr_installed: bool = False, formulas_provided: bool = False, **values: object):
    settings = IngestSettings(values={k.replace("__", "."): v for k, v in values.items()})
    return toggles_for(settings, ocr_installed=ocr_installed, formulas_provided=formulas_provided)


def test_toggles_resolve_as_spec_03_states__ING_045__MST_126() -> None:
    # Defaults: tables on, the figure toggles off; ocr and formulas off while nothing provides them.
    assert toggles() == {
        "ingest.special.tables": "on",
        "ingest.special.figures_extract": "off",
        "ingest.special.figures_describe": "off",
        "ingest.special.ocr": "off",
        "ingest.special.formulas": "off",
    }
    assert set(toggles()) == set(TOGGLE_KEYS)
    got = toggles(
        ingest__special__tables=False,
        ingest__special__figures_extract=True,
        ingest__special__figures_describe=True,
    )
    assert [got[k] for k in TOGGLE_KEYS[:3]] == ["off", "on", "on"]
    # ocr: off when set off or when the extra is missing; on for auto; force for force.
    ocr = "ingest.special.ocr"
    assert toggles(ocr_installed=True)[ocr] == "on"
    assert toggles(ocr_installed=True, ingest__special__ocr="force")[ocr] == "force"
    assert toggles(ocr_installed=True, ingest__special__ocr="off")[ocr] == "off"
    assert toggles(ocr_installed=False, ingest__special__ocr="force")[ocr] == "off"
    assert toggles(ocr_installed=False, ingest__special__ocr="auto")[ocr] == "off"
    # formulas: on for auto and on when a parser provides them; otherwise off.
    formulas = "ingest.special.formulas"
    assert toggles(formulas_provided=True)[formulas] == "on"
    assert toggles(formulas_provided=True, ingest__special__formulas="on")[formulas] == "on"
    assert toggles(formulas_provided=True, ingest__special__formulas="off")[formulas] == "off"
    assert toggles(formulas_provided=False, ingest__special__formulas="on")[formulas] == "off"
    # Installing an extra changes the fingerprint's toggles object.
    assert toggles(ocr_installed=True) != toggles(ocr_installed=False)
    assert toggles(formulas_provided=True) != toggles(formulas_provided=False)


# --- the whole fingerprint ----------------------------------------------------------------------


@dataclasses.dataclass
class FakeParser:
    name: str = "fakepdf"
    version: str = "2.1"

    def parse(self, data: bytes, options: ParseOptions) -> Any:  # never called
        raise AssertionError("the fingerprint does not parse")


def plain_rules() -> RuleSet:
    return RuleSet(version="7", allowlist=(), disabled=frozenset(), extra=())


def fingerprint_of(
    format_id: str = "docx",
    settings: IngestSettings | None = None,
    *,
    parser: FakeParser | None = None,
    chunker_version: str = "1.0+abc",
    sizing_tokenizer: str = "chars4",
    rules: RuleSet | None = None,
    **kw: bool,
) -> str:
    return processing_fingerprint(
        parser or FakeParser(),
        format_id,
        settings or IngestSettings(),
        chunker_version=chunker_version,
        sizing_tokenizer=sizing_tokenizer,
        rules=rules or plain_rules(),
        **kw,
    )


def test_fingerprint_is_the_hash_of_the_encoded_array__ING_045__MST_126() -> None:
    rules = plain_rules()
    expected_options = canonical_json(opts("docx"))
    expected = (
        '["processing","fakepdf","2.1",{"ingest.special.figures_describe":"off",'
        '"ingest.special.figures_extract":"off","ingest.special.formulas":"off",'
        '"ingest.special.ocr":"off","ingest.special.tables":"on"},'
        f"{expected_options},"
        f'"1.0+abc","chars4","{rules.fingerprint()}","{injection_rules_version()}"]'
    )
    got = fingerprint_of()
    assert got == sha(expected)
    assert re.fullmatch(r"[0-9a-f]{64}", got)
    # The default options of a docx, written out.
    assert expected_options == (
        '{"conflicts.scope_keys":["project","product","version","as_of","environment",'
        '"platform","jurisdiction"],"ingest.dates.body_max_candidates":10,'
        '"ingest.dates.body_scan_chars":20000,"ingest.injection.allow_paths":[],'
        '"ingest.injection.mode":"flag","ingest.language.detect":true,'
        '"ingest.scope.metadata_keys":[],"ingest.scope.path_rules":[],'
        '"ingest.scope.use_git_tag":true,"ingest.secrets.entropy.base64_min":4.0,'
        '"ingest.secrets.entropy.hex_min":3.0,"ingest.secrets.entropy.min_length":20,'
        '"ingest.secrets.max_line_chars":100000,"ingest.secrets.mode":"mask",'
        '"ingest.tables.summary_rows":3,"ingest.tables.wide_columns":12,'
        '"ingest.tags.path_rules":[]}'
    )


def test_each_slot_changes_the_fingerprint__ING_045__MST_126(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = fingerprint_of()
    assert fingerprint_of() == base
    changed = {
        "parser name": fingerprint_of(parser=FakeParser(name="other")),
        "parser version": fingerprint_of(parser=FakeParser(version="2.2")),
        "toggle": fingerprint_of(settings=IngestSettings(values={"ingest.special.tables": False})),
        "ocr installed": fingerprint_of(ocr_installed=True),
        "formulas provided": fingerprint_of(formulas_provided=True),
        "option": fingerprint_of(settings=IngestSettings(values={"ingest.secrets.mode": "skip"})),
        "chunker": fingerprint_of(chunker_version="1.0+abd"),
        "sizing tokenizer": fingerprint_of(sizing_tokenizer="tok@" + "1" * 64),
        "secret rules": fingerprint_of(
            rules=RuleSet(
                version="7",
                allowlist=(),
                disabled=frozenset(),
                extra=(ExtraRule(id="x.y", regex="a+", group=None),),
            )
        ),
        "secret rules version": fingerprint_of(
            rules=RuleSet(version="8", allowlist=(), disabled=frozenset(), extra=())
        ),
    }
    monkeypatch.setattr(fp, "injection_rules_version", lambda: "next")
    changed["injection rules version"] = fingerprint_of()
    assert all(value != base for value in changed.values()), changed
    assert len(set(changed.values())) == len(changed)
    monkeypatch.undo()
    assert fingerprint_of() == base


def test_secret_mode_is_in_the_fingerprint_first__ING_045() -> None:
    """The scan mode decides whether a version exists and what text it stores, so it is an
    `options` key of every format."""
    for format_id in ("docx", "pdf", "text", "code:python", "ipynb", "image"):
        modes = {
            fingerprint_of(format_id, IngestSettings(values={"ingest.secrets.mode": mode}))
            for mode in ("off", "report", "mask", "skip")
        }
        assert len(modes) == 4, format_id


def test_a_pdf_option_changes_a_pdf_and_leaves_a_docx_unchanged__ING_045() -> None:
    pdf_changed = IngestSettings(values={"ingest.pdf.heading_size_ratio": 1.3})
    assert fingerprint_of("pdf", pdf_changed) != fingerprint_of("pdf")
    assert fingerprint_of("docx", pdf_changed) == fingerprint_of("docx")
    assert fingerprint_of("text", pdf_changed) == fingerprint_of("text")
    # A table option changes a format with tables and not a PDF (ING-146).
    tables = IngestSettings(values={"ingest.tables.wide_columns": 5})
    assert fingerprint_of("docx", tables) != fingerprint_of("docx")
    assert fingerprint_of("pdf", tables) == fingerprint_of("pdf")
    # The OCR page threshold is a PDF option only; the engine reaches pdf and image.
    pages = IngestSettings(values={"ingest.ocr.min_chars_per_page": 40})
    assert fingerprint_of("pdf", pages) != fingerprint_of("pdf")
    assert fingerprint_of("image", pages) == fingerprint_of("image")
    engine = IngestSettings(values={"ingest.ocr.engine": "tesseract"})
    assert fingerprint_of("pdf", engine) != fingerprint_of("pdf")
    assert fingerprint_of("image", engine) != fingerprint_of("image")
    assert fingerprint_of("docx", engine) == fingerprint_of("docx")
    # A notebook option reaches a notebook only.
    nb = IngestSettings(values={"ingest.notebook.include_outputs": True})
    assert fingerprint_of("ipynb", nb) != fingerprint_of("ipynb")
    assert fingerprint_of("text", nb) == fingerprint_of("text")


def test_an_unregistered_key_at_its_default_changes_nothing__ING_045() -> None:
    """Registering a key in a later milestone, at its default, marks no version stale."""
    explicit = IngestSettings(values=dict(UNREGISTERED_DEFAULTS))
    assert fingerprint_of("pdf", explicit) == fingerprint_of("pdf")
    changed = IngestSettings(values={"ingest.ocr.min_confidence": 0.7})
    assert fingerprint_of("pdf", changed) != fingerprint_of("pdf")
    # A float given as a whole number is the same fingerprint as the float.
    assert fingerprint_of(
        "pdf", IngestSettings(values={"ingest.pdf.heading_size_ratio": 2})
    ) == fingerprint_of("pdf", IngestSettings(values={"ingest.pdf.heading_size_ratio": 2.0}))


def test_unknown_format_is_refused__ING_045() -> None:
    with pytest.raises(KeyError):
        fingerprint_of("nosuchformat")


def test_settings_are_not_changed__ING_045() -> None:
    values: Mapping[str, object] = {"ingest.scope.path_rules": [{"glob": "a"}]}
    settings = IngestSettings(values=values)
    got = options_for("docx", caps("docx"), settings)
    got["ingest.scope.path_rules"].append("x")  # type: ignore[union-attr]
    assert values == {"ingest.scope.path_rules": [{"glob": "a"}]}
