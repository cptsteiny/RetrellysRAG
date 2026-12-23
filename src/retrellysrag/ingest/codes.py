"""Ingestion error and notice codes: ING-352 (spec 03 section 18), with the three codes of
CH-044 (`ING_FILE_UNREADABLE`, `ING_SCAN_FAILED`, `ING_DOCUMENT_FAILED`) and `ING_FILE_ENCRYPTED`
(CH-116: a parser's answer for a file it cannot read without a password, which the run records
as skipped `encrypted`, ING-022).

Retryable are `ING_FILE_UNSTABLE`, `ING_FILE_UNREADABLE` and `ING_URL_FETCH_FAILED`; the spec
says "others are not retryable". `ING_CASE_COLLISION` (ING-019, a run-report warning),
`ING_NAME_UNDECODABLE` (a run-report warning: a file whose name is not valid Unicode is skipped,
U8-F7) `ING_MASS_REMOVAL_BLOCKED` (ING-041, reported per root and not fatal) and `ING_GIT_FALLBACK`
(ING-015: the in-house matcher read a work-tree folder without the global excludes; CH-103) and
`ING_GRAMMAR_MISSING` (ING-246: a code file's language has no grammar, so the fallback ran; CH-139)
are notices.
The spec gives no hint text; each hint names the next step. A hint names a parameter in plain
words, and a tool in backticks, so the hint check of `tests/model/test_errors.py` finds only
real tools.
"""

from __future__ import annotations

from retrellysrag.model.errors import ErrorDef

CODES: tuple[ErrorDef, ...] = (
    ErrorDef(
        "ING_SOURCE_NOT_FOUND",
        "error",
        False,
        "Check the root name and path, then declare the source again with `ingest`",
        "The source named in the call was not found.",
    ),
    ErrorDef(
        "ING_SOURCE_INVALID",
        "error",
        False,
        "Fix the pattern, URL scheme, git name or path (a path inside the data home or a "
        "corpus directory is never ingested); where two sources would share a name, give one "
        "an explicit name; then call `ingest` again",
        "A source declaration is not valid.",
    ),
    ErrorDef(
        "ING_NO_SOURCES",
        "error",
        False,
        "Declare a source root with `ingest` first",
        "The corpus has no source roots to sync.",
    ),
    ErrorDef(
        "ING_UNSUPPORTED_FORMAT",
        "error",
        False,
        "Convert the file to a supported format, or leave it out of the source",
        "The file has a format that cannot be ingested.",
    ),
    ErrorDef(
        "ING_FILE_TOO_LARGE",
        "error",
        False,
        "Split the file, or raise `ingest.limits.max_file_bytes` with the `config` tool",
        "The file is larger than the size limit.",
    ),
    ErrorDef(
        "ING_FILE_UNSTABLE",
        "error",
        True,
        "Run `sync` again once the file is no longer being written",
        "The file changed while it was being read.",
    ),
    ErrorDef(
        "ING_FILE_UNREADABLE",
        "error",
        True,
        "Close the program that holds the file or fix its permissions, then run `sync` again",
        "The file could not be read after several attempts.",
    ),
    ErrorDef(
        "ING_SCAN_FAILED",
        "error",
        False,
        "Run `retrellys secrets test` on the file to see the failure; nothing of the document "
        "was stored",
        "The secret scan failed for this document.",
    ),
    ErrorDef(
        "ING_DOCUMENT_FAILED",
        "error",
        False,
        "Read the failed documents with `document_list` (status failed), fix the cause, then "
        "call `sync` with retry_failed set; documents already committed stay committed, and a "
        "run stops after 25 failures in a row",
        "An unexpected error stopped the processing of a document.",
    ),
    ErrorDef(
        "ING_PARSE_FAILED",
        "error",
        False,
        "Check that the file is not damaged or password protected; it is tried again when it "
        "changes",
        "The file could not be parsed.",
    ),
    ErrorDef(
        "ING_PARSE_TIMEOUT",
        "error",
        False,
        "Split the file, or raise `ingest.limits.parse_timeout_s` with the `config` tool",
        "Parsing the file took longer than the limit.",
    ),
    ErrorDef(
        "ING_FILE_ENCRYPTED",
        "error",
        False,
        "Save a copy of the file without its password inside the source, then run `sync` again",
        "The file is encrypted and its text cannot be read without a password.",
    ),
    ErrorDef(
        "ING_URL_CONTENT_TYPE",
        "error",
        False,
        "Use a URL that serves a supported format",
        "The content type of the URL has no parser.",
    ),
    ErrorDef(
        "ING_URL_FETCH_FAILED",
        "error",
        True,
        "Check the network and the address, then run `sync` again",
        "The URL could not be fetched.",
    ),
    ErrorDef(
        "ING_NETWORK_DENIED",
        "error",
        False,
        "Allow the host in the privacy network settings, or turn offline mode off",
        "The network policy does not allow fetching this URL.",
    ),
    ErrorDef(
        "ING_GIT_UNAVAILABLE",
        "error",
        False,
        "Install git and put it on PATH; folder roots still work",
        "git is not available, so the git root cannot be read.",
    ),
    ErrorDef(
        "ING_MASS_REMOVAL_BLOCKED",
        "notice",
        False,
        "Check that the folder is mounted and complete; to remove them anyway call `sync` "
        "with allow_mass_removal set",
        "No source of root {root} was removed: more of them are missing than the guard allows.",
    ),
    ErrorDef(
        "ING_NO_MATCH",
        "error",
        False,
        "Check the selector against `document_list`",
        "No source matches the selector.",
    ),
    ErrorDef(
        "ING_SELECTOR_INVALID",
        "error",
        False,
        "Give exactly one selector form, and a pattern that compiles",
        "The selector is not valid.",
    ),
    ErrorDef(
        "ING_FILTER_INVALID",
        "error",
        False,
        "Fix the filter named in the detail, then call `document_list` again",
        "A document list filter is not valid.",
    ),
    ErrorDef(
        "ING_TOKENIZER_MISSING",
        "error",
        False,
        "Download the sizing tokenizer the corpus names, then run the job again; no other "
        "counter is used",
        "The sizing tokenizer file of this corpus is missing on this machine.",
    ),
    ErrorDef(
        "ING_ROOT_NAME_FIXED",
        "error",
        False,
        "Keep the root's name and change only its path",
        "A root's name cannot change once it has sources.",
    ),
    ErrorDef(
        "ING_CASE_COLLISION",
        "notice",
        False,
        "Rename one of the files; the first in sorted order was kept",
        "Two names in one root map to the same identifier, so one file was skipped.",
    ),
    ErrorDef(
        "ING_NAME_UNDECODABLE",
        "notice",
        False,
        "Rename the file to a name that is valid Unicode; the rest of the root was ingested",
        "A file name is not valid Unicode, so the file was skipped.",
    ),
    ErrorDef(
        "ING_GIT_FALLBACK",
        "notice",
        False,
        "Install git and put it on PATH to apply the global excludes as well",
        "git could not list the folder, so it was read without the global git excludes.",
    ),
    ErrorDef(
        "ING_GRAMMAR_MISSING",
        "notice",
        False,
        "Install the `codepack` extra to add grammars for more languages; the files were "
        "chunked at blank lines meanwhile",
        "No grammar for {language} is installed, so its files were chunked at blank lines "
        "without symbols; the [{extra}] extra adds grammars for more languages.",
    ),
)
