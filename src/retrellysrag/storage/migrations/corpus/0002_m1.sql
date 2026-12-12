-- additive: true
-- rebuilds: chunk_fts
-- The M1 corpus tables of spec 02 section 5 (M1 P1 plan, Task 4; amended in place by the M1 P2
-- plan, Task 10, as STO-251 allows before the first release). Additive (STO-252): new tables,
-- indexes, three new columns (`jobs.busy_s`, `dead_letters.content_sha256` and
-- `dead_letters.processing_fingerprint`), five triggers that refuse writes and two new
-- `corpus_meta` rows; nothing that exists changes, so an M0 plugin can still read the database.
-- The keyword table is created here, empty; on an existing corpus the runner records the
-- rebuild its header declares (STO-255), and the rebuild job fills it.
-- The optional trigram table is not created here: its rebuild creates it (STO-094, STO-097).
-- The runner adds the `schema_migrations` row, `schema_version` and `min_compatible_version`.

-- The corpus configuration layer (specs 07, 12). Not in the visible set (CFG-038).
CREATE TABLE corpus_settings (
    key        TEXT PRIMARY KEY NOT NULL,
    value_json TEXT NOT NULL CHECK (json_valid(value_json)),
    updated_at TEXT NOT NULL
);

-- Path identity of the source roots (ING-019, D-077).
CREATE TABLE root_identities (
    name       TEXT PRIMARY KEY NOT NULL,
    case_rule  TEXT NOT NULL CHECK (case_rule IN ('fold', 'exact')),
    probed     INTEGER NOT NULL CHECK (probed IN (0, 1)),
    created_at TEXT NOT NULL
);

-- One row per finding of the secret scan in a version (spec 01 section 2.2, DAT-060).
CREATE TABLE secret_findings (
    source_version_id TEXT NOT NULL REFERENCES source_versions (source_version_id),
    rule_id           TEXT NOT NULL,
    rules_version     TEXT NOT NULL,
    char_start        INTEGER NOT NULL,
    char_end          INTEGER NOT NULL,
    line_start        INTEGER NOT NULL,
    line_end          INTEGER NOT NULL,
    PRIMARY KEY (source_version_id, char_start, rule_id),
    CHECK (char_end >= char_start)
);
CREATE INDEX secret_findings_rule ON secret_findings (rule_id);

-- Tables found by the parser, and their cell grid (ING-140).
CREATE TABLE tables (
    source_version_id TEXT NOT NULL REFERENCES source_versions (source_version_id),
    table_id          TEXT NOT NULL,
    n_rows            INTEGER NOT NULL CHECK (n_rows >= 0),
    n_cols            INTEGER NOT NULL CHECK (n_cols >= 0),
    page              INTEGER,
    x0                REAL,
    y0                REAL,
    x1                REAL,
    y1                REAL,
    coord_origin      TEXT CHECK (coord_origin IS NULL
                                  OR coord_origin IN ('top-left', 'bottom-left')),
    unit              TEXT CHECK (unit IS NULL OR unit IN ('pt', 'px')),
    caption           TEXT,
    PRIMARY KEY (source_version_id, table_id)
);

CREATE TABLE table_cells (
    source_version_id TEXT NOT NULL,
    table_id          TEXT NOT NULL,
    row_idx           INTEGER NOT NULL,
    col_idx           INTEGER NOT NULL,
    row_span          INTEGER NOT NULL CHECK (row_span >= 1),
    col_span          INTEGER NOT NULL CHECK (col_span >= 1),
    text              TEXT NOT NULL,
    header_kind       TEXT NOT NULL CHECK (header_kind IN ('none', 'column', 'row')),
    page              INTEGER,
    x0                REAL,
    y0                REAL,
    x1                REAL,
    y1                REAL,
    PRIMARY KEY (source_version_id, table_id, row_idx, col_idx),
    FOREIGN KEY (source_version_id, table_id) REFERENCES tables (source_version_id, table_id)
) WITHOUT ROWID;

-- The keyword index (spec 02 section 6, STO-093): contentless, five weighted fields.
CREATE VIRTUAL TABLE chunk_fts USING fts5(
  heading, header, prefix, body, ident,
  content = '', contentless_delete = 1,
  tokenize = "unicode61 tokenchars '_'", detail = full);

-- Embedding spaces and vectors (spec 02 section 7).
CREATE TABLE embedding_spaces (
    model_fingerprint TEXT PRIMARY KEY NOT NULL,
    state             TEXT NOT NULL CHECK (state IN ('building', 'active', 'retired')),
    dim               INTEGER NOT NULL CHECK (dim > 0),
    db_dtype          TEXT NOT NULL CHECK (db_dtype IN ('float16', 'float32')),
    fingerprint_json  TEXT NOT NULL CHECK (json_valid(fingerprint_json)),
    file_name         TEXT,
    file_generation   INTEGER NOT NULL DEFAULT 0 CHECK (file_generation >= 0),
    created_at        TEXT NOT NULL,
    retired_at        TEXT
);

-- `embedding_id` is never reused (AUTOINCREMENT): a reused id at or below a vector file's
-- `high_water` would be in neither the file nor the delta (STO-120). `chunk_seq` holds an
-- index id (a chunk's `chunk_seq`, or 2**62 + `artifact_seq`, STO-108) and has no foreign key
-- to `chunks`: a vector outlives its chunk as an orphan until collected (STO-073, STO-103).
CREATE TABLE embeddings (
    embedding_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    model_fingerprint TEXT NOT NULL REFERENCES embedding_spaces (model_fingerprint),
    chunk_seq         INTEGER NOT NULL,
    vector            BLOB NOT NULL,
    index_text_sha256 TEXT NOT NULL CHECK (length(index_text_sha256) = 64
                                           AND index_text_sha256 NOT GLOB '*[^0-9a-f]*'),
    truncated         INTEGER NOT NULL DEFAULT 0 CHECK (truncated IN (0, 1)),
    embedded_at       TEXT NOT NULL,
    orphaned_at       TEXT
);
CREATE UNIQUE INDEX embeddings_space_chunk ON embeddings (model_fingerprint, chunk_seq);
CREATE INDEX embeddings_space_text ON embeddings (model_fingerprint, index_text_sha256);
CREATE INDEX embeddings_orphaned ON embeddings (orphaned_at) WHERE orphaned_at IS NOT NULL;
-- The non-orphan rows, covering STO-105's lookups (wanting, coverage): they read no table row,
-- so never the `vector` pages or their overflow chain. `orphaned_at` (always null here) is a
-- column too, because SQLite counts a partial index as covering only when it holds every
-- column the query names, the ones of its own WHERE included.
CREATE INDEX embeddings_live ON embeddings (model_fingerprint, chunk_seq, truncated, orphaned_at)
    WHERE orphaned_at IS NULL;

-- The result cache (spec 05, QRY-180). Keyed on the epochs, so not in the visible set.
CREATE TABLE result_cache (
    cache_key    TEXT PRIMARY KEY NOT NULL,
    home_epoch   INTEGER NOT NULL,
    epochs_json  TEXT NOT NULL CHECK (json_valid(epochs_json)),
    created_at   TEXT NOT NULL,
    last_used_at TEXT NOT NULL,
    value_z      BLOB NOT NULL
);
CREATE INDEX result_cache_last_used ON result_cache (last_used_at);

-- Golden queries and evaluation records (spec 14 sections 5.1, 5.4, 7.2; spec 06).
CREATE TABLE golden_queries (
    golden_id  TEXT PRIMARY KEY NOT NULL,
    status     TEXT NOT NULL
               CHECK (status IN ('active', 'needs_review', 'stale', 'orphaned', 'retired')),
    answerable INTEGER NOT NULL CHECK (answerable IN (0, 1)),
    review     TEXT NOT NULL CHECK (review IN ('confirmed', 'unreviewed')),
    created_at TEXT NOT NULL,
    body_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(body_json))
);
CREATE INDEX golden_queries_status ON golden_queries (status);

CREATE TABLE golden_entries (
    golden_id      TEXT NOT NULL REFERENCES golden_queries (golden_id),
    entry_no       INTEGER NOT NULL,
    source_id      TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    span_start     INTEGER,
    span_end       INTEGER,
    grade          INTEGER NOT NULL CHECK (grade IN (1, 2)),
    state          TEXT NOT NULL CHECK (state IN ('valid', 'stale', 'orphaned')),
    body_json      TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(body_json)),
    PRIMARY KEY (golden_id, entry_no)
) WITHOUT ROWID;
CREATE INDEX golden_entries_source ON golden_entries (source_id);

CREATE TABLE eval_records (
    record_id  INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL,
    subject    TEXT NOT NULL,
    created_at TEXT NOT NULL,
    stale      INTEGER NOT NULL DEFAULT 0 CHECK (stale IN (0, 1)),
    body_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(body_json))
);
CREATE INDEX eval_records_kind_subject ON eval_records (kind, subject, created_at);

-- A job's busy time since its last committed unit (STO-347, D-110): busy requeues add to it,
-- a committed unit sets it to 0, and reaching `data.worker.max_busy_s` fails the job.
ALTER TABLE jobs ADD COLUMN busy_s REAL NOT NULL DEFAULT 0;

-- Ingestion records (spec 02 section 5, "Ingestion records"; ING-046, ING-093). A document
-- failure records the file's hash and the processing fingerprint it was processed under, each
-- null until known (STO-167); other kinds leave both null.
ALTER TABLE dead_letters ADD COLUMN content_sha256 TEXT
    CHECK (content_sha256 IS NULL
           OR (length(content_sha256) = 64 AND content_sha256 NOT GLOB '*[^0-9a-f]*'));
ALTER TABLE dead_letters ADD COLUMN processing_fingerprint TEXT
    CHECK (processing_fingerprint IS NULL
           OR (length(processing_fingerprint) = 64
               AND processing_fingerprint NOT GLOB '*[^0-9a-f]*'));

-- A file skipped for a secret (ING-093), keyed for re-evaluation by its hash and the processing
-- fingerprint in force when the skip was recorded (MST-126, D-114), as `dead_letters` keys a
-- failure. No foreign key: `sources` may hold no row for the URI. Outside the visible set
-- (STO-151); copies for export and snapshots leave it empty (OPS-103).
CREATE TABLE ingest_skips (
    canonical_uri          TEXT PRIMARY KEY NOT NULL,
    reason                 TEXT NOT NULL CHECK (reason IN ('skipped_secret')),
    content_sha256         TEXT NOT NULL CHECK (length(content_sha256) = 64
                                                AND content_sha256 NOT GLOB '*[^0-9a-f]*'),
    processing_fingerprint TEXT NOT NULL CHECK (length(processing_fingerprint) = 64
                                                AND processing_fingerprint NOT GLOB '*[^0-9a-f]*'),
    scan_mode              TEXT NOT NULL CHECK (scan_mode IN ('off', 'report', 'mask', 'skip')),
    recorded_at            TEXT NOT NULL
);

-- Re-embed marks (spec 02 section 5, "Re-embed marks"; spec 04 section 5.3, TIR-063): the vector
-- of `chunk_seq` in the space was built from index text that has since changed. `mark_seq` is
-- never reused (AUTOINCREMENT), so a later mark has a higher number and an `embed` job's bound
-- stays a bound. `chunk_seq` holds an index id and has no foreign key, as for `embeddings`
-- (STO-073). Outside the visible set (STO-151). The second index serves the deletion of a
-- chunk's marks in every space when it stops being indexed (STO-103).
CREATE TABLE reembed_marks (
    mark_seq          INTEGER PRIMARY KEY AUTOINCREMENT,
    model_fingerprint TEXT NOT NULL,
    chunk_seq         INTEGER NOT NULL,
    marked_at         TEXT NOT NULL
);
CREATE UNIQUE INDEX reembed_marks_space_chunk ON reembed_marks (model_fingerprint, chunk_seq);
CREATE INDEX reembed_marks_chunk ON reembed_marks (chunk_seq);

-- The options the keyword tables are built with (STO-097): the defaults of
-- `data.keyword.split_identifiers` and `data.keyword.trigram`, which the tables above match.
INSERT OR IGNORE INTO corpus_meta (key, value)
VALUES ('keyword_options', '{"split_identifiers": true, "trigram": false}');

-- The highest `artifact_seq` ever allocated (STO-108); allocation takes it + 1.
INSERT OR IGNORE INTO corpus_meta (key, value)
SELECT 'artifact_seq_high', CAST(COALESCE(MAX(artifact_seq), 0) AS TEXT) FROM derived_artifacts;

-- An origin record is kept while its version has a ledger entry (DAT-038).
CREATE TRIGGER origin_records_keep BEFORE DELETE ON origin_records
WHEN EXISTS (SELECT 1 FROM ledger_events WHERE source_version_id = OLD.source_version_id)
BEGIN
    SELECT RAISE(ABORT, 'origin_records are kept while the version has a ledger entry');
END;

-- An artifact's identity and generator fields never change (DAT-146, DAT-165).
CREATE TRIGGER derived_artifacts_fixed
BEFORE UPDATE OF artifact_id, artifact_seq, kind, generator_kind, provider, model, model_version,
    prompt_sha256, parameters_json, code_version, generator_fingerprint, input_fingerprint
ON derived_artifacts
BEGIN
    SELECT RAISE(ABORT, 'derived_artifacts identity fields are fixed');
END;

-- The two triggers above do not fire when a row is replaced: SQLite's REPLACE conflict
-- resolution (INSERT OR REPLACE, REPLACE INTO) deletes and inserts, firing neither UPDATE
-- triggers nor, with recursive_triggers off, DELETE triggers (review R1-F4). A BEFORE INSERT
-- trigger runs before any conflict resolution, so these two refuse an insert over a kept row,
-- and an upsert too.
CREATE TRIGGER origin_records_keep_replace BEFORE INSERT ON origin_records
WHEN EXISTS (
    SELECT 1 FROM origin_records AS o JOIN ledger_events AS e
        ON e.source_version_id = o.source_version_id
    WHERE o.origin_id = NEW.origin_id
)
BEGIN
    SELECT RAISE(ABORT, 'origin_records are kept while the version has a ledger entry');
END;

-- UPDATE OR REPLACE that moves another row onto a kept origin_id deletes the kept row the
-- same unseen way (review FB13a-N2); a BEFORE UPDATE trigger runs before the conflict check.
-- (`derived_artifacts_fixed` already refuses any change of an artifact's id or seq.)
CREATE TRIGGER origin_records_keep_moved_onto BEFORE UPDATE OF origin_id ON origin_records
WHEN NEW.origin_id IS NOT OLD.origin_id AND EXISTS (
    SELECT 1 FROM origin_records AS o JOIN ledger_events AS e
        ON e.source_version_id = o.source_version_id
    WHERE o.origin_id = NEW.origin_id
)
BEGIN
    SELECT RAISE(ABORT, 'origin_records are kept while the version has a ledger entry');
END;

CREATE TRIGGER derived_artifacts_no_replace BEFORE INSERT ON derived_artifacts
WHEN EXISTS (
    SELECT 1 FROM derived_artifacts
    WHERE artifact_id = NEW.artifact_id OR artifact_seq = NEW.artifact_seq
)
BEGIN
    SELECT RAISE(ABORT, 'derived_artifacts rows are never replaced');
END;
