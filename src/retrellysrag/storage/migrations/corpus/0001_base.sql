-- additive: false
-- The first corpus schema: the M0 table set of spec 02 section 21.
-- The keyword index and the other tables of later milestones are created by later scripts.
-- The runner adds the `schema_migrations` row, `schema_version` and `min_compatible_version`.

CREATE TABLE schema_migrations (
    version       INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    script_sha256 TEXT NOT NULL,
    applied_at    TEXT NOT NULL,
    app_version   TEXT NOT NULL
);

CREATE TABLE corpus_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- The corpus fence (spec 02 STO-197): the corpus's current lease generation, raised by each
-- new holder at acquire step 6 and checked inside every lease-carrying write.
INSERT INTO corpus_meta (key, value) VALUES ('lease_generation', '0');

CREATE TABLE index_epoch (
    id               INTEGER PRIMARY KEY CHECK (id = 1),
    epoch            INTEGER NOT NULL CHECK (epoch >= 1),
    changed_at       TEXT NOT NULL,
    last_reason      TEXT NOT NULL,
    graph_generation INTEGER NOT NULL CHECK (graph_generation >= 0)
);

INSERT INTO index_epoch (id, epoch, changed_at, last_reason, graph_generation)
VALUES (1, 1, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'), 'created', 0);

CREATE TABLE sources (
    source_id         TEXT PRIMARY KEY,
    canonical_uri     TEXT NOT NULL,
    uri_kind          TEXT NOT NULL CHECK (uri_kind IN ('file', 'url', 'git_file')),
    title             TEXT,
    mimetype          TEXT,
    authority_class   TEXT,
    tags              TEXT CHECK (tags IS NULL OR json_valid(tags)),
    status            TEXT NOT NULL CHECK (status IN ('active', 'removed')),
    current_version_id TEXT,
    first_seen_at     TEXT NOT NULL,
    removed_by_user   INTEGER NOT NULL DEFAULT 0 CHECK (removed_by_user IN (0, 1))
);
CREATE UNIQUE INDEX sources_canonical_uri ON sources (canonical_uri);
CREATE INDEX sources_status ON sources (status);

CREATE TABLE source_versions (
    source_version_id     TEXT PRIMARY KEY,
    source_id             TEXT NOT NULL REFERENCES sources (source_id),
    content_sha256        TEXT NOT NULL CHECK (length(content_sha256) = 64),
    size_bytes            INTEGER NOT NULL CHECK (size_bytes >= 0),
    source_modified_at    TEXT,
    source_mtime_ns       INTEGER,
    status                TEXT NOT NULL
                          CHECK (status IN ('current', 'superseded', 'removed', 'expired')),
    ingest_state          TEXT NOT NULL
                          CHECK (ingest_state IN ('acquired', 'indexed', 'recorded', 'failed')),
    ingested_at           TEXT NOT NULL,
    superseded_at         TEXT,
    removed_at            TEXT,
    expired_at            TEXT,
    replaced_by           TEXT,
    parser_name           TEXT,
    parser_version        TEXT,
    extracted_text_sha256 TEXT,
    processing_fingerprint TEXT,
    parse_status          TEXT CHECK (parse_status IS NULL
                                      OR parse_status IN ('ok', 'partial', 'failed', 'no_text')),
    doc_properties        TEXT CHECK (doc_properties IS NULL OR json_valid(doc_properties)),
    scope_hints           TEXT CHECK (scope_hints IS NULL OR json_valid(scope_hints)),
    page_count            INTEGER,
    language              TEXT,
    original_state        TEXT NOT NULL
                          CHECK (original_state IN ('stored', 'purged', 'not_stored')),
    original_has_secret   INTEGER NOT NULL DEFAULT 0 CHECK (original_has_secret IN (0, 1)),
    secret_scan_mode      TEXT CHECK (secret_scan_mode IS NULL
                                      OR secret_scan_mode IN ('off', 'report', 'mask')),
    secret_rules_version  TEXT,
    searchable            INTEGER NOT NULL DEFAULT 0 CHECK (searchable IN (0, 1))
);
CREATE INDEX source_versions_source_status ON source_versions (source_id, status);
CREATE INDEX source_versions_content ON source_versions (content_sha256);
CREATE INDEX source_versions_status_superseded ON source_versions (status, superseded_at);
CREATE INDEX source_versions_current_fingerprint ON source_versions (processing_fingerprint)
    WHERE status = 'current';

CREATE TABLE extracted_texts (
    source_version_id TEXT PRIMARY KEY REFERENCES source_versions (source_version_id),
    text_z            BLOB NOT NULL,
    compression       TEXT NOT NULL DEFAULT 'zlib' CHECK (compression = 'zlib'),
    text_sha256       TEXT NOT NULL CHECK (length(text_sha256) = 64),
    char_count        INTEGER NOT NULL CHECK (char_count >= 0),
    line_count        INTEGER NOT NULL CHECK (line_count >= 0)
);

CREATE TABLE originals (
    content_sha256 TEXT PRIMARY KEY CHECK (length(content_sha256) = 64),
    size_bytes     INTEGER NOT NULL CHECK (size_bytes >= 0),
    stored_at      TEXT NOT NULL,
    storage_ref    TEXT NOT NULL,
    has_secret     INTEGER NOT NULL DEFAULT 0 CHECK (has_secret IN (0, 1))
);

CREATE TABLE ledger_events (
    event_id          TEXT PRIMARY KEY,
    at                TEXT NOT NULL,
    source_id         TEXT NOT NULL,
    source_version_id TEXT,
    kind              TEXT NOT NULL
                      CHECK (kind IN ('added', 'superseded', 'removed', 'expired', 'reprocessed',
                                      'original_stored', 'original_purged')),
    detail_json       TEXT CHECK (detail_json IS NULL OR json_valid(detail_json))
);
CREATE INDEX ledger_events_source ON ledger_events (source_id, event_id);
CREATE INDEX ledger_events_kind ON ledger_events (kind);

CREATE TRIGGER ledger_events_no_update BEFORE UPDATE ON ledger_events
BEGIN
    SELECT RAISE(ABORT, 'ledger_events is append-only');
END;

CREATE TRIGGER ledger_events_no_delete BEFORE DELETE ON ledger_events
BEGIN
    SELECT RAISE(ABORT, 'ledger_events is append-only');
END;

CREATE TABLE origin_records (
    origin_id             TEXT PRIMARY KEY,
    source_id             TEXT NOT NULL,
    source_version_id     TEXT NOT NULL,
    acquired_at           TEXT NOT NULL,
    acquired_on_host      TEXT NOT NULL,
    fs_path               TEXT,
    fs_relative_path      TEXT,
    fs_birthtime          TEXT,
    os_meta_kind          TEXT CHECK (os_meta_kind IS NULL OR os_meta_kind IN
                                      ('zone_identifier', 'macos_wherefroms', 'xdg_origin')),
    os_download_url       TEXT,
    os_referrer_url       TEXT,
    os_zone_id            INTEGER,
    fetch_requested_url   TEXT,
    fetch_final_url       TEXT,
    fetch_at              TEXT,
    http_status           INTEGER,
    content_type          TEXT,
    http_etag             TEXT,
    http_last_modified    TEXT,
    vcs_kind              TEXT CHECK (vcs_kind IS NULL OR vcs_kind = 'git'),
    vcs_remote_url        TEXT,
    vcs_commit            TEXT,
    vcs_commit_date       TEXT,
    vcs_branch            TEXT,
    vcs_relative_path     TEXT,
    vcs_dirty             INTEGER CHECK (vcs_dirty IS NULL OR vcs_dirty IN (0, 1))
);
CREATE INDEX origin_records_version ON origin_records (source_version_id);
CREATE INDEX origin_records_source ON origin_records (source_id);

CREATE TABLE date_candidates (
    candidate_id      TEXT PRIMARY KEY,
    source_version_id TEXT NOT NULL,
    kind              TEXT NOT NULL
                      CHECK (kind IN ('embedded_created', 'embedded_modified', 'frontmatter',
                                      'header_date', 'body_mention', 'git_first', 'git_last',
                                      'http_last_modified', 'fs_birth', 'fs_mtime')),
    value             TEXT NOT NULL,
    precision         TEXT NOT NULL CHECK (precision IN ('year', 'month', 'day', 'datetime')),
    found_in          TEXT NOT NULL,
    raw_text          TEXT,
    char_start        INTEGER,
    char_end          INTEGER,
    confidence        REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    extractor         TEXT NOT NULL
);
CREATE INDEX date_candidates_version ON date_candidates (source_version_id);

CREATE TABLE chunks (
    chunk_seq       INTEGER PRIMARY KEY AUTOINCREMENT,
    chunk_id        TEXT NOT NULL,
    source_id       TEXT NOT NULL REFERENCES sources (source_id),
    text            TEXT NOT NULL,
    text_sha256     TEXT NOT NULL CHECK (length(text_sha256) = 64),
    heading_path    TEXT NOT NULL CHECK (json_valid(heading_path)),
    occurrence      INTEGER NOT NULL CHECK (occurrence >= 0),
    block_type      TEXT NOT NULL
                    CHECK (block_type IN ('paragraph', 'code', 'table', 'figure', 'list',
                                          'heading', 'formula')),
    index_header    TEXT,
    chunker_name    TEXT NOT NULL,
    chunker_version TEXT NOT NULL,
    indexed         INTEGER NOT NULL DEFAULT 0 CHECK (indexed IN (0, 1)),
    token_count     INTEGER
);
CREATE UNIQUE INDEX chunks_chunk_id ON chunks (chunk_id);
CREATE INDEX chunks_source ON chunks (source_id);
CREATE INDEX chunks_text_sha256 ON chunks (text_sha256);
CREATE INDEX chunks_indexed ON chunks (indexed, chunk_seq);

CREATE TABLE chunk_placements (
    source_version_id TEXT NOT NULL REFERENCES source_versions (source_version_id),
    ordinal           INTEGER NOT NULL CHECK (ordinal >= 0),
    chunk_seq         INTEGER NOT NULL REFERENCES chunks (chunk_seq),
    char_start        INTEGER NOT NULL CHECK (char_start >= 0),
    char_end          INTEGER NOT NULL,
    line_start        INTEGER NOT NULL,
    line_end          INTEGER NOT NULL,
    page_start        INTEGER,
    page_end          INTEGER,
    page_label        TEXT,
    table_id          TEXT,
    figure_id         TEXT,
    cell_range        TEXT,
    symbol_path       TEXT,
    byte_start        INTEGER,
    byte_end          INTEGER,
    native            TEXT CHECK (native IS NULL OR json_valid(native)),
    parent_seq        INTEGER,
    prev_seq          INTEGER,
    next_seq          INTEGER,
    PRIMARY KEY (source_version_id, ordinal),
    CHECK (char_end >= char_start)
) WITHOUT ROWID;
CREATE UNIQUE INDEX chunk_placements_chunk_version
    ON chunk_placements (chunk_seq, source_version_id);
CREATE INDEX chunk_placements_table ON chunk_placements (table_id) WHERE table_id IS NOT NULL;

CREATE TABLE chunk_regions (
    source_version_id TEXT NOT NULL,
    ordinal           INTEGER NOT NULL,
    region_no         INTEGER NOT NULL CHECK (region_no >= 0),
    page              INTEGER NOT NULL,
    x0                REAL NOT NULL,
    y0                REAL NOT NULL,
    x1                REAL NOT NULL,
    y1                REAL NOT NULL,
    coord_origin      TEXT NOT NULL CHECK (coord_origin IN ('top-left', 'bottom-left')),
    unit              TEXT NOT NULL CHECK (unit IN ('pt', 'px')),
    page_width        REAL NOT NULL,
    page_height       REAL NOT NULL,
    char_start        INTEGER,
    char_end          INTEGER,
    PRIMARY KEY (source_version_id, ordinal, region_no),
    FOREIGN KEY (source_version_id, ordinal)
        REFERENCES chunk_placements (source_version_id, ordinal)
) WITHOUT ROWID;

CREATE TABLE derived_artifacts (
    artifact_id           TEXT PRIMARY KEY,
    artifact_seq          INTEGER NOT NULL,
    kind                  TEXT NOT NULL
                          CHECK (kind IN ('context_prefix', 'table_summary', 'figure_description',
                                          'entity', 'relation', 'community_report',
                                          'corpus_card')),
    text                  TEXT,
    text_sha256           TEXT NOT NULL CHECK (length(text_sha256) = 64),
    generator_kind        TEXT NOT NULL CHECK (generator_kind IN ('llm', 'local_model', 'algorithm')),
    provider              TEXT,
    model                 TEXT,
    model_version         TEXT,
    prompt_sha256         TEXT,
    parameters_json       TEXT NOT NULL CHECK (json_valid(parameters_json)),
    code_version          TEXT NOT NULL,
    generator_fingerprint TEXT NOT NULL,
    input_fingerprint     TEXT NOT NULL,
    status                TEXT NOT NULL CHECK (status IN ('valid', 'stale', 'tombstoned')),
    generated_at          TEXT NOT NULL,
    invalidated_at        TEXT,
    invalid_reason        TEXT
);
CREATE UNIQUE INDEX derived_artifacts_seq ON derived_artifacts (artifact_seq);
CREATE INDEX derived_artifacts_kind_status ON derived_artifacts (kind, status);
CREATE INDEX derived_artifacts_input_fingerprint ON derived_artifacts (input_fingerprint);

CREATE TABLE derivation_links (
    artifact_id   TEXT NOT NULL REFERENCES derived_artifacts (artifact_id),
    input_kind    TEXT NOT NULL CHECK (input_kind IN ('chunk', 'artifact')),
    input_id      TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('support', 'context', 'member')),
    input_hash    TEXT NOT NULL,
    support_start INTEGER,
    support_end   INTEGER,
    PRIMARY KEY (artifact_id, input_kind, input_id, role)
) WITHOUT ROWID;
CREATE INDEX derivation_links_input ON derivation_links (input_kind, input_id);

CREATE TABLE jobs (
    job_id           TEXT PRIMARY KEY,
    kind             TEXT NOT NULL,
    cost_class       TEXT NOT NULL CHECK (cost_class IN ('free', 'cpu-heavy', 'paid', 'delegated')),
    state            TEXT NOT NULL DEFAULT 'queued'
                     CHECK (state IN ('queued', 'running', 'paused', 'succeeded', 'failed',
                                      'cancelled')),
    parameters_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(parameters_json)),
    estimate_json    TEXT CHECK (estimate_json IS NULL OR json_valid(estimate_json)),
    progress_json    TEXT CHECK (progress_json IS NULL OR json_valid(progress_json)),
    result_json      TEXT CHECK (result_json IS NULL OR json_valid(result_json)),
    created_at       TEXT NOT NULL,
    started_at       TEXT,
    finished_at      TEXT,
    priority         INTEGER NOT NULL DEFAULT 0,
    not_before       TEXT,
    parent_job_id    TEXT,
    requested_by     TEXT,
    control          TEXT NOT NULL DEFAULT 'none' CHECK (control IN ('none', 'pause', 'cancel')),
    pause_reason     TEXT CHECK (pause_reason IS NULL
                                 OR pause_reason IN ('deferred', 'consent', 'access', 'budget',
                                                     'disk')),
    consent_ref      TEXT,
    approval_id      TEXT,
    wait_for         TEXT CHECK (wait_for IS NULL
                                 OR wait_for IN ('cost', 'overrun', 'cloud_permission',
                                                 'download')),
    lease_holder     TEXT,
    lease_generation INTEGER,
    attempts         INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    crash_resumes    INTEGER NOT NULL DEFAULT 0 CHECK (crash_resumes >= 0),
    error_code       TEXT,
    error_message    TEXT
);
CREATE INDEX jobs_state_priority_created ON jobs (state, priority, created_at);
CREATE INDEX jobs_kind ON jobs (kind);

CREATE TABLE job_checkpoints (
    job_id      TEXT NOT NULL REFERENCES jobs (job_id),
    unit_key    TEXT NOT NULL,
    done_at     TEXT NOT NULL,
    detail_json TEXT CHECK (detail_json IS NULL OR json_valid(detail_json)),
    PRIMARY KEY (job_id, unit_key)
) WITHOUT ROWID;

CREATE TABLE run_reports (
    job_id      TEXT PRIMARY KEY REFERENCES jobs (job_id),
    report_json TEXT NOT NULL CHECK (json_valid(report_json)),
    created_at  TEXT NOT NULL
);

CREATE TABLE dead_letters (
    dead_letter_id    INTEGER PRIMARY KEY,
    kind              TEXT NOT NULL CHECK (kind IN ('document', 'work_item', 'artifact')),
    subject           TEXT NOT NULL,
    source_id         TEXT,
    source_version_id TEXT,
    step              TEXT NOT NULL,
    error_code        TEXT NOT NULL,
    message           TEXT NOT NULL,
    attempts          INTEGER NOT NULL DEFAULT 1 CHECK (attempts >= 1),
    job_id            TEXT,
    first_seen_at     TEXT NOT NULL,
    last_seen_at      TEXT NOT NULL,
    state             TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'resolved', 'dismissed'))
);
CREATE UNIQUE INDEX dead_letters_identity ON dead_letters (kind, subject, step);
CREATE INDEX dead_letters_state_job ON dead_letters (state, job_id);
