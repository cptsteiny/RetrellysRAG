"""Read the markdown tables of the specification files (M0 plan Tasks 8 and later).

Tests that compare code with a spec parse the spec file itself, so the two cannot drift.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SPECS = REPO_ROOT / "docs" / "specs"

MASTER_SPEC = SPECS / "00-master-spec.md"
STORAGE_SPEC = SPECS / "02-storage.md"
INGEST_SPEC = SPECS / "03-ingestion.md"
CONFIG_SPEC = SPECS / "12-configuration.md"


@cache
def _section(text: str, heading_prefix: str) -> tuple[str, ...]:
    lines = text.splitlines()
    level = len(heading_prefix) - len(heading_prefix.lstrip("#"))
    start = next(i for i, line in enumerate(lines) if line.startswith(heading_prefix))
    out: list[str] = []
    for line in lines[start + 1 :]:
        m = re.match(r"^(#+) ", line)
        if m and len(m.group(1)) <= level:
            break
        out.append(line)
    return tuple(out)


def section_lines(path: Path, heading_prefix: str) -> list[str]:
    """Lines of the section whose heading starts with ``heading_prefix`` (for example
    ``"### 5.1 "``), up to the next heading of the same or a higher level.

    The file is read on every call and the section is cut once per text (a cache keyed on the
    text, so a file a test rewrites is never served from an old parse; I1 Task 13)."""
    return list(_section(path.read_text(encoding="utf-8"), heading_prefix))


def table_rows(lines: list[str]) -> list[list[str]]:
    """Cells of every table row (header and separator rows removed)."""
    rows: list[list[str]] = []
    for line in lines:
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-+:?", c) for c in cells):
            continue
        rows.append(cells)
    return rows[1:] if rows else rows  # drop the header row of the first table


def code_names(cell: str) -> list[str]:
    """The backticked names of a cell, in order."""
    return re.findall(r"`([^`]+)`", cell)


def master_switches() -> list[str]:
    """Switch names of master section 6.2."""
    rows = table_rows(section_lines(MASTER_SPEC, "### 6.2 "))
    return [code_names(r[0])[0] for r in rows if r and code_names(r[0])]


def master_roles() -> list[str]:
    """Model role names of master section 7."""
    rows = table_rows(section_lines(MASTER_SPEC, "## 7. "))
    return [code_names(r[0])[0] for r in rows if len(r) >= 3 and code_names(r[0])]


def _ingest_row(req_id: str) -> str:
    for line in section_lines(INGEST_SPEC, "### 8.1 ") + section_lines(INGEST_SPEC, "### 8.3 "):
        if line.startswith(f"| {req_id} |"):
            return line
    raise AssertionError(f"{req_id} not found in spec 03 section 8")


def ingest_extensions() -> dict[str, list[str]]:
    """ING-117: each `format_id` and its extensions as written, `code:<language>` expanded to
    one id per bundled grammar (M1 P2 Tasks 14 and 15)."""
    row = _ingest_row("ING-117")
    head, code = row.split("`code:<language>`", 1)
    found: dict[str, list[str]] = {}
    for m in re.finditer(r"`([a-z]+)`: ((?:`\.[^`]+`(?:, )?)+)", head):
        found[m.group(1)] = code_names(m.group(2))
    grammars = code.split("(section 12):", 1)[1].split(". The `[codepack]`", 1)[0]
    for item in grammars.split(";"):
        names = code_names(item)
        found[f"code:{names[0]}"] = names[1:]
    return found


def ingest_format_ids() -> list[str]:
    """ING-100's `format_id` list, in order, with `code:<language>` expanded to the bundled
    grammars of ING-117."""
    row = _ingest_row("ING-100")
    listed = code_names(row.split("maps a `format_id` (", 1)[1].split(")", 1)[0])
    languages = [k for k in ingest_extensions() if k.startswith("code:")]
    out: list[str] = []
    for name in listed:
        out.extend(languages if name == "code:<language>" else [name])
    return out


def master_conflict_types() -> list[str]:
    """Conflict types of master section 8.4."""
    for r in table_rows(section_lines(MASTER_SPEC, "### 8.4 ")):
        if r[0] == "Conflict type":
            return code_names(r[1])
    raise AssertionError("conflict type row not found")


# Keys of the M0 registry: the `data.*` keys of spec 02's M0 parts (spec 12 section 13). An
# explicit list, not a prefix: the other `data.*` keys (`data.keyword.*`, `data.vectors.*`,
# `data.ann.*` and the rest) belong to M1 or later and must not enter the registry in M0. The
# one copy of the list: `test_milestone_scope.py`, `config/test_registry.py` and
# `config/test_keys_m1.py` import it.
M0_KEYS = frozenset(
    {
        "data.home",
        "data.allow_unsafe_paths",
        "data.sqlite.synchronous",
        "data.sqlite.busy_timeout_ms",
        "data.sqlite.read_txn_max_s",
        "data.sqlite.wal_truncate_bytes",
        "data.text.compression_level",
        "data.tmp.max_age_hours",
        "data.worker.heartbeat_s",
        "data.worker.lapse_s",
        "data.worker.election_poll_s",
        "data.worker.max_running_jobs",
        "data.worker.max_cpu_heavy_jobs",
        "data.worker.max_crash_resumes",
        "data.jobs.retention_days",
        "data.migrations.keep_backups",
        "data.check.sample_pct",
        "data.querylog.busy_timeout_ms",
    }
)

# Keys of milestone M1 registered so far: the keys M1 phase P1 reads (P1 plan, Task 5), each
# placed in M1 by spec 12 section 13 (`ingest.*`, the other `data.*`, `hardware.*`). An
# explicit list, like `M0_KEYS`, not read from `keys_m1`: a key of a later milestone added
# there must fail the checks that use it. A later M1 task adds its keys here on purpose.
M1_KEYS = frozenset(
    {
        "ingest.history.searchable",
        "ingest.history.retention_versions",
        "ingest.history.retention_days",
        "data.keyword.split_identifiers",
        "data.keyword.trigram",
        "data.keyword.rebuild_batch_ids",
        "data.vectors.db_dtype",
        "data.vectors.headroom_pct",
        "data.vectors.compact_tombstone_pct",
        "data.vectors.search_block_rows",
        "data.vectors.delta_max_rows",
        "data.vectors.rebuild_batch_rows",
        "data.vectors.reuse_grace_hours",
        "data.vectors.sqlite_scan_rows",
        "hardware.search_threads",
        "hardware.max_open_vector_files",
        "data.worker.max_busy_s",  # STO-347 (D-110), read by the P1 worker loop
    }
)

# Keys of milestone M1 that phase P2 adds (the `ingest.*` keys of spec 12 section 5.3 that section
# 13 places in M1, less P1's `ingest.history.*`). An explicit list, like `M1_KEYS`, so a key of
# M7 (layout, the other OCR keys, watch, schedule) added to `keys_ingest` fails the checks that
# use it.
P2_INGEST_KEYS = frozenset(
    {
        "ingest.sources",
        "ingest.originals.store",
        "ingest.originals.warn_bytes",
        "ingest.origin.read_os_metadata",
        "ingest.origin.redact_query",
        "ingest.locator.affix_chars",
        "ingest.ignore.default_excludes",
        "ingest.unknown_text_as_plaintext",
        "ingest.language.detect",
        "ingest.limits.max_file_bytes",
        "ingest.limits.parse_timeout_s",
        "ingest.parse_workers",
        "ingest.retries",
        "ingest.sync.on_removed",
        "ingest.sync.max_removed_fraction",
        "ingest.sync.min_removed_for_guard",
        "ingest.url.max_bytes",
        "ingest.url.max_redirects",
        "ingest.url.min_refetch_minutes",
        "ingest.url.allow_private",
        "ingest.url.user_agent",
        "ingest.git.max_history_commits",
        "ingest.special.tables",
        "ingest.special.figures_extract",
        "ingest.special.figures_describe",
        "ingest.special.ocr",
        "ingest.special.formulas",
        "ingest.ocr.min_chars_per_page",
        "ingest.tables.wide_columns",
        "ingest.tables.summary_rows",
        "ingest.pdf.strip_running_headers",
        "ingest.pdf.heading_size_ratio",
        "ingest.notebook.include_outputs",
        "ingest.dates.body_scan_chars",
        "ingest.dates.body_max_candidates",
        "ingest.scope.path_rules",
        "ingest.scope.metadata_keys",
        "ingest.scope.use_git_tag",
        "ingest.tags.path_rules",
        "ingest.chunk.tokenizer",
        "ingest.chunk.target_tokens",
        "ingest.chunk.overlap_tokens",
        "ingest.chunk.max_tokens",
        "ingest.chunk.min_tokens",
        "ingest.chunk.sentence_splitter",
        "ingest.code.max_error_fraction",
        "ingest.refresh.startup_check_budget_ms",
        "ingest.secrets.mode",
        "ingest.secrets.allowlist",
        "ingest.secrets.rules.disabled",
        "ingest.secrets.rules.extra",
        "ingest.secrets.entropy.min_length",
        "ingest.secrets.entropy.base64_min",
        "ingest.secrets.entropy.hex_min",
        "ingest.secrets.max_line_chars",
        "ingest.injection.mode",
        "ingest.injection.allow_paths",
        "ingest.limits.max_archive_bytes",
        "ingest.limits.max_archive_ratio",
        "ingest.parsers.<format_id>",  # T9-1: the `<format_id>` check of CFG-043 (Task 15)
    }
)
