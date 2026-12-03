"""The storage protocols and where storage code may live (Task 20).

MST-040, MST-041, STO-004, STO-320.
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
import subprocess
import sys
import typing
from collections.abc import Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from types import UnionType

import pytest

import retrellysrag
import retrellysrag.storage as storage
from retrellysrag.storage import protocols
from retrellysrag.storage.corpus import SqliteCorpusStore, WriteTxn, set_lease_verifier
from retrellysrag.storage.embeddings import SqliteVectorIndex
from retrellysrag.storage.jobs import LeaseToken, SqliteJobQueue
from retrellysrag.storage.keyword import SqliteKeywordIndex
from retrellysrag.storage.lease import WorkerLease as LeaseImpl
from retrellysrag.storage.maintenance import Maintenance as MaintenanceImpl
from retrellysrag.storage.migrate import Migrator as MigratorImpl
from retrellysrag.storage.originals import DirOriginalsStore
from retrellysrag.storage.registry import SqliteRegistry
from tests.storage.contracts.corpus_store_contract import CorpusStoreContract
from tests.storage.contracts.job_queue_contract import JobQueueContract
from tests.storage.contracts.keyword_index_contract import KeywordIndexContract
from tests.storage.contracts.maintenance_contract import MaintenanceContract
from tests.storage.contracts.migrator_contract import MigratorContract
from tests.storage.contracts.originals_store_contract import OriginalsStoreContract
from tests.storage.contracts.registry_contract import RegistryContract
from tests.storage.contracts.vector_index_contract import VectorIndexContract
from tests.storage.contracts.worker_lease_contract import WorkerLeaseContract
from tests.storage.test_keyword import seed_version
from tests.support.maint_fixtures import Token, make_env
from tests.support.procs import REPO_ROOT
from tests.support.store_fixtures import make_registry

SRC = Path(retrellysrag.__file__).resolve().parent
CONTRACTS = Path(__file__).resolve().parent / "contracts"

PROTOCOL_NAMES = (
    "Registry",
    "CorpusStore",
    "OriginalsStore",
    "JobQueue",
    "WorkerLease",
    "Maintenance",
    "Migrator",
    "KeywordIndex",
    "VectorIndex",
)

# Methods a default does not have yet, with the task that adds them. The defaults test checks
# every other method of the protocol and that these are still absent, so the task that adds them
# must also empty its entry, which restores the full `isinstance` check.
PENDING_METHODS: dict[str, frozenset[str]] = {
    # M1 P1 Task 18 adds the vector-file methods to `SqliteVectorIndex`.
    "VectorIndex": frozenset(
        {
            "publish",
            "tombstone",
            "search_dense",
            "rebuild",
            "delete_space",
            "tombstone_stale",
            "sweep_leftovers",
        }
    ),
}


# --- the default implementations pass every contract suite (MST-040) ---------------------------


@pytest.fixture
def accepting_verifier() -> Iterator[None]:
    """A lease verifier that accepts every token, for suites that test what a held lease allows."""
    set_lease_verifier(lambda token: True)
    yield
    set_lease_verifier(None)


class TestRegistryDefault(RegistryContract):
    @pytest.fixture
    def registry(self, data_home: Path) -> SqliteRegistry:
        return make_registry(data_home)[0]


class TestCorpusStoreDefault(CorpusStoreContract):
    @pytest.fixture
    def store(self, data_home: Path) -> Iterator[SqliteCorpusStore]:
        _, _, _, store = make_env(data_home)
        yield store
        store.close()


class TestOriginalsDefault(OriginalsStoreContract):
    @pytest.fixture(autouse=True)
    def _verifier(self, accepting_verifier: None) -> None:
        return None

    @pytest.fixture
    def originals(self, data_home: Path) -> Iterator[DirOriginalsStore]:
        _, _, record, store = make_env(data_home)
        yield DirOriginalsStore(store, record.path)
        store.close()

    @pytest.fixture
    def lease_token(self) -> Token:
        return Token()


class TestJobQueueDefault(JobQueueContract):
    @pytest.fixture(autouse=True)
    def _verifier(self, accepting_verifier: None) -> None:
        return None

    @pytest.fixture
    def queue(self, data_home: Path) -> Iterator[SqliteJobQueue]:
        _, cfg, record, store = make_env(data_home)
        self.uid = record.corpus_uid
        yield SqliteJobQueue(store, cfg)
        store.close()

    @pytest.fixture
    def lease_token(self, queue: SqliteJobQueue) -> LeaseToken:
        return LeaseToken(self.uid, "wk_contract", 1)


class TestWorkerLeaseDefault(WorkerLeaseContract):
    @pytest.fixture
    def worker_lease(self, data_home: Path) -> Iterator[LeaseImpl]:
        registry, cfg = make_registry(data_home)
        self.uid = registry.create_corpus("alpha").corpus_uid
        yield LeaseImpl(registry, cfg, holder_kind="worker")
        set_lease_verifier(None)

    @pytest.fixture
    def corpus_uid(self, worker_lease: LeaseImpl) -> str:
        return self.uid


class TestMaintenanceDefault(MaintenanceContract):
    @pytest.fixture
    def maintenance(self, data_home: Path) -> MaintenanceImpl:
        registry, cfg = make_registry(data_home)
        self.uid = registry.create_corpus("alpha").corpus_uid
        return MaintenanceImpl(registry, cfg)

    @pytest.fixture
    def corpus_uid(self, maintenance: MaintenanceImpl) -> str:
        return self.uid


class TestMigratorDefault(MigratorContract):
    @pytest.fixture
    def migrator(self) -> MigratorImpl:
        return MigratorImpl("registry")

    @pytest.fixture
    def database_path(self, data_home: Path) -> Path:
        make_registry(data_home)
        return data_home / "registry.db"

    @pytest.fixture
    def missing_path(self, data_home: Path) -> Path:
        return data_home / "nothing.db"


class TestKeywordIndexDefault(KeywordIndexContract):
    @pytest.fixture
    def _store(self, data_home: Path) -> Iterator[SqliteCorpusStore]:
        _, _, _, store = make_env(data_home)
        yield store
        store.close()

    @pytest.fixture
    def keyword_index(self) -> SqliteKeywordIndex:
        return SqliteKeywordIndex()

    @pytest.fixture
    def writer(self, _store: SqliteCorpusStore):  # type: ignore[no-untyped-def]
        @contextmanager
        def factory() -> Iterator[WriteTxn]:
            with _store.write(name="contract") as txn:
                yield txn
                _store.bump_epoch(txn, "document")

        return factory

    @pytest.fixture
    def reader(self, _store: SqliteCorpusStore):  # type: ignore[no-untyped-def]
        return _store.read

    @pytest.fixture
    def seed(self, _store: SqliteCorpusStore):  # type: ignore[no-untyped-def]
        def factory(text: str, *, source_id: str, searchable: bool) -> int:
            uri = f"file:{source_id}"
            _, (seq,) = seed_version(_store, [text], uri=uri, searchable=searchable, sid=source_id)
            return seq

        return factory


class TestVectorIndexDefault(VectorIndexContract):
    @pytest.fixture
    def _env(self, data_home: Path, db_dtype: str):  # type: ignore[no-untyped-def]
        _, cfg, record, store = make_env(data_home)
        cfg.write_user("data.vectors.db_dtype", db_dtype, actor="test")
        yield cfg, record, store
        store.close()

    @pytest.fixture
    def _store(self, _env) -> SqliteCorpusStore:  # type: ignore[no-untyped-def]
        return _env[2]

    @pytest.fixture
    def vector_index(self, _env) -> SqliteVectorIndex:  # type: ignore[no-untyped-def]
        cfg, record, store = _env
        return SqliteVectorIndex(store, cfg, record.path)

    @pytest.fixture
    def writer(self, _store: SqliteCorpusStore):  # type: ignore[no-untyped-def]
        @contextmanager
        def factory() -> Iterator[WriteTxn]:
            with _store.write(name="contract") as txn:
                yield txn
                _store.bump_epoch(txn, "embeddings")

        return factory

    @pytest.fixture
    def reader(self, _store: SqliteCorpusStore):  # type: ignore[no-untyped-def]
        return _store.read

    @pytest.fixture
    def seed(self, _store: SqliteCorpusStore):  # type: ignore[no-untyped-def]
        def factory(n: int) -> list[int]:
            return seed_version(_store, [f"chunk {i}" for i in range(n)])[1]

        return factory


def test_storage_defaults_satisfy_protocols__MST_040(data_home: Path) -> None:
    registry, cfg, record, store = make_env(data_home)
    try:
        defaults = {
            "Registry": registry,
            "CorpusStore": store,
            "OriginalsStore": DirOriginalsStore(store, record.path),
            "JobQueue": SqliteJobQueue(store, cfg),
            "WorkerLease": LeaseImpl(registry, cfg, holder_kind="worker"),
            "Maintenance": MaintenanceImpl(registry, cfg),
            "Migrator": MigratorImpl("corpus"),
            "KeywordIndex": SqliteKeywordIndex(),
            "VectorIndex": SqliteVectorIndex(store, cfg, record.path),
        }
        assert set(defaults) == set(PROTOCOL_NAMES)
        assert set(PENDING_METHODS) <= set(PROTOCOL_NAMES)
        for name, instance in defaults.items():
            protocol = getattr(storage, name)
            assert getattr(protocols, name) is protocol
            assert not isinstance(object(), protocol), name  # the check is not vacuous
            pending = PENDING_METHODS.get(name, frozenset())
            if not pending:
                assert isinstance(instance, protocol), name
                continue
            methods = {method for method, _ in _public_methods(protocol)}
            assert pending < methods, name
            for method in sorted(methods - pending):
                assert callable(getattr(instance, method, None)), f"{name}.{method}"
            # a pending method that now exists must leave the list (Task 18 empties it)
            assert not [m for m in pending if hasattr(instance, m)], name
    finally:
        store.close()
        set_lease_verifier(None)


def test_every_contract_suite_is_bound_to_a_default__MST_040() -> None:
    """A contract module with no `Test...Default` class here would test nothing."""
    bound = {
        base.__name__
        for cls in globals().values()
        if isinstance(cls, type) and cls.__name__.startswith("Test")
        for base in cls.__bases__
        if base.__name__.endswith("Contract")
    }
    assert bound == {f"{n}Contract" for n in PROTOCOL_NAMES}


# --- the shape of the protocols (MST-041, STO-320) ---------------------------------------------

# Dataclasses the storage modules define for results, and the two transaction handles of
# `CorpusStore`. Naming them here means a new return type is added to this list on purpose.
STORAGE_RESULT_TYPES = frozenset(
    {
        "JobRecord",
        "PutResult",
        "OriginalRecord",
        "PurgeReport",
        "AcquireResult",
        "LeaseStatus",
        "CheckReport",
        "CollectReport",
        "Migration",
        # M1 P1 Task 5: the value types of the index protocols (STO-320).
        "KeywordFields",
        "KeywordFilters",
        "SpaceRecord",
        "VectorRow",
        "StoredVector",
        "Coverage",
        "RebuildReport",
        "DeleteSpaceReport",
        "GenerationSweep",
        # M1 P1 Task 22: the moved-object listing of `OriginalsStore.moved_pending` (SR-26).
        "MovedObject",
    }
)
TRANSACTION_HANDLES = frozenset({"ReadTxn", "WriteTxn"})
SCALARS = (str, int, float, bool, bytes, Path, typing.BinaryIO, type(None))
CONTAINERS = (list, set, frozenset, tuple, dict, Iterable, AbstractContextManager)


def _allowed(tp: object) -> bool:
    if tp in SCALARS or tp is Ellipsis:
        return True
    origin = typing.get_origin(tp)
    if origin is typing.Literal:
        return True
    if origin is typing.Union or origin is UnionType or origin in CONTAINERS:
        return all(_allowed(arg) for arg in typing.get_args(tp))
    if isinstance(tp, type):
        if tp.__name__ in TRANSACTION_HANDLES:
            return True
        if dataclasses.is_dataclass(tp):
            if tp.__module__.startswith("retrellysrag.model."):
                return True
            return tp.__module__.startswith("retrellysrag.storage.") and (
                tp.__name__ in STORAGE_RESULT_TYPES
            )
    return False


def _public_methods(protocol: type) -> Iterator[tuple[str, typing.Callable]]:
    for name, member in vars(protocol).items():
        if not name.startswith("_") and inspect.isfunction(member):
            yield name, member


def test_protocol_returns_are_model_dataclasses__MST_041() -> None:
    checked = 0
    for protocol_name in PROTOCOL_NAMES:
        protocol = getattr(protocols, protocol_name)
        for name, method in _public_methods(protocol):
            hints = typing.get_type_hints(method)
            assert "return" in hints, f"{protocol_name}.{name} has no return annotation"
            assert _allowed(hints["return"]), f"{protocol_name}.{name} returns {hints['return']}"
            checked += 1
    assert checked > 40
    # the check itself refuses what it should
    import sqlite3

    assert not _allowed(sqlite3.Row)
    assert not _allowed(sqlite3.Connection)
    assert not _allowed(list[sqlite3.Row])
    assert not _allowed(typing.Any)


def test_protocols_live_in_storage_with_contract_suites__STO_320() -> None:
    assert set(PROTOCOL_NAMES) <= set(storage.__all__)
    for name in PROTOCOL_NAMES:
        protocol = getattr(storage, name)
        assert protocol.__module__ == "retrellysrag.storage.protocols"
        assert getattr(protocol, "_is_runtime_protocol", False), f"{name} is not runtime_checkable"
        module = CONTRACTS / f"{_snake(name)}_contract.py"
        assert module.is_file(), f"no contract suite for {name}"
        assert f"class {name}Contract" in module.read_text(encoding="utf-8")
    # every name in `__all__` resolves (the lazy table has no typo)
    for exported in storage.__all__:
        assert getattr(storage, exported) is not None


# --- the index protocols of M1 (STO-320, MST-041; M1 P1 Task 5) -------------------------------

# They have no default and no contract suite yet: Tasks 16 and 17 move each into
# `PROTOCOL_NAMES` with its default and its suite.
M1_INDEX_PROTOCOLS = ("KeywordIndex", "VectorIndex")
INDEX_VALUE_TYPES = (
    "KeywordFields",
    "KeywordFilters",
    "SpaceRecord",
    "VectorRow",
    "StoredVector",
    "Coverage",
    "RebuildReport",
    "DeleteSpaceReport",
    "GenerationSweep",
)
VECTOR_INDEX_M1_METHODS = frozenset(
    {
        "ensure_space",
        "add",
        "find_vector",
        "copy_vector",
        "get_vectors",
        "orphan",
        "wanting",
        "coverage",
        "publish",
        "tombstone",
        "search_dense",
        "rebuild",
        "delete_space",
        "tombstone_stale",
        "sweep_leftovers",
    }
)
VECTOR_INDEX_M3_METHODS = frozenset(
    {"build_beside", "activate_space", "reopen_space", "abort_build"}
)
KEYWORD_INDEX_METHODS = frozenset(
    {"add", "remove", "search", "trigram_search", "count", "available"}
)


def test_index_protocols_exported_and_runtime_checkable__STO_320() -> None:
    for name in M1_INDEX_PROTOCOLS:
        assert name in storage.__all__, name
        protocol = getattr(storage, name)
        assert protocol is getattr(protocols, name)
        assert protocol.__module__ == "retrellysrag.storage.protocols"
        assert getattr(protocol, "_is_runtime_protocol", False), f"{name} is not runtime_checkable"
        assert not isinstance(object(), protocol), name
        # each has its default and contract suite (Tasks 16 and 17)
        assert name in storage.PROTOCOLS, name
    for name in (*INDEX_VALUE_TYPES, "KeywordTable"):
        assert name in storage.__all__, name
        assert getattr(storage, name) is getattr(protocols, name), name
    for name in INDEX_VALUE_TYPES:
        cls = getattr(protocols, name)
        assert dataclasses.is_dataclass(cls), name
        assert cls.__dataclass_params__.frozen, name  # type: ignore[attr-defined]
    assert typing.get_args(protocols.KeywordTable) == ("live", "rebuild")

    vector = {name for name, _ in _public_methods(protocols.VectorIndex)}
    assert vector == VECTOR_INDEX_M1_METHODS
    assert not vector & VECTOR_INDEX_M3_METHODS  # M3 methods are absent (MOD-152)
    keyword = {name for name, _ in _public_methods(protocols.KeywordIndex)}
    assert keyword == KEYWORD_INDEX_METHODS
    # KeywordIndex.search and VectorIndex.search_dense take `notices` (SR-15, STO-120).
    for protocol, method in (
        (protocols.KeywordIndex, "search"),
        (protocols.VectorIndex, "search_dense"),
    ):
        parameter = inspect.signature(getattr(protocol, method)).parameters["notices"]
        assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
        assert parameter.default is None
    hints = typing.get_type_hints(protocols.VectorIndex.sweep_leftovers)
    assert hints["return"] is protocols.GenerationSweep

    # A class with the methods is an instance; one missing a method is not.
    # (a separate class for each case: the ABC machinery caches a class's result)
    def stub(methods: frozenset[str]) -> object:
        return type("Stub", (), {m: lambda self, *a, **k: None for m in methods})()

    assert isinstance(stub(KEYWORD_INDEX_METHODS), protocols.KeywordIndex)
    assert not isinstance(stub(KEYWORD_INDEX_METHODS - {"available"}), protocols.KeywordIndex)
    assert isinstance(stub(VECTOR_INDEX_M1_METHODS), protocols.VectorIndex)
    assert not isinstance(
        stub(VECTOR_INDEX_M1_METHODS - {"sweep_leftovers"}), protocols.VectorIndex
    )


FORBIDDEN_TYPE_MODULES = ("numpy", "sqlite3", "_sqlite3")


def _forbidden_types(tp: object) -> list[str]:
    """Types reachable from an annotation (through unions, containers, callables and literals)
    whose module is NumPy's or SQLite's."""
    if isinstance(tp, list):  # the parameter list of a `Callable`
        return [bad for arg in tp for bad in _forbidden_types(arg)]
    origin = typing.get_origin(tp)
    if origin is typing.Literal:
        return []
    found: list[str] = []
    if origin is not None:
        found += _forbidden_types(origin)
        for arg in typing.get_args(tp):
            if arg is not Ellipsis:
                found += _forbidden_types(arg)
        return found
    module = getattr(tp, "__module__", "") or ""
    if module.split(".")[0] in FORBIDDEN_TYPE_MODULES:
        found.append(f"{module}.{getattr(tp, '__qualname__', tp)}")
    return found


def test_protocol_annotations_name_no_numpy_or_sqlite3_type__MST_041__STO_320() -> None:
    checked = 0
    for protocol_name in dict.fromkeys((*PROTOCOL_NAMES, *M1_INDEX_PROTOCOLS)):
        protocol = getattr(protocols, protocol_name)
        for name, method in _public_methods(protocol):
            hints = typing.get_type_hints(method)  # every annotation resolves
            parameters = set(inspect.signature(method).parameters) - {"self"}
            assert parameters <= set(hints), f"{protocol_name}.{name} has an unannotated parameter"
            assert "return" in hints, f"{protocol_name}.{name} has no return annotation"
            for label, hint in hints.items():
                assert _forbidden_types(hint) == [], f"{protocol_name}.{name} {label}: {hint}"
            checked += 1
    assert checked > 60
    # the module imports neither
    tree = ast.parse(Path(protocols.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots = {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            roots = {(node.module or "").split(".")[0]}
        else:
            continue
        assert not roots & set(FORBIDDEN_TYPE_MODULES), roots
    # the checker refuses what it should
    import sqlite3

    planted = type("ndarray", (), {"__module__": "numpy"})
    assert _forbidden_types(planted)
    assert _forbidden_types(list[planted] | None)  # type: ignore[valid-type]
    assert _forbidden_types(typing.Callable[[planted], None])  # type: ignore[valid-type]
    assert _forbidden_types(sqlite3.Row)
    assert _forbidden_types(dict[str, sqlite3.Connection])
    assert _forbidden_types(typing.Literal["numpy"]) == []
    assert _forbidden_types(bytes) == []


def test_index_protocol_returns_are_allowed_types__MST_041() -> None:
    checked = 0
    for protocol_name in M1_INDEX_PROTOCOLS:
        protocol = getattr(protocols, protocol_name)
        for name, method in _public_methods(protocol):
            hints = typing.get_type_hints(method)
            assert "return" in hints, f"{protocol_name}.{name} has no return annotation"
            assert _allowed(hints["return"]), f"{protocol_name}.{name} returns {hints['return']}"
            checked += 1
    assert checked == len(KEYWORD_INDEX_METHODS) + len(VECTOR_INDEX_M1_METHODS)
    # a storage dataclass not named in STORAGE_RESULT_TYPES is refused
    planted = dataclasses.make_dataclass("Unlisted", [("x", int)], frozen=True)
    planted.__module__ = "retrellysrag.storage.protocols"
    assert not _allowed(planted)
    assert _allowed(protocols.Coverage)


def _snake(name: str) -> str:
    out = ""
    for char in name:
        out += ("_" if char.isupper() and out else "") + char.lower()
    return out


def test_importing_storage_is_cheap_and_cycle_free__MST_040() -> None:
    """Nothing opens or loads until a name is used, and any submodule imports first."""
    cheap = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, retrellysrag.storage as s;"
            "assert 'sqlite3' not in sys.modules, 'sqlite3 loaded';"
            "assert 'retrellysrag.storage.registry' not in sys.modules;"
            "s.Registry; assert 'retrellysrag.storage.protocols' in sys.modules",
        ],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=60,
    )
    assert cheap.returncode == 0, cheap.stderr
    for module in (
        "protocols",
        "registry",
        "corpus",
        "originals",
        "jobs",
        "lease",
        "maintenance",
        "migrate",
        "copy",
        "limits",
        "codes",
        "keyword",
        "embeddings",
    ):
        first = subprocess.run(
            [sys.executable, "-c", f"import retrellysrag.storage.{module}"],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            timeout=60,
        )
        assert first.returncode == 0, f"{module}: {first.stderr}"


# --- only storage opens databases (STO-004) ----------------------------------------------------

BANNED_MODULES = frozenset({"sqlite3", "_sqlite3", "mmap", "apsw", "aiosqlite"})
PROTECTED_PARTS = frozenset({"corpora", "originals", "corpus.db"})
OPENERS = frozenset(
    {
        "open", "read_bytes", "read_text", "write_bytes", "write_text", "iterdir", "glob",
        "rglob", "scandir", "listdir", "unlink", "rmtree", "join", "mkdir", "touch", "stat",
    }
)  # fmt: skip


def _protected_constants(node: ast.AST) -> bool:
    return any(
        isinstance(n, ast.Constant)
        and isinstance(n.value, str)
        and any(part == n.value or n.value.startswith(part + "/") for part in PROTECTED_PARTS)
        for n in ast.walk(node)
    )


def scan_source(source: str) -> list[str]:
    """What STO-004 forbids outside `storage`: a database or mapping module imported, or a path
    under `corpora/` or `originals/` built or opened."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in BANNED_MODULES or alias.name == "numpy.memmap":
                    found.append(f"import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root in BANNED_MODULES:
                found.append(f"from {node.module} import ...")
            if root == "numpy" and any(a.name == "memmap" for a in node.names):
                found.append("from numpy import memmap")
        elif isinstance(node, ast.Attribute) and node.attr == "memmap":
            found.append("numpy memmap")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            if _protected_constants(node):
                found.append("path built under a storage directory")
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if name in OPENERS and _protected_constants(node):
                found.append(f"{name}() on a storage path")
    return found


def test_only_storage_opens_databases__STO_004() -> None:
    offenders: dict[str, list[str]] = {}
    scanned = 0
    for path in sorted(SRC.rglob("*.py")):
        relative = path.relative_to(SRC)
        if relative.parts[0] == "storage":
            continue
        scanned += 1
        found = scan_source(path.read_text(encoding="utf-8"))
        if found:
            offenders[relative.as_posix()] = found
    assert scanned > 10
    assert offenders == {}, "only retrellysrag.storage may open databases or storage paths"


def test_the_storage_scan_finds_what_it_forbids__STO_004() -> None:
    assert scan_source("import sqlite3") == ["import sqlite3"]
    assert scan_source("from mmap import mmap")
    assert scan_source("import numpy as np\nx = np.memmap('f')")
    assert scan_source("from numpy import memmap")
    assert scan_source("p = home / 'corpora' / cid")
    assert scan_source("open(os.path.join(home, 'corpora', cid, 'corpus.db'))")
    assert scan_source("Path(x).joinpath('a').read_bytes() if 0 else (d / 'originals/ab')")
    assert scan_source("import json\nvalue = 'corpora are listed here'") == []
    assert scan_source("p = home / 'config.toml'") == []
