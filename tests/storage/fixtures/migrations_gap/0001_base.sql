-- additive: true
CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    script_sha256 TEXT NOT NULL,
    applied_at TEXT NOT NULL,
    app_version TEXT
);
CREATE TABLE corpus_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE registry_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE querylog_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE t (id INTEGER PRIMARY KEY, body TEXT);
