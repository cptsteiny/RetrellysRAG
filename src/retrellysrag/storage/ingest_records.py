"""Ingestion's records in the corpus database (spec 02 section 5, "Ingestion records"; ING-019).

Two repositories over the caller's transaction (STO-004); neither opens one:

* `IngestRecords`: the skip record of a file skipped for a secret (`ingest_skips`, ING-093),
  the open document failure with its hash and processing fingerprint (`dead_letters`, ING-046,
  STO-167; written by `JobQueue.record_failure`, read here), and the time of the last full
  expiry pass (`corpus_meta.last_expiry_pass`, ING-274).
* `RootIdentities`: the case rule of each root (`root_identities`, ING-019, D-077), written
  once, at the root's first declaration.

The writer is the lease holder, in its fenced transactions (STO-053, STO-197). None of these
tables is in the visible set, so a write here raises no epoch (STO-151). A method that writes
refuses a read transaction with `TypeError`; a malformed value is refused with `ValueError`
before any statement runs. `ingest_skips` is written with a delete and an insert, never an upsert
or `REPLACE`. A database error propagates unchanged: the caller's job maps it.

A document failure's subject is its canonical URI: `failure_of` reads the `document` rows whose
subject is that URI, so the ingestion job records a document's failure with the URI as subject.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, get_args

from retrellysrag.model.timefmt import parse_utc_text
from retrellysrag.storage.corpus import ReadTxn, WriteTxn

__all__ = [
    "LAST_EXPIRY_PASS_KEY",
    "CaseRule",
    "FailedAttempt",
    "IngestRecords",
    "IngestSkip",
    "RootIdentities",
    "RootIdentity",
    "ScanMode",
    "SkipRecordReason",
]

SkipRecordReason = Literal["skipped_secret"]
ScanMode = Literal["off", "report", "mask", "skip"]  # `ingest.secrets.mode` (spec 03 section 7)
CaseRule = Literal["fold", "exact"]
LAST_EXPIRY_PASS_KEY = "last_expiry_pass"


def _is_sha256(value: object) -> bool:
    return (
        isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)
    )


def _check_time(value: object, label: str) -> None:
    if not isinstance(value, str):
        raise ValueError(f"{label} is a UTC timestamp")
    parse_utc_text(value)  # ValueError on any other form


def _writer(txn: ReadTxn | WriteTxn) -> WriteTxn:
    if not isinstance(txn, WriteTxn):
        raise TypeError("this method writes and needs the transaction of a write()")
    return txn


@dataclass(frozen=True)
class IngestSkip:
    """One `ingest_skips` row (ING-093): a file skipped because it holds a secret."""

    canonical_uri: str
    reason: SkipRecordReason
    content_sha256: str
    processing_fingerprint: str
    """The processing fingerprint (MST-126, D-114) in force when the skip was recorded: it
    holds every secret-scan setting, so a change of any of them re-evaluates the file."""
    scan_mode: ScanMode
    """The `ingest.secrets.mode` in force when the skip was recorded."""
    recorded_at: str


@dataclass(frozen=True)
class FailedAttempt:
    """The open `document` dead letter of a file seen last (ING-046, STO-167). The hash and the
    processing fingerprint are each null when the failure came before they were known."""

    canonical_uri: str
    step: str
    error_code: str
    attempts: int
    job_id: str | None
    content_sha256: str | None
    processing_fingerprint: str | None
    last_seen_at: str


@dataclass(frozen=True)
class RootIdentity:
    """One `root_identities` row (ING-019): `probed` false means the rule is the system's
    default, recorded as `assumed`."""

    name: str
    case_rule: CaseRule
    probed: bool
    created_at: str


class IngestRecords:
    """Skip records, open document failures and the last expiry pass, in one transaction."""

    def __init__(self, txn: ReadTxn | WriteTxn) -> None:
        self._txn = txn

    # --- ingest_skips (ING-093) -----------------------------------------------------------

    def skip_of(self, canonical_uri: str) -> IngestSkip | None:
        """The skip record of the file, or None."""
        rows = self._txn.query(
            "SELECT canonical_uri, reason, content_sha256, processing_fingerprint, scan_mode,"
            " recorded_at FROM ingest_skips WHERE canonical_uri = ?",
            (canonical_uri,),
        )
        if not rows:
            return None
        uri, reason, content, fingerprint, mode, at = rows[0]
        return IngestSkip(uri, reason, content, fingerprint, mode, at)

    def record_skip(self, skip: IngestSkip) -> None:
        """Record the skip; a record the file already has is replaced (one row per URI)."""
        txn = _writer(self._txn)
        if not (isinstance(skip.canonical_uri, str) and skip.canonical_uri):
            raise ValueError("canonical_uri is a non-empty string")
        if skip.reason not in get_args(SkipRecordReason):
            raise ValueError(f"reason is one of {get_args(SkipRecordReason)}")
        if skip.scan_mode not in get_args(ScanMode):
            raise ValueError(f"scan_mode is one of {get_args(ScanMode)}")
        if not (_is_sha256(skip.content_sha256) and _is_sha256(skip.processing_fingerprint)):
            raise ValueError("content_sha256 and processing_fingerprint are lowercase hex SHA-256")
        _check_time(skip.recorded_at, "recorded_at")
        txn.execute("DELETE FROM ingest_skips WHERE canonical_uri = ?", (skip.canonical_uri,))
        txn.execute(
            "INSERT INTO ingest_skips (canonical_uri, reason, content_sha256,"
            " processing_fingerprint, scan_mode, recorded_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                skip.canonical_uri,
                skip.reason,
                skip.content_sha256,
                skip.processing_fingerprint,
                skip.scan_mode,
                skip.recorded_at,
            ),
        )

    def clear_skip(self, canonical_uri: str) -> None:
        """Delete the file's skip record (any other outcome for the file, ING-093); a file with
        none is no error."""
        _writer(self._txn).execute(
            "DELETE FROM ingest_skips WHERE canonical_uri = ?", (canonical_uri,)
        )

    # --- dead_letters (ING-046, STO-167) --------------------------------------------------

    def failure_of(self, canonical_uri: str) -> FailedAttempt | None:
        """The file's open `document` dead letter seen last, with its hash and processing
        fingerprint as the last failure recorded them; None when it has no open one."""
        rows = self._txn.query(
            "SELECT subject, step, error_code, attempts, job_id, content_sha256,"
            " processing_fingerprint, last_seen_at FROM dead_letters"
            " WHERE kind = 'document' AND subject = ? AND state = 'open'"
            " ORDER BY last_seen_at DESC, dead_letter_id DESC LIMIT 1",
            (canonical_uri,),
        )
        if not rows:
            return None
        subject, step, code, attempts, job_id, content, fingerprint, last_seen = rows[0]
        return FailedAttempt(
            canonical_uri=subject,
            step=step,
            error_code=code,
            attempts=int(attempts),
            job_id=job_id,
            content_sha256=content,
            processing_fingerprint=fingerprint,
            last_seen_at=last_seen,
        )

    # --- corpus_meta.last_expiry_pass (ING-274) -------------------------------------------

    def last_expiry_pass(self) -> str | None:
        """The time of the last full expiry pass; None until the first one."""
        rows = self._txn.query(
            "SELECT value FROM corpus_meta WHERE key = ?", (LAST_EXPIRY_PASS_KEY,)
        )
        return None if not rows else str(rows[0][0])

    def set_last_expiry_pass(self, at: str) -> None:
        """Record the time of a full expiry pass (a UTC timestamp)."""
        txn = _writer(self._txn)
        _check_time(at, "at")
        changed = txn.execute(
            "UPDATE corpus_meta SET value = ? WHERE key = ?", (at, LAST_EXPIRY_PASS_KEY)
        )
        if changed == 0:
            txn.execute(
                "INSERT INTO corpus_meta (key, value) VALUES (?, ?)", (LAST_EXPIRY_PASS_KEY, at)
            )


class RootIdentities:
    """The case rule of each root (`root_identities`, ING-019), in one transaction."""

    def __init__(self, txn: ReadTxn | WriteTxn) -> None:
        self._txn = txn

    def get(self, root_name: str) -> RootIdentity | None:
        """The recorded identity of the root named exactly `root_name`, or None."""
        rows = self._txn.query(
            "SELECT name, case_rule, probed, created_at FROM root_identities WHERE name = ?",
            (root_name,),
        )
        if not rows:
            return None
        name, rule, probed, created = rows[0]
        return RootIdentity(name=name, case_rule=rule, probed=bool(probed), created_at=created)

    def record(self, identity: RootIdentity) -> None:
        """Record the first declaration of a root. A name already recorded is refused with
        `ValueError` and its record is kept: a root's rule never changes (D-077)."""
        txn = _writer(self._txn)
        if not (isinstance(identity.name, str) and identity.name):
            raise ValueError("a root name is a non-empty string")
        if identity.case_rule not in get_args(CaseRule):
            raise ValueError(f"case_rule is one of {get_args(CaseRule)}")
        if not isinstance(identity.probed, bool):
            raise ValueError("probed is a bool")
        _check_time(identity.created_at, "created_at")
        if self.get(identity.name) is not None:
            raise ValueError(f"the root {identity.name!r} already has a recorded identity")
        txn.execute(
            "INSERT INTO root_identities (name, case_rule, probed, created_at) VALUES (?, ?, ?, ?)",
            (identity.name, identity.case_rule, 1 if identity.probed else 0, identity.created_at),
        )

    def replace_assumed(self, identity: RootIdentity) -> None:
        """Replace a rule recorded as `assumed` (`probed` = 0) by the probed `identity` (ING-019,
        CH-093). Refused with `ValueError`, changing nothing, when `identity` is not probed or
        the name has no assumed record: a probed rule never changes (D-077). The caller checks
        that the root has no sources, in the same write transaction."""
        txn = _writer(self._txn)
        if identity.probed is not True:
            raise ValueError("only a probed rule replaces an assumed one")
        if identity.case_rule not in get_args(CaseRule):
            raise ValueError(f"case_rule is one of {get_args(CaseRule)}")
        _check_time(identity.created_at, "created_at")
        changed = txn.execute(
            "UPDATE root_identities SET case_rule = ?, probed = 1, created_at = ?"
            " WHERE name = ? AND probed = 0",
            (identity.case_rule, identity.created_at, identity.name),
        )
        if changed != 1:  # no row, or a probed one: nothing was changed
            raise ValueError(f"the root {identity.name!r} has no assumed rule to replace")
