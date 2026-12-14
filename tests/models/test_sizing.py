"""The sizing tokenizer (M1 P2 Task 13; MOD-075, MST-127).

Requirements: MOD-075 (fixed at creation, `chars4` when no file is on disk, refused when the
recorded file is absent), MST-127 (one fact per corpus, written once at creation; CFG-037 shows
it as `ingest.chunk.tokenizer`).

The fixture `tokenizer.json` is a word-level model of five tokens, built with `tokenizers`
inside the test: nothing is downloaded and nothing touches `huggingface_hub`.
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from tokenizers import Tokenizer, models, pre_tokenizers, processors

from retrellysrag.config.corpus_layer import corpus_layer
from retrellysrag.config.registry import default_registry
from retrellysrag.model.errors import RagError, lookup
from retrellysrag.model.notices import make_notice
from retrellysrag.models.sizing import (
    CHARS4,
    chars4_notice,
    fix_sizing_tokenizer,
    invalid_tokenizer_error,
    open_sizing_tokenizer,
    tokenizer_path,
)
from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.storage.registry import SqliteRegistry
from retrellysrag.storage.settings import CorpusSettings
from tests.support.store_fixtures import make_registry

NAME = "fixture/word-level"
WORDS = {"[UNK]": 0, "hello": 1, "world": 2, "foo": 3, "[CLS]": 4, "[SEP]": 5}


def write_tokenizer(
    models_dir: Path,
    name: str = NAME,
    *,
    words: dict[str, int] = WORDS,
    truncation: int | None = None,
    padding: int | None = None,
) -> Path:
    """A word-level `tokenizer.json` at the place `open_sizing_tokenizer` looks for `name`.

    The post-processor wraps a text in `[CLS]` and `[SEP]`, so a count that includes special
    tokens is two too many. `truncation` and `padding` save the file with those settings on, as
    a model's own `tokenizer.json` often is."""
    tok = Tokenizer(models.WordLevel(dict(words), unk_token="[UNK]"))
    tok.pre_tokenizer = pre_tokenizers.Whitespace()
    if truncation is not None:
        tok.enable_truncation(max_length=truncation)
    if padding is not None:
        tok.enable_padding(length=padding, pad_id=0, pad_token="[UNK]")
    tok.post_processor = processors.TemplateProcessing(
        single="[CLS] $A [SEP]", special_tokens=[("[CLS]", 4), ("[SEP]", 5)]
    )
    path = tokenizer_path(models_dir, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    tok.save(str(path))
    return path


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def models_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "models"
    directory.mkdir()
    return directory


@pytest.fixture
def registry(tmp_path: Path) -> SqliteRegistry:
    return make_registry(tmp_path / "home")[0]


def corpus_meta(db: Path) -> dict[str, str]:
    conn = sqlite3.connect(db)
    try:
        return {str(k): str(v) for k, v in conn.execute("SELECT key, value FROM corpus_meta")}
    finally:
        conn.close()


# --- fixing the tokenizer at creation (MOD-075) -----------------------------------------------


def test_creation_without_tokenizer_file_fixes_chars4__MOD_075(models_dir: Path) -> None:
    fact, notices = fix_sizing_tokenizer(NAME, None)
    assert fact == "chars4" == CHARS4
    assert len(notices) == 1
    assert NAME in notices[0].message  # names the tokenizer
    assert "characters divided by 4" in notices[0].message
    counter = open_sizing_tokenizer(fact, models_dir=models_dir)
    assert counter.tokenizer_id == "chars4"
    assert counter.count("abcdefgh") == 2
    # A text is never counted as nothing, and the count never undershoots the characters / 4.
    assert [counter.count(t) for t in ("", "a", "abcd", "abcde")] == [0, 1, 1, 2]
    # A file that is named but not on disk is the same case as no file at all.
    absent, again = fix_sizing_tokenizer(NAME, models_dir / "nothing" / "tokenizer.json")
    assert absent == "chars4" and len(again) == 1


def test_creation_with_file_fixes_name_and_hash__MOD_075(models_dir: Path) -> None:
    path = write_tokenizer(models_dir)
    fact, notices = fix_sizing_tokenizer(NAME, path)
    assert fact == f"{NAME}@{sha256_of(path)}"
    assert notices == []
    counter = open_sizing_tokenizer(fact, models_dir=models_dir)
    assert counter.tokenizer_id == fact
    # The file counts the words of the text: an unknown word is one token, and the
    # post-processor's special tokens are not part of a chunk's size.
    assert counter.count("hello world foo hello") == 4
    assert counter.count("zzz hello") == 2
    assert counter.count("hello, world!") == 4  # the file's pre-tokenizer splits punctuation
    assert counter.count("") == 0
    assert counter.count("hello world foo hello") != len("hello world foo hello") // 4


def test_unloadable_file_at_creation_refuses_instead_of_recording__MOD_075(
    models_dir: Path,
) -> None:
    path = tokenizer_path(models_dir, NAME)
    path.parent.mkdir(parents=True)
    path.write_text("not a tokenizer", encoding="utf-8")
    with pytest.raises(RagError) as err:
        fix_sizing_tokenizer(NAME, path)
    assert err.value.code == "ING_TOKENIZER_MISSING"
    assert err.value.detail["reason"] == "unreadable"


def write_uncounting_tokenizer(models_dir: Path) -> Path:
    """A word-level file that loads but cannot count: its `unk_token` is not in its vocabulary,
    so any text with a word outside the vocabulary raises a plain `Exception`."""
    tok = Tokenizer(models.WordLevel({"hello": 0}, unk_token="[UNK]"))
    tok.pre_tokenizer = pre_tokenizers.Whitespace()
    path = tokenizer_path(models_dir, NAME)
    path.parent.mkdir(parents=True, exist_ok=True)
    tok.save(str(path))
    return path


def test_a_file_that_loads_but_cannot_count_is_refused_and_never_recorded__MOD_075(
    models_dir: Path,
) -> None:
    """FB-U9b-R2: a file whose model raises on a text with a word it lacks (`unk_token` missing
    from the vocabulary) refuses as `unreadable`, at creation, so it is not the corpus's counter
    for life, and at open."""
    path = write_uncounting_tokenizer(models_dir)
    loaded = Tokenizer.from_buffer(path.read_bytes())  # the precondition: it loads
    with pytest.raises(Exception):  # noqa: B017, PT011  (the library's own plain Exception)
        loaded.encode("zzz qqq", add_special_tokens=False)
    with pytest.raises(RagError) as at_creation:
        fix_sizing_tokenizer(NAME, path)
    with pytest.raises(RagError) as at_open:
        open_sizing_tokenizer(f"{NAME}@{sha256_of(path)}", models_dir=models_dir)
    for err in (at_creation.value, at_open.value):
        assert (err.code, err.detail["reason"]) == ("ING_TOKENIZER_MISSING", "unreadable")
        assert len(err.message) <= 300 and not err.retryable


# --- the fact is written once, at creation (MST-127) ------------------------------------------


def test_fact_written_once_at_creation__MST_127(registry: SqliteRegistry, models_dir: Path) -> None:
    fact, _ = fix_sizing_tokenizer(NAME, write_tokenizer(models_dir))
    record = registry.create_corpus("alpha", sizing_tokenizer=fact)
    assert corpus_meta(record.path / "corpus.db")["sizing_tokenizer"] == fact
    assert registry.pending_notices() == []  # a real tokenizer needs no notice

    store = SqliteCorpusStore.open(record, "write", registry._cfg)
    try:
        settings = CorpusSettings(store, registry=default_registry())
        with store.read() as txn:
            rows, facts = settings.rows(txn), settings.facts(txn)
        layer = corpus_layer(rows, corpus_id="alpha", meta=store.meta(), facts=facts)
        assert layer.values["ingest.chunk.tokenizer"] == fact  # CFG-037: shown, read-only

        other = "other@" + "0" * 64
        # No later call changes it: a second create, a configuration write, an unset.
        with pytest.raises(RagError) as again:
            registry.create_corpus("alpha", sizing_tokenizer=other)
        assert again.value.code == "COR_ID_EXISTS"
        for call in (
            lambda txn: settings.set(txn, "ingest.chunk.tokenizer", '"other"'),
            lambda txn: settings.unset(txn, "ingest.chunk.tokenizer"),
        ):
            with pytest.raises(RagError) as fixed:
                with store.write(name="settings") as txn:
                    call(txn)
            assert fixed.value.code == "COR_KEY_FIXED"
    finally:
        store.close()
    assert corpus_meta(record.path / "corpus.db")["sizing_tokenizer"] == fact


def test_create_corpus_without_keyword_fixes_chars4__MST_127(registry: SqliteRegistry) -> None:
    record = registry.create_corpus("alpha")
    assert corpus_meta(record.path / "corpus.db")["sizing_tokenizer"] == "chars4"
    notices = registry.pending_notices()
    chars4 = [n for n in notices if n.code == "MOD_SIZING_CHARS4"]
    assert len(chars4) == 1
    assert chars4[0].corpus == "alpha"
    assert "characters divided by 4" in chars4[0].message


def test_create_corpus_refuses_a_malformed_fact_before_anything_is_made__MST_127(
    registry: SqliteRegistry,
) -> None:
    for bad in (
        "",
        "word-level",
        "word-level@abc",
        "x@" + "G" * 64,
        "x@" + "A" * 64,
        "@" + "0" * 64,
    ):
        with pytest.raises(RagError) as err:
            registry.create_corpus("alpha", sizing_tokenizer=bad)
        assert err.value.code == "API_INVALID_PARAMETER"
        assert err.value.detail["parameter"] == "sizing_tokenizer"
        assert not (registry.data_home / "corpora" / "alpha").exists()
    assert registry.create_corpus("alpha").corpus_id == "alpha"  # the id was never taken


def test_create_corpus_records_an_explicit_chars4__MST_127(registry: SqliteRegistry) -> None:
    record = registry.create_corpus("alpha", sizing_tokenizer="chars4")
    assert corpus_meta(record.path / "corpus.db")["sizing_tokenizer"] == "chars4"


# --- an absent or changed file refuses, and nothing stands in (MOD-075) -----------------------


def test_missing_file_refuses_with_its_name__MOD_075(models_dir: Path) -> None:
    path = write_tokenizer(models_dir)
    fact, _ = fix_sizing_tokenizer(NAME, path)

    # The hash differs: the file was replaced after the corpus was created.
    write_tokenizer(models_dir, words={**WORDS, "extra": 6})
    with pytest.raises(RagError) as changed:
        open_sizing_tokenizer(fact, models_dir=models_dir)
    assert changed.value.code == "ING_TOKENIZER_MISSING"
    assert changed.value.detail == {"tokenizer": NAME, "reason": "hash_mismatch"}

    # The file is absent.
    path.unlink()
    with pytest.raises(RagError) as absent:
        open_sizing_tokenizer(fact, models_dir=models_dir)
    assert absent.value.code == "ING_TOKENIZER_MISSING"
    assert absent.value.detail == {"tokenizer": NAME, "reason": "absent"}
    assert not absent.value.retryable

    # Both messages name the tokenizer and the download; no path of this machine appears.
    for err in (changed.value, absent.value):
        assert NAME in err.message
        assert "download" in err.message.lower() and "tokenizer.json" in err.message
        assert str(models_dir) not in err.message and str(models_dir) not in err.hint
        assert len(err.message) <= 300


def test_a_directory_in_place_of_the_file_is_absent__MOD_075(models_dir: Path) -> None:
    fact = f"{NAME}@{'0' * 64}"
    tokenizer_path(models_dir, NAME).mkdir(parents=True)
    with pytest.raises(RagError) as err:
        open_sizing_tokenizer(fact, models_dir=models_dir)
    assert (err.value.code, err.value.detail["reason"]) == ("ING_TOKENIZER_MISSING", "absent")


def test_file_with_the_recorded_hash_that_does_not_load_refuses__MOD_075(
    models_dir: Path,
) -> None:
    path = tokenizer_path(models_dir, NAME)
    path.parent.mkdir(parents=True)
    path.write_bytes(b'{"model": 1}')  # the library's own error on a file that is not a tokenizer
    fact = f"{NAME}@{sha256_of(path)}"
    with pytest.raises(RagError) as err:
        open_sizing_tokenizer(fact, models_dir=models_dir)
    assert err.value.code == "ING_TOKENIZER_MISSING"
    assert err.value.detail["reason"] == "unreadable"


def test_unknown_read_error_is_not_swallowed__MOD_075(
    models_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_tokenizer(models_dir)
    fact, _ = fix_sizing_tokenizer(NAME, path)
    real = Path.read_bytes

    def refuse(self: Path) -> bytes:
        if self == path:
            raise PermissionError("denied")
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", refuse)
    with pytest.raises(PermissionError):
        open_sizing_tokenizer(fact, models_dir=models_dir)


@pytest.mark.parametrize(
    "fact",
    [
        "",
        "word-level",  # no hash
        "word-level@abc",  # a short hash
        f"word-level@{'A' * 64}",  # not lowercase hex
        f"@{'0' * 64}",  # no name
        f"../escape@{'0' * 64}",  # leaves the models directory
        f"a/../../escape@{'0' * 64}",
        f"/abs@{'0' * 64}",
        f"back\\slash@{'0' * 64}",
        f"a//b@{'0' * 64}",
        f"{NAME}@{'0' * 64}\n",  # trailing text after the hash
        f"{NAME}@{'0' * 64}x",
    ],
)
def test_a_fact_that_is_not_a_tokenizer_fact_refuses__MOD_075(fact: str, models_dir: Path) -> None:
    with pytest.raises(RagError) as err:
        open_sizing_tokenizer(fact, models_dir=models_dir)
    assert err.value.code == "ING_TOKENIZER_MISSING"
    assert err.value.detail["reason"] == "invalid_fact"


def test_a_name_never_reaches_a_file_outside_the_models_directory__MOD_075(
    tmp_path: Path,
) -> None:
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    outside = write_tokenizer(tmp_path, "escape")  # a valid file one level above `models`
    fact = f"../escape@{sha256_of(outside)}"
    with pytest.raises(RagError) as err:
        open_sizing_tokenizer(fact, models_dir=models_dir)
    assert err.value.detail["reason"] == "invalid_fact"


# --- the name check, guard by guard (MOD-075; U9-F2, F4, F5, F6) -----------------------------

BAD_NAMES = [
    "",
    "../x",
    "/abs",
    "a//b",
    "a\\b",
    "a:b",  # a stream on Windows
    "C:foo",  # a drive-relative path on Windows: `joinpath` drops the folders before it
    "a\x00b",
    "a/./b",
    " a",
    "a ",
    "a/b ",
    "a\nb",
    "a\tb",
    "a\x7fb",
    "a\x85b",  # a C1 control (next line): `Cc`, a line break to `str.splitlines`
    "a\x9bb",  # a C1 control (the 8-bit escape introducer)
    "x" * 256,  # a folder name over 255 bytes
    "\u00e9" * 128,  # 256 bytes in 128 characters
    "/".join(["a" * 200] * 3),  # a whole name over 512 bytes
    "/".join(["x" * 255, "y" * 255, "z"]),  # 513 bytes: one over the whole-name limit
    "\ud800",  # a lone surrogate: not text that any file name or database can hold
    "a\udfffb",
    "ok/\ud83d",  # half of a pair
]
LONG_OK = [
    "x" * 255,
    "\u00e9" * 127 + "x",  # 255 bytes in 128 characters
    "/".join(["x" * 255, "y" * 255]),
    "/".join(["x" * 255, "y" * 254, "z"]),  # exactly 512 bytes
    "/".join(["x" * 255, "\u00e9" * 127, "z"]),  # 255 + 1 + 254 + 1 + 1 = 512
]  # at the limits


@pytest.mark.parametrize("name", BAD_NAMES)
def test_a_bad_name_is_refused_at_creation_with_a_catalogued_error__MOD_075(name: str) -> None:
    """The name comes from a caller (`corpus_create` `tokenizer`): a bad one is a bad
    argument, `API_INVALID_PARAMETER`, never a `ValueError` or a file read."""
    with pytest.raises(RagError) as err:
        fix_sizing_tokenizer(name, None)  # no file: `chars4` would be recorded without the check
    assert err.value.code == "API_INVALID_PARAMETER"
    assert err.value.detail["parameter"] == "tokenizer"
    assert err.value.retryable is False
    assert len(err.value.message) <= 300
    assert len(name) < 8 or name[:8] not in err.value.message  # the value is not echoed


@pytest.mark.parametrize("name", BAD_NAMES)
def test_a_bad_name_in_a_recorded_fact_is_invalid_fact__MOD_075(
    name: str, models_dir: Path
) -> None:
    with pytest.raises(RagError) as err:
        open_sizing_tokenizer(f"{name}@{'0' * 64}", models_dir=models_dir)
    assert err.value.code == "ING_TOKENIZER_MISSING"
    assert err.value.detail["reason"] == "invalid_fact"
    # No file of ours is to be downloaded into a folder that was refused, and the text of an
    # untrusted name never puts a raw newline or a path into the message.
    assert "download" not in (err.value.message + err.value.hint).lower()
    assert "\n" not in err.value.message and "\x00" not in err.value.message
    assert str(models_dir) not in err.value.message and len(err.value.message) <= 300
    # The detail goes on the wire: it holds no raw name (a lone surrogate cannot be encoded).
    json.dumps(err.value.to_wire(), ensure_ascii=False).encode("utf-8")
    assert len(str(err.value.detail["tokenizer"])) <= 70


@pytest.mark.parametrize("name", LONG_OK)
def test_names_at_the_length_limits_are_absent_not_invalid__MOD_075(
    name: str, models_dir: Path
) -> None:
    with pytest.raises(RagError) as err:
        open_sizing_tokenizer(f"{name}@{'0' * 64}", models_dir=models_dir)
    assert err.value.detail["reason"] == "absent"
    assert str(models_dir) not in err.value.message
    assert len(err.value.message) <= 300


@pytest.mark.parametrize("name", LONG_OK)
def test_names_at_the_length_limits_are_accepted_at_creation__MOD_075(
    name: str, registry: SqliteRegistry
) -> None:
    """The limits are 255 bytes a part and 512 bytes in all, both inclusive: one byte more is
    refused (`BAD_NAMES`), exactly the limit is a name."""
    fact, notices = fix_sizing_tokenizer(name, None)
    assert fact == CHARS4 and len(notices) == 1
    record = registry.create_corpus("alpha", sizing_tokenizer=f"{name}@{'0' * 64}")
    assert corpus_meta(record.path / "corpus.db")["sizing_tokenizer"] == f"{name}@{'0' * 64}"


def test_create_corpus_refuses_every_bad_name_and_leaves_nothing__MST_127(
    registry: SqliteRegistry,
) -> None:
    """A fact whose name is bad is refused before a directory or a row is made, so the id is
    free for the next call (R-F3: a lone surrogate once failed after the directory existed)."""
    corpora = registry.data_home / "corpora"
    for name in BAD_NAMES:
        with pytest.raises(RagError) as err:
            registry.create_corpus("alpha", sizing_tokenizer=f"{name}@{'0' * 64}")
        assert err.value.code == "API_INVALID_PARAMETER", repr(name)
        assert not (corpora / "alpha").exists(), repr(name)
        assert registry.list_corpora() == [], repr(name)
    # The retry after the refusals is not `COR_ID_EXISTS`.
    assert registry.create_corpus("alpha").corpus_id == "alpha"


# Each rule the check enforces, a name that breaks it, and a word `detail.expected` must hold.
RULES = [
    ("a//b", "empty"),
    ("/abs", "empty"),
    ("a/./b", "'.'"),
    ("../x", "'..'"),
    (" a", "space"),
    ("a ", "space"),
    ("a:b", "':'"),
    ("a\\b", "backslash"),
    ("a\x00b", "control"),
    ("x" * 256, "255"),
    ("/".join(["x" * 255, "y" * 255, "z"]), "512"),
    ("\ud800", "unicode"),
    ("a/b", "'/'"),  # the form is folders separated by `/`
]


@pytest.mark.parametrize(
    ("name", "word"), RULES, ids=[w + ":" + str(i) for i, (_, w) in enumerate(RULES)]
)
def test_the_expected_text_names_every_rule__MOD_075(name: str, word: str) -> None:
    """API-013: `detail.expected` states the form, so a caller told `a//b` is bad learns why."""
    expected = str(invalid_tokenizer_error("tokenizer").detail["expected"]).lower()
    assert word in expected
    if name != "a/b":
        with pytest.raises(RagError) as err:
            fix_sizing_tokenizer(name, None)
        assert (
            err.value.detail["expected"] == invalid_tokenizer_error("tokenizer").detail["expected"]
        )


def test_a_file_in_place_of_a_name_folder_is_absent__MOD_075(models_dir: Path) -> None:
    (models_dir / "fixture").write_text("a file, not a folder", encoding="utf-8")
    with pytest.raises(RagError) as err:
        open_sizing_tokenizer(f"{NAME}@{'0' * 64}", models_dir=models_dir)
    assert (err.value.code, err.value.detail["reason"]) == ("ING_TOKENIZER_MISSING", "absent")


def test_a_long_name_is_cut_in_the_error_message__MOD_075(models_dir: Path) -> None:
    long_name = "x" * 250
    with pytest.raises(RagError) as err:
        open_sizing_tokenizer(f"{long_name}@{'0' * 64}", models_dir=models_dir)
    assert err.value.detail["reason"] == "absent"
    assert len(err.value.message) <= 300  # API-034
    assert "tokenizer.json" in err.value.message  # the download step is not cut off


# Names that push a message past the limit: the longest a name may be, text that `repr` blows up
# (control characters, lone surrogates), characters that count one but encode to three or four.
LONG_NAMES = [
    "x" * 250,
    "/".join(["x" * 255, "y" * 254, "z"]),
    "/".join(["\u200b" * 85] * 2),
    "\U0001f600" * 63,
]
UGLY_NAMES = ["\x01" * 100, "\u200b" * 100, "\ud800" * 100, "x" * 600, "'\"" * 100, "\\" * 100]

_NAME_IDS = [
    "ascii250",
    "ascii512",
    "zero-width-171",
    "emoji63",
    "control100",
    "zero-width100",
    "surrogate100",
    "ascii600",
    "quotes100",
    "backslash100",
]


def _all_messages(name: str, models_dir: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every message and hint `models.sizing` raises or returns for `name`, by each reason."""
    served: dict[str, bytes] = {}
    real = Path.read_bytes

    def read(self: Path) -> bytes:
        if self.name == "tokenizer.json" and self.parent != models_dir:
            if "data" in served:
                return served["data"]
            raise FileNotFoundError(self)
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", read)
    out: list[str] = []
    errors: list[RagError] = []
    for data in (None, b"other", b"not a tokenizer"):  # absent, hash_mismatch, unreadable
        served.clear()
        if data is not None:
            served["data"] = data
        wanted = hashlib.sha256(b"not a tokenizer" if data != b"other" else b"x").hexdigest()
        for fact_name in (name,):
            with pytest.raises(RagError) as err:
                open_sizing_tokenizer(f"{fact_name}@{wanted}", models_dir=models_dir)
            errors.append(err.value)
    with pytest.raises(RagError) as invalid:  # invalid_fact
        open_sizing_tokenizer(f"{name}\x00@{'0' * 64}", models_dir=models_dir)
    errors.append(invalid.value)
    served["data"] = b"not a tokenizer"
    try:
        fix_sizing_tokenizer(name, Path("tokenizer.json"))  # unreadable at creation
    except RagError as err:
        errors.append(err)
    with pytest.raises(RagError) as bad:  # a name refused at creation
        fix_sizing_tokenizer(name + "\x00", None)
    errors.append(bad.value)
    errors.append(invalid_tokenizer_error("tokenizer"))
    for e in errors:
        out += [e.message, e.hint]
    return out


@pytest.mark.parametrize("name", LONG_NAMES + UGLY_NAMES, ids=_NAME_IDS)
def test_every_message_is_at_most_300_characters_for_any_name__API_034(
    name: str, models_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every message `models.sizing` raises (each reason, at creation and at open) and the
    notice stay within 300 characters whatever the name, keep the download step that tells the
    caller what to do, and never carry the path of the models directory (API-034)."""
    for text in _all_messages(name, models_dir, monkeypatch):
        assert len(text) <= 300, text
        assert str(models_dir) not in text
    notice = chars4_notice(name, corpus="alpha")
    assert len(notice.message) <= 300
    assert "characters divided by 4" in notice.message


@pytest.mark.parametrize("reason", ["absent", "hash_mismatch", "unreadable"])
@pytest.mark.parametrize("name", LONG_NAMES, ids=_NAME_IDS[: len(LONG_NAMES)])
def test_the_download_step_survives_the_cut__MOD_075(
    reason: str, name: str, models_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    served = {"absent": None, "hash_mismatch": b"other", "unreadable": b"not a tokenizer"}[reason]
    real = Path.read_bytes

    def read(self: Path) -> bytes:
        if self.name == "tokenizer.json" and self.parent != models_dir:
            if served is None:
                raise FileNotFoundError(self)
            return served
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", read)
    sha = hashlib.sha256(b"not a tokenizer").hexdigest()
    with pytest.raises(RagError) as err:
        open_sizing_tokenizer(f"{name}@{sha}", models_dir=models_dir)
    assert err.value.detail["reason"] == reason
    assert len(err.value.message) <= 300
    assert "tokenizer.json" in err.value.message and "models directory" in err.value.message


def test_a_load_error_that_is_not_the_librarys_is_not_swallowed__MOD_075(
    models_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_tokenizer(models_dir)
    fact, _ = fix_sizing_tokenizer(NAME, path)

    class Exhausted:
        @staticmethod
        def from_buffer(data: bytes) -> object:
            raise MemoryError

    monkeypatch.setattr("tokenizers.Tokenizer", Exhausted)
    with pytest.raises(MemoryError):
        open_sizing_tokenizer(fact, models_dir=models_dir)
    with pytest.raises(MemoryError):
        fix_sizing_tokenizer(NAME, path)


def _panicking_tokenizer_bytes() -> bytes:
    """A `tokenizer.json` that is valid JSON and whose normalizer is a `Precompiled` one with a
    charsmap that is not one: the library panics in Rust (`pyo3_runtime.PanicException`, a
    `BaseException`, not an `Exception`)."""
    data = json.loads(Tokenizer(models.WordLevel(dict(WORDS), unk_token="[UNK]")).to_str())
    data["normalizer"] = {"type": "Precompiled", "precompiled_charsmap": "AAAA"}
    return json.dumps(data).encode("utf-8")


def test_a_rust_panic_while_loading_is_unreadable__MOD_075(models_dir: Path) -> None:
    """A damaged sentencepiece-style file makes `tokenizers` panic. It is the file's fault, so
    it refuses with `ING_TOKENIZER_MISSING` (`unreadable`), at creation and at open, and the
    caller's `except Exception` never meets a `BaseException`."""
    path = tokenizer_path(models_dir, NAME)
    path.parent.mkdir(parents=True)
    path.write_bytes(_panicking_tokenizer_bytes())
    with pytest.raises(BaseException) as raw:  # the fixture still makes the library fail
        Tokenizer.from_buffer(path.read_bytes())
    assert type(raw.value).__name__ in ("PanicException", "Exception")
    with pytest.raises(RagError) as at_creation:
        fix_sizing_tokenizer(NAME, path)
    with pytest.raises(RagError) as at_open:
        open_sizing_tokenizer(f"{NAME}@{sha256_of(path)}", models_dir=models_dir)
    for err in (at_creation.value, at_open.value):
        assert (err.code, err.detail["reason"]) == ("ING_TOKENIZER_MISSING", "unreadable")
        assert len(err.message) <= 300 and str(models_dir) not in err.message
        assert not err.retryable


@pytest.mark.parametrize("raised", [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_a_base_exception_that_is_not_the_librarys_panic_is_not_swallowed__MOD_075(
    raised: type[BaseException], models_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_tokenizer(models_dir)
    fact, _ = fix_sizing_tokenizer(NAME, path)

    class Interrupted:
        @staticmethod
        def from_buffer(data: bytes) -> object:
            raise raised

    monkeypatch.setattr("tokenizers.Tokenizer", Interrupted)
    with pytest.raises(raised):
        open_sizing_tokenizer(fact, models_dir=models_dir)
    with pytest.raises(raised):
        fix_sizing_tokenizer(NAME, path)


def test_a_panic_while_counting_the_probe_is_unreadable_and_an_interrupt_is_not__MOD_075(
    models_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FB-U9b-R2: the probe is counted inside the boundary of the load: the library's panic
    class (matched by its module and name) maps to `unreadable`; any other `BaseException`
    propagates."""
    path = write_tokenizer(models_dir)
    fact, _ = fix_sizing_tokenizer(NAME, path)
    panic = type("PanicException", (BaseException,), {"__module__": "pyo3_runtime"})

    def fake(raised: type[BaseException]) -> type:
        class Probe:
            def no_truncation(self) -> None: ...

            def no_padding(self) -> None: ...

            def encode(self, text: str, add_special_tokens: bool = True) -> object:
                raise raised

        return type("Tokenizer", (), {"from_buffer": staticmethod(lambda data: Probe())})

    monkeypatch.setattr("tokenizers.Tokenizer", fake(panic))
    with pytest.raises(RagError) as at_creation:
        fix_sizing_tokenizer(NAME, path)
    with pytest.raises(RagError) as at_open:
        open_sizing_tokenizer(fact, models_dir=models_dir)
    for err in (at_creation.value, at_open.value):
        assert (err.code, err.detail["reason"]) == ("ING_TOKENIZER_MISSING", "unreadable")
    monkeypatch.setattr("tokenizers.Tokenizer", fake(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        fix_sizing_tokenizer(NAME, path)
    with pytest.raises(KeyboardInterrupt):
        open_sizing_tokenizer(fact, models_dir=models_dir)


# --- the count ignores the file's own truncation and padding (MOD-075, ING-202) ---------------


@pytest.mark.parametrize(
    ("saved_with", "text", "expected"),
    [
        ({"truncation": 3}, "hello " * 100, 100),
        ({"padding": 16}, "hello hello", 2),
        ({"truncation": 3, "padding": 16}, "hello " * 100 + "foo", 101),
    ],
    ids=["truncation", "padding", "both"],
)
def test_count_ignores_the_files_truncation_and_padding__MOD_075(
    models_dir: Path, saved_with: dict[str, int], text: str, expected: int
) -> None:
    path = write_tokenizer(models_dir, **saved_with)
    fact, notices = fix_sizing_tokenizer(NAME, path)
    assert notices == []
    counter = open_sizing_tokenizer(fact, models_dir=models_dir)
    assert counter.count(text) == expected  # a long text is never counted as `max_length`


# --- the notice is catalogued (MST-101, MST-201, API-034) -------------------------------------


def test_the_chars4_notice_is_in_the_catalogue__MST_201() -> None:
    d = lookup("MOD_SIZING_CHARS4")  # raises LookupError when it is not registered
    assert d.kind == "notice" and d.retryable is False
    assert d.hint.strip() and d.hint.strip() != d.message.strip()
    made = make_notice("MOD_SIZING_CHARS4", why="was named", subject="No sizing tokenizer")
    assert made.code == "MOD_SIZING_CHARS4"


@pytest.mark.parametrize("name", ["x" * 1000, "\u00e9" * 500, None, NAME])
def test_the_chars4_notice_message_is_cut_to_the_limit__API_034(name: str | None) -> None:
    notice = chars4_notice(name, corpus="alpha")
    assert notice.code == "MOD_SIZING_CHARS4" and notice.corpus == "alpha"
    assert len(notice.message) <= 300
    assert "characters divided by 4" in notice.message  # the point is never the part cut off
    assert notice.message.startswith("No sizing tokenizer" if name is None else "The sizing")


# --- offline (MOD-075) ------------------------------------------------------------------------


def test_tokenizer_loads_offline_with_no_socket__MOD_075(
    models_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_tokenizer(models_dir)

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("the sizing tokenizer opened a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    for key in [k for k in os.environ if k.upper().startswith("HF_")]:
        monkeypatch.delenv(key)
    assert not [k for k in os.environ if k.upper().startswith("HF_")]
    fact, notices = fix_sizing_tokenizer(NAME, path)  # the creation path loads the file too
    assert notices == []
    counter = open_sizing_tokenizer(fact, models_dir=models_dir)
    assert counter.count("hello world") == 2
    assert open_sizing_tokenizer("chars4", models_dir=models_dir).count("abcdefgh") == 2


def test_fixture_tokenizer_is_what_the_library_reads_back__MOD_075(models_dir: Path) -> None:
    """The fixture builder writes a file `Tokenizer.from_file` reads, so the counts above come
    from the file and not from a stub."""
    path = write_tokenizer(models_dir)
    encoded = Tokenizer.from_file(str(path)).encode("hello world", add_special_tokens=True)
    assert len(encoded.ids) == 4  # the post-processor adds two


@pytest.fixture(autouse=True)
def _no_hub_leak(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """No test of this file may reach the hub by accident."""
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    yield
