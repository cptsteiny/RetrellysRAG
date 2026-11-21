"""Which locked packages a CI system installs (SEC-301, R4-F11 a). Standard library only.

The licence scan reads the installed distributions, so it sees only what one system
installs. This module answers the other question from the lock: is a package installed by
at least one CI system? A package that none installs is never scanned and needs a reviewed
entry (`[licence_unscanned]` in `supply-chain/policy.toml`).

The rule, in full:

* A CI system is one runner of the `test` matrix of `.github/workflows/ci.yml` (Linux,
  Windows, macOS) with one Python (3.12 or 3.13). `CI_ENVIRONMENTS` holds each as a marker
  environment; a test keeps the lists equal to the workflow matrix.
* Python's patch level is not fixed by the matrix, so each minor version is tried at patch 0
  and at patch 99, and a package counts as installed when any of them reaches it.
* The roots are the lock's own projects (source `virtual`, `editable` or `directory`). CI
  runs `uv sync --locked --no-build`, so a root contributes its `dependencies` and the
  `dev` dependency group (uv's default group). It does not contribute its extras or any
  other group; a package reached only through those is unscanned and must be reviewed.
* An edge (a dependency entry) is followed when its `marker` is true in that environment.
  An entry naming `extra = [...]` also follows the target's `optional-dependencies` for
  those extras.
* A marker this module cannot read is treated as false (fail closed: the package may then
  need a review) and is returned in the list of unreadable markers.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from _sc_common import normalize_name

__all__ = [
    "CI_ENVIRONMENTS",
    "CI_GROUPS",
    "CI_PYTHONS",
    "CI_RUNNERS",
    "MarkerError",
    "ci_installed",
    "evaluate_marker",
    "normalize_name",
]

CI_RUNNERS = ("ubuntu-latest", "windows-latest", "macos-latest")
CI_PYTHONS = ("3.12", "3.13")
CI_GROUPS = ("dev",)  # the groups `uv sync` installs by default

_RUNNER_ENV = {
    "ubuntu-latest": {
        "sys_platform": "linux",
        "platform_system": "Linux",
        "os_name": "posix",
        "platform_machine": "x86_64",
    },
    "windows-latest": {
        "sys_platform": "win32",
        "platform_system": "Windows",
        "os_name": "nt",
        "platform_machine": "AMD64",
    },
    "macos-latest": {
        "sys_platform": "darwin",
        "platform_system": "Darwin",
        "os_name": "posix",
        "platform_machine": "arm64",
    },
}


def _environments() -> list[dict[str, str]]:
    found = []
    for runner in CI_RUNNERS:
        for python in CI_PYTHONS:
            for patch in (0, 99):
                found.append(
                    {
                        **_RUNNER_ENV[runner],
                        "implementation_name": "cpython",
                        "platform_python_implementation": "CPython",
                        "python_version": python,
                        "python_full_version": f"{python}.{patch}",
                        "extra": "",
                    }
                )
    return found


CI_ENVIRONMENTS = _environments()


# --- marker evaluation -------------------------------------------------------------------------


class MarkerError(ValueError):
    """A marker this module cannot read."""


_VERSION_VARS = {"python_version", "python_full_version"}
_STRING_VARS = {
    "sys_platform",
    "platform_system",
    "os_name",
    "platform_machine",
    "implementation_name",
    "platform_python_implementation",
    "extra",
}
_TOKEN = re.compile(
    r"\s*(?:(?P<op>===|==|!=|<=|>=|~=|<|>)|(?P<paren>[()])|(?P<str>'[^']*'|\"[^\"]*\")"
    r"|(?P<word>[A-Za-z_][A-Za-z0-9_.]*))"
)


def _tokens(marker: str) -> list[tuple[str, str]]:
    tokens, pos = [], 0
    marker = marker.rstrip()
    while pos < len(marker):
        match = _TOKEN.match(marker, pos)
        if not match:
            raise MarkerError(f"cannot read marker {marker!r} at {marker[pos:]!r}")
        pos = match.end()
        kind = match.lastgroup or ""
        tokens.append((kind, match.group(kind)))
    if not tokens:
        raise MarkerError("empty marker")
    return tokens


def _version(text: str) -> tuple[int, ...]:
    if not re.fullmatch(r"\d+(\.\d+)*", text):
        raise MarkerError(f"cannot compare version {text!r}")
    parts = [int(p) for p in text.split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


class _MarkerParser:
    def __init__(self, marker: str, env: Mapping[str, str]) -> None:
        self.tokens = _tokens(marker)
        self.pos = 0
        self.env = env

    def peek(self) -> tuple[str, str] | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self) -> tuple[str, str]:
        token = self.peek()
        if token is None:
            raise MarkerError("marker ends too soon")
        self.pos += 1
        return token

    def keyword(self, word: str) -> bool:
        token = self.peek()
        if token and token[0] == "word" and token[1] == word:
            self.pos += 1
            return True
        return False

    def parse(self) -> bool:
        value = self.parse_or()
        if self.peek() is not None:
            raise MarkerError(f"unexpected {self.peek()[1]!r}")  # type: ignore[index]
        return value

    def parse_or(self) -> bool:
        value = self.parse_and()
        while self.keyword("or"):
            value = self.parse_and() or value  # evaluate both sides: syntax is always checked
        return value

    def parse_and(self) -> bool:
        value = self.parse_atom()
        while self.keyword("and"):
            value = self.parse_atom() and value
        return value

    def parse_atom(self) -> bool:
        token = self.peek()
        if token == ("paren", "("):
            self.pos += 1
            value = self.parse_or()
            if self.take() != ("paren", ")"):
                raise MarkerError("missing closing parenthesis")
            return value
        left = self.operand()
        op = self.operator()
        right = self.operand()
        return self.compare(left, op, right)

    def operand(self) -> tuple[str, str]:
        kind, text = self.take()
        if kind == "str":
            return "str", text[1:-1]
        if kind == "word":
            if text not in _VERSION_VARS | _STRING_VARS:
                raise MarkerError(f"unknown marker variable {text!r}")
            if text not in self.env:
                raise MarkerError(f"no value for marker variable {text!r}")
            return text, self.env[text]
        raise MarkerError(f"unexpected {text!r}")

    def operator(self) -> str:
        kind, text = self.take()
        if kind == "op":
            return text
        if kind == "word" and text == "in":
            return "in"
        if kind == "word" and text == "not":
            if self.take() == ("word", "in"):
                return "not in"
        raise MarkerError(f"unexpected operator {text!r}")

    @staticmethod
    def compare(left: tuple[str, str], op: str, right: tuple[str, str]) -> bool:
        if op in {"in", "not in"}:
            return (left[1] in right[1]) == (op == "in")
        if op in {"===", "~="}:
            raise MarkerError(f"operator {op!r} is not supported")
        if left[0] in _VERSION_VARS or right[0] in _VERSION_VARS:
            a, b = _version(left[1]), _version(right[1])
        else:
            a, b = left[1], right[1]
        match op:
            case "==":
                return a == b
            case "!=":
                return a != b
            case "<":
                return a < b  # type: ignore[operator]
            case "<=":
                return a <= b  # type: ignore[operator]
            case ">":
                return a > b  # type: ignore[operator]
            case _:
                return a >= b  # type: ignore[operator]


def evaluate_marker(marker: str, env: Mapping[str, str]) -> bool:
    """Whether a PEP 508 marker is true in `env`; raises `MarkerError` when unreadable."""
    return _MarkerParser(marker, env).parse()


# --- reachability ------------------------------------------------------------------------------


def _is_root(package: Mapping[str, Any]) -> bool:
    source = package.get("source") or {}
    return any(key in source for key in ("virtual", "editable", "directory"))


def _edges(
    package: Mapping[str, Any], groups: tuple[str, ...], extras: tuple[str, ...], root: bool
) -> list[Mapping[str, Any]]:
    edges = list(package.get("dependencies") or [])
    for extra in extras:
        edges += (package.get("optional-dependencies") or {}).get(extra, [])
    if root:
        for group in groups:
            edges += (package.get("dev-dependencies") or {}).get(group, [])
    return edges


def ci_installed(lock: Mapping[str, Any]) -> tuple[set[str], list[str]]:
    """`(names, unreadable markers)`: the normalised names of the lock's packages that at
    least one CI system installs, and the markers that could not be read (see the module
    text for the rule)."""
    packages = {normalize_name(p["name"]): p for p in lock.get("package", [])}
    roots = {name for name, p in packages.items() if _is_root(p)}
    installed: set[str] = set()
    unreadable: list[str] = []
    for env in CI_ENVIRONMENTS:
        seen: set[tuple[str, tuple[str, ...]]] = set()
        todo: list[tuple[str, tuple[str, ...]]] = [(name, ()) for name in sorted(roots)]
        while todo:
            name, extras = todo.pop()
            if (name, extras) in seen or name not in packages:
                continue
            seen.add((name, extras))
            installed.add(name)
            for edge in _edges(packages[name], CI_GROUPS, extras, name in roots):
                marker = edge.get("marker")
                if marker:
                    try:
                        if not evaluate_marker(marker, env):
                            continue
                    except MarkerError:
                        if marker not in unreadable:
                            unreadable.append(marker)
                        continue
                todo.append((normalize_name(edge["name"]), tuple(sorted(edge.get("extra") or []))))
    return installed, unreadable
