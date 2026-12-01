-- additive: true
-- The M1 registry tables (M1 P1 plan, Task 4): profiles (spec 12), audit events and snapshots
-- (spec 13 section 2), the lease's `released_at` (STO-342) and the corpus lifecycle columns
-- of spec 07 section 4. Additive (STO-252): an M0 plugin can still read the registry.
-- The runner adds the `schema_migrations` row, `schema_version` and `min_compatible_version`.

CREATE TABLE profiles (
    name       TEXT PRIMARY KEY NOT NULL,
    body_json  TEXT NOT NULL CHECK (json_valid(body_json)),
    updated_at TEXT NOT NULL
);

-- The typed columns of spec 13 section 2; the rest of an event lives in `body_json`.
CREATE TABLE audit_events (
    event_id   TEXT PRIMARY KEY NOT NULL,
    at         TEXT NOT NULL,
    action     TEXT NOT NULL,
    corpus_uid TEXT,
    body_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(body_json))
);
CREATE INDEX audit_events_action ON audit_events (action);
CREATE INDEX audit_events_corpus ON audit_events (corpus_uid);

CREATE TABLE snapshots (
    snapshot_id TEXT PRIMARY KEY NOT NULL,
    corpus_uid  TEXT NOT NULL,
    name        TEXT,
    kind        TEXT NOT NULL CHECK (kind IN ('manual', 'auto')),
    state       TEXT NOT NULL CHECK (state IN ('building', 'complete')),
    pinned      INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0, 1)),
    created_at  TEXT NOT NULL,
    size_bytes  INTEGER CHECK (size_bytes IS NULL OR size_bytes >= 0),
    body_json   TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(body_json))
);
CREATE INDEX snapshots_corpus ON snapshots (corpus_uid);

-- Null until a Release (STO-342).
ALTER TABLE worker_leases ADD COLUMN released_at TEXT;

-- The corpus lifecycle columns (spec 07 section 4). `updated_at` stays nullable because
-- `ADD COLUMN ... NOT NULL` needs a constant default; every writer sets it. The 500-character
-- limit of `description` [CAL] is checked in code.
ALTER TABLE corpora ADD COLUMN description TEXT;
ALTER TABLE corpora ADD COLUMN previous_ids_json TEXT NOT NULL DEFAULT '[]'
    CHECK (json_valid(previous_ids_json));
ALTER TABLE corpora ADD COLUMN cloud_permission TEXT NOT NULL DEFAULT 'unset'
    CHECK (cloud_permission IN ('unset', 'allow', 'local_only'));
ALTER TABLE corpora ADD COLUMN cloud_decided_at TEXT;
ALTER TABLE corpora ADD COLUMN updated_at TEXT;
UPDATE corpora SET updated_at = registered_at;
