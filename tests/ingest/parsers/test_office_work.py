"""Every loop of the Office parsers is charged to the document's work counter (ING-103, SEC-092's
intent; owner, 2026-12-18, the re-review of FB-U16c in `docs/plans/reviews/m1-p2-u16.md`).

The Office parsers bound the time and memory of a parse by a constant times the file's size plus
`office.MAX_DOCUMENT_WORK`: each step of each loop is charged before it is done. This scan reads
the source of `src/retrellysrag/ingest/parsers/office.py` (a path relative to the repository root)
and fails on any loop it cannot see charged, so a loop added without a charge fails here.

**What counts as charged** (each form has a planted-file test below):

1. a `for` loop or a comprehension whose iterable is a call of a method named `each` (the
   counter's `work.each(items)`, which charges one step before it yields each item);
2. a `for` or `while` loop whose body calls a method named `charge` (outside any function or
   class defined in the body);
3. a loop over a fixed collection: a literal tuple, list, set or dict display, a module-level name
   bound to one (or to `frozenset` of one), the `.items()`, `.keys()` or `.values()` of such a
   name, or `range` of an integer literal;
4. any of the above wrapped in `enumerate`, `reversed`, `sorted`, `list`, `tuple` or `iter`.

**Known limits** (each has a test showing the scan does not see it): a builtin that loops in C
over a collection (`sum`, `sorted`, `max`, `str.join`, `set`, `map`, `in` on a list) or a library
call that loops internally (`lxml`'s `findall`, a `python-docx` or `openpyxl` property): these are
linear in a collection a charged loop built or in a part read once; recursion outside any loop; a
charge that the body holds but does not run on every pass (`if False: work.charge()`); and a loop
in another module (`tables.serialize_rows`, `security.zipcheck`).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
OFFICE = Path("src/retrellysrag/ingest/parsers/office.py")

_LOOPS = (ast.For, ast.AsyncFor, ast.While)
_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)


def _fixed_names(tree: ast.Module) -> set[str]:
    """Module-level names bound to a literal display (or to `frozenset` of one)."""
    names: set[str] = set()
    for node in tree.body:
        targets: list[ast.expr] = []
        value: ast.expr | None = None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        if value is None or not _display(value):
            continue
        names |= {t.id for t in targets if isinstance(t, ast.Name)}
    return names


def _display(node: ast.expr) -> bool:
    if isinstance(node, ast.Tuple | ast.List | ast.Set | ast.Dict):
        return True
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "frozenset"
        and len(node.args) == 1
        and _display(node.args[0])
    )


_WRAPPERS = frozenset({"enumerate", "reversed", "sorted", "list", "tuple", "iter"})


def _charged_iterable(node: ast.expr, fixed: set[str]) -> bool:
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _WRAPPERS
        and node.args
    ):
        return _charged_iterable(node.args[0], fixed)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr == "each":
            return True
        if node.func.attr in ("items", "keys", "values"):
            target = node.func.value
            return isinstance(target, ast.Name) and target.id in fixed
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
    )


def _calls_charge(body: list[ast.stmt]) -> bool:
    """A call of a method named `charge` in `body`, outside functions and classes it defines."""
    pending: list[ast.AST] = list(body)
    while pending:
        node = pending.pop()
        if isinstance(node, _SCOPES):
            continue
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "charge"
        ):
            return True
        pending.extend(ast.iter_child_nodes(node))
    return False


def uncharged(source: str) -> list[tuple[int, str]]:
    """The line and source of each loop in `source` that the module docstring's rules do not see
    charged."""
    tree = ast.parse(source)
    fixed = _fixed_names(tree)
    out: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.For | ast.AsyncFor):
            if not (_charged_iterable(node.iter, fixed) or _calls_charge(node.body)):
                out.append((node.lineno, ast.unparse(node.iter)))
        elif isinstance(node, ast.While):
            if not _calls_charge(node.body):
                out.append((node.lineno, f"while {ast.unparse(node.test)}"))
        elif isinstance(node, _COMPREHENSIONS):
            out += [
                (node.lineno, ast.unparse(generator.iter))
                for generator in node.generators
                if not _charged_iterable(generator.iter, fixed)
            ]
    return sorted(out)


def _loops(source: str) -> int:
    tree = ast.parse(source)
    return sum(isinstance(n, _LOOPS) for n in ast.walk(tree)) + sum(
        len(n.generators) for n in ast.walk(tree) if isinstance(n, _COMPREHENSIONS)
    )


def test_every_office_loop_is_charged_to_the_work_counter__ING_103() -> None:
    """No loop of `office.py` goes uncharged, so the time and memory of a parse are bounded by a
    constant times the file's size plus `MAX_DOCUMENT_WORK` (owner, 2026-12-18)."""
    source = (ROOT / OFFICE).read_text(encoding="utf-8")
    assert _loops(source) > 60  # the scan is not vacuous: the module's loops are seen
    assert source.count(".each(") > 40 and "def charge(" in source
    assert uncharged(source) == []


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
}


@pytest.mark.parametrize("form", list(PLANTED_UNCHARGED))
def test_scan_finds_a_planted_uncharged_loop__ING_103(form: str) -> None:
    """A loop with no charge, in each form a loop takes, is reported."""
    assert uncharged(PLANTED_UNCHARGED[form]), form


PLANTED_CHARGED = {
    "each": "def f(work, xs):\n    for x in work.each(xs):\n        print(x)\n",
    "charge_in_body": "def f(work, xs):\n    for x in xs:\n        work.charge()\n",
    "charge_in_while": "def f(work, n):\n    while n:\n        work.charge()\n        n -= 1\n",
    "comprehension_each": "def f(work, xs):\n    return any(x for x in work.each(xs))\n",
    "fixed_tuple": "_KINDS = ('a', 'b')\ndef f():\n    for k in _KINDS:\n        print(k)\n",
    "fixed_frozenset": "_ON = frozenset({'1'})\ndef f():\n    return [v for v in _ON]\n",
    "fixed_items": "_BITS = {'a': 1}\ndef f():\n    for k, v in _BITS.items():\n        print(k)\n",
    "literal_display": "def f():\n    for k in ('a', 'b'):\n        print(k)\n",
    "literal_range": "def f():\n    for i in range(4):\n        print(i)\n",
    "wrapped_each": (
        "def f(work, xs):\n    for i, x in enumerate(work.each(xs)):\n        print(x)\n"
    ),
    "wrapped_twice": "def f(work, xs):\n    return [x for x in reversed(list(work.each(xs)))]\n",
}


@pytest.mark.parametrize("form", list(PLANTED_CHARGED))
def test_scan_accepts_each_charged_form__ING_103(form: str) -> None:
    """The forms the docstring counts as charged are accepted."""
    assert uncharged(PLANTED_CHARGED[form]) == [], form


PLANTED_UNSEEN = {
    "builtin_over_a_collection": "def f(xs):\n    return sum(xs), sorted(xs), '-'.join(xs)\n",
    "map_call": "def f(xs):\n    return list(map(str, xs))\n",
    "library_call": "def f(tbl):\n    return len(tbl.findall('w:tr'))\n",
    "recursion": "def f(node):\n    return f(node.parent) if node else 0\n",
    "charge_never_run": (
        "def f(work, xs):\n    for x in xs:\n        if False:\n            work.charge()\n"
    ),
}


@pytest.mark.parametrize("form", list(PLANTED_UNSEEN))
def test_scan_known_limits__ING_103(form: str) -> None:
    """The forms the docstring lists as limits pass the scan: a test that failed here would mean
    the docstring is out of date."""
    assert uncharged(PLANTED_UNSEEN[form]) == [], form


def test_scan_reads_only_the_office_module__ING_103() -> None:
    """A loop in another module is not read (a known limit): the shared serializer's loops are
    uncharged by these rules and are bounded instead by the budgets charged before it runs."""
    tables = (ROOT / "src/retrellysrag/ingest/tables.py").read_text(encoding="utf-8")
    assert uncharged(tables)
