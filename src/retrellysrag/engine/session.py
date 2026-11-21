"""One session of one front end (the MCP server process or one CLI run).

A session holds the notice log that admits each notice key once (MST-083, API-036). The
session id is ``ses_`` plus a UUIDv7; API-005 gives it more duties in M1.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from retrellysrag.model.ids import new_id
from retrellysrag.model.notices import NoticeLog

__all__ = ["Session"]


@dataclass
class Session:
    session_id: str = field(default_factory=lambda: new_id("ses"))
    notices: NoticeLog = field(default_factory=NoticeLog)
