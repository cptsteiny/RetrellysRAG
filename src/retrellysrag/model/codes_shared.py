"""Codes owned by spec 07 (COR), spec 13 (OPS) and spec 14 (EVL) that more than one subsystem
returns."""

from __future__ import annotations

from retrellysrag.model.errors import ErrorDef

CODES: tuple[ErrorDef, ...] = (
    # Spec 07: COR-300 (hidden and missing look the same), COR-014, COR-031, COR-301.
    ErrorDef(
        "COR_CORPUS_NOT_FOUND",
        "error",
        False,
        "Call `corpus_list` to see the corpora you can use",
        "No corpus with that id is available.",
    ),
    ErrorDef(
        "COR_ID_INVALID",
        "error",
        False,
        "Use 1 to 48 lowercase letters, digits or hyphens, starting with a letter or digit; "
        "`all`, `default` and `none` are reserved",
        "The corpus id is not valid.",
    ),
    ErrorDef(
        "COR_ID_EXISTS",
        "error",
        False,
        "Choose another id, or call `corpus_list` to see the ids in use",
        "A corpus or an alias already has that id.",
    ),
    ErrorDef(
        "COR_CORPUS_READ_ONLY",
        "error",
        False,
        "The user clears the rule through the CLI or the `config` tool",
        "The corpus is read-only and cannot be changed.",
    ),
    # Spec 13 and spec 10 section 9: approval and consent.
    ErrorDef(
        "OPS_APPROVAL_NEEDS_TERMINAL",
        "error",
        False,
        "Ask the user to run `retrellys approve` in an interactive terminal",
        "This action needs approval at an interactive terminal, and none is available.",
    ),
    ErrorDef(
        "OPS_CONSENT_DECLINED",
        "error",
        False,
        "Nothing was changed; ask the user before trying again",
        "The user declined the request, or it was not answered in time.",
    ),
    # Spec 13 OPS-080: a gated action recorded as a pending approval, and a job written
    # `paused` for consent (OPS-017; spec 04 TIR-061, ING-251).
    ErrorDef(
        "OPS_APPROVAL_PENDING",
        "notice",
        False,
        "Ask the user to run `retrellys approve` for the approval id shown",
        "Approval {approval_id} is waiting for the user (estimate: {estimate}); nothing was done.",
    ),
    # Spec 14: EVL-003 (a query-log write failure); STO-346 raises it from the storage layer.
    ErrorDef(
        "EVL_LOG_WRITE_FAILED",
        "notice",
        False,
        "Run doctor if this persists",
        "The query log could not be written; records of some queries were dropped.",
    ),
)
