-- additive: false
-- The first query-log schema. Spec 14 owns the query-log tables and adds them by later
-- scripts; M0 holds only the meta and migration tables (spec 02 section 21).
-- The runner adds the `schema_migrations` row, `schema_version` and `min_compatible_version`.

CREATE TABLE schema_migrations (
    version       INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    script_sha256 TEXT NOT NULL,
    applied_at    TEXT NOT NULL,
    app_version   TEXT NOT NULL
);

CREATE TABLE querylog_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
