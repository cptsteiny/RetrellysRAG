"""Tool specs: the parameter table of one tool and the catalog of tools (spec 10 section 3).

A tool's parameter table is the one source of its input schema (API-011) and of its
validation (API-012 to API-018). ``HandlerContext`` is defined by the engine (Task 22); it is
named here only as a string annotation.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Literal

__all__ = [
    "NAME_PATTERN",
    "Catalog",
    "ConfigDefault",
    "ParamSpec",
    "ParamType",
    "ToolSpec",
]

ParamType = Literal[
    "string",
    "integer",
    "number",
    "boolean",
    "enum",
    "list",
    "object",
    "date",
    "timestamp",
    "corpus_ref",
    "slug",
    "cursor",
]

NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]*")  # API-010


@dataclass(frozen=True)
class ConfigDefault:
    """A default named by a configuration key: its effective value at call time (API-014)."""

    key: str


@dataclass(frozen=True)
class ParamSpec:
    """One row of a tool's parameter table.

    ``required`` is ``yes``, ``no``, ``one of`` (members share ``group``) or ``per action``
    (required when ``action`` is one of ``actions``, refused for the other values, API-015).
    ``owner_code`` marks an API-018 parameter: the schema types it loosely and
    ``owner_check`` (true when the value is good) decides whether the owner's code is returned.
    """

    name: str
    type: ParamType
    required: Literal["yes", "no", "one of", "per action"]
    default: object | ConfigDefault | None = None
    enum: tuple[str, ...] | None = None
    minimum: float | None = None
    maximum: float | None = None
    item_type: ParamType | None = None
    max_length: int | None = None
    max_items: int | None = None
    group: str | None = None
    actions: tuple[str, ...] | None = None
    owner_code: str | None = None
    owner_check: Callable[[object], bool] | None = None


@dataclass(frozen=True)
class ToolSpec:
    """One tool. ``handler`` takes the validated parameters and the engine's ``HandlerContext``."""

    name: str
    toolset: Literal["query", "admin", "work"]
    owner: str
    params: tuple[ParamSpec, ...]
    handler: Callable[[dict, HandlerContext], dict]  # noqa: F821  (defined by Task 22)
    gate: Literal["never", "every_call", "actions"] = "never"
    gated_actions: tuple[str, ...] = ()
    read_only: bool = False
    destructive: bool = False
    names_corpus: bool = False
    paged: bool = False
    result_schema: dict = field(default_factory=dict)
    error_codes: tuple[str, ...] = ()
    summary: Callable[[dict], str] | None = None


class Catalog:
    """The tools of one build, by name. Names are unique and snake case (API-010)."""

    def __init__(self, tools: Iterable[ToolSpec]) -> None:
        self._tools: dict[str, ToolSpec] = {}
        for tool in tools:
            if not NAME_PATTERN.fullmatch(tool.name):
                raise ValueError(f"tool name {tool.name!r} is not lower-case snake case")
            if tool.name in self._tools:
                raise ValueError(f"duplicate tool name {tool.name!r}")
            for p in tool.params:
                if not NAME_PATTERN.fullmatch(p.name):
                    raise ValueError(f"parameter name {tool.name}.{p.name!r} is not snake case")
            self._tools[tool.name] = tool

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def all(self) -> list[ToolSpec]:
        return list(self._tools.values())

    def enabled(self, toolsets: frozenset[str]) -> list[ToolSpec]:
        return [t for t in self._tools.values() if t.toolset in toolsets]
