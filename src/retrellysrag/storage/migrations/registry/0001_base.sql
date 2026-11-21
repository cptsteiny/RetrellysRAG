-- additive: false
-- The first registry schema: the M0 table set of spec 02 section 21 (D-102 puts
-- `pending_approvals` here; its compare-and-set rules, STO-032, are M1).
-- The runner adds the `schema_migrations` row, `schema_version` and `min_compatible_version`.

CREATE TABLE schema_migrations (
    version       INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    script_sha256 TEXT NOT NULL,
    applied_at    TEXT NOT NULL,
    app_version   TEXT NOT NULL
);

CREATE TABLE registry_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE corpora (
    corpus_uid    TEXT PRIMARY KEY,
    corpus_id     TEXT NOT NULL UNIQUE,
    path          TEXT NOT NULL,
    location_kind TEXT NOT NULL CHECK (location_kind IN ('home', 'external')),
    state         TEXT NOT NULL DEFAULT 'active'
                  CHECK (state IN ('active', 'deleting', 'missing')),
    created_at    TEXT NOT NULL,
    registered_at TEXT NOT NULL
);

CREATE TABLE worker_leases (
    corpus_uid         TEXT PRIMARY KEY,
    holder_id          TEXT,
    pid                INTEGER,
    host               TEXT,
    process_started_at TEXT,
    holder_kind        TEXT CHECK (holder_kind IS NULL OR holder_kind IN ('server', 'worker')),
    generation         INTEGER NOT NULL CHECK (generation >= 0),
    acquired_at        TEXT,
    heartbeat_at       TEXT,
    holds_os_lock      INTEGER NOT NULL DEFAULT 0 CHECK (holds_os_lock IN (0, 1)),
    yield_requested    INTEGER NOT NULL DEFAULT 0 CHECK (yield_requested IN (0, 1))
);

CREATE TABLE pending_approvals (
    approval_id     TEXT PRIMARY KEY,
    kind            TEXT NOT NULL
                    CHECK (kind IN ('tool_call', 'consent', 'cloud_permission', 'download')),
    tool            TEXT NOT NULL,
    parameters_json TEXT NOT NULL CHECK (json_valid(parameters_json)),
    summary         TEXT NOT NULL,
    requested_at    TEXT NOT NULL,
    requested_by    TEXT NOT NULL,
    state           TEXT NOT NULL DEFAULT 'pending'
                    CHECK (state IN ('pending', 'approved', 'denied', 'expired', 'done', 'failed')),
    decided_at      TEXT,
    decided_by      TEXT,
    result_json     TEXT CHECK (result_json IS NULL OR json_valid(result_json))
);
