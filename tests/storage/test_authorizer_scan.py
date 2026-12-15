"""STO-348: only the epoch guard's write watch calls `set_authorizer` (spec 02; R7-N3).

Any other `set_authorizer` call on a write store's connection switches the guard off for the
statement texts it has already seen, so a source scan of `src/` refuses every other one.
"""

from __future__ import annotations

import ast
import shutil
from pathlib import Path

from tests.support import repo_parse

SRC = repo_parse.SRC
NAME = "set_authorizer"
# The one place allowed: `_WriteWatch` in `storage/corpus.py`, installing its own callback.
ALLOWED_FILE = ("storage", "corpus.py")
ALLOWED_CLASS = "_WriteWatch"
ALLOWED_ARGUMENT = "self._authorize"


def _is_allowed_call(node: ast.AST, parent: ast.AST | None, owner: str | None, rel: tuple) -> bool:
    """True for `<x>.set_authorizer(self._authorize)` inside `_WriteWatch` of the allowed file."""
    return (
        rel == ALLOWED_FILE
        and owner == ALLOWED_CLASS
        and isinstance(parent, ast.Call)
        and parent.func is node
        and len(parent.args) == 1
        and not parent.keywords
        and ast.unparse(parent.args[0]) == ALLOWED_ARGUMENT
    )


def authorizer_uses(tree: ast.Module, rel: tuple[str, ...]) -> list[tuple[int, bool]]:
    """Each use of `set_authorizer` in ``tree`` as (line, allowed).

    A use is an attribute or a name `set_authorizer` (a call, or a reference kept to call
    later: `f = conn.set_authorizer`), or the exact string `"set_authorizer"` (a `getattr` or
    `operator.methodcaller` with a literal name). A use is allowed only when it is the call
    `<x>.set_authorizer(self._authorize)` inside a top-level class `_WriteWatch` of
    `storage/corpus.py` (a class of that name nested in a class or a function is not the
    watch); the install and the re-install of the watch are the two such calls (STO-348).
    ``rel`` is the file's path relative to the package, as parts.

    Known limits (a heuristic, `.claude/rules/testing.md`, "Guard scans are heuristics"), each
    with a test below: a name built at run time (`getattr(conn, "set_" + "authorizer")`) is not
    seen; and the scan checks the argument's text, not its value, so `_WriteWatch` rebinding
    `self._authorize` to another callable before its call passes. Code outside `src/` (the tests
    themselves call `set_authorizer` on their own connections) is outside the requirement.
    """
    found: list[tuple[int, bool]] = []

    def visit(node: ast.AST, parent: ast.AST | None, owner: str | None) -> None:
        if isinstance(node, ast.ClassDef):
            # Only a class of the module itself can be the watch; a nested one is not.
            owner = node.name if isinstance(parent, ast.Module) else None
        if (isinstance(node, ast.Attribute) and node.attr == NAME) or (
            isinstance(node, ast.Name) and node.id == NAME
        ):
            found.append((node.lineno, _is_allowed_call(node, parent, owner, rel)))
        elif isinstance(node, ast.Constant) and node.value == NAME:
            found.append((node.lineno, False))
        elif isinstance(node, ast.alias) and NAME in (node.name, node.asname):
            found.append((getattr(node, "lineno", 0), False))
        for child in ast.iter_child_nodes(node):
            visit(child, node, owner)

    visit(tree, None, None)
    return found


def scan_tree(root: Path) -> tuple[list[str], int]:
    """The forbidden uses under ``root`` (a copy of the package) as `path:line`, and the count
    of allowed ones."""
    problems: list[str] = []
    allowed = 0
    for path in repo_parse.python_files(root):
        rel = path.relative_to(root).parts
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for line, ok in authorizer_uses(tree, rel):
            if ok:
                allowed += 1
            else:
                problems.append(f"{'/'.join(rel)}:{line}")
    return problems, allowed


def _uses(source: str, rel: tuple[str, ...] = ("storage", "other.py")) -> list[tuple[int, bool]]:
    return authorizer_uses(ast.parse(source), rel)


def test_only_write_watch_calls_set_authorizer__STO_348(tmp_path: Path) -> None:
    problems: list[str] = []
    allowed = 0
    for path, tree in repo_parse.src_trees().items():
        for line, ok in authorizer_uses(tree, path.relative_to(SRC).parts):
            if ok:
                allowed += 1
            else:
                problems.append(f"{path.relative_to(SRC).as_posix()}:{line}")
    assert problems == []
    # The scan sees the two calls it allows: the watch's install and its re-install.
    assert allowed == 2

    # A planted `set_authorizer(None)` in a scratch copy fails the scan, in a module of the
    # package and in a scratch module of its own. The copy holds the `storage` subpackage, where
    # the watch lives, so the scan of the copy is the scan of `src/` on fewer files.
    copy = tmp_path / "retrellysrag"
    shutil.copytree(SRC / "storage", copy / "storage", ignore=shutil.ignore_patterns("__pycache__"))
    registry = copy / "storage" / "registry.py"
    lines = len(registry.read_text(encoding="utf-8").splitlines())
    with registry.open("a", encoding="utf-8") as handle:
        handle.write("\n\ndef _planted(conn):\n    conn.set_authorizer(None)\n")
    (copy / "scratch.py").write_text("def f(conn):\n    conn.set_authorizer(None)\n", "utf-8")
    found, allowed_in_copy = scan_tree(copy)
    assert sorted(found) == ["scratch.py:2", f"storage/registry.py:{lines + 4}"]
    assert allowed_in_copy == 2


def test_forms_the_scan_refuses__STO_348() -> None:
    # Inside `_WriteWatch` of the allowed file, only its own callback may be installed.
    inside = (
        "class _WriteWatch:\n"
        "    def __init__(self, conn):\n"
        "        conn.set_authorizer(self._authorize)\n"
        "    def off(self):\n"
        "        self._conn.set_authorizer(None)\n"
        "    def other(self):\n"
        "        self._conn.set_authorizer(self._other)\n"
    )
    allowed_file = ("storage", "corpus.py")
    assert _uses(inside, allowed_file) == [(3, True), (5, False), (7, False)]
    # The same class in another file is not the watch.
    assert _uses(inside) == [(3, False), (5, False), (7, False)]
    # A class named `_WriteWatch` nested in another class or in a function is not the watch:
    # only a top-level class of the allowed file is (U13-F8).
    nested = (
        "class Other:\n"
        "    class _WriteWatch:\n"
        "        def __init__(self, c):\n"
        "            c.set_authorizer(self._authorize)\n"
        "def build(c):\n"
        "    class _WriteWatch:\n"
        "        def __init__(self, c):\n"
        "            c.set_authorizer(self._authorize)\n"
    )
    assert _uses(nested, allowed_file) == [(4, False), (8, False)]
    # A reference kept to call later, a literal name for getattr or methodcaller, an import.
    assert _uses("f = conn.set_authorizer\nf(None)\n") == [(1, False)]
    assert _uses("getattr(conn, 'set_authorizer')(None)\n") == [(1, False)]
    assert _uses("import operator\noperator.methodcaller('set_authorizer', None)(c)\n") == [
        (2, False)
    ]
    assert _uses("from sqlite3 import Connection\nConnection.set_authorizer(c, None)\n") == [
        (2, False)
    ]
    assert _uses("set_authorizer(None)\n") == [(1, False)]
    # A keyword argument or a second argument is not the allowed call.
    keyword = (
        "class _WriteWatch:\n"
        "    def f(self, c):\n"
        "        c.set_authorizer(callback=self._authorize)\n"
        "    def g(self, c):\n"
        "        c.set_authorizer(self._authorize, None)\n"
    )
    assert _uses(keyword, allowed_file) == [(3, False), (5, False)]
    # Prose in a docstring is not a use.
    assert _uses('"""Only _WriteWatch calls set_authorizer."""\n') == []


def test_scan_known_limits__STO_348() -> None:
    """The limits the docstring of `authorizer_uses` lists, each shown passing the scan."""
    built = "getattr(conn, 'set_' + 'authorizer')(None)\n"
    assert _uses(built) == []
    rebound = (
        "class _WriteWatch:\n"
        "    def __init__(self, conn):\n"
        "        self._authorize = None\n"
        "        conn.set_authorizer(self._authorize)\n"
    )
    assert _uses(rebound, ("storage", "corpus.py")) == [(4, True)]
