"""The engine facade: the one entry both the MCP server and the CLI call (PLG-001).

``Engine.call`` runs one tool call in this order: data home known (CFG-113), tool exists,
parameter validation (API-012 to API-016), corpus resolution (API-017, API-122), the owner's
parameter checks (API-018), the approval gate (PLG-313), the handler. Every failure becomes an
``Outcome`` with a ``RagError``; nothing escapes except interpreter-level exceptions. The
engine holds no CLI or MCP logic: no output format, no protocol, no exit code.

Side effects are lazy. The configuration service and the registry are created on first use,
so a call that needs neither leaves the data home untouched.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from retrellysrag.config.process import ProcessSettings
from retrellysrag.config.registry import default_registry
from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.config.service import ConfigService
from retrellysrag.engine.approval import (
    ApprovalStore,
    Confirmer,
    approval_screen,
    is_gated_call,
    pending_error,
)
from retrellysrag.engine.session import Session
from retrellysrag.mcp.toolspec import Catalog, ToolSpec
from retrellysrag.mcp.validate import check_owner_params, validate_schema
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.notices import Notice, NoticeLog
from retrellysrag.storage.registry import SqliteRegistry

__all__ = [
    "RESERVED_FIELDS",
    "CallContext",
    "Engine",
    "HandlerContext",
    "Outcome",
]

log = logging.getLogger("retrellysrag.engine")

RESERVED_FIELDS: frozenset[str] = frozenset(
    {"notices", "next_cursor", "job_id", "job", "approval", "content_notice"}
)  # API-031


@dataclass(frozen=True)
class CallContext:
    """Who is calling: the session, the front end (``actor``) and, at a terminal, a confirmer."""

    session: Session
    actor: Literal["mcp", "cli"]
    confirmer: Confirmer | None = None


@dataclass(frozen=True)
class HandlerContext:
    """What a tool handler receives. A handler appends the notices it raises to ``notices``."""

    engine: Engine
    call: CallContext
    cfg: ConfigSnapshot | None
    notices: list[Notice]


@dataclass(frozen=True)
class Outcome:
    """The result of one call. ``notices`` are candidates: the session's log admits each key
    once when the outcome is put on the wire."""

    ok: bool
    result: dict | None
    error: RagError | None
    notices: tuple[Notice, ...]


class Engine:
    def __init__(
        self,
        catalog: Catalog,
        settings: ProcessSettings,
        *,
        approvals: ApprovalStore | None = None,
        registry_factory: Callable[[], SqliteRegistry] | None = None,
    ) -> None:
        self.catalog = catalog
        self.settings = settings
        self._approvals = approvals
        self._registry_factory = registry_factory
        self._registry: SqliteRegistry | None = None
        self._lock = threading.RLock()
        self.config = ConfigService(
            settings.config_path,
            default_registry(),
            NoticeLog(),
            data_home_known=settings.data_home is not None,
            wrong_layer_keys=settings.wrong_layer_keys,
        )

    # --- lazily created collaborators ----------------------------------------------------

    @property
    def registry(self) -> SqliteRegistry | None:
        """The registry, created on first use; ``None`` when the data home is unknown.

        Creating it can raise a ``RagError`` (a data home that cannot be used)."""
        if self.settings.data_home is None:
            return None
        with self._lock:
            if self._registry is None:
                factory = self._registry_factory or self._default_registry
                self._registry = factory()
            return self._registry

    def _default_registry(self) -> SqliteRegistry:
        return SqliteRegistry(self.settings, self.config)

    @property
    def approvals(self) -> ApprovalStore:
        """The store for pending approvals: the one passed in, else the registry (D-102 a)."""
        if self._approvals is not None:
            return self._approvals
        registry = self.registry
        if registry is None:
            raise make_error("CFG_FILE_INVALID")
        return registry

    # --- the call ------------------------------------------------------------------------

    def call(self, tool: str, params: Mapping[str, object] | None, ctx: CallContext) -> Outcome:
        notices: list[Notice] = []
        try:
            result = self._run(tool, params, ctx, notices)
        except RagError as err:
            return self._outcome(None, err, notices)
        except Exception as exc:  # noqa: BLE001  any handler fault must not stop serving
            # The type and the tool only: an exception message may hold document text (STO-289).
            log.error("tool %s failed with %s", tool, type(exc).__name__)
            return self._outcome(None, make_error("API_INTERNAL_ERROR"), notices)
        return self._outcome(result, None, notices)

    def _outcome(self, result: dict | None, error: RagError | None, own: list[Notice]) -> Outcome:
        collected: list[Notice] = list(self.settings.notices)
        if self.settings.data_home is not None:
            collected.extend(self.config.pending_notices())
            if self._registry is not None:
                collected.extend(self._registry.pending_notices())
        collected.extend(own)
        return Outcome(error is None, result, error, tuple(collected))

    def _run(
        self,
        tool_name: str,
        params: Mapping[str, object] | None,
        ctx: CallContext,
        notices: list[Notice],
    ) -> dict:
        if self.settings.data_home is None:
            raise make_error("CFG_FILE_INVALID")  # CFG-113
        tool = self.catalog.get(tool_name)
        if tool is None:
            raise make_error("API_INTERNAL_ERROR")
        cfg = self.config.snapshot()
        valid = validate_schema(tool, params, cfg)  # API-012 to API-016
        self._resolve_corpora(tool, valid)  # access, API-017
        check_owner_params(tool, valid)  # API-018
        self._gate(tool, valid, ctx)
        result = tool.handler(valid, HandlerContext(self, ctx, cfg, notices))
        return self._checked(tool, result)

    def _resolve_corpora(self, tool: ToolSpec, params: Mapping[str, object]) -> None:
        for spec in tool.params:
            value = params.get(spec.name)
            if spec.type == "corpus_ref" and isinstance(value, str):
                registry = self.registry
                assert registry is not None
                registry.get_corpus(value)  # COR_CORPUS_NOT_FOUND

    def _gate(self, tool: ToolSpec, params: Mapping[str, object], ctx: CallContext) -> None:
        if not is_gated_call(tool, params):
            return
        screen, summary = approval_screen(tool, params)
        confirmer = ctx.confirmer
        if confirmer is not None and confirmer.available():
            if confirmer.confirm(screen):
                return
            raise make_error("OPS_CONSENT_DECLINED")
        approval_id = self.approvals.record_pending_approval(
            kind="tool_call",
            tool=tool.name,
            parameters=dict(params),
            summary=summary,
            requested_by=ctx.actor,
        )
        raise pending_error(approval_id)

    @staticmethod
    def _checked(tool: ToolSpec, result: object) -> dict:
        """The handler's result as an object that serialises. The engine owns the reserved
        fields of API-031 and API-062: a handler sets none of them, except ``next_cursor`` in a
        paged tool. ``approval`` comes only from the gate (MST-133, API-098); ``job_id``, ``job``
        and ``content_notice`` get their engine path when job-starting tools and evidence arrive."""
        if not isinstance(result, dict):
            raise TypeError("result is not an object")
        allowed = {"next_cursor"} if tool.paged else set()
        if (RESERVED_FIELDS - allowed) & result.keys():
            raise TypeError("result sets a reserved field")
        try:
            json.dumps(result, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise TypeError("result does not serialise") from exc
        if tool.paged:
            result.setdefault("next_cursor", None)
        return result
