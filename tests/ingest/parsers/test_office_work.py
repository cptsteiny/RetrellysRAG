"""Every step of an Office parse is charged to the document's work counter (ING-103, SEC-092's
intent; owner, 2026-12-18 and 2026-12-19, the re-reviews of FB-U16c and FB-U16d in
`docs/plans/reviews/m1-p2-u16.md`).

Two scans read the source of `src/retrellysrag/ingest/parsers/office.py` (a path relative to the
repository root): every loop is charged, and no library lookup runs per item.

**Every loop is charged** (`uncharged`; each form has a planted-source test below). A loop counts
as charged when it is:

1. a `for` loop or a comprehension whose iterable is a call of `each` on the counter: a name
   `work`, or an attribute named `work` (`self.work.each(items)`, `builder.work.each(items)`),
   which charges one step before it yields each item (inside the counter's own class `_Work`,
   `self` is the counter);
2. a `for` loop or a comprehension over a call of the streaming reader (`CHARGING_READERS`:
   `_events` and `_read_part`, which charge every element of a part before they yield it);
3. a `for` or `while` loop whose body calls `charge` on the counter (the same receivers),
   outside any function, class or comprehension the body holds, and not with a literal number
   of steps below 1, read from the first argument or the `steps` keyword, with a unary minus
   folded and a bool read as its integer (`work.charge(0)`, `charge(-1)`, `charge(False)` and
   `charge(steps=0)` charge nothing);
4. a loop over a fixed collection: a literal tuple, list, set or dict display in the loop
   itself, its items written out (a starred item `[*xs]` or a dict unpacking `{**m}` is not
   fixed); a module-level name bound to a non-empty tuple display of that kind or to
   `frozenset` of one (both immutable), when the enclosing function does not bind that name
   itself (a parameter or a local of that name shadows it); or `range` of an integer literal of
   at most `MAX_FIXED_RANGE`;
5. any of the above wrapped in `enumerate`, `reversed`, `sorted`, `list`, `tuple` or `iter`.

**No library lookup per item** (`lookups`; each form has a planted-source test below). The
parser reads each part once into its own records and walks an element's children only through
the charged loops above (owner, 2026-12-19). The scan refuses:

- a call of a method named as one of `lxml`'s searches and walks (`LXML_SEARCHES`: `find`,
  `findall`, `findtext`, `iterfind`, `xpath`, `iter`, `iterdescendants`, `iterancestors`,
  `itersiblings`, `getiterator`, `iterlinks`, `itertext`, `iterwalk`, `getchildren` and
  `index`), each a C loop over an element's children, descendants or text that no charge sees,
  and `iterchildren` with a tag (it skips the other children in C: the parser walks every child,
  charged, and tests the tag itself);
- an attribute named as one of the `python-docx` and `python-pptx` lookups the parser used to
  call per paragraph, run, table or shape (`LIBRARY_LOOKUPS`: `style`, `pPr`, `name_val`,
  `shape_id`, `shapes`, `text_frame`, `cells` and the rest);
- an import from `docx`, `pptx` or `openpyxl` outside the functions and names of
  `LIBRARY_ENTRY_POINTS`: opening the package (once per document), the library's part classes
  (once per document, to know which parts it builds), the error classifier, a style's display
  name (once per style) and pure functions of one value (a date serial, a number format, a cell
  address or range, a column number).

**Known limits** (each has a test showing a scan does not see it):

- the loop scan: a builtin that loops in C over a collection (`sum`, `sorted`, `max`,
  `str.join`, `set`, `map`, `in` on a list); recursion outside any loop; a charge that the body
  holds but does not run on every pass (under a condition, after a `continue`, or only in an
  inner loop); loops over fixed collections nested in one another (each is fixed, their product
  is not counted: three nested `range(64)` are 262,144 passes); a loop in another module
  (`tables.serialize_rows`, `security.zipcheck`);
- the lookup scan: a library property reached through `getattr` with a string; a property whose
  name is also a field of the parser's own records (`text`, `table`, `rows`, `columns`), which
  the list leaves out; a library method under a name not on the list; `len(element)` and
  `element[i]`, each a C walk over an element's children, not told apart from the same forms on
  a list or a string; and what the entry points do inside the library (opening the package
  builds every XML part into a tree, which the parser counts node by node, within the package's
  caps, before the library opens it).

What the scans cannot check is the rule they stand for: a step that reads a library value reads
only the item the loop charged, or a record built once per part. The probes of
`test_office_parts_are_read_once_into_the_parsers_indexes__ING_103__SEC_092` (U16-T1, U16-T2) are
its tests.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
OFFICE = Path("src/retrellysrag/ingest/parsers/office.py")

MAX_FIXED_RANGE = 64  # a literal `range` above this is a loop whose length the code chose freely

_LOOPS = (ast.For, ast.AsyncFor, ast.While)
_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_SCOPES = (*_FUNCTIONS, ast.ClassDef)


def _fixed_names(tree: ast.Module) -> set[str]:
    """Module-level names bound to a non-empty tuple display (or to `frozenset` of a display)."""
    names: set[str] = set()
    for node in tree.body:
        targets: list[ast.expr] = []
        value: ast.expr | None = None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        if value is None or not _immutable(value):
            continue
        names |= {t.id for t in targets if isinstance(t, ast.Name)}
    return names


def _display(node: ast.expr) -> bool:
    """A literal tuple, list, set or dict display whose items are written out: a starred item
    (`[*xs]`) or a dict unpacking (`{**m}`) makes its length the length of another collection."""
    if isinstance(node, ast.Dict):
        return None not in node.keys
    return isinstance(node, ast.Tuple | ast.List | ast.Set) and not any(
        isinstance(item, ast.Starred) for item in node.elts
    )


def _immutable(node: ast.expr) -> bool:
    if isinstance(node, ast.Tuple):
        return bool(node.elts) and _display(node)
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "frozenset"
        and len(node.args) == 1
        and _display(node.args[0])
    )


def _is_counter(node: ast.expr, in_counter: bool = False) -> bool:
    """The work counter: a name `work` or an attribute named `work`, or `self` inside the
    counter's own class (`_Work.each`)."""
    return (
        (isinstance(node, ast.Name) and node.id == "work")
        or (isinstance(node, ast.Attribute) and node.attr == "work")
        or (in_counter and isinstance(node, ast.Name) and node.id == "self")
    )


def _counter_call(node: ast.AST, method: str, in_counter: bool = False) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == method
        and _is_counter(node.func.value, in_counter)
    )


def _literal_steps(node: ast.expr | None) -> float | None:
    """The number a literal step count states: an integer or a float, a bool as its integer, a
    unary minus or plus on one; None for anything else (a name, a call, a sum)."""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        inner = _literal_steps(node.operand)
        if inner is None:
            return None
        return -inner if isinstance(node.op, ast.USub) else inner
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return float(node.value)  # a bool is an int: False is 0, True is 1
    return None


def _charges(node: ast.AST, in_counter: bool = False) -> bool:
    """A call of the counter's `charge` that charges: not with a literal number of steps below 1
    (`work.charge(0)`, `charge(-1)`, `charge(False)`, `charge(steps=0)`), the steps read from the
    first argument or the `steps` keyword."""
    if not _counter_call(node, "charge", in_counter):
        return False
    assert isinstance(node, ast.Call)
    steps = node.args[0] if node.args else None
    for keyword in node.keywords:
        if keyword.arg == "steps":
            steps = keyword.value
    value = _literal_steps(steps)
    return value is None or value >= 1


_WRAPPERS = frozenset({"enumerate", "reversed", "sorted", "list", "tuple", "iter"})
# The parser's streaming reader: it charges each element, comment and processing instruction of a
# part itself before it yields its events (`office._events`, and `office._read_part` over it).
CHARGING_READERS = frozenset({"_events", "_read_part"})


def _charged_iterable(node: ast.expr, fixed: set[str]) -> bool:
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _WRAPPERS
        and node.args
    ):
        return _charged_iterable(node.args[0], fixed)
    if _counter_call(node, "each"):
        return True
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in CHARGING_READERS
    ):
        return True
    if _display(node):
        return True
    if isinstance(node, ast.Name):
        return node.id in fixed
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "range"
        and len(node.args) == 1
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, int)
        and node.args[0].value <= MAX_FIXED_RANGE
    )


def _calls_charge(body: list[ast.stmt], in_counter: bool = False) -> bool:
    """A call of the counter's `charge` that charges (`_charges`) in `body`, outside the
    functions, classes and comprehensions it holds (a comprehension's body runs once for each of
    its own items, which may be none)."""
    pending: list[ast.AST] = list(body)
    while pending:
        node = pending.pop()
        if isinstance(node, (*_SCOPES, *_COMPREHENSIONS)):
            continue
        if _charges(node, in_counter):
            return True
        pending.extend(ast.iter_child_nodes(node))
    return False


def _local_names(function: ast.AST) -> set[str]:
    """The names a function binds itself: its parameters and every name it stores, outside the
    functions and classes it defines."""
    names: set[str] = set()
    if isinstance(function, _FUNCTIONS):
        arguments = function.args
        every = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
        every += [a for a in (arguments.vararg, arguments.kwarg) if a is not None]
        names |= {a.arg for a in every}
    pending = list(ast.iter_child_nodes(function))
    while pending:
        node = pending.pop()
        if isinstance(node, _SCOPES):
            continue
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        pending.extend(ast.iter_child_nodes(node))
    return names


COUNTER_CLASS = "_Work"  # the counter's own class: its `each` charges through `self`


def _loops_by_scope(tree: ast.Module) -> list[tuple[ast.AST, set[str], bool]]:
    """Each loop or comprehension with the names its enclosing function binds and whether it
    lies in the counter's own class."""
    found: list[tuple[ast.AST, set[str], bool]] = []
    pending: list[tuple[ast.AST, set[str], bool]] = [(tree, set(), False)]
    while pending:
        node, local, in_counter = pending.pop()
        for child in ast.iter_child_nodes(node):
            inner = _local_names(child) if isinstance(child, _FUNCTIONS) else local
            counter = in_counter or (
                isinstance(child, ast.ClassDef) and child.name == COUNTER_CLASS
            )
            if isinstance(child, (*_LOOPS, *_COMPREHENSIONS)):
                found.append((child, local, in_counter))
            pending.append((child, inner, counter))
    return found


def uncharged(source: str) -> list[tuple[int, str]]:
    """The line and source of each loop in `source` that the module docstring's rules do not see
    charged."""
    tree = ast.parse(source)
    module_fixed = _fixed_names(tree)
    out: list[tuple[int, str]] = []
    for node, local, in_counter in _loops_by_scope(tree):
        fixed = module_fixed - local
        if isinstance(node, ast.For | ast.AsyncFor):
            charged = _calls_charge(node.body, in_counter)
            if not (_charged_iterable(node.iter, fixed) or charged):
                out.append((node.lineno, ast.unparse(node.iter)))
        elif isinstance(node, ast.While):
            if not _calls_charge(node.body, in_counter):
                out.append((node.lineno, f"while {ast.unparse(node.test)}"))
        elif isinstance(node, _COMPREHENSIONS):
            out += [
                (node.lineno, ast.unparse(generator.iter))
                for generator in node.generators
                if not _charged_iterable(generator.iter, fixed)
            ]
    return sorted(out)


# `lxml` methods that walk an element's children or descendants in C.
LXML_SEARCHES = frozenset(
    {
        "find",
        "findall",
        "findtext",
        "iterfind",
        "xpath",
        "iter",
        "iterdescendants",
        "iterancestors",
        "itersiblings",
        "getiterator",
        "iterlinks",
        "itertext",
        "iterwalk",
        "getchildren",
        "index",
    }
)
# `python-docx` and `python-pptx` properties that look an item's values up in the library's
# object model (each scans elements on every call; the parser called them per item before
# FB-U16e).
LIBRARY_LOOKUPS = frozenset(
    {
        "style",
        "pPr",
        "rPr",
        "numPr",
        "numId",
        "font",
        "hidden",
        "name_val",
        "paragraphs",
        "runs",
        "tables",
        "shapes",
        "shape_id",
        "title",
        "text_frame",
        "has_text_frame",
        "has_table",
        "notes_text_frame",
        "notes_placeholder",
        "placeholders",
        "cells",
        "first_row",
        "is_spanned",
        "is_merge_origin",
        "span_height",
        "span_width",
        "tc_lst",
        "tr_lst",
        "p_lst",
        "content_children",
        "cSld",
        "spTree",
        "tblPr",
        "graphicData_uri",
    }
)
# The functions that may import from the Office libraries, and what each may import.
LIBRARY_ENTRY_POINTS: dict[str, frozenset[str]] = {
    "_damage_cause": frozenset(
        {"PackageNotFoundError", "InvalidFileException"}
    ),  # the error classifier
    "_parse_docx": frozenset({"Document"}),  # opens the package once
    "_parse_pptx": frozenset({"Presentation"}),  # opens the package once
    "_built_types": frozenset({"PartFactory", "XmlPart"}),  # the library's part classes, once
    "_docx_style_name": frozenset({"BabelFish"}),  # a style's name, once per style
    "_xlsx_value": frozenset(
        {"from_excel", "from_ISO8601", "coordinate_to_tuple"}
    ),  # one cell's own value
    "_xlsx_date_styles": frozenset(
        {"is_date_format", "is_timedelta_format", "builtin_format_code"}
    ),  # one number format, once per format
    "_xlsx_epoch": frozenset({"CALENDAR_MAC_1904", "WINDOWS_EPOCH"}),
    "_xlsx_box": frozenset({"range_boundaries"}),  # one range reference
    "_parse_xlsx": frozenset({"get_column_letter"}),  # one column number
}
_LIBRARIES = ("docx", "pptx", "openpyxl")


def _functions(tree: ast.Module) -> list[tuple[str, ast.AST]]:
    """Each function of the module (methods and nested functions included) with its name."""
    return [
        (node.name, node)
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    ]


def lookups(source: str) -> list[tuple[int, str]]:
    """The line and form of each per-item library lookup in `source` that the module
    docstring's rules refuse."""
    tree = ast.parse(source)
    out: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in LXML_SEARCHES
        ):
            out.append((node.lineno, f".{node.func.attr}("))
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "iterchildren"
            and (node.args or node.keywords)
        ):
            out.append((node.lineno, ".iterchildren(<filter>)"))
        elif isinstance(node, ast.Attribute) and node.attr in LIBRARY_LOOKUPS:
            out.append((node.lineno, f".{node.attr}"))
    owner: dict[int, str] = {}  # each node's innermost function
    for name, function in _functions(tree):  # `ast.walk` order: an outer function comes first
        for inner in ast.walk(function):
            owner[id(inner)] = name
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] in _LIBRARIES:
            allowed = LIBRARY_ENTRY_POINTS.get(owner.get(id(node), ""), frozenset())
            out += [
                (node.lineno, f"from {node.module} import {alias.name}")
                for alias in node.names
                if alias.name not in allowed
            ]
        elif isinstance(node, ast.Import):
            out += [
                (node.lineno, f"import {alias.name}")
                for alias in node.names
                if alias.name.split(".")[0] in _LIBRARIES
            ]
    return sorted(out)


def _loops(source: str) -> int:
    tree = ast.parse(source)
    return sum(isinstance(n, _LOOPS) for n in ast.walk(tree)) + sum(
        len(n.generators) for n in ast.walk(tree) if isinstance(n, _COMPREHENSIONS)
    )


def test_every_office_loop_is_charged_to_the_work_counter__ING_103() -> None:
    """No loop of `office.py` goes uncharged (owner, 2026-12-18)."""
    source = (ROOT / OFFICE).read_text(encoding="utf-8")
    assert _loops(source) > 60  # the scan is not vacuous: the module's loops are seen
    assert source.count(".each(") > 40 and "def charge(" in source
    assert uncharged(source) == []


def test_office_module_makes_no_library_lookup_per_item__ING_103() -> None:
    """`office.py` calls no `lxml` search and no `python-docx` or `python-pptx` lookup, and
    imports from the Office libraries only at the listed entry points (owner, 2026-12-19)."""
    source = (ROOT / OFFICE).read_text(encoding="utf-8")
    assert "iterchildren()" in source and "iterparse" in source  # the scan reads the real module
    assert lookups(source) == []


PLANTED_UNCHARGED = {
    "for_loop": "def f(xs):\n    for x in xs:\n        print(x)\n",
    "while_loop": "def f(n):\n    while n:\n        n -= 1\n",
    "list_comprehension": "def f(xs):\n    return [x for x in xs]\n",
    "generator_in_any": "def f(xs):\n    return any(x for x in xs)\n",
    "set_and_dict_comprehension": "def f(xs):\n    return {x for x in xs}, {x: 1 for x in xs}\n",
    "second_generator": "def f(work, xs):\n    return [y for x in work.each(xs) for y in x]\n",
    "charge_in_a_nested_function": (
        "def f(work, xs):\n    for x in xs:\n        def g():\n            work.charge()\n"
    ),
    "library_property": "def f(doc):\n    for p in doc.paragraphs:\n        print(p)\n",
    "wrapped_uncharged": "def f(xs):\n    for i, x in enumerate(sorted(xs)):\n        print(x)\n",
    # U16-T3: four forms the scan of FB-U16d accepted.
    "empty_display_grown_at_run_time": (
        "_SEEN = []\ndef add(x):\n    _SEEN.append(x)\ndef f():\n    for x in _SEEN:\n"
        "        print(x)\n"
    ),
    "parameter_shadows_a_fixed_name": (
        "_ON = frozenset({'1'})\ndef f(_ON):\n    for x in _ON:\n        print(x)\n"
    ),
    "local_shadows_a_fixed_name": (
        "_KINDS = ('a', 'b')\ndef f(xs):\n    _KINDS = xs\n    return [k for k in _KINDS]\n"
    ),
    "each_of_another_object": "def f(xs):\n    for x in xs.each(xs):\n        print(x)\n",
    "charge_of_another_object": "def f(xs, log):\n    for x in xs:\n        log.charge()\n",
    "self_charge_outside_the_counter": (
        "class Other:\n    def f(self, xs):\n        for x in xs:\n            self.charge()\n"
    ),
    "large_literal_range": "def f():\n    for i in range(10_000_000_000):\n        print(i)\n",
    "another_function_of_events": (
        "def f(source):\n    for event, element in parse_events(source):\n        print(event)\n"
    ),
    # U16-V7: forms the scan of FB-U16e accepted.
    "starred_item_in_a_display": (
        "def f(el):\n    for c in [*el.iterchildren()]:\n        print(c)\n"
    ),
    "starred_item_in_a_fixed_name": (
        "_ALL = (*range(10**9),)\ndef f():\n    for x in _ALL:\n        print(x)\n"
    ),
    "dict_unpacking_in_a_display": "def f(m):\n    for k in {**m}:\n        print(k)\n",
    "charge_of_zero": "def f(work, xs):\n    for x in xs:\n        work.charge(0)\n",
    # U16-X5: forms the scan of FB-U16f accepted.
    "charge_of_minus_one": "def f(work, xs):\n    for x in xs:\n        work.charge(-1)\n",
    "charge_of_keyword_zero": "def f(work, xs):\n    for x in xs:\n        work.charge(steps=0)\n",
    "charge_of_false": "def f(work, xs):\n    for x in xs:\n        work.charge(False)\n",
    "charge_in_a_comprehension_over_nothing": (
        "def f(work, xs):\n    for x in xs:\n        [work.charge() for _ in ()]\n"
    ),
}


@pytest.mark.parametrize("form", list(PLANTED_UNCHARGED))
def test_scan_finds_a_planted_uncharged_loop__ING_103(form: str) -> None:
    """A loop with no charge, in each form a loop takes, is reported."""
    assert uncharged(PLANTED_UNCHARGED[form]), form


PLANTED_CHARGED = {
    "each": "def f(work, xs):\n    for x in work.each(xs):\n        print(x)\n",
    "each_of_an_attribute": (
        "def f(self, xs):\n    for x in self.work.each(xs):\n        print(x)\n"
    ),
    "charge_in_body": "def f(work, xs):\n    for x in xs:\n        work.charge()\n",
    "charge_in_while": "def f(work, n):\n    while n:\n        work.charge()\n        n -= 1\n",
    "charge_of_keyword_steps": "def f(work, xs):\n    for x in xs:\n        work.charge(steps=2)\n",
    "counter_own_each": (
        "class _Work:\n    def each(self, items):\n        for item in items:\n"
        "            self.charge()\n            yield item\n"
    ),
    "comprehension_each": "def f(work, xs):\n    return any(x for x in work.each(xs))\n",
    "fixed_tuple": "_KINDS = ('a', 'b')\ndef f():\n    for k in _KINDS:\n        print(k)\n",
    "fixed_frozenset": "_ON = frozenset({'1'})\ndef f():\n    return [v for v in _ON]\n",
    "literal_display": "def f():\n    for k in ('a', 'b'):\n        print(k)\n",
    "literal_dict_items": "def f():\n    for k in {'a': 1}:\n        print(k)\n",
    "literal_range": "def f():\n    for i in range(4):\n        print(i)\n",
    "wrapped_each": (
        "def f(work, xs):\n    for i, x in enumerate(work.each(xs)):\n        print(x)\n"
    ),
    "wrapped_twice": "def f(work, xs):\n    return [x for x in reversed(list(work.each(xs)))]\n",
    "streaming_reader": (
        "def f(archive, name, work):\n"
        "    for event, element in _read_part(archive, name, work):\n        print(event)\n"
    ),
}


@pytest.mark.parametrize("form", list(PLANTED_CHARGED))
def test_scan_accepts_each_charged_form__ING_103(form: str) -> None:
    """The forms the docstring counts as charged are accepted."""
    assert uncharged(PLANTED_CHARGED[form]) == [], form


PLANTED_UNSEEN = {
    "builtin_over_a_collection": "def f(xs):\n    return sum(xs), sorted(xs), '-'.join(xs)\n",
    "map_call": "def f(xs):\n    return list(map(str, xs))\n",
    "recursion": "def f(node):\n    return f(node.parent) if node else 0\n",
    "charge_never_run": (
        "def f(work, xs):\n    for x in xs:\n        if False:\n            work.charge()\n"
    ),
    "charge_after_continue": (
        "def f(work, xs):\n    for x in xs:\n        if x:\n            continue\n"
        "        work.charge()\n"
    ),
    "charge_only_in_an_inner_loop": (
        "def f(work, xs):\n    for x in xs:\n        for y in x:\n            work.charge()\n"
    ),
    "nested_literal_ranges": (
        "def f():\n    for a in range(64):\n        for b in range(64):\n"
        "            for c in range(64):\n                print(a, b, c)\n"
    ),
}


@pytest.mark.parametrize("form", list(PLANTED_UNSEEN))
def test_scan_known_limits__ING_103(form: str) -> None:
    """The forms the docstring lists as limits of the loop scan pass it: a test that failed here
    would mean the docstring is out of date."""
    assert uncharged(PLANTED_UNSEEN[form]) == [], form


def test_scan_reads_only_the_office_module__ING_103() -> None:
    """A loop in another module is not read (a known limit): the shared serializer's loops are
    uncharged by these rules and are bounded instead by the budgets charged before it runs."""
    tables = (ROOT / "src/retrellysrag/ingest/tables.py").read_text(encoding="utf-8")
    assert uncharged(tables)


PLANTED_LOOKUPS = {
    "lxml_find": "def f(tbl):\n    return tbl.find('w:tblPr')\n",
    "lxml_path_find": "def f(work, tbl):\n    return [g for g in work.each(tbl.iterfind('a/b'))]\n",
    "lxml_xpath": "def f(sp):\n    return sp.xpath('./*[1]')\n",
    "lxml_iter": "def f(work, p):\n    return [r for r in work.each(p.iter('w:r'))]\n",
    "paragraph_style": "def f(styles, p):\n    return styles.lookup(p.style, 'paragraph')\n",
    "style_name": "def f(style):\n    return style.name_val\n",
    "title_id": "def f(shape, title):\n    return shape.shape_id == title.shape_id\n",
    "run_font": "def f(run):\n    return run.font.hidden\n",
    "text_frame": "def f(shape):\n    return shape.has_text_frame and shape.text_frame\n",
    "row_cells": "def f(work, row):\n    return list(work.each(row.cells))\n",
    "filtered_children": (
        "def f(work, styles):\n    return list(work.each(styles.iterchildren('w:style')))\n"
    ),
    "library_proxy_import": (
        "def f(p, doc):\n    from docx.text.paragraph import Paragraph\n"
        "    return Paragraph(p, doc)\n"
    ),
    "worksheet_parser_import": (
        "def _read(source):\n    from openpyxl.worksheet._reader import WorkSheetParser\n"
        "    return WorkSheetParser(source, [])\n"
    ),
    "module_import": "import docx\n",
    "entry_point_other_name": (
        "def _parse_docx(data):\n    from docx.text.run import Run\n    return Run\n"
    ),
    # U16-V7: walks the list of FB-U16e left out.
    "lxml_itertext": "def f(el):\n    return ''.join(el.itertext())\n",
    "lxml_iterwalk": (
        "def f(work, el):\n    from lxml import etree\n"
        "    return [e for e in work.each(etree.iterwalk(el))]\n"
    ),
    "lxml_getchildren": "def f(work, el):\n    return [c for c in work.each(el.getchildren())]\n",
    "lxml_index": "def f(el, child):\n    return el.index(child)\n",
}


@pytest.mark.parametrize("form", list(PLANTED_LOOKUPS))
def test_lookup_scan_finds_a_planted_library_lookup__ING_103(form: str) -> None:
    """A per-item library lookup in each form the parser used before FB-U16e is reported."""
    assert lookups(PLANTED_LOOKUPS[form]), form


PLANTED_ALLOWED = {
    "charged_children": "def f(work, el):\n    return [c for c in work.each(el.iterchildren())]\n",
    "own_attribute": "def f(el):\n    return el.get('val'), el.tag, el.text\n",
    "entry_point": "def _parse_docx(data):\n    from docx import Document\n    return Document\n",
}


@pytest.mark.parametrize("form", list(PLANTED_ALLOWED))
def test_lookup_scan_accepts_the_parsers_own_reads__ING_103(form: str) -> None:
    """A charged walk of an element's children, an element's own attributes and an entry point
    pass the lookup scan."""
    assert lookups(PLANTED_ALLOWED[form]) == [], form


PLANTED_LOOKUP_UNSEEN = {
    "getattr_with_a_string": "def f(p):\n    return getattr(p, 'style')\n",
    "shared_field_name": "def f(shape):\n    return shape.table.rows, shape.text\n",
    "method_off_the_list": "def f(sp):\n    return sp.get_or_add_txBody()\n",
    "inside_an_entry_point": (
        "def _parse_pptx(data):\n    from pptx import Presentation\n"
        "    return Presentation(data).slides\n"
    ),
    "length_of_an_element": "def f(el):\n    return len(el)\n",
    "child_by_position": "def f(el, i):\n    return el[i]\n",
}


@pytest.mark.parametrize("form", list(PLANTED_LOOKUP_UNSEEN))
def test_lookup_scan_known_limits__ING_103(form: str) -> None:
    """The forms the docstring lists as limits of the lookup scan pass it."""
    assert lookups(PLANTED_LOOKUP_UNSEEN[form]) == [], form
