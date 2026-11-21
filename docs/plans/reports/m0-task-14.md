# M0 Task 14: Registry, corpus store and index epoch

Status: tests pass on macOS (uv-managed Python). Not committed.

## Files

Created: `src/retrellysrag/model/records.py`, `src/retrellysrag/storage/registry.py`,
`src/retrellysrag/storage/corpus.py`, `tests/storage/test_registry.py`,
`tests/storage/test_corpus_store.py`, `tests/storage/test_epoch.py`,
`tests/support/store_fixtures.py`, `tests/support/epoch_proc.py` (child process), this report.
No existing file was changed.

## Requirements covered by passing tests

STO-015, STO-016, STO-017, STO-030, STO-033, STO-034, STO-050 (store opens, modes), STO-053
(content write needs a lease; hook only), STO-060, STO-150, STO-151, STO-152, STO-234 (registry
and store call `ensure_data_home`), MST-123, D-102 (a) (real `pending_approvals` row), COR-014 id
form and reserved words.

## The lease hook for Task 17

`corpus.py` defines `LeaseToken` (Protocol: `corpus_uid`, `holder_id`, `generation`), `LeaseLost`
(an `Exception`) and `set_lease_verifier(fn | None)`. `store.write(..., content=True, lease=tok)`
calls the installed `fn(tok) -> bool`; it raises `LeaseLost` when `lease` is `None`, when no
verifier is installed, or when `fn` returns False. Task 17 must: (1) define its token class so it
satisfies `LeaseToken`; (2) call `set_lease_verifier` once with a function that checks the token
against the held OS lock and the registry row (`holder_id`, `generation`, `holds_os_lock`);
(3) re-export or reuse `LeaseLost` (spec 02 STO-162 names it) instead of defining another.
Non-content writes need no lease.

## Deviations and decisions

1. `lost_external` (STO-033). A lost `registry.db` holds no record of external corpora, so none
   can be listed after a wipe. Implemented: a registered external corpus whose directory is gone
   or holds no corpus is listed in `lost_external` (path) and set `missing`. The plan's wording
   ("an external one is listed as lost") is covered by that case. Open point for the owner.
2. STO-017 says delete removes the directory. It does so for external corpora as well. This
   deletes a directory the user registered from elsewhere. Open point: spec 07 may want
   unregister for external corpora.
3. A delete whose directory cannot be removed after the 5 retries logs a warning (no path) and
   re-raises the `OSError`; the row stays `deleting`. No catalogue code names this case.
4. `get_corpus` returns the record; the notice `STO_CORPUS_PATH_MISSING` is queued and read with
   `pending_notices()` (drained once). A directory that comes back sets the corpus `active`.
   `list_corpora` does not check directories.
5. Registry operations each open a short connection and close it (no connection kept), so a
   caller can delete files at any time and threads need no sharing.
6. Registry paths are stored absolute for home and external corpora. Nothing inside a corpus
   directory holds one (tested).
7. `create_corpus` refuses a directory that already exists under `corpora/` with
   `COR_ID_EXISTS` (an unregistered leftover; `rediscover_corpora` is the way back).
8. `open` of a store whose directory is missing raises `FileNotFoundError`, not a RagError.
9. Epoch visibility check is by statement text (the tables named after INSERT, UPDATE, DELETE
   or REPLACE) plus `total_changes` growing, so a statement that matches no row is not a visible
   change. A change reaching a visible table only through a trigger or cascade is not seen
   (M0 has none).
10. `WriteTxn` write bound is 1 s (STO-051); `content=True` has no bound (document commit).
11. `Registry` and `CorpusStore` Protocols are not defined here (Task 20 owns `protocols.py`).

## Open issues

Windows and Python 3.12 were not run here; the read-only registry test uses `os.chmod(S_IREAD)`,
which sets the read-only attribute on Windows, and skips when running as POSIX root.
