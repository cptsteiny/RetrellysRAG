"""Contract of the `VectorIndex` protocol (STO-100, STO-101, STO-102, STO-103, STO-106, STO-109,
STO-111, STO-121, STO-320): the SQLite part (Task 17) and the search part (Task 18).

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


class VectorIndexContract(VectorIndexSearchContract):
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
