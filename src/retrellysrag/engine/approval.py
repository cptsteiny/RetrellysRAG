"""Approval of gated calls (spec 10 section 9, PLG-313, D-054, D-055, D-102 a).

The engine asks a ``Confirmer`` when one is available and otherwise records a pending approval
through an ``ApprovalStore``. Showing the screen and reading the answer belong to the front end
(``cli/terminal.py``); the engine only decides when to ask. STO-032's rules for pending
approvals, pre-approval (D-054) and MCP elicitation arrive in M1.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal, Protocol

from retrellysrag.mcp.toolspec import ToolSpec
from retrellysrag.model.errors import RagError, make_error

__all__ = [
    "SCREEN_MAX_CHARS",
    "ApprovalStore",
    "Confirmer",
    "approval_screen",
    "is_gated_call",
    "pending_error",
]

SCREEN_MAX_CHARS = 2000  # API-095 [CAL]
_DRY_FLAGS = ("dry_run", "estimate_only", "inspect_only")  # API-097


class ApprovalStore(Protocol):
    """Records a request that nobody could answer now. ``SqliteRegistry`` implements it."""

    def record_pending_approval(
        self,
        *,
        kind: Literal["tool_call", "consent", "cloud_permission", "download"],
        tool: str,
        parameters: dict,
        summary: str,
        requested_by: str,
    ) -> str: ...


class Confirmer(Protocol):
    """A way to ask the person at an interactive terminal."""

    def available(self) -> bool: ...

    def confirm(self, screen: str) -> bool: ...


def is_gated_call(tool: ToolSpec, params: Mapping[str, object]) -> bool:
    """True when this call would act and its tool or action is gated (API-097)."""
    if tool.gate == "never":
        return False
    if any(params.get(flag) is True for flag in _DRY_FLAGS):
        return False
    if tool.gate == "actions":
        return params.get("action") in tool.gated_actions
    return True


def _summary(tool: ToolSpec, params: Mapping[str, object]) -> str:
    if tool.summary is not None:
        return tool.summary(dict(params))
    return f"Call {tool.name}"


def approval_screen(tool: ToolSpec, params: Mapping[str, object]) -> tuple[str, str]:
    """The screen of API-095 and the summary it contains.

    First line ``RetrellysRAG asks for approval: <tool> <action> on <corpus>`` with the action
    and corpus left out when the call has none; then the owner's summary.
    """
    first = f"RetrellysRAG asks for approval: {tool.name}"
    action = params.get("action")
    if isinstance(action, str):
        first += f" {action}"
    for spec in tool.params:
        value = params.get(spec.name)
        if spec.type == "corpus_ref" and isinstance(value, str):
            first += f" on {value}"
            break
    summary = _summary(tool, params)
    return (first + "\n" + summary)[:SCREEN_MAX_CHARS], summary


def pending_error(approval_id: str) -> RagError:
    """``OPS_APPROVAL_NEEDS_TERMINAL`` naming the pending request (PLG-313)."""
    err = make_error("OPS_APPROVAL_NEEDS_TERMINAL", detail={"approval_id": approval_id})
    err.hint = f"Run `retrellys approve {approval_id}` in a terminal"
    return err
