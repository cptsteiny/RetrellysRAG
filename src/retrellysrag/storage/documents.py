"""Sources, versions, ledger events, origins, date candidates and secret findings over a
transaction (M1 P1 Task 13).

`DocumentRepo` is plain SQL over the transaction it is given. It never opens a transaction,
never commits and never raises the index epoch: the caller's write transaction does (STO-151;
a commit uses reason `document`, expiry and reprocessing `propagation`). A write method called
with a read transaction raises `TypeError` before any statement.

* `sources` stores no `corpus_uid` column; a read fills it from `corpus_meta` (DAT-002) and
  `add_source` refuses another corpus's uid.
* `update_version` changes only the fields DAT-071 lists for its context; `update_source` only
  `SOURCE_MUTABLE`. Both name the offending field in a `ValueError` and write nothing then.
* The ledger, origin records and date candidates are append-only here: there is no method
  that updates or deletes one (STO-071, DAT-038, STO-257).
* No statement replaces a row or upserts: SQLite's replace conflict clause deletes and
  inserts without firing the `origin_records_keep` trigger (review R1-F4), and an UPDATE never
  lists a fixed column. Records that hold a map are unhashable (R1-F9), so nothing here puts
  one in a set or uses one as a key.

Errors are not caught: a `ValueError` or `TypeError` is a programming error that fails the
calling unit, and an `sqlite3.IntegrityError` from a key, check or trigger propagates and rolls
the caller's transaction back.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Iterable, Mapping
from types import MappingProxyType
from typing import Literal

from retrellysrag.model.data import (
    DateCandidate,
    LedgerEvent,
    OriginRecord,
    SecretFinding,
    Source,
    SourceVersion,
    VersionStatus,
)
from retrellysrag.model.ids import canonical_json
from retrellysrag.storage.corpus import ReadTxn, WriteTxn

__all__ = [
    "SOURCE_MUTABLE",
    "VERSION_ALWAYS",
    "VERSION_REPROCESS",
    "VERSION_TOUCH",
    "DocumentRepo",
]

# DAT-071, plus `ingest_state`: spec 02's physical progress column (ING-002), not a spec 01 field.
SOURCE_MUTABLE: frozenset[str] = frozenset(
    {
        "title",
        "mimetype",
        "authority_class",
        "tags",
        "status",
        "current_version_id",
        "removed_by_user",
    }
)
VERSION_ALWAYS: frozenset[str] = frozenset(
    {
        "status",
        "superseded_at",
        "removed_at",
        "expired_at",
        "replaced_by",
        "searchable",
        "original_state",
        "ingest_state",
    }
)
VERSION_TOUCH: frozenset[str] = frozenset({"source_mtime_ns"})
VERSION_REPROCESS: frozenset[str] = frozenset(
    {
        "parser_name",
        "parser_version",
        "extracted_text_sha256",
        "processing_fingerprint",
        "parse_status",
        "doc_properties",
        "scope_hints",
        "page_count",
        "language",
        "original_has_secret",
        "secret_scan_mode",
        "secret_rules_version",
    }
)

_CONTEXTS: dict[str, frozenset[str]] = {
    "status": VERSION_ALWAYS,
    "touch": VERSION_ALWAYS | VERSION_TOUCH,
    # DAT-071: `source_mtime_ns` changes only for a touched file; a reprocess reads no file.
    "reprocess": VERSION_ALWAYS | VERSION_REPROCESS,
}
_VERSION_JSON = frozenset({"doc_properties", "scope_hints"})
_VERSION_BOOL = frozenset({"searchable", "original_has_secret"})

_SOURCE_COLUMNS = (
    "source_id, canonical_uri, uri_kind, title, mimetype, authority_class, tags, status,"
    " current_version_id, first_seen_at, removed_by_user"
)
_VERSION_COLUMNS = (
    "source_version_id, source_id, content_sha256, size_bytes, source_modified_at,"
    " source_mtime_ns, status, ingested_at, superseded_at, removed_at, expired_at, replaced_by,"
    " parser_name, parser_version, extracted_text_sha256, processing_fingerprint, parse_status,"
    " doc_properties, scope_hints, page_count, language, original_state, original_has_secret,"
    " secret_scan_mode, secret_rules_version, searchable, ingest_state"
)
_ORIGIN_COLUMNS = (
    "origin_id, source_id, source_version_id, acquired_at, acquired_on_host, fs_path,"
    " fs_relative_path, fs_birthtime, os_meta_kind, os_download_url, os_referrer_url,"
    " os_zone_id, fetch_requested_url, fetch_final_url, fetch_at, http_status, content_type,"
    " http_etag, http_last_modified, vcs_kind, vcs_remote_url, vcs_commit, vcs_commit_date,"
    " vcs_branch, vcs_relative_path, vcs_dirty"
)
_CANDIDATE_COLUMNS = (
    "candidate_id, source_version_id, kind, value, precision, found_in, raw_text, char_start,"
    " char_end, confidence, extractor"
)
_FINDING_COLUMNS = (
    "source_version_id, rule_id, rules_version, char_start, char_end, line_start, line_end"
)


def _json_or_null(value: object) -> str | None:
    return None if value is None else canonical_json(value)


def _map_or_null(text: str | None) -> Mapping[str, object] | None:
    return None if text is None else MappingProxyType(json.loads(text))


def _bool_or_null(value: int | None) -> bool | None:
    return None if value is None else bool(value)


def _source_from(row: tuple, corpus_uid: str) -> Source:
    (sid, uri, uri_kind, title, mimetype, authority, tags, status, current, first_seen, removed) = (
        row
    )
    return Source(
        source_id=sid,
        corpus_uid=corpus_uid,
        canonical_uri=uri,
        uri_kind=uri_kind,
        title=title,
        mimetype=mimetype,
        authority_class=authority,
        tags=() if tags is None else tuple(json.loads(tags)),
        status=status,
        current_version_id=current,
        first_seen_at=first_seen,
        removed_by_user=bool(removed),
    )


def _version_from(row: tuple) -> SourceVersion:
    (
        svid,
        sid,
        sha,
        size,
        modified,
        mtime,
        status,
        ingested,
        superseded,
        removed,
        expired,
        replaced,
        parser,
        parser_version,
        text_sha,
        fingerprint,
        parse_status,
        props,
        hints,
        pages,
        language,
        original_state,
        has_secret,
        scan_mode,
        rules_version,
        searchable,
        ingest_state,
    ) = row
    return SourceVersion(
        source_version_id=svid,
        source_id=sid,
        content_sha256=sha,
        size_bytes=size,
        source_modified_at=modified,
        source_mtime_ns=mtime,
        status=status,
        ingested_at=ingested,
        superseded_at=superseded,
        removed_at=removed,
        expired_at=expired,
        replaced_by=replaced,
        parser_name=parser,
        parser_version=parser_version,
        extracted_text_sha256=text_sha,
        processing_fingerprint=fingerprint,
        parse_status=parse_status,
        doc_properties=_map_or_null(props),
        scope_hints=_map_or_null(hints),
        page_count=pages,
        language=language,
        original_state=original_state,
        original_has_secret=bool(has_secret),
        secret_scan_mode=scan_mode,
        secret_rules_version=rules_version,
        searchable=bool(searchable),
        ingest_state=ingest_state,
    )


def _origin_from(row: tuple) -> OriginRecord:
    values = list(row)
    values[25] = _bool_or_null(values[25])  # vcs_dirty
    return OriginRecord(*values)


class DocumentRepo:
    """Sources, versions, ledger, origins, date candidates and secret findings of one corpus
    transaction."""

    def __init__(self, txn: ReadTxn | WriteTxn) -> None:
        self._txn = txn
        self._uid: str | None = None

    # --- guards ----------------------------------------------------------------------------

    def _writer(self) -> WriteTxn:
        if not isinstance(self._txn, WriteTxn):
            raise TypeError("this method writes and needs the transaction of a write()")
        return self._txn

    def _corpus_uid(self) -> str:
        if self._uid is None:
            rows = self._txn.query("SELECT value FROM corpus_meta WHERE key = 'corpus_uid'")
            if not rows:
                raise ValueError("corpus_meta holds no corpus_uid")
            self._uid = str(rows[0][0])
        return self._uid

    # --- sources ---------------------------------------------------------------------------

    def add_source(self, source: Source) -> None:
        txn = self._writer()
        if source.corpus_uid != self._corpus_uid():
            raise ValueError(
                f"source {source.source_id} names another corpus than this one (corpus_uid)"
            )
        txn.execute(
            f"INSERT INTO sources ({_SOURCE_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                source.source_id,
                source.canonical_uri,
                source.uri_kind,
                source.title,
                source.mimetype,
                source.authority_class,
                canonical_json(list(source.tags)),
                source.status,
                source.current_version_id,
                source.first_seen_at,
                int(source.removed_by_user),
            ),
        )

    def get_source(self, source_id: str) -> Source | None:
        rows = self._txn.query(
            f"SELECT {_SOURCE_COLUMNS} FROM sources WHERE source_id = ?", (source_id,)
        )
        return _source_from(rows[0], self._corpus_uid()) if rows else None

    def source_by_uri(self, canonical_uri: str) -> Source | None:
        rows = self._txn.query(
            f"SELECT {_SOURCE_COLUMNS} FROM sources WHERE canonical_uri = ?", (canonical_uri,)
        )
        return _source_from(rows[0], self._corpus_uid()) if rows else None

    def has_source_with_uri_prefix(self, prefix: str) -> bool:
        """True when any source, active or removed, has a canonical URI starting with `prefix`
        (ING-014: a root's name is fixed once it has sources). One index seek: the URIs that
        start with `prefix` sort together from `prefix` on, so the first URI at or after it
        decides."""
        if not prefix:
            raise ValueError("the prefix is a non-empty string")
        rows = self._txn.query(
            "SELECT canonical_uri FROM sources WHERE canonical_uri >= ?"
            " ORDER BY canonical_uri LIMIT 1",
            (prefix,),
        )
        return bool(rows) and str(rows[0][0]).startswith(prefix)

    def update_source(self, source_id: str, changes: Mapping[str, object]) -> None:
        """Change fields of `SOURCE_MUTABLE`. A field outside it raises `ValueError` naming it
        and nothing is written."""
        txn = self._writer()
        for field in changes:
            if field not in SOURCE_MUTABLE:
                raise ValueError(f"the field {field} of a source never changes after creation")
        values: dict[str, object] = {}
        for field, value in changes.items():
            if field == "tags":
                assert isinstance(value, (tuple, list))
                values[field] = canonical_json(list(value))
            elif field == "removed_by_user":
                values[field] = int(bool(value))
            else:
                values[field] = value
        if not values:
            self._require_source(source_id)
            return
        assignments = ", ".join(f"{field} = ?" for field in values)
        changed = txn.execute(
            f"UPDATE sources SET {assignments} WHERE source_id = ?", (*values.values(), source_id)
        )
        if changed == 0:
            raise ValueError(f"source {source_id} is not stored")

    def _require_source(self, source_id: str) -> None:
        if not self._txn.query("SELECT 1 FROM sources WHERE source_id = ?", (source_id,)):
            raise ValueError(f"source {source_id} is not stored")

    # --- versions --------------------------------------------------------------------------

    def add_version(self, version: SourceVersion) -> None:
        txn = self._writer()
        txn.execute(
            f"INSERT INTO source_versions ({_VERSION_COLUMNS}) VALUES ({', '.join('?' * 27)})",
            (
                version.source_version_id,
                version.source_id,
                version.content_sha256,
                version.size_bytes,
                version.source_modified_at,
                version.source_mtime_ns,
                version.status,
                version.ingested_at,
                version.superseded_at,
                version.removed_at,
                version.expired_at,
                version.replaced_by,
                version.parser_name,
                version.parser_version,
                version.extracted_text_sha256,
                version.processing_fingerprint,
                version.parse_status,
                _json_or_null(version.doc_properties),
                _json_or_null(version.scope_hints),
                version.page_count,
                version.language,
                version.original_state,
                int(version.original_has_secret),
                version.secret_scan_mode,
                version.secret_rules_version,
                int(version.searchable),
                version.ingest_state,
            ),
        )

    def get_version(self, source_version_id: str) -> SourceVersion | None:
        rows = self._txn.query(
            f"SELECT {_VERSION_COLUMNS} FROM source_versions WHERE source_version_id = ?",
            (source_version_id,),
        )
        return _version_from(rows[0]) if rows else None

    def versions(
        self, source_id: str, *, statuses: Collection[VersionStatus] | None = None
    ) -> list[SourceVersion]:
        """The source's versions by `ingested_at`, then id; only those in `statuses` if given."""
        sql = f"SELECT {_VERSION_COLUMNS} FROM source_versions WHERE source_id = ?"
        params: list[object] = [source_id]
        if statuses is not None:
            wanted = sorted(set(statuses))
            if not wanted:
                return []
            sql += f" AND status IN ({','.join('?' * len(wanted))})"
            params.extend(wanted)
        sql += " ORDER BY ingested_at, source_version_id"
        return [_version_from(row) for row in self._txn.query(sql, params)]

    def sources_with_searchable_superseded(self, *, until: str) -> list[str]:
        """The `source_id`s with a `superseded`, `searchable` version superseded at or before
        `until` (a UTC timestamp of DAT-004, compared as text), in `source_id` order: the units
        of the `history_unsearchable` job (DAT-074; review R9-F7 moved its SQL here)."""
        rows = self._txn.query(
            "SELECT DISTINCT source_id FROM source_versions"
            " WHERE status = 'superseded' AND searchable = 1 AND superseded_at <= ?"
            " ORDER BY source_id",
            (until,),
        )
        return [str(row[0]) for row in rows]

    def update_version(
        self,
        source_version_id: str,
        changes: Mapping[str, object],
        *,
        context: Literal["status", "touch", "reprocess"] = "status",
    ) -> None:
        """Change fields DAT-071 allows in `context` (`status`: `VERSION_ALWAYS`; `touch`: it plus
        `VERSION_TOUCH`; `reprocess`: it plus `VERSION_REPROCESS`, never `source_mtime_ns`). A
        field outside the set, or an
        unknown context, raises `ValueError` naming it and nothing is written."""
        txn = self._writer()
        allowed = _CONTEXTS.get(context)
        if allowed is None:
            raise ValueError(f"unknown update context {context!r}")
        for field in changes:
            if field not in allowed:
                raise ValueError(
                    f"the field {field} of a version may not change in the {context} context"
                )
        values: dict[str, object] = {}
        for field, value in changes.items():
            if field in _VERSION_JSON:
                values[field] = _json_or_null(value)
            elif field in _VERSION_BOOL:
                values[field] = int(bool(value))
            else:
                values[field] = value
        if not values:
            if not txn.query(
                "SELECT 1 FROM source_versions WHERE source_version_id = ?", (source_version_id,)
            ):
                raise ValueError(f"version {source_version_id} is not stored")
            return
        assignments = ", ".join(f"{field} = ?" for field in values)
        changed = txn.execute(
            f"UPDATE source_versions SET {assignments} WHERE source_version_id = ?",
            (*values.values(), source_version_id),
        )
        if changed == 0:
            raise ValueError(f"version {source_version_id} is not stored")

    # --- ledger ----------------------------------------------------------------------------

    def append_event(self, event: LedgerEvent) -> None:
        txn = self._writer()
        txn.execute(
            "INSERT INTO ledger_events (event_id, at, source_id, source_version_id, kind,"
            " detail_json) VALUES (?, ?, ?, ?, ?, ?)",
            (
                event.event_id,
                event.at,
                event.source_id,
                event.source_version_id,
                event.kind,
                canonical_json(event.detail),
            ),
        )

    def events(self, source_id: str) -> list[LedgerEvent]:
        rows = self._txn.query(
            "SELECT event_id, at, source_id, source_version_id, kind, detail_json"
            " FROM ledger_events WHERE source_id = ? ORDER BY event_id",
            (source_id,),
        )
        return [
            LedgerEvent(
                event_id=eid,
                at=at,
                source_id=sid,
                source_version_id=svid,
                kind=kind,
                detail=MappingProxyType({} if detail is None else json.loads(detail)),
            )
            for eid, at, sid, svid, kind, detail in rows
        ]

    # --- origin records --------------------------------------------------------------------

    def add_origin(self, origin: OriginRecord) -> None:
        txn = self._writer()
        txn.execute(
            f"INSERT INTO origin_records ({_ORIGIN_COLUMNS}) VALUES ({', '.join('?' * 26)})",
            (
                origin.origin_id,
                origin.source_id,
                origin.source_version_id,
                origin.acquired_at,
                origin.acquired_on_host,
                origin.fs_path,
                origin.fs_relative_path,
                origin.fs_birthtime,
                origin.os_meta_kind,
                origin.os_download_url,
                origin.os_referrer_url,
                origin.os_zone_id,
                origin.fetch_requested_url,
                origin.fetch_final_url,
                origin.fetch_at,
                origin.http_status,
                origin.content_type,
                origin.http_etag,
                origin.http_last_modified,
                origin.vcs_kind,
                origin.vcs_remote_url,
                origin.vcs_commit,
                origin.vcs_commit_date,
                origin.vcs_branch,
                origin.vcs_relative_path,
                None if origin.vcs_dirty is None else int(origin.vcs_dirty),
            ),
        )

    def origins(self, source_version_id: str) -> list[OriginRecord]:
        """The version's origin records, oldest `acquired_at` first."""
        rows = self._txn.query(
            f"SELECT {_ORIGIN_COLUMNS} FROM origin_records WHERE source_version_id = ?"
            " ORDER BY acquired_at, origin_id",
            (source_version_id,),
        )
        return [_origin_from(row) for row in rows]

    def current_origin(self, source_id: str) -> OriginRecord | None:
        """The newest origin (by `acquired_at`) of the source's current version."""
        rows = self._txn.query(
            f"SELECT {_ORIGIN_COLUMNS} FROM origin_records WHERE source_version_id ="
            " (SELECT current_version_id FROM sources WHERE source_id = ?)"
            " ORDER BY acquired_at DESC, origin_id DESC LIMIT 1",
            (source_id,),
        )
        return _origin_from(rows[0]) if rows else None

    # --- date candidates -------------------------------------------------------------------

    def add_date_candidates(self, candidates: Iterable[DateCandidate]) -> None:
        txn = self._writer()
        for c in candidates:
            txn.execute(
                f"INSERT INTO date_candidates ({_CANDIDATE_COLUMNS})"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    c.candidate_id,
                    c.source_version_id,
                    c.kind,
                    c.value,
                    c.precision,
                    c.found_in,
                    c.raw_text,
                    c.char_start,
                    c.char_end,
                    c.confidence,
                    c.extractor,
                ),
            )

    def date_candidates(self, source_version_id: str) -> list[DateCandidate]:
        """The version's candidates in the order they were added."""
        rows = self._txn.query(
            f"SELECT {_CANDIDATE_COLUMNS} FROM date_candidates WHERE source_version_id = ?"
            " ORDER BY rowid",
            (source_version_id,),
        )
        return [DateCandidate(*row) for row in rows]

    # --- secret findings -------------------------------------------------------------------

    def replace_secret_findings(
        self, source_version_id: str, findings: Iterable[SecretFinding]
    ) -> None:
        """Replace the version's set of findings. A finding of another version, or two with
        one (`char_start`, `rule_id`), raises `ValueError` and the stored set stays."""
        txn = self._writer()
        batch = list(findings)
        seen: set[tuple[int, str]] = set()
        for f in batch:
            if f.source_version_id != source_version_id:
                raise ValueError(
                    f"a finding names another source_version_id than {source_version_id}"
                )
            key = (f.char_start, f.rule_id)
            if key in seen:
                raise ValueError(f"duplicate finding at offset {f.char_start} for rule {f.rule_id}")
            seen.add(key)
        txn.execute("DELETE FROM secret_findings WHERE source_version_id = ?", (source_version_id,))
        for f in batch:
            txn.execute(
                f"INSERT INTO secret_findings ({_FINDING_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    f.source_version_id,
                    f.rule_id,
                    f.rules_version,
                    f.char_start,
                    f.char_end,
                    f.line_start,
                    f.line_end,
                ),
            )

    def secret_findings(self, source_version_id: str) -> list[SecretFinding]:
        rows = self._txn.query(
            f"SELECT {_FINDING_COLUMNS} FROM secret_findings WHERE source_version_id = ?"
            " ORDER BY char_start, rule_id",
            (source_version_id,),
        )
        return [SecretFinding(*row) for row in rows]

    def delete_secret_findings(self, source_version_id: str) -> int:
        txn = self._writer()
        return txn.execute(
            "DELETE FROM secret_findings WHERE source_version_id = ?", (source_version_id,)
        )
