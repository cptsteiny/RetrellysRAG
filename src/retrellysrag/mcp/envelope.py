"""The result and error envelopes on the wire (API-030 to API-032, API-034, API-036).

``outcome_to_wire`` turns the engine's ``Outcome`` into ``(is_error, text)``: one compact JSON
object, ``isError`` true for a failure. The session's notice log decides which notices go out;
a notice key appears once per session across all tools.
"""

from __future__ import annotations

import json

from retrellysrag.engine.facade import Outcome
from retrellysrag.engine.session import Session
from retrellysrag.model.errors import MAX_MESSAGE_CHARS

__all__ = ["outcome_to_wire"]


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def outcome_to_wire(outcome: Outcome, session: Session) -> tuple[bool, str]:
    """``(is_error, compact JSON text)`` for one call, with this session's new notices."""
    notices = [n.to_wire() for n in session.notices.admit(outcome.notices)]
    if outcome.ok:
        body = dict(outcome.result or {})
        body["notices"] = notices
        return False, _dump(body)
    assert outcome.error is not None
    error = outcome.error.to_wire()
    error["message"] = str(error["message"])[:MAX_MESSAGE_CHARS]
    return True, _dump({"error": error, "notices": notices})
