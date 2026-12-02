"""Pending-approval rules over the registry's `pending_approvals` table (spec 02 STO-032).

* Every state change is one `BEGIN IMMEDIATE` registry transaction holding one compare-and-set
  `UPDATE ... WHERE approval_id = ? AND state = ?`; it returns True when one row changed. Two
  approvals of one request therefore cannot both succeed, in one process or across processes.
* `decide`, `fail` and `expire` move a `pending` request; `finish` moves an `approved` one to
  `done` or `failed` (OPS-083). Each sets `decided_at` and `decided_by`.
* Expiry is derived on read (`effective_state`): a `pending` request is `expired` once `now` is
  strictly after `requested_at + ttl_hours`. `decide` refuses such a request even while its row
  still says `pending`; `expire` is the primitive that writes `expired` for OPS-084's writers.
* Zero rows changed means the request was already decided, expired or is gone: the function
  returns False and changes nothing; the caller reads `get_approval` to report the state.
* A read-only registry: `STO_REGISTRY_READONLY` before any write (STO-034). `STO_DB_BUSY` after
  STO-055's retries is raised; the compare-and-set keeps a retry safe.
* Every operation that touches the registry first calls `require_version` with
  `REGISTRY_VERSION_NEEDED` (spec 02 section 14, SR-11).

`ttl_hours` is an argument: `data.approvals.ttl_hours` (OPS-084) is registered by a later phase.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal, get_args

from retrellysrag.model.timefmt import parse_utc_text, to_utc_text, utc_now
from retrellysrag.storage.registry import SqliteRegistry

__all__ = [
    "REGISTRY_VERSION_NEEDED",
    "ApprovalRow",
    "ApprovalState",
    "FailReason",
    "decide",
    "effective_state",
    "expire",
    "fail",
    "finish",
    "get_approval",
]

REGISTRY_VERSION_NEEDED = 1  # `pending_approvals` is an M0 table (SR-11)

ApprovalState = Literal["pending", "approved", "denied", "expired", "done", "failed"]
FailReason = Literal["job_cancelled", "job_gone", "corpus_deleted"]

_COLUMNS = (
    "approval_id, kind, tool, parameters_json, summary, requested_at, requested_by, state,"
    " decided_at, decided_by, result_json"
)


@dataclass(frozen=True)
class ApprovalRow:
    """One `pending_approvals` row as stored."""

    approval_id: str
    kind: str
    tool: str
    parameters_json: str
    summary: str
    requested_at: str
    requested_by: str
    state: ApprovalState
    decided_at: str | None
    decided_by: str | None
    result_json: str | None


def _cutoff(now: str, ttl_hours: int) -> str:
    """`now - ttl_hours` as UTC text: a request is past its expiry when `requested_at` is
    strictly before this instant. Raises `ValueError` for a malformed `now` or TTL."""
    if isinstance(ttl_hours, bool) or not isinstance(ttl_hours, int) or ttl_hours < 0:
        raise ValueError("ttl_hours must be a non-negative integer")
    return to_utc_text(parse_utc_text(now) - timedelta(hours=ttl_hours))


def _result_json(value: object) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("the result is not JSON") from exc


def _cas(
    registry: SqliteRegistry,
    approval_id: str,
    from_state: ApprovalState,
    to_state: ApprovalState,
    extra_set: tuple[tuple[str, object], ...],
    extra_where: tuple[tuple[str, object], ...],
    *,
    name: str,
) -> bool:
    """One compare-and-set from `from_state` to `to_state` in its own write transaction.

    `extra_set` adds `column = ?` assignments; `extra_where` adds `AND <condition ?>` terms.
    Both hold fixed SQL from this module only. True when exactly one row changed.
    """
    sets = ", ".join(["state = ?", *(f"{column} = ?" for column, _ in extra_set)])
    where = " AND ".join(["approval_id = ?", "state = ?", *(term for term, _ in extra_where)])
    params = [
        to_state,
        *(value for _, value in extra_set),
        approval_id,
        from_state,
        *(value for _, value in extra_where),
    ]
    with registry._write(name) as conn:
        cursor = conn.execute(f"UPDATE pending_approvals SET {sets} WHERE {where}", params)  # noqa: S608
        return cursor.rowcount == 1


def get_approval(registry: SqliteRegistry, approval_id: str) -> ApprovalRow | None:
    """The stored row, or None when there is none. Works on a read-only registry."""
    registry.require_version(REGISTRY_VERSION_NEEDED)
    with registry._read() as conn:
        row = conn.execute(
            f"SELECT {_COLUMNS} FROM pending_approvals WHERE approval_id = ?",  # noqa: S608
            (approval_id,),
        ).fetchone()
    return None if row is None else ApprovalRow(*tuple(row))


def effective_state(row: ApprovalRow, *, now: str, ttl_hours: int) -> str:
    """The state every reader reports: `expired` for a `pending` row when `now` is strictly
    after `requested_at + ttl_hours`, else the stored state (STO-032, OPS-084)."""
    if row.state != "pending":
        return row.state
    return "expired" if row.requested_at < _cutoff(now, ttl_hours) else "pending"


def decide(
    registry: SqliteRegistry,
    approval_id: str,
    *,
    to: Literal["approved", "denied"],
    by: str,
    now: str,
    ttl_hours: int,
) -> bool:
    """Approve or deny a `pending` request not past its expiry at `now` (STO-032, OPS-083).

    `now` and `ttl_hours` are required, so no caller approves an expired request by omission.
    `decided_at` is `now`. False when the request was already decided, has expired or is gone.
    """
    registry.require_version(REGISTRY_VERSION_NEEDED)
    if to not in ("approved", "denied"):
        raise ValueError("decide moves a request to 'approved' or 'denied'")
    cutoff = _cutoff(now, ttl_hours)
    return _cas(
        registry,
        approval_id,
        "pending",
        to,
        (("decided_at", now), ("decided_by", by)),
        (("requested_at >= ?", cutoff),),
        name="approval_decide",
    )


def fail(registry: SqliteRegistry, approval_id: str, *, reason: FailReason, by: str) -> bool:
    """Move a `pending` request to `failed` with `result_json = {"reason": reason}`: its job was
    cancelled or is gone, or its corpus was deleted (STO-032, OPS-086, OPS-089)."""
    registry.require_version(REGISTRY_VERSION_NEEDED)
    if reason not in get_args(FailReason):
        raise ValueError("unknown fail reason")
    return _cas(
        registry,
        approval_id,
        "pending",
        "failed",
        (
            ("decided_at", utc_now()),
            ("decided_by", by),
            ("result_json", _result_json({"reason": reason})),
        ),
        (),
        name="approval_fail",
    )


def expire(
    registry: SqliteRegistry, approval_id: str, *, now: str, ttl_hours: int, by: str
) -> bool:
    """Write `expired` for a `pending` request past its expiry at `now` (OPS-084's writers).

    `decided_at` is `now`. False for a request not yet past its expiry or no longer pending."""
    registry.require_version(REGISTRY_VERSION_NEEDED)
    cutoff = _cutoff(now, ttl_hours)
    return _cas(
        registry,
        approval_id,
        "pending",
        "expired",
        (("decided_at", now), ("decided_by", by)),
        (("requested_at < ?", cutoff),),
        name="approval_expire",
    )


def finish(
    registry: SqliteRegistry,
    approval_id: str,
    *,
    to: Literal["done", "failed"],
    result: dict,
    by: str,
) -> bool:
    """Move an `approved` request to `done` or `failed` with `result_json` (OPS-083)."""
    registry.require_version(REGISTRY_VERSION_NEEDED)
    if to not in ("done", "failed"):
        raise ValueError("finish moves a request to 'done' or 'failed'")
    return _cas(
        registry,
        approval_id,
        "approved",
        to,
        (("decided_at", utc_now()), ("decided_by", by), ("result_json", _result_json(result))),
        (),
        name="approval_finish",
    )
