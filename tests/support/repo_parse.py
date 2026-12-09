"""Parses of repository files, cached by the file's content (I1 plan Task 13).

Many tests read the same repository files: the specs, the plans, the test tree and `src`. A
parse costs far more than a read, so a parse is kept for the life of the process (one
pytest worker) and keyed on the text it parsed. A file a test writes or rewrites during the
session is read again on every call, so its new text gets its own parse and an old parse is
never returned for it. File lists are not cached at all: a file created during the session
appears in the next listing.
"""

from __future__ import annotations

import ast
import functools
import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

T = TypeVar("T")

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC = REPO_ROOT / "src" / "retrellysrag"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@functools.cache
def _parse(text: str, filename: str) -> ast.Module:
    return ast.parse(text, filename=filename)


def parsed(path: Path) -> ast.Module:
    """The syntax tree of the file as it is now. Callers must not change the tree."""
    return _parse(read(path), str(path))


def python_files(root: Path, *, pattern: str = "*.py", recursive: bool = True) -> list[Path]:
    """Sorted Python files under ``root``, listed on every call (`__pycache__` left out)."""
    found = root.rglob(pattern) if recursive else root.glob(pattern)
    return sorted(p for p in found if "__pycache__" not in p.parts)


def src_trees(root: Path = SRC) -> dict[Path, ast.Module]:
    """Every module under ``root`` (default: the package) with its parsed tree."""
    return {path: parsed(path) for path in python_files(root)}


def tree_digest(root: Path, pattern: str = "*.md") -> str:
    """A digest of the names and bytes of every file under ``root`` that matches ``pattern``."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob(pattern)):
        digest.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")
        digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


@functools.cache
def _by_digest[T](function: Callable[[Path], T], root: Path, digest: str) -> T:
    return function(root)


def of_tree[T](function: Callable[[Path], T], root: Path, pattern: str = "*.md") -> T:
    """``function(root)``, computed once for the content of the tree: a file added, removed or
    changed under ``root`` gives a new digest and a new call. The result is shared, so a caller
    must not change it. ``function`` is the same function object on every call."""
    return _by_digest(function, root, tree_digest(root, pattern))


def cached_on(*paths: Path) -> Callable[[Callable[[], T]], Callable[[], T]]:
    """Decorate a function of no arguments that parses ``paths``: it runs once for the text of
    those files and again when any of them changes, so a file a test rewrites is never served from
    an old result. The result is shared: a caller must not change it."""

    def decorate(function: Callable[[], T]) -> Callable[[], T]:
        results: dict[tuple[str, ...], T] = {}

        @functools.wraps(function)
        def wrapper() -> T:
            key = tuple(read(path) for path in paths)
            if key not in results:
                results[key] = function()
            return results[key]

        return wrapper

    return decorate
