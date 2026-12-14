"""Re-embed marks in the SQLite `VectorIndex` (spec 02 section 5, Re-embed marks; M1 P2 Task 36).

The backend-free obligations are in `tests/storage/contracts/vector_index_contract.py`
(`VectorIndexMarkContract`). This file tests what needs the SQLite tables: a mark per space of
the corpus whatever its `state` (a second space row planted by SQL, since `build_beside` is M3),
the first `marked_at` kept, the statement form, the mark of another space kept, `delete_space`,
the reads that touch no `embeddings` or no `vector`, write step 1's count with artifacts and
`skip`, and `ChunkRepo.max_chunk_seq` (spec 04 section 5.3; spec 02 section 18; CH-056 to
CH-058). Chunks and artifacts are seeded with the direct-SQL helpers of the keyword tests.
"""

from __future__ import annotations

import ast
import hashlib
import math
import re
import sqlite3
import struct
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest

from retrellysrag.config.service import ConfigService
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage import embeddings as embeddings_module
from retrellysrag.storage.artifacts import INDEX_ID_BASE
from retrellysrag.storage.chunks import ChunkRepo
from retrellysrag.storage.corpus import SqliteCorpusStore, WriteTxn, set_lease_verifier
from retrellysrag.storage.embeddings import SqliteVectorIndex
from retrellysrag.storage.protocols import VectorRow
from tests.storage.test_keyword import seed_artifact, seed_version
from tests.support.maint_fixtures import NOW, Token, make_env

FP = "a" * 64
FP2 = "b" * 64
DIM = 4
STORAGE_SRC = Path(embeddings_module.__file__).resolve().parent


@dataclass
class Env:
    cfg: ConfigService
    record: CorpusRecord
    store: SqliteCorpusStore
    index: SqliteVectorIndex


@pytest.fixture
def env(data_home: Path) -> Iterator[Env]:
    _, cfg, record, store = make_env(data_home)
    yield Env(cfg, record, store, SqliteVectorIndex(store, cfg, record.path))
    store.close()


@contextmanager
def write(store: SqliteCorpusStore, reason: str | None = "embeddings") -> Iterator[WriteTxn]:
    with store.write(name="test") as txn:
        yield txn
        if reason is not None:
            store.bump_epoch(txn, reason)


def vrow(index_id: int, values: list[float], label: str | None = None) -> VectorRow:
    text = label or f"text-{index_id}"
    return VectorRow(
        index_id,
        struct.pack(f"<{DIM}f", *values),
        hashlib.sha256(text.encode()).hexdigest(),
        False,
    )


def make_space(env: Env) -> None:
    with write(env.store, "space") as txn:
        env.index.ensure_space(txn, FP, DIM, '{"model": "test"}')


def plant_space(env: Env, fingerprint: str = FP2, state: str = "retired") -> None:
    """A second space row, as M3's `build_beside` or an activation leaves one."""
    with write(env.store, "space") as txn:
        txn.execute(
            "INSERT INTO embedding_spaces (model_fingerprint, state, dim, db_dtype,"
            " fingerprint_json, created_at, retired_at) VALUES (?, ?, ?, 'float32', '{}', ?, ?)",
            (fingerprint, state, DIM, NOW, NOW if state == "retired" else None),
        )


def mark_rows(store: SqliteCorpusStore) -> list[tuple[str, int, int, str]]:
    """(model_fingerprint, chunk_seq, mark_seq, marked_at), in space and id order."""
    with store.read() as txn:
        return txn.query(
            "SELECT model_fingerprint, chunk_seq, mark_seq, marked_at FROM reembed_marks"
            " ORDER BY model_fingerprint, chunk_seq"
        )


def marks_of(store: SqliteCorpusStore, fingerprint: str) -> list[int]:
    return [r[1] for r in mark_rows(store) if r[0] == fingerprint]


@contextmanager
def watched(store: SqliteCorpusStore) -> Iterator[tuple[list[tuple[str, str]], list[str]]]:
    """The (table, column) pairs SQLite reads, and the statements it runs, on the store's
    connection while the block runs."""
    reads: list[tuple[str, str]] = []
    statements: list[str] = []

    def authorizer(action: int, arg1: str | None, arg2: str | None, *_: object) -> int:
        if action == sqlite3.SQLITE_READ:
            reads.append((str(arg1), str(arg2)))
        return sqlite3.SQLITE_OK

    conn = store._connection()  # noqa: SLF001
    conn.set_authorizer(authorizer)
    conn.set_trace_callback(statements.append)
    try:
        yield reads, statements
    finally:
        conn.set_authorizer(None)
        conn.set_trace_callback(None)


# --- the statement form (spec 02 section 5, Re-embed marks: no upsert, no REPLACE) -----------

_FORBIDDEN = re.compile(
    r"\bREPLACE\b|\bON\s+CONFLICT\b|\bINSERT\s+OR\b|\bUPDATE\s+OR\b|\bUPSERT\b", re.IGNORECASE
)


def _docstrings(tree: ast.AST) -> set[int]:
    """The ids of the docstring nodes of a module, its classes and functions: prose, not SQL."""
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(id(first.value))
    return found


def _strings(tree: ast.AST) -> Iterator[str]:
    """Each string literal of a module but its docstrings; an f-string is its literal parts
    joined. Adjacent literals are one constant in the tree, so a statement split over lines
    reads as one."""
    prose = _docstrings(tree)
    for node in ast.walk(tree):
        if id(node) in prose:
            continue
        if isinstance(node, ast.JoinedStr):
            yield "".join(
                v.value
                for v in node.values
                if isinstance(v, ast.Constant) and isinstance(v.value, str)
            )
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value


def upserts_on_marks(path: Path) -> list[str]:
    """The string literals of `path` that name `reembed_marks` and an upsert or a REPLACE.

    Docstrings are skipped: they describe the rule in prose. Known limits (a heuristic,
    `.claude/rules/testing.md`): it reads one literal at a time, so a
    statement assembled at run time from literals held in separate names, or from `%` or
    `.format` pieces, is not seen whole; and a table name built at run time is not seen. Each
    limit has a test below."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return [s for s in _strings(tree) if "reembed_marks" in s and _FORBIDDEN.search(s)]


def test_mark_statement_is_insert_where_not_exists__STO_109(tmp_path: Path) -> None:
    sources = sorted(STORAGE_SRC.glob("*.py"))
    assert STORAGE_SRC / "embeddings.py" in sources
    for path in sources:
        assert upserts_on_marks(path) == [], path.name
    mark_sql = [
        s
        for s in _strings(ast.parse((STORAGE_SRC / "embeddings.py").read_text(encoding="utf-8")))
        if re.search(r"INSERT\s+INTO\s+reembed_marks", s)
    ]
    assert len(mark_sql) == 1 and "WHERE NOT EXISTS" in mark_sql[0]
    # planted files: each forbidden form is found
    planted = {
        "replace.py": 'SQL = "INSERT OR REPLACE INTO reembed_marks (chunk_seq) VALUES (?)"\n',
        "ignore.py": (
            'SQL = ("INSERT OR IGNORE INTO reembed_marks"\n       " (chunk_seq) VALUES (?)")\n'
        ),
        "upsert.py": (
            'SQL = f"INSERT INTO reembed_marks (chunk_seq) VALUES ({X})"'
            ' " ON CONFLICT (model_fingerprint, chunk_seq) DO NOTHING"\n'
        ),
        "replace_into.py": 'SQL = """REPLACE INTO reembed_marks\n VALUES (?)"""\n',
        "update_or.py": 'SQL = "UPDATE OR REPLACE reembed_marks SET marked_at = ?"\n',
    }
    for name, text in planted.items():
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        assert len(upserts_on_marks(path)) == 1, name
    clean = tmp_path / "clean.py"
    clean.write_text(
        '"""No REPLACE on reembed_marks."""\n'
        'def f():\n    """Never INSERT OR REPLACE INTO reembed_marks."""\n'
        'SQL = "INSERT OR REPLACE INTO other_table VALUES (?)"\n',
        encoding="utf-8",
    )
    assert upserts_on_marks(clean) == []  # another table, and docstrings, are not statements
    in_body = tmp_path / "in_body.py"  # a string that is not the first statement is read
    in_body.write_text('def f():\n    x = 1\n    "INSERT OR REPLACE INTO reembed_marks"\n')
    assert len(upserts_on_marks(in_body)) == 1


def test_mark_statement_scan_limits__STO_109(tmp_path: Path) -> None:
    """The scan's known limits, each shown: a statement joined at run time from separate names,
    and a table name built at run time, pass it."""
    split = tmp_path / "split.py"
    split.write_text('A = "INSERT OR REPLACE INTO "\nB = "reembed_marks VALUES (?)"\nSQL = A + B\n')
    assert upserts_on_marks(split) == []
    built = tmp_path / "built.py"
    built.write_text('T = "reembed" + "_marks"\nSQL = "INSERT OR REPLACE INTO %s" % T\n')
    assert upserts_on_marks(built) == []


# --- writing a mark (STO-109, TIR-025) ---------------------------------------------------------


def test_mark_written_once_per_space_in_callers_transaction__STO_109__TIR_025(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b, c = seed_version(env.store, ["a", "b", "c"])[1]
    with write(env.store, None) as txn:  # no space: nothing is marked (CH-056)
        assert env.index.mark_reembed(txn, [a]) == 0
    assert mark_rows(env.store) == []
    make_space(env)
    plant_space(env, FP2, "retired")  # no filter on the space's state
    original = embeddings_module.utc_now
    with monkeypatch.context() as patch:
        patch.setattr(embeddings_module, "utc_now", lambda: "2026-12-01T00:00:00.000Z")
        with write(env.store, None) as txn:
            assert env.index.mark_reembed(txn, [a, b]) == 4
            inside = txn.query("SELECT count(*) FROM reembed_marks")[0][0]
        assert inside == 4  # written in the caller's transaction
        first = mark_rows(env.store)
        patch.setattr(embeddings_module, "utc_now", lambda: "2026-12-02T00:00:00.000Z")
        with write(env.store, None) as txn:  # a second mark of the same ids changes nothing
            assert env.index.mark_reembed(txn, [b, a, b]) == 0
        assert mark_rows(env.store) == first
        with write(env.store, None) as txn:
            assert env.index.mark_reembed(txn, [a, c]) == 2
    assert embeddings_module.utc_now is original  # the clock is restored
    rows = mark_rows(env.store)
    assert [(r[0], r[1]) for r in rows] == [(FP, a), (FP, b), (FP, c), (FP2, a), (FP2, b), (FP2, c)]
    by_key = {(r[0], r[1]): r for r in rows}
    for key in ((FP, a), (FP, b), (FP2, a), (FP2, b)):  # first mark_seq and first marked_at
        assert by_key[key][2:] == next(r for r in first if (r[0], r[1]) == key)[2:]
        assert by_key[key][3] == "2026-12-01T00:00:00.000Z"
    assert by_key[(FP, c)][3] == "2026-12-02T00:00:00.000Z"
    assert by_key[(FP, c)][2] > max(r[2] for r in first)
    # a rollback leaves no mark
    (d,) = seed_version(env.store, ["d"])[1]
    with pytest.raises(KeyError):
        with write(env.store, None) as txn:
            assert env.index.mark_reembed(txn, [d]) == 2
            raise KeyError("body failed")
    assert d not in {r[1] for r in mark_rows(env.store)}
    # the mark is not a visible change: a write of marks alone needs no epoch raise (STO-151)
    epoch = env.store.epoch().epoch
    with write(env.store, None) as txn:
        env.index.mark_reembed(txn, [d])
    assert env.store.epoch().epoch == epoch


def test_mark_again_after_one_space_used_its_mark__STO_109__TIR_063(env: Env) -> None:
    """An id whose mark was used up in one space, while another space still holds its mark,
    gets a new mark in the first space: the `NOT EXISTS` is per space (TIR-063; STO-124: the
    retired space keeps its marks)."""
    make_space(env)
    plant_space(env, FP2, "retired")
    (a,) = seed_version(env.store, ["a"])[1]
    with write(env.store, None) as txn:
        assert env.index.mark_reembed(txn, [a]) == 2
    first = {r[0]: r for r in mark_rows(env.store)}
    with write(env.store) as txn:  # the active space re-embeds `a`: its mark goes, FP2's stays
        env.index.add(txn, FP, [vrow(a, [1.0, 0, 0, 0], "a-new")])
    assert marks_of(env.store, FP) == [] and marks_of(env.store, FP2) == [a]
    with write(env.store, None) as txn:  # the index text changed again
        assert env.index.mark_reembed(txn, [a]) == 1
    second = {r[0]: r for r in mark_rows(env.store)}
    assert marks_of(env.store, FP) == [a] and marks_of(env.store, FP2) == [a]
    assert second[FP][2] > first[FP][2]  # a new mark_seq in the space that had used its mark
    assert second[FP2] == first[FP2]  # the space still holding its mark keeps that row


# --- deleting a mark (STO-102, STO-103, STO-107, STO-109) --------------------------------------


def test_add_deletes_mark_valid_or_refused__STO_109(env: Env) -> None:
    make_space(env)
    plant_space(env, FP2, "building")
    a, b = seed_version(env.store, ["a", "b"])[1]
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(a, [1.0, 0, 0, 0]), vrow(b, [0, 1.0, 0, 0], "b-old")])
        env.index.mark_reembed(txn, [a, b])
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(a, [0, 0, 1.0, 0], "a-new")])
        assert marks_of_txn(txn, FP) == [b]  # in the same transaction
    rejected: list[int] = []
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(b, [math.inf, 0, 0, 0], "b-new")], rejected=rejected)
    assert rejected == [b]
    assert marks_of(env.store, FP) == []
    assert marks_of(env.store, FP2) == [a, b]  # the other space keeps its marks
    with env.store.read() as txn:
        orphaned = txn.query(
            "SELECT orphaned_at IS NOT NULL FROM embeddings WHERE model_fingerprint = ?"
            " AND chunk_seq = ?",
            (FP, b),
        )
    assert orphaned == [(1,)]  # STO-109's exception: the refused id's row is orphaned


def marks_of_txn(txn: WriteTxn, fingerprint: str) -> list[int]:
    return [
        int(r[0])
        for r in txn.query(
            "SELECT chunk_seq FROM reembed_marks WHERE model_fingerprint = ? ORDER BY chunk_seq",
            (fingerprint,),
        )
    ]


def test_copy_vector_deletes_mark__STO_102(env: Env) -> None:
    make_space(env)
    plant_space(env, FP2, "retired")
    a, b = seed_version(env.store, ["a", "b"])[1]
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(a, [1.0, 0, 0, 0], "shared")])
        env.index.mark_reembed(txn, [b])
    with env.store.read() as txn:
        stored = env.index.find_vector(txn, FP, hashlib.sha256(b"shared").hexdigest())
    assert stored is not None
    with write(env.store) as txn:
        env.index.copy_vector(txn, stored, b)
        assert marks_of_txn(txn, FP) == []
    assert marks_of(env.store, FP) == [] and marks_of(env.store, FP2) == [b]


def test_unindexing_deletes_marks_in_every_space__STO_103(env: Env) -> None:
    make_space(env)
    plant_space(env, FP2, "retired")
    a, b, c = seed_version(env.store, ["a", "b", "c"])[1]
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(a, [1.0, 0, 0, 0]), vrow(b, [0, 1.0, 0, 0])])
        env.index.mark_reembed(txn, [a, b, c])
    with write(env.store, "propagation") as txn:  # the dense-off orphan keeps them (TIR-025)
        assert env.index.orphan(txn, [b], drop_marks=False) == 1
    assert marks_of(env.store, FP) == [a, b, c] and marks_of(env.store, FP2) == [a, b, c]
    with env.store.read() as txn:
        assert env.index.coverage(txn, FP).marked == 3
    with write(env.store, "propagation") as txn:  # unindexing: every space, row or not
        env.index.orphan(txn, [a, c])
        assert marks_of_txn(txn, FP) == [b] and marks_of_txn(txn, FP2) == [b]
    with write(env.store, "propagation") as txn:  # default drop_marks: b's marks go too
        env.index.orphan(txn, [b])
    assert mark_rows(env.store) == []


def test_deleting_a_space_deletes_its_marks__STO_107(env: Env) -> None:
    make_space(env)
    plant_space(env, FP2, "retired")
    a, b = seed_version(env.store, ["a", "b"])[1]
    with write(env.store) as txn:
        env.index.add(txn, FP2, [vrow(a, [1.0, 0, 0, 0])])
        env.index.mark_reembed(txn, [a, b])
    set_lease_verifier(lambda token: True)  # reset by the storage conftest
    report = env.index.delete_space(Token(env.record.corpus_uid, "holder", 0), FP2)
    assert report.rows_deleted == 1
    assert marks_of(env.store, FP2) == []
    assert marks_of(env.store, FP) == [a, b]  # the other space's marks stay
    with pytest.raises(ValueError):  # the active space is refused, and keeps its marks
        env.index.delete_space(Token(env.record.corpus_uid, "holder", 0), FP)
    assert marks_of(env.store, FP) == [a, b]


@pytest.mark.parametrize("fails_when", ["space_row_gone", "marks_gone"])
def test_space_row_and_marks_leave_in_one_transaction__STO_107(
    env: Env, monkeypatch: pytest.MonkeyPatch, fails_when: str
) -> None:
    """The deletion of a space deletes its marks in the transaction that deletes the space row
    (spec 02 section 5, Re-embed marks, Deletion). A `delete_space` transaction made to fail once
    the space row, or once the marks, are gone must roll both back: a mark delete in a separate
    transaction, before or after the row's, leaves one without the other."""
    make_space(env)
    plant_space(env, FP2, "retired")
    a, b = seed_version(env.store, ["a", "b"])[1]
    with write(env.store) as txn:
        env.index.add(txn, FP2, [vrow(a, [1.0, 0, 0, 0])])
        env.index.mark_reembed(txn, [a, b])
    set_lease_verifier(lambda token: True)  # reset by the storage conftest
    real_write = env.store.write

    class Interrupted(Exception):
        pass

    @contextmanager
    def failing_write(*args: object, **kwargs: object) -> Iterator[WriteTxn]:
        with real_write(*args, **kwargs) as txn:  # type: ignore[arg-type]
            yield txn
            if kwargs.get("name") == "vector.delete_space":
                gone = {
                    "space_row_gone": not txn.query(
                        "SELECT 1 FROM embedding_spaces WHERE model_fingerprint = ?", (FP2,)
                    ),
                    "marks_gone": not txn.query(
                        "SELECT 1 FROM reembed_marks WHERE model_fingerprint = ?", (FP2,)
                    ),
                }[fails_when]
                if gone:
                    raise Interrupted

    with monkeypatch.context() as patch:
        patch.setattr(env.store, "write", failing_write)
        with pytest.raises(Interrupted):
            env.index.delete_space(Token(env.record.corpus_uid, "holder", 0), FP2)
    assert env.store.write == real_write  # the patch is undone
    with env.store.read() as txn:
        space_rows = txn.query("SELECT 1 FROM embedding_spaces WHERE model_fingerprint = ?", (FP2,))
    assert space_rows != [] and marks_of(env.store, FP2) == [a, b]


# --- reading marks (STO-105, STO-109) ----------------------------------------------------------


def test_marked_and_count_read_marks_only__STO_109(env: Env) -> None:
    make_space(env)
    plant_space(env, FP2, "retired")
    ids = seed_version(env.store, [f"t{n}" for n in range(5)])[1]
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(i, [1.0, 0, 0, float(i)]) for i in ids])
        env.index.mark_reembed(txn, [ids[3], ids[0], ids[2]])
    with env.store.read() as txn, watched(env.store) as (reads, statements):
        top = env.index.max_mark_seq(txn)
        listed = env.index.marked(txn, FP, max_mark_seq=top, after=None, limit=10)
        paged = env.index.marked(txn, FP, max_mark_seq=None, after=ids[0], limit=1)
        counted = env.index.count_marked(txn, FP, max_mark_seq=None)
    assert listed == sorted([ids[3], ids[0], ids[2]]) and paged == [ids[2]] and counted == 3
    assert top == max(r[2] for r in mark_rows(env.store))
    assert statements, "the trace saw the reads"
    assert not [s for s in statements if re.search(r"\bembeddings\b", s)]
    assert all(table != "embeddings" for table, _ in reads)
    assert any(table == "reembed_marks" for table, _ in reads)  # the check is not vacuous
    with write(env.store, None) as txn:  # `unmark` touches only the named ids of that space
        assert env.index.unmark(txn, FP, [ids[0], ids[1]]) == 1
    assert marks_of(env.store, FP) == [ids[2], ids[3]]
    assert marks_of(env.store, FP2) == sorted([ids[3], ids[0], ids[2]])


def test_coverage_counts_marked__STO_105(env: Env) -> None:
    make_space(env)
    plant_space(env, FP2, "retired")
    a, b, c = seed_version(env.store, ["a", "b", "c"])[1]
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(a, [1.0, 0, 0, 0]), vrow(b, [0, 1.0, 0, 0])])
        env.index.mark_reembed(txn, [a, b])
    with write(env.store, None) as txn:  # a mark of the other space alone
        txn.execute(
            "INSERT INTO reembed_marks (model_fingerprint, chunk_seq, marked_at) VALUES (?, ?, ?)",
            (FP2, c, NOW),
        )
    with env.store.read() as txn:
        coverage = env.index.coverage(txn, FP)
        assert coverage.marked == 2 == env.index.count_marked(txn, FP, max_mark_seq=None)
        assert env.index.coverage(txn, FP2).marked == 3
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(a, [0, 0, 1.0, 0], "new")])
    with env.store.read() as txn:
        coverage = env.index.coverage(txn, FP)
        assert coverage.marked == 1 == env.index.count_marked(txn, FP, max_mark_seq=None)


# --- write step 1's count (spec 04 section 5.3; ING-251; CH-057, CH-058) ----------------------


def test_wanting_or_marked_counted_once_within_bound__ING_251(env: Env) -> None:
    make_space(env)
    plant_space(env, FP2, "retired")
    c1, c2, c3, c4, c5, c6, c7 = seed_version(env.store, [f"t{n}" for n in range(7)])[1]
    art1 = seed_artifact(env.store, c1)
    art2 = seed_artifact(env.store, c1)
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(i, [1.0, 0, 0, float(i)]) for i in (c1, c2, c3, c7)])
        env.index.mark_reembed(txn, [c1, c4])  # c1 has a vector; c4 wants one and is marked
    with env.store.read() as txn:
        bound_mark = env.index.max_mark_seq(txn)
    with write(env.store) as txn:
        env.index.mark_reembed(txn, [c2])  # above the bound's mark_seq
    # c3: a vector refused, held out by `skip` at that refusal's max_mark_seq ...
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(c3, [math.nan, 0, 0, 0], "c3-new")], rejected=[])
        refused_c3 = env.index.max_mark_seq(txn)
    # ... c7: refused too, then marked again (its index text changed): counted again (CH-058)
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(c7, [math.nan, 0, 0, 0], "c7-new")], rejected=[])
        refused_c7 = env.index.max_mark_seq(txn)
    with write(env.store) as txn:
        env.index.mark_reembed(txn, [c7])
    with write(env.store, None) as txn:  # a mark of another space only
        txn.execute(
            "INSERT INTO reembed_marks (model_fingerprint, chunk_seq, marked_at) VALUES (?, ?, ?)",
            (FP2, c6, NOW),
        )
    with env.store.read() as txn:
        top = env.index.max_mark_seq(txn)
        wanting = set(env.index.wanting(txn, FP, limit=100))
    assert wanting == {c3, c4, c5, c6, c7, art1, art2}
    art1_seq = art1 - INDEX_ID_BASE
    skip = [(c3, refused_c3), (c7, refused_c7), (c1, 0)]

    def count(**kw: object) -> int:
        args: dict[str, object] = {
            "max_chunk_seq": c5,
            "max_artifact_seq": art1_seq,
            "max_mark_seq": bound_mark,
            "skip": skip,
        }
        args.update(kw)
        with env.store.read() as txn:
            return env.index.count_wanting_or_marked(txn, FP, **args)  # type: ignore[arg-type]

    # Within c5, art1 and bound_mark: c1 (marked; its entry (c1, 0) holds nothing, its mark
    # being above 0), c4 (wanting and marked, counted once), c5 and art1 (wanting). Not: c2
    # (marked above bound_mark), c3 (held out by its entry), c6 (above c5; marked in FP2 only),
    # c7 (above c5; its new mark above bound_mark), art2 (above art1).
    assert count() == len({c1, c4, c5, art1})
    # each limit moves the count by what it holds
    assert count(max_chunk_seq=c7) == len({c1, c4, c5, c6, c7, art1})
    assert count(max_artifact_seq=art1_seq + 1) == len({c1, c4, c5, art1, art2})
    assert count(max_mark_seq=top) == len({c1, c2, c4, c5, c7, art1})
    assert count(max_chunk_seq=0, max_artifact_seq=0, max_mark_seq=0) == 0
    # skip: without it c3 counts; an entry above c7's new mark holds c7 out again
    assert count(skip=[], max_chunk_seq=c7) == len({c1, c3, c4, c5, c6, c7, art1})
    assert count(skip=[(c7, top)], max_chunk_seq=c7) == len({c1, c3, c4, c5, c6, art1})
    assert count(skip=[(c4, top)]) == len({c1, c3, c5, art1})
    # with no skip given, the whole bound counts each id once and reads no `vector`
    with env.store.read() as txn, watched(env.store) as (reads, _):
        whole = env.index.count_wanting_or_marked(
            txn, FP, max_chunk_seq=c7, max_artifact_seq=art1_seq + 1, max_mark_seq=top
        )
    assert whole == len({c1, c2, c3, c4, c5, c6, c7, art1, art2})
    assert ("embeddings", "vector") not in reads
    assert any(table == "embeddings" for table, _ in reads)  # the check is not vacuous
    assert any(table == "reembed_marks" for table, _ in reads)


def insert_artifact(store: SqliteCorpusStore, kind: str, status: str) -> int:
    """A bare `derived_artifacts` row of this kind and status; returns its index id."""
    with write(store, "artifact") as txn:
        seq = int(
            txn.query("SELECT COALESCE(MAX(artifact_seq), 0) + 1 FROM derived_artifacts")[0][0]
        )
        txn.execute(
            "INSERT INTO derived_artifacts (artifact_id, artifact_seq, kind, text, text_sha256,"
            " generator_kind, parameters_json, code_version, generator_fingerprint,"
            " input_fingerprint, status, generated_at) VALUES (?, ?, ?, 'x', ?, 'algorithm', '{}',"
            " '1', 'gf', 'if', ?, ?)",
            (f"art_{seq:020d}", seq, kind, "0" * 64, status, NOW),
        )
    return INDEX_ID_BASE + seq


def test_count_leaves_out_unindexed_chunks_and_unindexable_artifacts__ING_251(env: Env) -> None:
    """The count wants only what `wanting` lists (STO-105, STO-108): an unindexed chunk, and an
    artifact that is `stale`, `tombstoned` or of a kind that is not indexed, add nothing, though
    none has a vector (spec 04 section 5.3, write step 1; CH-057)."""
    make_space(env)
    (c1,) = seed_version(env.store, ["indexed"], uri="file:one")[1]
    (c2,) = seed_version(env.store, ["unindexed"], uri="file:two", indexed=False)[1]
    valid = seed_artifact(env.store, c1)
    insert_artifact(env.store, "table_summary", "stale")
    insert_artifact(env.store, "figure_description", "tombstoned")
    insert_artifact(env.store, "entity", "valid")  # a kind that is not indexed in M1
    top_art = insert_artifact(env.store, "figure_description", "valid") - INDEX_ID_BASE
    with env.store.read() as txn:
        wanting = set(env.index.wanting(txn, FP, limit=100))
        count = env.index.count_wanting_or_marked(
            txn, FP, max_chunk_seq=c2, max_artifact_seq=top_art + 1, max_mark_seq=0
        )
    assert wanting == {c1, valid, INDEX_ID_BASE + top_art}
    assert count == len(wanting) == 3


def captured_marked_statement(env: Env) -> tuple[str, tuple[object, ...]]:
    """The SQL text and parameters `marked` hands the transaction when `after` is given."""

    class Recorder:
        calls: list[tuple[str, tuple[object, ...]]]

        def __init__(self, inner: object) -> None:
            self.inner = inner
            self.calls = []

        def query(self, sql: str, params: tuple[object, ...] = ()) -> list[tuple[object, ...]]:
            self.calls.append((sql, tuple(params)))
            return self.inner.query(sql, params)  # type: ignore[attr-defined, no-any-return]

    with env.store.read() as txn:
        recorder = Recorder(txn)
        env.index.marked(recorder, FP, max_mark_seq=None, after=5, limit=10)  # type: ignore[arg-type]
    assert len(recorder.calls) == 1
    return recorder.calls[0]


def test_marked_after_searches_an_index_range__STO_109(env: Env) -> None:
    """Paging `marked` by `after` starts at `after` in the (space, id) index instead of walking
    the space's marks from the first (a plan with `chunk_seq>?` in its SEARCH line)."""
    make_space(env)
    sql, params = captured_marked_statement(env)
    with env.store.read() as txn:
        plan = [str(r[3]) for r in txn.query("EXPLAIN QUERY PLAN " + sql, params)]
    assert any(
        line.startswith("SEARCH") and "reembed_marks_space_chunk" in line and "chunk_seq>?" in line
        for line in plan
    ), plan


# --- the bound's chunk_seq (spec 02 section 18; ING-251) --------------------------------------


def test_max_chunk_seq_is_highest_or_zero__ING_251(env: Env) -> None:
    with env.store.read() as txn:
        assert ChunkRepo(txn).max_chunk_seq() == 0
    seqs = seed_version(env.store, ["a", "b", "c"])[1]
    more = seed_version(env.store, ["d"], indexed=False)[1]
    with env.store.read() as txn:
        assert ChunkRepo(txn).max_chunk_seq() == max(seqs + more)
    with write(env.store, None) as txn:  # in a write transaction too
        assert ChunkRepo(txn).max_chunk_seq() == max(seqs + more)
