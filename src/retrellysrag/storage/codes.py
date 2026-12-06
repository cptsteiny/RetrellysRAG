"""Storage error and notice codes: the table of spec 02 section 16 (STO-287).

The hint text is the spec's, word for word; a test compares the two.
"""

from __future__ import annotations

from retrellysrag.model.errors import ErrorDef

CODES: tuple[ErrorDef, ...] = (
    ErrorDef(
        "STO_SQLITE_UNSUITABLE",
        "error",
        False,
        "Use the uv-managed Python (STO-002)",
        "SQLite {found} is older than 3.43 or lacks full-text search or RETURNING.",
    ),
    ErrorDef(
        "STO_PATH_NETWORK",
        "error",
        False,
        "Choose a local directory (STO-013)",
        "The data location is on a network file system.",
    ),
    ErrorDef(
        "STO_PATH_SYNCED",
        "error",
        False,
        "Choose a folder outside cloud sync, or set `data.allow_unsafe_paths`",
        "The data location is inside a cloud-synced folder.",
    ),
    ErrorDef(
        "STO_PATH_MAYBE_SYNCED",
        "notice",
        False,
        "If this folder is synced (for example by iCloud Desktop and Documents), move the "
        "corpus; otherwise set `data.allow_unsafe_paths` (STO-012)",
        "The data location may be inside a cloud-synced folder.",
    ),
    ErrorDef(
        "STO_CPU_HEAVY_WAIT",
        "notice",
        False,
        "Another `cpu-heavy` job is running; this one starts when a slot frees, or raise "
        "`data.worker.max_cpu_heavy_jobs` (STO-163)",
        "This job waits for the machine-wide slot of a cpu-heavy job.",
    ),
    ErrorDef(
        "STO_CORPUS_DUPLICATE_UID",
        "error",
        False,
        "The corpus is already registered under another id",
        "A corpus with the same unique id is already registered.",
    ),
    ErrorDef(
        "STO_CORPUS_PATH_MISSING",
        "notice",
        False,
        "Restore the directory or register the new path",
        "The directory of a registered corpus is missing.",
    ),
    ErrorDef(
        "STO_REGISTRY_READONLY",
        "error",
        False,
        "Make `registry.db` writable, or restart",
        "The registry database cannot be written.",
    ),
    ErrorDef(
        "STO_DB_BUSY",
        "error",
        True,
        "Retry; another process holds the write lock, or the database could not yet be "
        "opened after a crash (STO-341). A job that stayed busy longer than "
        "`data.worker.max_busy_s` fails with it (STO-347): find the process holding the "
        "corpus's write lock. If it persists, run `doctor`",
        "The database is busy: another process holds the write lock.",
    ),
    ErrorDef(
        "STO_SCHEMA_TOO_NEW",
        "error",
        False,
        "Update the plugin, or reopen the database for writing so its migrations run (STO-056)",
        "The database schema version does not match this version of the plugin.",
    ),
    ErrorDef(
        "STO_SCHEMA_NEWER_READONLY",
        "notice",
        False,
        "Update the plugin to write",
        "The database is from a newer version; it is open for reading only.",
    ),
    ErrorDef(
        "STO_NOT_OUR_DB",
        "error",
        False,
        "The file is not a RetrellysRAG database; it was not changed",
        "The file is not a RetrellysRAG database.",
    ),
    ErrorDef(
        "STO_MIGRATION_NO_SPACE",
        "error",
        True,
        "Free disk space, then open again",
        "There is not enough disk space to migrate the database.",
    ),
    ErrorDef(
        "STO_MIGRATION_FAILED",
        "error",
        False,
        "The pre-migration copy is kept; run `doctor` or restore it",
        "The database migration {script} failed.",
    ),
    ErrorDef(
        "STO_VECTOR_FILE_INVALID",
        "notice",
        False,
        "Search fell back to SQLite; a rebuild is queued",
        "A vector file is invalid.",
    ),
    ErrorDef(
        "STO_VECTOR_DELTA_LARGE",
        "notice",
        False,
        "A sync is requested; no action needed",
        "The vector delta file is large.",
    ),
    ErrorDef(
        "STO_KEYWORD_REBUILDING",
        "notice",
        False,
        "The keyword index is being rebuilt after an upgrade; keyword results return "
        "when the rebuild job finishes (`job_status` shows it) (STO-255)",
        "Keyword search is unavailable while the keyword index is rebuilt.",
    ),
    ErrorDef(
        "STO_SPACE_INCOMPLETE",
        "error",
        True,
        "Wait for the embed job to cover every chunk, then activate again",
        "The embedding space does not cover every chunk yet.",
    ),
    ErrorDef(
        "STO_SPACE_BUSY",
        "error",
        True,
        "Let the current embedding build finish or abort it, then roll back (STO-118)",
        "An embedding build is running for this space.",
    ),
    ErrorDef(
        "STO_JOB_CRASH_LOOP",
        "error",
        False,
        "Read the dead-letter list for the document that stops the worker",
        "A job keeps crashing the worker and was stopped.",
    ),
    ErrorDef(
        "STO_NO_WORKER",
        "notice",
        False,
        "Start a session on the corpus or run `retrellys worker`",
        "No worker is running for this corpus, so queued work waits.",
    ),
    ErrorDef(
        "STO_DISK_FULL",
        "error",
        True,
        "Free disk space, then resume the job",
        "The disk is full; the write was rolled back.",
    ),
    ErrorDef(
        "STO_DB_CORRUPT",
        "error",
        False,
        "Run `doctor`; restore from a snapshot if it reports loss",
        "A corpus database is damaged.",
    ),
    ErrorDef(
        "STO_DB_READONLY",
        "error",
        False,
        "Make the named database file, its `-wal` and `-shm` files and their directory "
        "writable, then try again (STO-288)",
        "The write to {file} was refused as read-only and rolled back.",
    ),
)
