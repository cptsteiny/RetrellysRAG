"""Checks on `uv.lock` (SEC-300, SEC-303, MOD-250, MOD-253, MST-050, TIR-282, MOD-251).

* every artifact has a SHA-256 hash and every package has a wheel (SEC-300);
* the project refuses source builds: `[tool.uv] no-build = true` (SEC-300, PLG-032);
* no upload is newer than `exclude-newer`, and the lock records the same cutoff (SEC-303);
* every runtime package has a wheel for each supported Python and system (MOD-250);
* the macOS version the runtime wheels need is stated (MST-050);
* no package of the policy deny list is locked (TIR-282, MOD-251, ING-122).

Run: `uv run python tools/supply_chain/lock_checks.py`. Standard library only.
"""

from __future__ import annotations

import argparse
import datetime
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _sc_common import (  # noqa: E402
    DEFAULT_LOCK,
    DEFAULT_POLICY,
    DEFAULT_PYPROJECT,
    load_toml,
    normalize_name,
)

PYTHONS = ("cp312", "cp313")
SYSTEMS = ("win_amd64", "macosx_arm64", "manylinux_x86_64")
HASH = re.compile(r"^sha256:[0-9a-f]{64}$")

# The marker environment of each supported system.
SYSTEM_ENV: dict[str, dict[str, str]] = {
    "win_amd64": {
        "sys_platform": "win32",
        "platform_system": "Windows",
        "os_name": "nt",
        "platform_machine": "AMD64",
    },
    "macosx_arm64": {
        "sys_platform": "darwin",
        "platform_system": "Darwin",
        "os_name": "posix",
        "platform_machine": "arm64",
    },
    "manylinux_x86_64": {
        "sys_platform": "linux",
        "platform_system": "Linux",
        "os_name": "posix",
        "platform_machine": "x86_64",
    },
}


def marker_environment(python: str, system: str) -> dict[str, str]:
    minor = int(python[3:])
    return {
        **SYSTEM_ENV[system],
        "implementation_name": "cpython",
        "platform_python_implementation": "CPython",
        "python_version": f"3.{minor}",
        "python_full_version": f"3.{minor}.0",
    }


# --- markers ---------------------------------------------------------------------------------

_MARKER_TOKEN = re.compile(
    r"\s*(\(|\)|==|!=|<=|>=|~=|<|>|'[^']*'|\"[^\"]*\"|[A-Za-z_][A-Za-z0-9_.]*)"
)
_VERSION_VARIABLES = {"python_version", "python_full_version", "implementation_version"}


def _version_tuple(text: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", text)[:4])


def _compare(left: str, op: str, right: str, version: bool) -> bool:
    if version:
        a, b = _version_tuple(left), _version_tuple(right)
        width = max(len(a), len(b))
        a, b = a + (0,) * (width - len(a)), b + (0,) * (width - len(b))
    else:
        a, b = left, right  # type: ignore[assignment]
    return {
        "==": a == b,
        "!=": a != b,
        "<": a < b,
        "<=": a <= b,
        ">": a > b,
        ">=": a >= b,
        "~=": a >= b,
    }[op]


def evaluate_marker(marker: str | None, env: Mapping[str, str]) -> bool:
    """Evaluate the PEP 508 marker subset that lock files use.

    A variable the environment does not define makes its comparison true, so an unknown
    marker keeps a package in scope (the safe side for the checks that use this).
    """
    if not marker or not marker.strip():
        return True
    tokens: list[str] = []
    position = 0
    text = marker.strip()
    while position < len(text):
        match = _MARKER_TOKEN.match(text, position)
        if not match:
            raise ValueError(f"cannot read marker {marker!r} at {text[position:]!r}")
        tokens.append(match.group(1))
        position = match.end()
    index = 0

    def peek() -> str | None:
        return tokens[index] if index < len(tokens) else None

    def take() -> str:
        nonlocal index
        token = tokens[index]
        index += 1
        return token

    def operand(token: str) -> tuple[str, bool]:
        """(value, is_variable)"""
        if token[0] in "'\"":
            return token[1:-1], False
        return token, True

    def atom() -> bool:
        if peek() == "(":
            take()
            value = disjunction()
            take()  # ")"
            return value
        left, left_var = operand(take())
        op = take()
        right, right_var = operand(take())
        variable = left if left_var else right if right_var else None
        if variable is None or variable not in env:
            return True
        left_value = env[left] if left_var else left
        right_value = env[right] if right_var else right
        return _compare(left_value, op, right_value, variable in _VERSION_VARIABLES)

    def conjunction() -> bool:
        value = atom()
        while peek() == "and":
            take()
            value = atom() and value
        return value

    def disjunction() -> bool:
        value = conjunction()
        while peek() == "or":
            take()
            value = conjunction() or value
        return value

    return disjunction()


# --- lock structure --------------------------------------------------------------------------


def is_project(package: Mapping[str, Any]) -> bool:
    source = package.get("source", {})
    return "editable" in source or "virtual" in source


def package_index(lock: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {normalize_name(p["name"]): p for p in lock.get("package", [])}


def _edges(
    package: Mapping[str, Any], extras: Sequence[str], env: Mapping[str, str] | None
) -> list[tuple[str, list[str]]]:
    """Dependencies of `package` (and of its selected extras): (name, extras requested)."""
    entries = list(package.get("dependencies", []))
    optional = package.get("optional-dependencies", {})
    for extra in extras:
        entries.extend(optional.get(extra, []))
    edges = []
    for entry in entries:
        if env is not None and not evaluate_marker(entry.get("marker"), env):
            continue
        edges.append((normalize_name(entry["name"]), list(entry.get("extra", []))))
    return edges


def runtime_closure(lock: Mapping[str, Any], env: Mapping[str, str] | None = None) -> set[str]:
    """Names of the packages reachable from the project's non-dev dependencies.

    Optional extras of a dependency count when the dependency asks for them (`pyjwt[crypto]`).
    With `env` (a marker environment) an edge whose marker is false there is not followed;
    without it every edge is followed, so the result covers every system.
    """
    index = package_index(lock)
    projects = [p for p in lock.get("package", []) if is_project(p)]
    reached: set[str] = set()
    seen: set[tuple[str, tuple[str, ...]]] = set()
    queue: list[tuple[str, list[str]]] = []
    for project in projects:
        queue.extend(_edges(project, [], env))
    while queue:
        name, extras = queue.pop()
        key = (name, tuple(sorted(extras)))
        if key in seen:
            continue
        seen.add(key)
        package = index.get(name)
        if package is None:
            continue
        reached.add(name)
        queue.extend(_edges(package, extras, env))
    return reached


def artifacts(package: Mapping[str, Any]) -> list[tuple[str, Mapping[str, Any]]]:
    found = []
    sdist = package.get("sdist")
    if sdist:
        found.append((sdist.get("url", "").rsplit("/", 1)[-1] or "sdist", sdist))
    for wheel in package.get("wheels", []):
        found.append((wheel.get("url", "").rsplit("/", 1)[-1] or "wheel", wheel))
    return found


def wheel_names(package: Mapping[str, Any]) -> list[str]:
    return [w.get("url", "").rsplit("/", 1)[-1] for w in package.get("wheels", [])]


# --- SEC-300 ---------------------------------------------------------------------------------


def check_hashes(lock: Mapping[str, Any]) -> list[str]:
    problems = []
    for package in lock.get("package", []):
        if is_project(package):
            continue
        label = f"{package['name']} {package.get('version', '?')}"
        if "registry" not in package.get("source", {}):
            problems.append(f"{label}: not installed from a registry ({package.get('source')})")
        for filename, artifact in artifacts(package):
            if not HASH.match(str(artifact.get("hash", ""))):
                problems.append(f"{label}: artifact {filename} has no valid sha256 hash")
    return problems


def check_has_wheels(lock: Mapping[str, Any]) -> list[str]:
    return [
        f"{p['name']} {p.get('version', '?')}: no wheel (sdist only); a source build is refused"
        for p in lock.get("package", [])
        if not is_project(p) and not p.get("wheels")
    ]


def check_no_build(pyproject: Mapping[str, Any]) -> list[str]:
    if pyproject.get("tool", {}).get("uv", {}).get("no-build") is True:
        return []
    return ["pyproject.toml: [tool.uv] no-build is not true, so a source build could run"]


# --- SEC-303 ---------------------------------------------------------------------------------


def parse_time(text: str) -> datetime.datetime:
    moment = datetime.datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=datetime.UTC)
    return moment


def check_cutoff(lock: Mapping[str, Any], exclude_newer: str) -> list[str]:
    cutoff = parse_time(exclude_newer)
    problems = []
    for package in lock.get("package", []):
        for filename, artifact in artifacts(package):
            uploaded = artifact.get("upload-time")
            if uploaded and parse_time(uploaded) > cutoff:
                problems.append(
                    f"{package['name']} {package.get('version', '?')}: {filename} uploaded "
                    f"{uploaded}, after the cutoff {exclude_newer}"
                )
    return problems


def check_cutoff_option(lock: Mapping[str, Any], pyproject: Mapping[str, Any]) -> list[str]:
    wanted = pyproject.get("tool", {}).get("uv", {}).get("exclude-newer")
    recorded = lock.get("options", {}).get("exclude-newer")
    if wanted is None:
        return ["pyproject.toml: [tool.uv] exclude-newer is not set"]
    if recorded != wanted:
        return [f"uv.lock records exclude-newer {recorded!r}; pyproject.toml has {wanted!r}"]
    return []


# --- wheels per Python and system (MOD-250, MST-050) -----------------------------------------

_MACOS_TAG = re.compile(r"^macosx_(\d+)_(\d+)_(arm64|universal2)$")
_MANYLINUX_X86_64 = re.compile(r"^manylinux(?:1|2010|2014|_\d+_\d+)_x86_64$")


def _wheel_tags(filename: str) -> tuple[list[str], list[str], list[str]]:
    stem = filename[:-4] if filename.endswith(".whl") else filename
    python, abi, platform = stem.split("-")[-3:]
    return python.split("."), abi.split("."), platform.split(".")


def _python_matches(python_tags: list[str], abis: list[str], python: str) -> bool:
    minor = int(python[3:])
    for tag in python_tags:
        if tag == "py3":
            return True
        if re.fullmatch(r"py3\d+", tag) and int(tag[3:]) <= minor:
            return True
        match = re.fullmatch(r"cp3(\d+)", tag)
        if match:
            number = int(match.group(1))
            if "abi3" in abis and number <= minor:
                return True
            if number == minor and (f"cp3{minor}" in abis or "none" in abis):
                return True
    return False


def _platform_matches(platforms: list[str], system: str) -> bool:
    if "any" in platforms:
        return True
    if system == "win_amd64":
        return "win_amd64" in platforms
    if system == "macosx_arm64":
        return any(_MACOS_TAG.match(p) for p in platforms)
    if system == "manylinux_x86_64":
        return any(_MANYLINUX_X86_64.match(p) for p in platforms)
    raise ValueError(f"unknown system {system}")


def wheel_matches(filename: str, python: str, system: str) -> bool:
    python_tags, abis, platforms = _wheel_tags(filename)
    return _python_matches(python_tags, abis, python) and _platform_matches(platforms, system)


def macos_wheel_minimum(filename: str) -> tuple[int, int] | None:
    """The lowest macOS an Apple Silicon machine needs for this wheel; (0, 0) for a wheel with
    no platform tag; None when the wheel is not for Apple Silicon."""
    platforms = _wheel_tags(filename)[2]
    if "any" in platforms:
        return (0, 0)
    versions = []
    for tag in platforms:
        match = _MACOS_TAG.match(tag)
        if match:
            # Apple Silicon runs macOS 11.0 or later, whatever an older tag says.
            versions.append(max((int(match.group(1)), int(match.group(2))), (11, 0)))
    return min(versions) if versions else None


def check_wheels(
    lock: Mapping[str, Any],
    pythons: Sequence[str] = PYTHONS,
    systems: Sequence[str] = SYSTEMS,
) -> list[str]:
    """Every runtime package that a system installs has a wheel for each Python."""
    index = package_index(lock)
    problems = []
    for system in systems:
        for python in pythons:
            for name in sorted(runtime_closure(lock, marker_environment(python, system))):
                package = index[name]
                if not any(wheel_matches(f, python, system) for f in wheel_names(package)):
                    problems.append(
                        f"{package['name']} {package.get('version', '?')}: "
                        f"no wheel for {python} on {system}"
                    )
    return problems


def macos_minimum(lock: Mapping[str, Any], pythons: Sequence[str] = PYTHONS) -> tuple[int, int]:
    """The lowest macOS on Apple Silicon that can install every runtime package.

    For each package and Python the wheel with the lowest minimum counts (uv takes any wheel
    that fits the machine); a wheel without a platform tag counts as no minimum. The result is
    the highest of those over all packages and Pythons.
    """
    index = package_index(lock)
    highest = (0, 0)
    for python in pythons:
        for name in runtime_closure(lock, marker_environment(python, "macosx_arm64")):
            minima = [
                m
                for f in wheel_names(index[name])
                if wheel_matches(f, python, "macosx_arm64")
                and (m := macos_wheel_minimum(f)) is not None
            ]
            if minima:
                highest = max(highest, min(minima))
    return highest


def check_denied(lock: Mapping[str, Any], deny: Sequence[str]) -> list[str]:
    denied = {normalize_name(n) for n in deny}
    return [
        f"{p['name']}: on the deny list (TIR-282, MOD-251, ING-122, SEC-302)"
        for p in lock.get("package", [])
        if normalize_name(p["name"]) in denied
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check uv.lock against the supply-chain rules.")
    parser.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    parser.add_argument("--pyproject", type=Path, default=DEFAULT_PYPROJECT)
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    args = parser.parse_args(argv)

    lock = load_toml(args.lock)
    pyproject = load_toml(args.pyproject)
    policy = load_toml(args.policy)

    problems: list[str] = []
    problems += check_hashes(lock)
    problems += check_has_wheels(lock)
    problems += check_no_build(pyproject)
    problems += check_cutoff_option(lock, pyproject)
    exclude_newer = pyproject.get("tool", {}).get("uv", {}).get("exclude-newer")
    if exclude_newer:
        problems += check_cutoff(lock, exclude_newer)
    problems += check_wheels(lock)
    problems += check_denied(lock, policy["deny"])
    for problem in problems:
        print(problem)

    major, minor = macos_minimum(lock)
    packages = [p for p in lock.get("package", []) if not is_project(p)]
    print(
        f"macOS minimum for the runtime wheels on Apple Silicon: {major}.{minor} "
        "(supported: 14 or later, MST-050)"
    )
    if (major, minor) > (14, 0):
        problems.append("a runtime wheel needs a macOS newer than 14.0")
        print(problems[-1])
    print(f"lock checks: {len(problems)} problems in {len(packages)} locked packages")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
