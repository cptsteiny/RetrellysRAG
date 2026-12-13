"""Contract of the `VectorIndex` protocol (STO-100, STO-101, STO-102, STO-103, STO-105, STO-106,
STO-109, STO-111, STO-121, STO-320, ING-251): the SQLite part (Task 17), the search part
(Task 18) and the re-embed marks with write step 1's count (M1 P2 Task 36).

A binding class provides six fixtures:

- `vector_index`: the index under test, configured to store vectors as `db_dtype` (a fixture
  this class defines, parametrized over `float16` and `float32`): the binding depends on it;
- `writer` and `reader`: factories of context managers yielding the backend's write and read
  transactions (a write commits when its block returns, with whatever epoch raise the backend
  needs);
- `seed`: `seed(n) -> list[int]`, the index ids of `n` new indexed chunks;
- `lease_token`: a token the backend accepts as the held lease for `publish` (whether the
  holder also holds `worker.lock` is the backend's business: the search answer is the same).

Whatever `db_dtype` a backend stores, every vector it hands back (`get_vectors`,
`StoredVector.vector`) is little-endian float32 bytes of `dim` values (STO-106, STO-320; R1-F3).
The suite uses no NumPy, so a later backend can bind it with
`from tests.storage.contracts.vector_index_contract import VectorIndexContract`.
"""

from __future__ import annotations

import dataclasses
import hashlib
import math
import random
import struct

import pytest

from retrellysrag.storage.protocols import Coverage, SpaceRecord, StoredVector, VectorRow

FP = "c" * 64  # a model fingerprint (MOD-240)
DIM = 4


def pack(values: list[float]) -> bytes:
    """Little-endian float32 bytes."""
    return struct.pack(f"<{len(values)}f", *values)


def unpack(data: bytes) -> list[float]:
    assert isinstance(data, bytes)
    assert len(data) == 4 * DIM, f"{len(data)} bytes is not {DIM} float32 values"
    return list(struct.unpack(f"<{DIM}f", data))


def unit(values: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in values))
    return [v / norm for v in values]


def text_hash(label: str) -> str:
    return hashlib.sha256(label.encode()).hexdigest()


def row(index_id: int, values: list[float], label: str | None = None) -> VectorRow:
    return VectorRow(index_id, pack(values), text_hash(label or f"text-{index_id}"), False)


TOLERANCE = 1e-3  # float16 keeps about 3 decimal digits in [-1, 1]


def close(a: list[float], b: list[float]) -> bool:
    return all(abs(x - y) <= TOLERANCE for x, y in zip(a, b, strict=True))


def _builtin_only(value: object, where: str) -> None:
    """No NumPy (or other third-party) value anywhere in a return (STO-320, MST-041)."""
    module = type(value).__module__
    assert module == "builtins" or module.startswith("retrellysrag."), f"{where}: {type(value)}"
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        for field in dataclasses.fields(value):
            _builtin_only(getattr(value, field.name), f"{where}.{field.name}")
    elif isinstance(value, dict):
        for key, item in value.items():
            _builtin_only(key, f"{where} key")
            _builtin_only(item, f"{where}[{key}]")
    elif isinstance(value, list | tuple):
        for n, item in enumerate(value):
            _builtin_only(item, f"{where}[{n}]")


class VectorIndexSearchContract:
    """The search part (Task 18), mixed into `VectorIndexContract` below."""

    def _corpus(self, writer, vector_index, seed) -> dict[int, list[float]]:  # type: ignore[no-untyped-def]
        with writer() as txn:
            vector_index.ensure_space(txn, FP, DIM, '{"model": "contract"}')
        ids = seed(6)
        values = [
            [1.0, 0.0, 0.0, 0.0],
            [0.9, 0.1, 0.0, 0.0],
            [0.5, 0.5, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [-1.0, 0.0, 0.0, 0.0],
        ]
        vectors = {i: unit(v) for i, v in zip(ids, values, strict=True)}
        with writer() as txn:
            vector_index.add(txn, FP, [row(i, v) for i, v in vectors.items()])
        return vectors

    @staticmethod
    def _brute(vectors: dict[int, list[float]], q: list[float], k: int, allowed=None):  # type: ignore[no-untyped-def]
        qn = unit(q)
        scored = [
            (i, sum(a * b for a, b in zip(v, qn, strict=True)))
            for i, v in vectors.items()
            if allowed is None or i in allowed
        ]
        return sorted(scored, key=lambda p: -p[1])[:k]

    def _check(self, got, want) -> None:  # type: ignore[no-untyped-def]
        assert [i for i, _ in got] == [i for i, _ in want]
        assert all(abs(a - b) <= TOLERANCE for (_, a), (_, b) in zip(got, want, strict=True))
        for index_id, score in got:
            assert type(index_id) is int and type(score) is float

    def test_contract_search_exact__STO_121(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        vectors = self._corpus(writer, vector_index, seed)
        q = [1.0, 0.2, 0.1, 0.0]
        for k in (1, 3, 6, 10):
            with reader() as txn:
                got = vector_index.search_dense(txn, FP, pack(unit(q)), k)
            self._check(got, self._brute(vectors, q, k))
        with pytest.raises(ValueError):
            with reader() as txn:
                vector_index.search_dense(txn, FP, pack([0.0, 0.0, 0.0, 0.0]), 3)

    def test_contract_search_allowed__STO_121(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        vectors = self._corpus(writer, vector_index, seed)
        ids = list(vectors)
        allowed = frozenset([ids[2], ids[4], ids[5]])
        q = [1.0, 0.0, 0.0, 0.0]
        with reader() as txn:
            got = vector_index.search_dense(txn, FP, pack(q), 2, allowed)
        self._check(got, self._brute(vectors, q, 2, allowed))
        with reader() as txn:
            assert vector_index.search_dense(txn, FP, pack(q), 5, frozenset()) == []

    def test_contract_publish_then_search__STO_111(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype, lease_token
    ) -> None:
        vectors = self._corpus(writer, vector_index, seed)
        vector_index.publish(lease_token, FP)
        (extra,) = seed(1)
        vectors[extra] = unit([0.0, 0.0, 0.0, 1.0])
        with writer() as txn:
            vector_index.add(txn, FP, [row(extra, vectors[extra])])
        vector_index.publish(lease_token, FP)
        q = [0.1, 0.0, 0.2, 1.0]
        with reader() as txn:
            got = vector_index.search_dense(txn, FP, pack(unit(q)), 3)
        self._check(got, self._brute(vectors, q, 3))
        assert got[0][0] == extra


class VectorIndexMarkContract:
    """The re-embed marks (spec 02 section 5, Re-embed marks; M1 P2 Task 36), mixed into
    `VectorIndexContract` below. Each obligation here needs one space only, which a backend
    makes through `ensure_space`; the obligations about several spaces (a mark per space, a
    mark of another space kept, `delete_space`) need a second space, which M1's protocol cannot
    make (`build_beside` is M3), so the SQLite binding tests them on a planted space row in
    `tests/storage/test_reembed_marks.py`."""

    def _mark_space(self, writer, vector_index) -> None:  # type: ignore[no-untyped-def]
        with writer() as txn:
            vector_index.ensure_space(txn, FP, DIM, '{"model": "contract"}')

    @staticmethod
    def _marked(reader, vector_index, max_mark_seq=None) -> list[int]:  # type: ignore[no-untyped-def]
        with reader() as txn:
            return vector_index.marked(
                txn, FP, max_mark_seq=max_mark_seq, after=None, limit=1_000_000
            )

    def test_contract_mark_once_per_id__STO_109__TIR_025(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        a, b, c = seed(3)
        with writer() as txn:  # with no space nothing is marked (CH-056)
            assert vector_index.mark_reembed(txn, [a, b]) == 0
        with reader() as txn:
            assert vector_index.max_mark_seq(txn) == 0
        assert self._marked(reader, vector_index) == []
        self._mark_space(writer, vector_index)
        with writer() as txn:
            assert vector_index.mark_reembed(txn, [b, a]) == 2
        with reader() as txn:
            first = vector_index.max_mark_seq(txn)
        assert first > 0 and self._marked(reader, vector_index) == [a, b]
        with writer() as txn:  # an id already marked keeps its one mark and its mark_seq
            assert vector_index.mark_reembed(txn, [a, a]) == 0
        with reader() as txn:
            assert vector_index.max_mark_seq(txn) == first
        with writer() as txn:
            assert vector_index.mark_reembed(txn, [a, c]) == 1
        with reader() as txn:
            assert vector_index.max_mark_seq(txn) > first
        assert self._marked(reader, vector_index, first) == [a, b]  # a kept its first mark_seq
        assert self._marked(reader, vector_index) == [a, b, c]
        # the mark is written in the caller's transaction: a rollback leaves none
        (d,) = seed(1)
        with pytest.raises(KeyError):
            with writer() as txn:
                assert vector_index.mark_reembed(txn, [d]) == 1
                raise KeyError("body failed")
        assert self._marked(reader, vector_index) == [a, b, c]

    def test_contract_add_deletes_mark_valid_or_refused__STO_109(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        self._mark_space(writer, vector_index)
        a, b, c = seed(3)
        with writer() as txn:
            vector_index.add(txn, FP, [row(a, [1.0, 0, 0, 0], "a0"), row(b, [0, 1.0, 0, 0])])
            vector_index.mark_reembed(txn, [a, b, c])
        with writer() as txn:  # a valid add deletes the mark in its transaction
            vector_index.add(txn, FP, [row(a, [0, 0, 1.0, 0], "a1")])
            assert vector_index.marked(txn, FP, max_mark_seq=None, after=None, limit=10) == [b, c]
        rejected: list[int] = []
        with writer() as txn:  # a refused vector deletes it too and orphans the row
            vector_index.add(txn, FP, [row(b, [math.nan, 0, 0, 0], "b1")], rejected=rejected)
        assert rejected == [b]
        assert self._marked(reader, vector_index) == [c]
        assert set(self._get_live(reader, vector_index, [a, b])) == {a}
        with reader() as txn:
            assert vector_index.wanting(txn, FP, limit=10) == [b, c]
        # an add rolled back keeps the mark
        with pytest.raises(KeyError):
            with writer() as txn:
                vector_index.add(txn, FP, [row(c, [0, 0, 0, 1.0])])
                raise KeyError("body failed")
        assert self._marked(reader, vector_index) == [c]

    @staticmethod
    def _get_live(reader, vector_index, ids) -> dict[int, bytes]:  # type: ignore[no-untyped-def]
        with reader() as txn:
            return vector_index.get_vectors(txn, FP, ids)

    def test_contract_copy_vector_deletes_mark__STO_102(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        self._mark_space(writer, vector_index)
        a, b, c = seed(3)
        with writer() as txn:
            vector_index.add(txn, FP, [row(a, [1.0, 0, 0, 0], "shared")])
            vector_index.mark_reembed(txn, [b, c])
        with reader() as txn:
            stored = vector_index.find_vector(txn, FP, text_hash("shared"))
        with writer() as txn:
            vector_index.copy_vector(txn, stored, b)
        assert self._marked(reader, vector_index) == [c]

    def test_contract_unindexing_deletes_marks__STO_103(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        self._mark_space(writer, vector_index)
        a, b, c = seed(3)
        with writer() as txn:
            vector_index.add(txn, FP, [row(a, [1.0, 0, 0, 0]), row(b, [0, 1.0, 0, 0])])
            vector_index.mark_reembed(txn, [a, b, c])
        with writer() as txn:  # the dense-off orphan keeps the marks (TIR-025)
            assert vector_index.orphan(txn, [b], drop_marks=False) == 1
        assert self._marked(reader, vector_index) == [a, b, c]
        with reader() as txn:
            assert vector_index.coverage(txn, FP).marked == 3
        with writer() as txn:  # unindexing deletes them, with or without a row (STO-103)
            assert vector_index.orphan(txn, [a, c]) == 1
        assert self._marked(reader, vector_index) == [b]
        with reader() as txn:
            assert vector_index.coverage(txn, FP).marked == 1

    def test_contract_marked_and_count__STO_109(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        self._mark_space(writer, vector_index)
        ids = seed(6)
        seqs: dict[int, int] = {}
        for index_id in (ids[4], ids[1], ids[5], ids[0], ids[3]):  # marked out of id order
            with writer() as txn:
                assert vector_index.mark_reembed(txn, [index_id]) == 1
            with reader() as txn:
                seqs[index_id] = vector_index.max_mark_seq(txn)
        assert sorted(seqs.values()) == list(seqs.values())  # each new mark has a higher number
        with reader() as txn:
            everything = vector_index.marked(txn, FP, max_mark_seq=None, after=None, limit=100)
            assert everything == sorted(seqs)
            assert vector_index.count_marked(txn, FP, max_mark_seq=None) == 5
            for limit_seq in sorted(seqs.values()):
                want = sorted(i for i, s in seqs.items() if s <= limit_seq)
                got = vector_index.marked(txn, FP, max_mark_seq=limit_seq, after=None, limit=100)
                assert got == want
                assert vector_index.count_marked(txn, FP, max_mark_seq=limit_seq) == len(want)
            # pages by `after`, in id order
            pages: list[int] = []
            after = None
            for _ in range(len(everything) + 1):  # bounded: a page that ignores `after` repeats
                page = vector_index.marked(txn, FP, max_mark_seq=None, after=after, limit=2)
                if not page:
                    break
                assert len(page) <= 2
                pages += page
                after = page[-1]
            assert pages == everything
            assert vector_index.marked(txn, FP, max_mark_seq=None, after=None, limit=0) == []
            assert vector_index.marked(txn, "f" * 64, max_mark_seq=None, after=None, limit=9) == []
            assert vector_index.count_marked(txn, "f" * 64, max_mark_seq=None) == 0
            top = vector_index.max_mark_seq(txn)
        with writer() as txn:  # `unmark` deletes only the named ids of that space
            assert vector_index.unmark(txn, FP, [ids[1], ids[2], ids[3]]) == 2
            assert vector_index.unmark(txn, "f" * 64, [ids[0]]) == 0
        assert self._marked(reader, vector_index) == [ids[0], ids[4], ids[5]]
        with reader() as txn:  # the highest mark_seq ever given, not the highest present
            assert vector_index.max_mark_seq(txn) == top
        with writer() as txn:
            vector_index.unmark(txn, FP, [ids[0], ids[4], ids[5]])
        with reader() as txn:
            assert vector_index.max_mark_seq(txn) == top
        with writer() as txn:
            vector_index.mark_reembed(txn, [ids[2]])
        with reader() as txn:
            assert vector_index.max_mark_seq(txn) > top

    def test_contract_coverage_counts_marked__STO_105(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        self._mark_space(writer, vector_index)
        a, b, c = seed(3)
        with writer() as txn:
            vector_index.add(txn, FP, [row(a, [1.0, 0, 0, 0]), row(b, [0, 1.0, 0, 0])])
        with reader() as txn:
            assert vector_index.coverage(txn, FP).marked == 0
        with writer() as txn:
            vector_index.mark_reembed(txn, [a, b])
        with reader() as txn:
            coverage = vector_index.coverage(txn, FP)
            assert coverage.marked == 2 == vector_index.count_marked(txn, FP, max_mark_seq=None)
            assert coverage.with_vector == 2  # a marked chunk's vector still serves
        with writer() as txn:
            vector_index.add(txn, FP, [row(a, [0, 0, 1.0, 0], "new")])
        with reader() as txn:
            coverage = vector_index.coverage(txn, FP)
            assert coverage.marked == 1 == vector_index.count_marked(txn, FP, max_mark_seq=None)
        assert c not in self._marked(reader, vector_index)

    def test_contract_wanting_or_marked_brute_force__ING_251(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        """`count_wanting_or_marked` agrees with a count built from `wanting` and a model of the
        marks on a randomized fixture (spec 04 section 5.3, write step 1; CH-057, CH-058)."""
        self._mark_space(writer, vector_index)
        rng = random.Random(36)
        ids = seed(24)
        embedded = rng.sample(ids, 12)
        with writer() as txn:
            vector_index.add(txn, FP, [row(i, [1.0, float(i % 3), 0, 0.5]) for i in embedded])
        marks: dict[int, int] = {}  # index id -> its mark_seq, kept by the test
        for index_id in rng.choices(ids, k=16):  # some ids twice: one mark each
            with writer() as txn:
                added = vector_index.mark_reembed(txn, [index_id])
            assert added == (0 if index_id in marks else 1)
            if added:
                with reader() as txn:
                    marks[index_id] = vector_index.max_mark_seq(txn)
        orphaned = rng.sample(embedded, 3)  # wanting again, marks kept (the dense-off orphan)
        with writer() as txn:
            vector_index.orphan(txn, orphaned, drop_marks=False)
        with reader() as txn:
            wanting = set(vector_index.wanting(txn, FP, limit=1_000))
            top = vector_index.max_mark_seq(txn)
        assert wanting == (set(ids) - set(embedded)) | set(orphaned)
        both = wanting & set(marks)
        assert both, "the fixture has a chunk both wanting and marked"

        def brute(max_chunk: int, max_mark: int, skip: list[tuple[int, int]]) -> int:
            def held(index_id: int) -> bool:
                return any(
                    s_id == index_id and not (index_id in marks and marks[index_id] > m)
                    for s_id, m in skip
                )

            chosen = {i for i in wanting if i <= max_chunk}
            chosen |= {i for i, s in marks.items() if s <= max_mark}
            return len({i for i in chosen if not held(i)})

        cases = [(max(ids), top, [])]
        for _ in range(40):
            skip = [(rng.choice(ids), rng.randint(0, top)) for _ in range(rng.randint(0, 4))]
            cases.append((rng.choice([0, *ids]), rng.randint(0, top), skip))
        with reader() as txn:
            for max_chunk, max_mark, skip in cases:
                got = vector_index.count_wanting_or_marked(
                    txn,
                    FP,
                    max_chunk_seq=max_chunk,
                    max_artifact_seq=0,
                    max_mark_seq=max_mark,
                    skip=skip,
                )
                assert got == brute(max_chunk, max_mark, skip), (max_chunk, max_mark, skip)
            # the whole bound with no skip counts each id once
            assert vector_index.count_wanting_or_marked(
                txn, FP, max_chunk_seq=max(ids), max_artifact_seq=0, max_mark_seq=top
            ) == len(wanting | set(marks))


class VectorIndexContract(VectorIndexSearchContract, VectorIndexMarkContract):
    @pytest.fixture(params=["float16", "float32"])
    def db_dtype(self, request: pytest.FixtureRequest) -> str:
        return str(request.param)

    def _space(self, writer, vector_index) -> SpaceRecord:  # type: ignore[no-untyped-def]
        with writer() as txn:
            return vector_index.ensure_space(txn, FP, DIM, '{"model": "contract"}')

    def _add(self, writer, vector_index, rows) -> list[int]:  # type: ignore[no-untyped-def]
        with writer() as txn:
            return vector_index.add(txn, FP, rows)

    def _get(self, reader, vector_index, ids) -> dict[int, bytes]:  # type: ignore[no-untyped-def]
        with reader() as txn:
            return vector_index.get_vectors(txn, FP, ids)

    def test_contract_add_get_roundtrip__STO_106(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        space = self._space(writer, vector_index)
        assert space.db_dtype == db_dtype  # the binding stores the parametrized type
        assert space.dim == DIM and space.state == "active"
        a, b, missing = seed(3)
        va, vb = unit([0.5, -0.25, 0.75, 0.1]), unit([0.0, 0.0, 1.0, 0.0])
        ids = self._add(writer, vector_index, [row(a, va), row(b, vb)])
        assert len(ids) == 2 and len(set(ids)) == 2
        found = self._get(reader, vector_index, [a, b, missing])
        assert set(found) == {a, b}  # a missing vector is reported as missing
        # float32 bytes of `dim` values whatever `db_dtype` stores (R1-F3)
        assert close(unpack(found[a]), va) and close(unpack(found[b]), vb)
        if db_dtype == "float32":
            assert found[b] == pack(vb)

    def test_contract_normalized_cosine__STO_100(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        self._space(writer, vector_index)
        a, b = seed(2)
        self._add(writer, vector_index, [row(a, [3.0, 4.0, 0.0, 0.0]), row(b, [2.0, 2, 2, 2])])
        found = self._get(reader, vector_index, [a, b])
        ua, ub = unpack(found[a]), unpack(found[b])
        assert close(ua, [0.6, 0.8, 0.0, 0.0]) and close(ub, [0.5, 0.5, 0.5, 0.5])
        for values in (ua, ub):
            assert abs(math.sqrt(sum(v * v for v in values)) - 1.0) <= TOLERANCE
        dot = sum(x * y for x, y in zip(ua, ub, strict=True))
        assert abs(dot - 0.7) <= TOLERANCE  # the cosine of the inputs

    def test_contract_unstorable_vectors_rejected__STO_100(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        """A vector with a NaN, an inf or a zero norm gets no row; its index id is reported in
        `rejected`, in batch order, and the chunk stays wanting (R6-F1)."""
        self._space(writer, vector_index)
        good, nan, inf, zero = seed(4)
        rejected: list[int] = []
        rows = [
            row(nan, [math.nan, 1.0, 1.0, 1.0]),
            row(good, [1.0, 2.0, 3.0, 4.0]),
            row(inf, [1.0, math.inf, 1.0, 1.0]),
            row(zero, [0.0, 0.0, 0.0, 0.0]),
        ]
        with writer() as txn:
            ids = vector_index.add(txn, FP, rows, rejected=rejected)
        assert rejected == [nan, inf, zero]
        assert len(ids) == 1  # only the stored row has an embedding id
        assert set(self._get(reader, vector_index, [good, nan, inf, zero])) == {good}
        with reader() as txn:
            for label in (nan, inf, zero):
                assert vector_index.find_vector(txn, FP, text_hash(f"text-{label}")) is None
            assert vector_index.wanting(txn, FP, limit=10) == [nan, inf, zero]
            coverage = vector_index.coverage(txn, FP)
        assert coverage.with_vector == 1 and coverage.delta_rows == 1
        # `rejected` is optional: without it the same rows are still not stored
        with writer() as txn:
            assert vector_index.add(txn, FP, [row(zero, [0.0, 0.0, 0.0, 0.0])]) == []
        assert self._get(reader, vector_index, [zero]) == {}

    def test_contract_rejected_reembed_leaves_no_serving_row__STO_100(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        """A refused re-embed of an id with a vector: the chunk gets no row, so the old vector
        stops serving, the id is wanting again and no non-orphan row keeps the old hash (R6-F3)."""
        self._space(writer, vector_index)
        a, b = seed(2)
        self._add(writer, vector_index, [row(a, [1.0, 0, 0, 0], "old"), row(b, [0, 1.0, 0, 0])])
        rejected: list[int] = []
        with writer() as txn:
            ids = vector_index.add(txn, FP, [row(a, [math.nan, 0, 0, 0], "new")], rejected=rejected)
        assert ids == [] and rejected == [a]
        assert set(self._get(reader, vector_index, [a, b])) == {b}
        with reader() as txn:
            assert vector_index.wanting(txn, FP, limit=10) == [a]
            assert vector_index.coverage(txn, FP).with_vector == 1
            old = vector_index.find_vector(txn, FP, text_hash("old"))
            assert vector_index.find_vector(txn, FP, text_hash("new")) is None
        # the old vector may still be reused by its own hash, but only as an orphan
        assert old is None or old.orphaned

    def test_contract_duplicate_index_id_refused__STO_109(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        """A batch naming one index id twice raises `ValueError` before any write (R6-F4)."""
        self._space(writer, vector_index)
        a, b = seed(2)
        self._add(writer, vector_index, [row(b, [0, 1.0, 0, 0], "kept")])
        with pytest.raises(ValueError, match=str(a)):
            with writer() as txn:
                vector_index.add(
                    txn,
                    FP,
                    [
                        row(a, [1.0, 0, 0, 0], "v1"),
                        row(b, [0, 0, 1.0, 0], "v2"),
                        row(a, [0, 0, 0, 1.0], "v3"),
                    ],
                )
        found = self._get(reader, vector_index, [a, b])
        assert set(found) == {b} and close(unpack(found[b]), [0, 1.0, 0, 0])

    def test_contract_ensure_space_reports_creation__STO_101(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        """`created` receives the fingerprint only from the call that creates the space, so the
        caller knows to raise the epoch with reason `space` (STO-151, SR-19; R6-F5)."""
        created: list[str] = []
        with writer() as txn:
            first = vector_index.ensure_space(
                txn, FP, DIM, '{"model": "contract"}', created=created
            )
        assert created == [FP]
        with writer() as txn:
            again = vector_index.ensure_space(
                txn, FP, DIM, '{"model": "contract"}', created=created
            )
        assert created == [FP] and again == first

    def test_contract_orphan_hides__STO_103(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        self._space(writer, vector_index)
        a, b = seed(2)
        self._add(writer, vector_index, [row(a, [1.0, 0, 0, 0], "ta"), row(b, [0, 1.0, 0, 0])])
        with writer() as txn:
            assert vector_index.orphan(txn, [a]) == 1
        with writer() as txn:
            assert vector_index.orphan(txn, [a]) == 0  # already an orphan
        assert set(self._get(reader, vector_index, [a, b])) == {b}
        with reader() as txn:
            stored = vector_index.find_vector(txn, FP, text_hash("ta"))
        assert stored is not None and stored.orphaned and stored.index_id == a

    def test_contract_live_ids__STO_103(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        """`live_ids` names the ids among those given that hold a non-orphan row in any space,
        so the DAT-170 audit asks the index instead of its tables (MST-040; review R9-F7)."""
        with reader() as txn:
            assert vector_index.live_ids(txn, [1, 2]) == set()  # no space yet
        self._space(writer, vector_index)
        a, b, c = seed(3)
        self._add(writer, vector_index, [row(a, [1.0, 0, 0, 0]), row(b, [0, 1.0, 0, 0])])
        with writer() as txn:
            vector_index.orphan(txn, [b])
        with reader() as txn:
            assert vector_index.live_ids(txn, [a, b, c]) == {a}
            assert vector_index.live_ids(txn, []) == set()
        with writer() as txn:
            assert vector_index.live_ids(txn, [a, b]) == {a}  # in a write too

    def test_contract_find_copy__STO_102(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        self._space(writer, vector_index)
        a, b = seed(2)
        values = unit([0.3, 0.1, -0.9, 0.2])
        self._add(writer, vector_index, [row(a, values, "shared")])
        with reader() as txn:
            stored = vector_index.find_vector(txn, FP, text_hash("shared"))
            assert vector_index.find_vector(txn, FP, text_hash("nothing")) is None
        assert isinstance(stored, StoredVector)
        assert stored.index_id == a and not stored.orphaned
        assert stored.index_text_sha256 == text_hash("shared")
        assert close(unpack(stored.vector), values)  # float32 bytes (R1-F3)
        with writer() as txn:
            new_id = vector_index.copy_vector(txn, stored, b)
        assert new_id > stored.embedding_id
        found = self._get(reader, vector_index, [a, b])
        assert found[b] == found[a]

    def test_contract_replace__STO_109(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        self._space(writer, vector_index)
        (a,) = seed(1)
        (first,) = self._add(writer, vector_index, [row(a, [1.0, 0, 0, 0], "old")])
        (second,) = self._add(writer, vector_index, [row(a, [0, 0, 0, 1.0], "new")])
        assert second > first
        assert close(unpack(self._get(reader, vector_index, [a])[a]), [0, 0, 0, 1.0])
        with reader() as txn:
            assert vector_index.find_vector(txn, FP, text_hash("old")) is None

    def test_contract_bytes_only__STO_320(  # type: ignore[no-untyped-def]
        self, vector_index, writer, reader, seed, db_dtype
    ) -> None:
        returns: dict[str, object] = {"ensure_space": self._space(writer, vector_index)}
        a, b, c = seed(3)
        returns["add"] = self._add(writer, vector_index, [row(a, [1.0, 2, 3, 4], "x")])
        with reader() as txn:
            stored = vector_index.find_vector(txn, FP, text_hash("x"))
            returns["find_vector"] = stored
            returns["get_vectors"] = vector_index.get_vectors(txn, FP, [a])
            returns["wanting"] = vector_index.wanting(txn, FP, limit=10)
            returns["coverage"] = vector_index.coverage(txn, FP)
        with writer() as txn:
            returns["copy_vector"] = vector_index.copy_vector(txn, stored, b)
            returns["orphan"] = vector_index.orphan(txn, [c])
        for name, value in returns.items():
            _builtin_only(value, name)
        assert type(returns["get_vectors"][a]) is bytes  # type: ignore[index]
        assert isinstance(returns["coverage"], Coverage)
        assert type(returns["coverage"].share) is float  # type: ignore[attr-defined]
        assert all(type(i) is int for i in returns["add"])  # type: ignore[attr-defined]
        assert type(stored.vector) is bytes  # type: ignore[union-attr]
        # the check itself refuses a value from another library
        with pytest.raises(AssertionError):
            _builtin_only(struct.Struct("<f"), "planted")
