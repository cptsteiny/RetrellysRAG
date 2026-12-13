"""Retrieval-tier notice codes (spec 04 section 2.1's table). Only `TIR_EMBED_QUEUED` is here
(M1 P2): the write step of the end-of-run `embed` job raises it (TIR-061). P4 adds the other
`TIR` codes of the table.
"""

from __future__ import annotations

from retrellysrag.model.errors import ErrorDef

CODES: tuple[ErrorDef, ...] = (
    # TIR-061: a cpu-heavy `embed` job written `queued` after `approved_told`.
    ErrorDef(
        "TIR_EMBED_QUEUED",
        "notice",
        False,
        "To defer it, call `job_cancel` with action pause (OPS-035)",
        "An embed job was queued for about {estimate} of work (estimate basis: {basis}).",
    ),
)
