"""The sizing tokenizer: how chunk size is counted (MOD-075, MST-127; spec 03 section 11).

A corpus fixes its sizing tokenizer once, when it is created, as the string `chars4` (the
characters-divided-by-4 counter, which has no file) or `<name>@<sha256>` (the tokenizer's name
and the lowercase hex SHA-256 of its `tokenizer.json`). The fact lives in `corpus_meta` and is
shown as `ingest.chunk.tokenizer` (CFG-037); nothing changes it afterwards (COR-003).

Where the file is: `<models_dir>/<name>/tokenizer.json`, the name's `/` separating folders
(`tokenizer_path`). Nothing here downloads: the file is read from disk, hashed, and loaded from
the very bytes that were hashed (`Tokenizer.from_buffer`), so the file cannot change between
the check and the load. The `tokenizers` import stays in this module and is made when a file is
first loaded, so a caller that only needs `chars4` (the registry at creation) loads no
third-party code. Nothing touches `huggingface_hub`.

Errors, by class (all fail the run; none is retried):

* `ING_TOKENIZER_MISSING` (`reason` in the detail): `absent` (no file at the place, or a
  directory there), `hash_mismatch` (the file is not the one the fact recorded),
  `unreadable` (the bytes are the recorded ones but the library cannot load them, or cannot
  count a short probe text),
  `invalid_fact` (the fact is not `chars4` or `<name>@<64 lowercase hex>`, or its name would
  leave the models directory, or is longer than a file system takes). It never falls back to
  `chars4`.
* `API_INVALID_PARAMETER`: a tokenizer name given by a caller (`fix_sizing_tokenizer`) or a
  fact given to `create_corpus` that is not valid: a bad argument, not a corpus fault.
* Any other error (a `PermissionError`, an I/O error, a `MemoryError` or `KeyboardInterrupt`
  while loading) propagates unchanged. The one `BaseException` that does not is the library's
  own Rust panic on a damaged file, which is the file's fault (`unreadable`).

What this module keeps, for every input:

* every message and hint it raises or returns is at most 300 characters (API-034): a name is
  shown cut to `_SHOWN_CHARS`, and the longest template with two names is 296;
* no value a caller sent and no path of this machine is echoed: a name that is refused is shown
  through `repr` and cut, and a refused name never reaches the disk;
* a name is valid Unicode text (a lone surrogate is refused, never encoded), and refusing one
  touches nothing: `create_corpus` checks the fact before it makes a directory or takes the id;
* a corpus that names a tokenizer never falls back to `chars4`: an absent, changed, unreadable
  or invalid file refuses.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Final, Protocol

from retrellysrag.model.errors import RagError, lookup, make_error
from retrellysrag.model.notices import Notice, make_notice

__all__ = [
    "CHARS4",
    "SizingTokenizer",
    "chars4_notice",
    "fix_sizing_tokenizer",
    "invalid_tokenizer_error",
    "open_sizing_tokenizer",
    "parse_fact",
    "tokenizer_path",
]

CHARS4: Final = "chars4"
FILE_NAME: Final = "tokenizer.json"
NOTICE_CODE: Final = "MOD_SIZING_CHARS4"
MAX_SEGMENT_BYTES: Final = 255  # what a file system takes for one folder name (UTF-8)
MAX_NAME_BYTES: Final = 512
_SHOWN_CHARS: Final = 60  # twice in the longest message (`hash_mismatch`): 176 + 2 * 60 = 296
# `fullmatch`, and `.` does not match a newline: a fact with text after the hash is no fact.
_FACT = re.compile(r"(?P<name>.+)@(?P<sha>[0-9a-f]{64})")
_BAD_SEGMENT_CHARS = re.compile(r"[\\:\x00-\x1f\x7f-\x9f]")  # separator, drive, control
# Counted once after a file loads: a model that loads but raises on a word it lacks (its
# `unk_token` missing from its vocabulary) is refused, not recorded for life (MOD-075).
_PROBE: Final = "a Z 9 é 一"


class SizingTokenizer(Protocol):
    """Counts the size of a text in the corpus's unit."""

    tokenizer_id: str  # "chars4" or "<name>@<file sha256>"

    def count(self, text: str) -> int: ...


class _Chars4:
    tokenizer_id = CHARS4

    def count(self, text: str) -> int:
        """Characters (code points) divided by 4, rounded up: a text with any characters is at
        least one token, and no chunk is sized below the limit it exceeds."""
        return (len(text) + 3) // 4


class _FileTokenizer:
    def __init__(self, tokenizer_id: str, tokenizer: object) -> None:
        self.tokenizer_id = tokenizer_id
        self._tokenizer = tokenizer

    def count(self, text: str) -> int:
        """Tokens of the file's model, without the special tokens a post-processor adds: those
        belong to the embedder's input, not to the size of the text."""
        return len(self._tokenizer.encode(text, add_special_tokens=False).ids)  # type: ignore[attr-defined]


def _shown(name: str) -> str:
    """A name as it appears in a message: cut, so the rest of the message is never pushed past
    the 300-character limit (API-034)."""
    return name if len(name) <= _SHOWN_CHARS else name[: _SHOWN_CHARS - 3] + "..."


def chars4_notice(name: str | None, *, corpus: str | None = None) -> Notice:
    """The notice of MOD-075: the corpus counts characters divided by 4, for life."""
    return make_notice(
        NOTICE_CODE,
        corpus=corpus,
        subject=f"The sizing tokenizer '{_shown(name)}'" if name else "No sizing tokenizer",
        why="has no file on this machine" if name else "was named",
    )


def invalid_tokenizer_error(parameter: str) -> RagError:
    """`API_INVALID_PARAMETER` for a tokenizer name or fact that a caller gave and that is not
    valid. The value is not echoed: it is untrusted text."""
    return make_error(
        "API_INVALID_PARAMETER",
        detail={
            "parameter": parameter,
            "expected": "a folder-style name: parts separated by '/', at most 512 bytes in all "
            "and 255 per part, of valid unicode text; no part is empty, '.' or '..', starts or "
            "ends with a space, or holds ':', a backslash or a control character",
        },
        parameter=parameter,
    )


def _segments(name: str) -> list[str]:
    """The folders of a tokenizer name; `ValueError` for a name that would leave the models
    directory or that no folder can carry."""
    try:
        raw = name.encode("utf-8")  # strict: a lone surrogate is not text, `ValueError`
    except UnicodeEncodeError:
        raise ValueError("not a tokenizer name") from None
    parts = name.split("/")
    if (
        not name
        or len(raw) > MAX_NAME_BYTES
        or any(len(part) > MAX_SEGMENT_BYTES for part in raw.split(b"/"))
        or any(
            not p or p in (".", "..") or _BAD_SEGMENT_CHARS.search(p) or p != p.strip()
            for p in parts
        )
    ):
        raise ValueError("not a tokenizer name")
    return parts


def tokenizer_path(models_dir: Path, name: str) -> Path:
    """Where the file of tokenizer `name` is: `<models_dir>/<name>/tokenizer.json`."""
    return models_dir.joinpath(*_segments(name), FILE_NAME)


def parse_fact(fact: str) -> tuple[str, str] | None:
    """`None` for `chars4`; else `(name, sha256)`. `ValueError` for any other string."""
    if fact == CHARS4:
        return None
    found = _FACT.fullmatch(fact)
    if found is None:
        raise ValueError("a sizing tokenizer fact is 'chars4' or '<name>@<64 lowercase hex>'")
    _segments(found["name"])
    return found["name"], found["sha"]


def _missing(name: str, reason: str) -> RagError:
    """`ING_TOKENIZER_MISSING` naming the tokenizer and the download (spec 03 section 11)."""
    d = lookup("ING_TOKENIZER_MISSING")
    if reason == "invalid_fact":
        # No download can help: the recorded name is refused, so no folder is named. The name is
        # untrusted: `repr` keeps a control character or a lone surrogate out of the text, and
        # the cut comes after it, because `repr` can make a character four to ten long.
        shown = _shown(repr(name[:_SHOWN_CHARS]))
        return RagError(
            d.code,
            f"The sizing tokenizer recorded for this corpus, {shown}, is not a valid "
            "tokenizer name, so it cannot be opened; no other counter is used.",
            d.retryable,
            "Make the corpus again with a valid tokenizer name, or import it again from its "
            "export; no file can stand for the recorded value",
            {"tokenizer": shown, "reason": reason},
        )
    why = {
        "absent": "is not on this machine",
        "hash_mismatch": "is not the file this corpus was created with",
        "unreadable": "cannot be loaded",
    }[reason]
    shown = _shown(name)
    detail = {"tokenizer": name, "reason": reason}
    message = (
        f"The sizing tokenizer '{shown}' {why}. Download its original tokenizer.json into the "
        f"'{shown}' folder of the models directory; no other counter is used."
    )
    return RagError(d.code, message, d.retryable, d.hint, detail)


class _Unloadable(Exception):
    """The library cannot load the bytes."""


def _is_panic(err: BaseException) -> bool:
    """The `tokenizers` Rust panic: `pyo3_runtime.PanicException`. Its module cannot be imported,
    so it is matched by the class's own module and name, not by `isinstance`."""
    return type(err).__module__ == "pyo3_runtime" and type(err).__name__ == "PanicException"


def _load(data: bytes) -> object:
    """The one call into `tokenizers`. The library raises a plain `Exception` for a file that
    is not a tokenizer, so that is caught (as `_Unloadable`), around this call alone; a
    `MemoryError` is not a fault of the file and propagates. The library's Rust panic on a
    damaged file (a bad `precompiled_charsmap`) is a `BaseException`, `pyo3_runtime.PanicException`:
    it is the file's fault too, so it is matched by its class and mapped; any other
    `BaseException` (`KeyboardInterrupt`, `SystemExit`) propagates.

    The file's own truncation and padding are switched off: `count` is the size of the whole
    text, never `max_length` or a padded length (ING-202). A short fixed text is counted once,
    inside the same boundary: a file that loads but cannot count is unreadable too."""
    from tokenizers import Tokenizer  # noqa: PLC0415  (kept out of module load: see the docstring)

    try:
        tokenizer = Tokenizer.from_buffer(data)
        tokenizer.no_truncation()
        tokenizer.no_padding()
        tokenizer.encode(_PROBE, add_special_tokens=False)
    except MemoryError:
        raise
    except Exception as err:
        raise _Unloadable from err
    except BaseException as err:  # noqa: BLE001  (re-raised unless it is the library's panic)
        if not _is_panic(err):
            raise
        raise _Unloadable from err
    return tokenizer


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return None
    except PermissionError:
        if path.is_dir():  # Windows opens a folder with EACCES, not EISDIR (MOD-075)
            return None
        raise


def fix_sizing_tokenizer(name: str, tokenizer_file: Path | None) -> tuple[str, list[Notice]]:
    """The fact to record for a corpus created with tokenizer `name` (MOD-075).

    With its file: `<name>@<sha256 of the file>`, no notice. With no file on disk (`None`, or a
    path with no file): `chars4` and the notice that says so. A file that is there but cannot
    be loaded raises `ING_TOKENIZER_MISSING` (`unreadable`) rather than record a tokenizer that
    could never open."""
    try:
        _segments(name)
    except ValueError:
        raise invalid_tokenizer_error("tokenizer") from None
    data = None if tokenizer_file is None else _read(tokenizer_file)
    if data is None:
        return CHARS4, [chars4_notice(name)]
    try:
        _load(data)
    except _Unloadable as err:
        raise _missing(name, "unreadable") from err
    return f"{name}@{hashlib.sha256(data).hexdigest()}", []


def open_sizing_tokenizer(fact: str, *, models_dir: Path) -> SizingTokenizer:
    """The counter a corpus's recorded fact names (spec 03 section 11 step 1).

    Raises `ING_TOKENIZER_MISSING` when the file is absent or its hash differs from the fact;
    it never substitutes `chars4` or any other counter."""
    try:
        parsed = parse_fact(fact)
    except ValueError:
        raise _missing(fact.rpartition("@")[0] or fact, "invalid_fact") from None
    if parsed is None:
        return _Chars4()
    name, sha = parsed
    data = _read(tokenizer_path(models_dir, name))
    if data is None:
        raise _missing(name, "absent")
    if hashlib.sha256(data).hexdigest() != sha:
        raise _missing(name, "hash_mismatch")
    try:
        return _FileTokenizer(fact, _load(data))
    except _Unloadable as err:
        raise _missing(name, "unreadable") from err
