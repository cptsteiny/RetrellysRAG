"""What the command-line tool prints, and its exit status (PLG-300, PLG-310, PLG-311).

Human form in M0 (plan, "Choices"): the tool's result object without ``notices`` as 2-space
indented JSON on standard output. Notices and errors go to standard error as
``notice <CODE>: <message>`` and ``error <CODE>: <message>``, ``hint: <hint>``,
``retryable: yes|no``. ``--json`` writes the wire text of the engine envelope, exactly one object
on one line (PLG-906). Each M1 command defines its own human layout.
"""

from __future__ import annotations

import json
from typing import IO

from retrellysrag.engine.facade import Outcome
from retrellysrag.engine.session import Session
from retrellysrag.mcp.envelope import outcome_to_wire
from retrellysrag.model.errors import MAX_MESSAGE_CHARS, RagError

__all__ = ["EXIT", "exit_code_for", "render_outcome", "render_usage_error"]

EXIT: dict[str, int] = {
    "ok": 0,
    "error": 1,
    "usage": 2,
    "approval": 3,
    "retryable": 4,
    "job_failed": 5,
}

# An approval or consent was needed and not given (PLG-300): pending, declined, expired, or no
# terminal. Codes of M1 are listed so the mapping does not change when they arrive.
_APPROVAL_CODES = frozenset(
    {
        "OPS_APPROVAL_NEEDS_TERMINAL",
        "OPS_CONSENT_DECLINED",
        "OPS_APPROVAL_EXPIRED",
        "OPS_APPROVAL_PENDING",
        "COR_CONSENT_REQUIRED",
    }
)


def exit_code_for(error: RagError | None) -> int:
    """The exit status of a call: 0 for success, else by the error (PLG-300)."""
    if error is None:
        return EXIT["ok"]
    if error.code in _APPROVAL_CODES:
        return EXIT["approval"]
    if error.code == "PLG_USAGE":
        return EXIT["usage"]
    return EXIT["retryable"] if error.retryable else EXIT["error"]


def _line(text: object) -> str:
    return " ".join(str(text).split())


def _error_lines(error: RagError) -> list[str]:
    return [
        f"error {error.code}: {_line(error.message)[:MAX_MESSAGE_CHARS]}",
        f"hint: {_line(error.hint)}",
        f"retryable: {'yes' if error.retryable else 'no'}",
    ]


def render_outcome(
    outcome: Outcome,
    session: Session,
    *,
    as_json: bool,
    quiet: bool,
    out: IO[str],
    err: IO[str],
) -> int:
    """Print one outcome and return its exit status."""
    if as_json:
        _is_error, text = outcome_to_wire(outcome, session)
        out.write(text + "\n")
        return exit_code_for(outcome.error)
    if not quiet:
        for notice in session.notices.admit(outcome.notices):
            err.write(f"notice {notice.code}: {_line(notice.message)}\n")
    else:
        session.notices.admit(outcome.notices)
    if outcome.error is not None:
        err.write("\n".join(_error_lines(outcome.error)) + "\n")
    else:
        out.write(json.dumps(outcome.result or {}, indent=2, ensure_ascii=False) + "\n")
    return exit_code_for(outcome.error)


def render_usage_error(error: RagError, *, as_json: bool, out: IO[str], err: IO[str]) -> int:
    """A command line that was not valid: the error lines on standard error and, when JSON was
    asked for, the error object on standard output (PLG-310)."""
    err.write("\n".join(_error_lines(error)) + "\n")
    usage = error.detail.get("usage")
    if isinstance(usage, str):
        err.write(usage + "\n")
    if as_json:
        body = {"error": error.to_wire(), "notices": []}
        out.write(json.dumps(body, ensure_ascii=False, separators=(",", ":")) + "\n")
    return EXIT["usage"]
