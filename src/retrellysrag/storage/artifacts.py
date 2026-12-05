"""Derived artifacts: generator records, links, dependents, fingerprints, index ids
(spec 01 section 8, spec 02 STO-108; M1 P1 Task 15).

`ArtifactRepo` runs inside a transaction its caller opened and starts and ends none itself
(TIR-025). `derived_artifacts` and `derivation_links` are visible tables, so the caller raises
the epoch in the same transaction (STO-151); this module never does.

The `derived_artifacts_fixed` trigger refuses an UPDATE that lists a fixed column and does not
fire when a row is replaced (R1-F4). So the module never replaces or upserts a row of
`derived_artifacts`, and every UPDATE of it leaves the fixed columns out.

Records with a map field are unhashable (R1-F9): nothing here keys a dict or a set by a record.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Iterable, Sequence
from types import MappingProxyType
from typing import Literal

from retrellysrag.model.data import (
    ArtifactStatus,
    DerivationLink,
    DerivedArtifact,
    Generator,
    InputKind,
    LinkRole,
)
from retrellysrag.model.ids import artifact_id as derive_artifact_id
from retrellysrag.model.ids import canonical_json, sha256_hex
from retrellysrag.storage.corpus import ReadTxn, WriteTxn

__all__ = ["INDEX_ID_BASE", "ArtifactRepo", "index_id_of", "input_fingerprint"]

INDEX_ID_BASE = 2**62
"""An index id at or above it is an artifact's (STO-108)."""

_SEQ_HIGH_KEY = "artifact_seq_high"

_COLUMNS = (
    "artifact_id, artifact_seq, kind, text, text_sha256, generator_kind, provider, model,"
    " model_version, prompt_sha256, parameters_json, code_version, generator_fingerprint,"
    " input_fingerprint, status, generated_at, invalidated_at, invalid_reason"
)


def index_id_of(artifact_seq: int) -> int:
    """The index id of an artifact (STO-108)."""
    return INDEX_ID_BASE + artifact_seq


def _fingerprint_of_pairs(pairs: Iterable[tuple[str, str]], generator_fingerprint: str) -> str:
    ordered = sorted(([i, h] for i, h in pairs))  # code-point order, never a collation
    payload = canonical_json(["input_fingerprint", ordered, generator_fingerprint])
    return sha256_hex(payload.encode("utf-8"))


def input_fingerprint(links: Iterable[DerivationLink], generator_fingerprint: str) -> str:
    """The `input_fingerprint` of D-109: SHA-256 (64 hex characters) over the compact JSON array
    `["input_fingerprint", [[input_id, input_hash], ...], generator_fingerprint]`, one pair per
    link, duplicates kept, sorted by `input_id` then `input_hash`."""
    return _fingerprint_of_pairs(
        ((link.input_id, link.input_hash) for link in links), generator_fingerprint
    )


def _artifact_from(row: tuple, corpus_uid: str) -> DerivedArtifact:
    parameters = json.loads(row[10])
    return DerivedArtifact(
        artifact_id=row[0],
        corpus_uid=corpus_uid,
        kind=row[2],
        text=row[3],
        text_sha256=row[4],
        generator=Generator(
            generator_kind=row[5],
            provider=row[6],
            model=row[7],
            model_version=row[8],
            prompt_sha256=row[9],
            parameters=MappingProxyType(parameters),
            code_version=row[11],
            generator_fingerprint=row[12],
        ),
        input_fingerprint=row[13],
        status=row[14],
        generated_at=row[15],
        invalidated_at=row[16],
        invalid_reason=row[17],
        artifact_seq=row[1],
    )


class ArtifactRepo:
    """Derived artifacts with their generator records and links."""

    def __init__(self, txn: ReadTxn | WriteTxn) -> None:
        self._txn = txn

    # --- writes ------------------------------------------------------------------------

    def create(
        self,
        artifact: DerivedArtifact,
        links: Sequence[DerivationLink],
        *,
        item_key: str | None = None,
    ) -> int:
        """Store an artifact with every link (no cap, DAT-142) and return its `artifact_seq`.

        Refuses with `ValueError`, writing nothing, an artifact with no link, a link naming
        another artifact, an `artifact_id` that master section 5 does not derive from the kind,
        the distinct input ids, the generator fingerprint and `item_key`, or an
        `input_fingerprint` that differs from `input_fingerprint(links, ...)` (DAT-140,
        DAT-146). `artifact.artifact_seq` is ignored: the sequence is allocated from
        `corpus_meta.artifact_seq_high` and the new high is written in the same transaction,
        so a number is never given twice (STO-108).
        """
        txn = self._write_txn()
        if not links:
            raise ValueError("an artifact needs at least one link (DAT-140)")
        if any(link.artifact_id != artifact.artifact_id for link in links):
            raise ValueError("a link names another artifact")
        generator = artifact.generator
        expected_id = derive_artifact_id(
            artifact.kind,
            {link.input_id for link in links},
            generator.generator_fingerprint,
            item_key,
        )
        if artifact.artifact_id != expected_id:
            raise ValueError("artifact_id does not match the kind, inputs, generator and item key")
        if artifact.input_fingerprint != input_fingerprint(links, generator.generator_fingerprint):
            raise ValueError("input_fingerprint does not match the links and the generator")

        seq = self._next_seq(txn)
        txn.execute(
            f"INSERT INTO derived_artifacts ({_COLUMNS}) VALUES"  # noqa: S608
            " (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                artifact.artifact_id,
                seq,
                artifact.kind,
                artifact.text,
                artifact.text_sha256,
                generator.generator_kind,
                generator.provider,
                generator.model,
                generator.model_version,
                generator.prompt_sha256,
                canonical_json(dict(generator.parameters)),
                generator.code_version,
                generator.generator_fingerprint,
                artifact.input_fingerprint,
                artifact.status,
                artifact.generated_at,
                artifact.invalidated_at,
                artifact.invalid_reason,
            ),
        )
        for link in links:
            txn.execute(
                "INSERT INTO derivation_links (artifact_id, input_kind, input_id, role,"
                " input_hash, support_start, support_end) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    link.artifact_id,
                    link.input_kind,
                    link.input_id,
                    link.role,
                    link.input_hash,
                    link.support_start,
                    link.support_end,
                ),
            )
        txn.execute(
            "INSERT INTO corpus_meta (key, value) VALUES (?, ?)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (_SEQ_HIGH_KEY, str(seq)),
        )
        return seq

    def set_status(
        self, artifact_id: str, status: ArtifactStatus, *, at: str, reason: str | None
    ) -> None:
        """Change an artifact's status. `tombstoned` erases the text and keeps every other
        field; `stale` and `tombstoned` record `at` and `reason`, `valid` clears them.

        A tombstoned artifact changes only through `rewrite` (DAT-164, DAT-165): `ValueError`
        for `stale` or `valid` on it, and a second `tombstoned` changes nothing, so the first
        tombstone's `invalidated_at` and `invalid_reason` stay. `ValueError` also for `valid`
        on an artifact with no text. `LookupError` for an unknown artifact."""
        txn = self._write_txn()
        row = txn.query(
            "SELECT status, text FROM derived_artifacts WHERE artifact_id = ?", (artifact_id,)
        )
        if not row:
            raise LookupError("no such artifact")
        if row[0][0] == "tombstoned":
            if status == "tombstoned":
                return
            raise ValueError("a tombstoned artifact changes only through rewrite (DAT-165)")
        if status == "valid":
            if row[0][1] is None:
                raise ValueError("an artifact without text cannot become valid; use rewrite")
            sql = (
                "UPDATE derived_artifacts SET status = 'valid', invalidated_at = NULL,"
                " invalid_reason = NULL WHERE artifact_id = ?"
            )
            params: tuple[object, ...] = (artifact_id,)
        elif status == "tombstoned":
            sql = (
                "UPDATE derived_artifacts SET status = 'tombstoned', text = NULL,"
                " invalidated_at = ?, invalid_reason = ? WHERE artifact_id = ?"
            )
            params = (at, reason, artifact_id)
        else:
            sql = (
                "UPDATE derived_artifacts SET status = ?, invalidated_at = ?, invalid_reason = ?"
                " WHERE artifact_id = ?"
            )
            params = (status, at, reason, artifact_id)
        if txn.execute(sql, params) == 0:
            raise LookupError("no such artifact")

    def rewrite(self, artifact_id: str, *, text: str, text_sha256: str, generated_at: str) -> None:
        """Regenerate an artifact with the same identity (DAT-165): set `text`, `text_sha256`,
        `generated_at` and `status = 'valid'`, and clear the invalidation fields that go with
        a `valid` status. `ValueError` while the artifact is `valid` (it is skipped, not
        rewritten); `LookupError` for an unknown one."""
        txn = self._write_txn()
        rows = txn.query(
            "SELECT status FROM derived_artifacts WHERE artifact_id = ?", (artifact_id,)
        )
        if not rows:
            raise LookupError("no such artifact")
        if rows[0][0] == "valid":
            raise ValueError("a valid artifact is not rewritten (DAT-165)")
        txn.execute(
            "UPDATE derived_artifacts SET text = ?, text_sha256 = ?, generated_at = ?,"
            " status = 'valid', invalidated_at = NULL, invalid_reason = NULL"
            " WHERE artifact_id = ?",
            (text, text_sha256, generated_at, artifact_id),
        )

    # --- reads -------------------------------------------------------------------------

    def get(self, artifact_id: str) -> DerivedArtifact | None:
        rows = self._txn.query(
            f"SELECT {_COLUMNS} FROM derived_artifacts WHERE artifact_id = ?",  # noqa: S608
            (artifact_id,),
        )
        if not rows:
            return None
        return _artifact_from(rows[0], self._corpus_uid())

    def links(self, artifact_id: str) -> list[DerivationLink]:
        """Every link of an artifact (an artifact's inputs, DAT-143), in a stable order."""
        rows = self._txn.query(
            "SELECT artifact_id, input_kind, input_id, input_hash, role, support_start,"
            " support_end FROM derivation_links WHERE artifact_id = ?"
            " ORDER BY input_id, input_kind, role",
            (artifact_id,),
        )
        return [DerivationLink(*row) for row in rows]

    def dependents(
        self,
        inputs: Iterable[tuple[InputKind, str]],
        *,
        transitive: bool = True,
        roles: Collection[LinkRole] | None = None,
    ) -> list[str]:
        """The ids of the artifacts that depend on any of `inputs` (DAT-143), sorted. Transitive
        by default, over artifact inputs, and safe against cycles. `roles` filters the first
        hop only. The inputs and roles travel as one JSON parameter each, so a large lost set
        stays under SQLite's variable limit."""
        seed = json.dumps([[kind, input_id] for kind, input_id in inputs])
        role_filter = None if roles is None else json.dumps(sorted(roles))
        recursion = (
            " UNION SELECT l.artifact_id FROM derivation_links l"
            " JOIN deps d ON l.input_kind = 'artifact' AND l.input_id = d.artifact_id"
            if transitive
            else ""
        )
        rows = self._txn.query(
            "WITH RECURSIVE seed(kind, input_id) AS ("
            " SELECT value ->> 0, value ->> 1 FROM json_each(?1)),"
            " deps(artifact_id) AS ("
            " SELECT l.artifact_id FROM seed JOIN derivation_links l"
            " ON l.input_kind = seed.kind AND l.input_id = seed.input_id"
            " WHERE (?2 IS NULL OR l.role IN (SELECT value FROM json_each(?2)))"
            f"{recursion})"
            " SELECT artifact_id FROM deps ORDER BY artifact_id",
            (seed, role_filter),
        )
        return [row[0] for row in rows]

    def recompute_input_fingerprint(self, artifact_id: str) -> str | None:
        """The fingerprint the artifact would have from its inputs' current hashes (DAT-145), or
        `None` when it does not exist or an input is gone or tombstoned. Reads SQLite only."""
        rows = self._txn.query(
            "SELECT generator_fingerprint FROM derived_artifacts WHERE artifact_id = ?",
            (artifact_id,),
        )
        if not rows:
            return None
        current = self._txn.query(
            "SELECT l.input_id,"
            " CASE l.input_kind"
            "  WHEN 'chunk' THEN (SELECT c.text_sha256 FROM chunks c WHERE c.chunk_id = l.input_id)"
            "  ELSE (SELECT a.text_sha256 FROM derived_artifacts a"
            "        WHERE a.artifact_id = l.input_id AND a.status != 'tombstoned')"
            " END FROM derivation_links l WHERE l.artifact_id = ?",
            (artifact_id,),
        )
        if not current or any(digest is None for _, digest in current):
            return None
        return _fingerprint_of_pairs(((i, h) for i, h in current), rows[0][0])

    def fingerprint_matches(self, artifact_id: str) -> bool:
        """True when the stored `input_fingerprint` equals the recomputed one (DAT-145)."""
        recomputed = self.recompute_input_fingerprint(artifact_id)
        if recomputed is None:
            return False
        rows = self._txn.query(
            "SELECT input_fingerprint FROM derived_artifacts WHERE artifact_id = ?",
            (artifact_id,),
        )
        return rows[0][0] == recomputed

    def index_id(self, artifact_id: str) -> int:
        """`2**62 + artifact_seq` (STO-108); `LookupError` for an unknown artifact."""
        rows = self._txn.query(
            "SELECT artifact_seq FROM derived_artifacts WHERE artifact_id = ?", (artifact_id,)
        )
        if not rows:
            raise LookupError("no such artifact")
        return index_id_of(int(rows[0][0]))

    def resolve_index_id(self, index_id: int) -> tuple[Literal["chunk", "artifact"], str]:
        """The chunk or artifact an index id names; `LookupError` when it names nothing."""
        if index_id >= INDEX_ID_BASE:
            rows = self._txn.query(
                "SELECT artifact_id FROM derived_artifacts WHERE artifact_seq = ?",
                (index_id - INDEX_ID_BASE,),
            )
            if rows:
                return "artifact", rows[0][0]
        elif index_id >= 0:
            rows = self._txn.query("SELECT chunk_id FROM chunks WHERE chunk_seq = ?", (index_id,))
            if rows:
                return "chunk", rows[0][0]
        raise LookupError("index id resolves to nothing")

    def valid_context_prefix(self, chunk_id: str) -> str | None:
        """The text of the `valid` `context_prefix` artifact with a `support` link to the chunk,
        with several, the earliest `generated_at`, then the lowest `artifact_id` (MST-064,
        TIR-027, TIR-125)."""
        rows = self._txn.query(
            "SELECT a.text FROM derived_artifacts a JOIN derivation_links l"
            " ON l.artifact_id = a.artifact_id"
            " WHERE a.kind = 'context_prefix' AND a.status = 'valid' AND a.text IS NOT NULL"
            " AND l.input_kind = 'chunk' AND l.input_id = ? AND l.role = 'support'"
            " ORDER BY a.generated_at, a.artifact_id LIMIT 1",
            (chunk_id,),
        )
        return rows[0][0] if rows else None

    def grounding_chunk(self, artifact_id: str) -> str | None:
        """The `support` chunk with the lowest ordinal in its source's current version
        (TIR-029), or `None` when none is placed in a current version."""
        rows = self._txn.query(
            "SELECT c.chunk_id FROM derivation_links l"
            " JOIN chunks c ON c.chunk_id = l.input_id"
            " JOIN chunk_placements p ON p.chunk_seq = c.chunk_seq"
            " JOIN source_versions v ON v.source_version_id = p.source_version_id"
            " WHERE l.artifact_id = ? AND l.input_kind = 'chunk' AND l.role = 'support'"
            " AND v.status = 'current'"
            " ORDER BY p.ordinal, c.chunk_id LIMIT 1",
            (artifact_id,),
        )
        return rows[0][0] if rows else None

    def returnable(
        self, artifact_ids: Iterable[str], *, stale_derived: Literal["exclude", "flag"]
    ) -> dict[str, ArtifactStatus]:
        """The statuses of the artifacts a caller may return (DAT-164): `valid` only with
        `exclude`, `valid` and `stale` with `flag`; never `tombstoned`; unknown ids absent."""
        if stale_derived == "exclude":
            allowed = ("valid",)
        elif stale_derived == "flag":
            allowed = ("valid", "stale")
        else:
            raise ValueError("stale_derived is 'exclude' or 'flag'")
        rows = self._txn.query(
            "SELECT artifact_id, status FROM derived_artifacts"
            " WHERE artifact_id IN (SELECT value FROM json_each(?))"
            " AND status IN (SELECT value FROM json_each(?))",
            (json.dumps(list(artifact_ids)), json.dumps(allowed)),
        )
        return {row[0]: row[1] for row in rows}

    # --- helpers -----------------------------------------------------------------------

    def _write_txn(self) -> WriteTxn:
        if not isinstance(self._txn, WriteTxn):
            raise TypeError("this method needs the transaction of a write()")
        return self._txn

    def _corpus_uid(self) -> str:
        rows = self._txn.query("SELECT value FROM corpus_meta WHERE key = 'corpus_uid'")
        return str(rows[0][0])

    def _next_seq(self, txn: WriteTxn) -> int:
        rows = txn.query("SELECT value FROM corpus_meta WHERE key = ?", (_SEQ_HIGH_KEY,))
        if rows:
            high = int(rows[0][0])
        else:  # the row is seeded by the M1 migration; tolerate its absence
            high = int(
                txn.query("SELECT COALESCE(MAX(artifact_seq), 0) FROM derived_artifacts")[0][0]
            )
        return high + 1
