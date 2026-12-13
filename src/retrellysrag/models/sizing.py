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
  `unreadable` (the bytes are the recorded ones but the library cannot load them),
  `invalid_fact` (the fact is not `chars4` or `<name>@<64 lowercase hex>`, or its name would
  leave the models directory). It never falls back to `chars4`.
* Any other error (a `PermissionError`, an I/O error) propagates unchanged.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Final, Protocol

from retrellysrag.model.errors import RagError, lookup
from retrellysrag.model.notices import Notice

__all__ = [
    "CHARS4",
    "SizingTokenizer",
    "chars4_notice",
    "fix_sizing_tokenizer",
    "open_sizing_tokenizer",
    "parse_fact",
    "tokenizer_path",
]

CHARS4: Final = "chars4"
FILE_NAME: Final = "tokenizer.json"
NOTICE_CODE: Final = "MOD_SIZING_CHARS4"  # not in spec 09's list; see the Task 13 report
_FACT = re.compile(r"^(?P<name>.+)@(?P<sha>[0-9a-f]{64})$", re.DOTALL)
_BAD_SEGMENT_CHARS = re.compile(r"[\\:\x00]")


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


def chars4_notice(name: str | None, *, corpus: str | None = None) -> Notice:
    """The notice of MOD-075: the corpus counts characters divided by 4, for life."""
    named = f"The sizing tokenizer '{name}'" if name else "No sizing tokenizer"
    reason = "has no file on this machine" if name else "was named"
    return Notice(
        NOTICE_CODE,
        f"{named} {reason}, so this corpus counts chunk size as characters divided by 4 "
        "(chars4), for the life of the corpus.",
        corpus,
    )


def _segments(name: str) -> list[str]:
    """The folders of a tokenizer name; `ValueError` for a name that would leave the models
    directory or that no folder can carry."""
    parts = name.split("/")
    if not name or any(
        not p or p in (".", "..") or _BAD_SEGMENT_CHARS.search(p) or p != p.strip() for p in parts
    ):
        raise ValueError(f"not a tokenizer name: {name!r}")
    return parts


def tokenizer_path(models_dir: Path, name: str) -> Path:
    """Where the file of tokenizer `name` is: `<models_dir>/<name>/tokenizer.json`."""
    return models_dir.joinpath(*_segments(name), FILE_NAME)


def parse_fact(fact: str) -> tuple[str, str] | None:
    """`None` for `chars4`; else `(name, sha256)`. `ValueError` for any other string."""
    if fact == CHARS4:
        return None
    found = _FACT.match(fact)
    if found is None:
        raise ValueError("a sizing tokenizer fact is 'chars4' or '<name>@<64 lowercase hex>'")
    _segments(found["name"])
    return found["name"], found["sha"]


def _missing(name: str, reason: str) -> RagError:
    """`ING_TOKENIZER_MISSING` naming the tokenizer and the download (spec 03 section 11)."""
    d = lookup("ING_TOKENIZER_MISSING")
    shown = name if len(name) <= 80 else name[:77] + "..."
    why = {
        "absent": "is not on this machine",
        "hash_mismatch": "is not the file this corpus was created with",
        "unreadable": "cannot be loaded",
        "invalid_fact": "is not a valid tokenizer name",
    }[reason]
    message = (
        f"The sizing tokenizer '{shown}' {why}. Download its original tokenizer.json into the "
        f"'{shown}' folder of the models directory; no other counter is used."
    )
    return RagError(d.code, message, d.retryable, d.hint, {"tokenizer": name, "reason": reason})


def _load(data: bytes) -> object:
    """The one call into `tokenizers`. The library raises a plain `Exception` for a file that
    is not a tokenizer, so that is what is caught, around this call alone."""
    from tokenizers import Tokenizer  # noqa: PLC0415  (kept out of module load: see the docstring)

    return Tokenizer.from_buffer(data)


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return None


def fix_sizing_tokenizer(name: str, tokenizer_file: Path | None) -> tuple[str, list[Notice]]:
    """The fact to record for a corpus created with tokenizer `name` (MOD-075).

    With its file: `<name>@<sha256 of the file>`, no notice. With no file on disk (`None`, or a
    path with no file): `chars4` and the notice that says so. A file that is there but cannot
    be loaded raises `ING_TOKENIZER_MISSING` (`unreadable`) rather than record a tokenizer that
    could never open."""
    _segments(name)
    data = None if tokenizer_file is None else _read(tokenizer_file)
    if data is None:
        return CHARS4, [chars4_notice(name)]
    try:
        _load(data)
    except Exception as err:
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
    except Exception as err:
        raise _missing(name, "unreadable") from err
