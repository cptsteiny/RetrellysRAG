"""Error model and the code catalog (MST-100, MST-101, API-033, API-034).

Every error has ``code``, ``message``, ``retryable`` and ``hint``. A code starts
with a subsystem prefix of master section 13. Each subsystem declares its codes in
its own ``codes.py`` as a tuple named ``CODES``; ``catalog()`` merges them. A
duplicate code or an unknown prefix is an ``ImportError``.
"""

from __future__ import annotations

import re
import string
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from typing import Literal, NoReturn

PREFIXES: frozenset[str] = frozenset(
    "MST DAT STO ING TIR QRY ESC COR CFL MOD API PLG CFG OPS EVL SEC RDM".split()
)

MAX_MESSAGE_CHARS = 300  # API-034 [CAL]

_CODE_RE = re.compile(r"^(" + "|".join(sorted(PREFIXES)) + r")_[A-Z0-9_]+$")


@dataclass(frozen=True)
class ErrorDef:
    """One catalog entry. ``message`` is a template of ``str.format`` fields.

    ``also_notice`` marks an error code that is also returned as a notice (for
    example ``CFG_FILE_INVALID``, CFG-112 and CFG-113).
    """

    code: str
    kind: Literal["error", "notice"]
    retryable: bool
    hint: str
    message: str
    also_notice: bool = False


class _Fill(dict[str, object]):
    """Format values; a field the caller did not give reads as ``(unspecified)``."""

    def __missing__(self, key: str) -> str:
        return "(unspecified)"


def render_message(template: str, fmt: Mapping[str, object]) -> str:
    """Format a message template and cut it to the 300-character limit."""
    text = string.Formatter().vformat(template, (), _Fill(fmt))
    return text[:MAX_MESSAGE_CHARS]


class RagError(Exception):
    """An error with the four fields of MST-100 and an optional ``detail``."""

    def __init__(
        self,
        code: str,
        message: str,
        retryable: bool,
        hint: str,
        detail: dict[str, object] | None = None,
    ) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.retryable = retryable
        self.hint = hint
        self.detail: dict[str, object] = dict(detail or {})

    def to_wire(self) -> dict[str, object]:
        wire: dict[str, object] = {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
            "hint": self.hint,
        }
        if self.detail:
            wire["detail"] = self.detail
        return wire


def _merge(modules: Iterable[Iterable[ErrorDef]]) -> dict[str, ErrorDef]:
    merged: dict[str, ErrorDef] = {}
    for codes in modules:
        for d in codes:
            if not _CODE_RE.match(d.code):
                raise ImportError(f"error code {d.code!r} does not start with a known prefix")
            if d.code in merged:
                raise ImportError(f"duplicate error code {d.code!r}")
            merged[d.code] = d
    return merged


@cache
def catalog() -> Mapping[str, ErrorDef]:
    """Every code of every codes module. A new codes module is added here by name."""
    # Imported here, by name, because each codes module imports ErrorDef from this
    # file. No dynamic import (SEC-305).
    from retrellysrag.cli import codes as cli_codes
    from retrellysrag.config import codes as config_codes
    from retrellysrag.ingest import codes as ingest_codes
    from retrellysrag.mcp import codes as mcp_codes
    from retrellysrag.model import codes_shared
    from retrellysrag.models import codes as models_codes
    from retrellysrag.storage import codes as storage_codes
    from retrellysrag.tiers import codes as tiers_codes

    return _merge(
        [
            codes_shared.CODES,
            storage_codes.CODES,
            config_codes.CODES,
            mcp_codes.CODES,
            cli_codes.CODES,
            ingest_codes.CODES,
            models_codes.CODES,
            tiers_codes.CODES,
        ]
    )


def lookup(code: str) -> ErrorDef:
    try:
        return catalog()[code]
    except KeyError:
        raise LookupError(f"unknown error or notice code {code!r}") from None


def make_error(code: str, *, detail: dict[str, object] | None = None, **fmt: object) -> RagError:
    d = lookup(code)
    if d.kind != "error":
        raise ValueError(f"{code} is a notice, not an error")
    return RagError(code, render_message(d.message, fmt), d.retryable, d.hint, detail)


def raise_error(code: str, *, detail: dict[str, object] | None = None, **fmt: object) -> NoReturn:
    raise make_error(code, detail=detail, **fmt)
