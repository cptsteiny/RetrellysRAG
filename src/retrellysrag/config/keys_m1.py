"""The keys that phase P1 of milestone M1 reads (spec 12 sections 5.1 to 5.3, CFG-060, CFG-061).

A key enters the registry in the milestone of the subsystem that reads it (spec 12 section 13).
These are the keys P1's storage and record tasks read that M0 does not register: the keyword and
vector keys of spec 02 section 20, its two `hardware` keys, `data.worker.max_busy_s` (STO-347),
and the history keys of spec 01 section 14. Defaults are `[CAL]` as their owner rows mark them;
ranges follow CFG-102 (counts and sizes at least 0, `_pct` from 0 to 100), except where the
owner states a narrower one (`data.worker.max_busy_s`, at least 1).
"""

from __future__ import annotations

from retrellysrag.config.keys import KeyType
from retrellysrag.config.registry import Derived, KeyClass, KeySpec, Layer, TakesEffect

_USER: frozenset[Layer] = frozenset({"default", "user"})
_USER_CORPUS: frozenset[Layer] = frozenset({"default", "user", "corpus"})
_SPEC_02 = "spec 02 section 20; spec 12 section 5.1"
_SPEC_02_HARDWARE = "spec 02 section 20; spec 12 section 5.2"
_SPEC_01 = "spec 01 section 14; spec 12 section 5.3"

# Spec 02 section 20: "0 (automatic: physical cores, at most 4) [CAL]". The value 0 stands for
# automatic; the entry points that start vector search (P6) turn it into a thread count before
# NumPy is first imported, so the registry's derived rule returns 0 itself.
SEARCH_THREADS_RULE = "0 (automatic: physical cores, at most 4)"


def _key(
    key: str,
    type_: KeyType,
    default: object,
    *,
    takes_effect: TakesEffect,
    owner: str,
    layers: frozenset[Layer] = _USER,
    klass: KeyClass = "A",
    aq: bool = False,
    **kw: object,
) -> KeySpec:
    numeric = isinstance(default, int | float | Derived) and not isinstance(default, bool)
    return KeySpec(
        key=key,
        type=type_,
        default=default,
        basis="CAL" if numeric else "none",
        layers=layers,
        klass=klass,
        aq=aq,
        takes_effect=takes_effect,
        owner=owner,
        **kw,  # type: ignore[arg-type]
    )


def _count(key: str, default: int | Derived, **kw: object) -> KeySpec:
    # CFG-102: counts, sizes and durations are at least 0; `_pct` integers are 0 to 100.
    maximum = 100 if key.endswith("_pct") else None
    return _key(key, "int", default, minimum=0, maximum=maximum, **kw)  # type: ignore[arg-type]


M1_SPECS: tuple[KeySpec, ...] = (
    # spec 01 section 14 (DAT-074, DAT-076): user and corpus keys, written by corpus_configure.
    _key(
        "ingest.history.searchable",
        "bool",
        False,
        takes_effect="job",
        owner=_SPEC_01,
        layers=_USER_CORPUS,
        klass="B",
        aq=True,
    ),
    _count(
        "ingest.history.retention_versions",
        3,
        takes_effect="job",
        owner=_SPEC_01,
        layers=_USER_CORPUS,
        klass="B",
    ),
    _count(
        "ingest.history.retention_days",
        365,
        takes_effect="job",
        owner=_SPEC_01,
        layers=_USER_CORPUS,
        klass="B",
    ),
    # spec 02 section 20: the keyword index (STO-091, STO-094, STO-097, STO-283).
    _key("data.keyword.split_identifiers", "bool", True, takes_effect="job", owner=_SPEC_02),
    _key("data.keyword.trigram", "bool", False, takes_effect="job", owner=_SPEC_02),
    _count("data.keyword.rebuild_batch_ids", 10000, takes_effect="job", owner=_SPEC_02),
    # spec 02 section 20: embeddings and vector files (STO-100 to STO-123).
    _key(
        "data.vectors.db_dtype",
        "enum",
        "float16",
        takes_effect="job",
        owner=_SPEC_02,
        enum=("float16", "float32"),
    ),
    _count("data.vectors.headroom_pct", 10, takes_effect="job", owner=_SPEC_02),
    _count("data.vectors.compact_tombstone_pct", 20, takes_effect="job", owner=_SPEC_02),
    _count("data.vectors.search_block_rows", 65536, takes_effect="job", owner=_SPEC_02),
    _count("data.vectors.delta_max_rows", 50000, takes_effect="job", owner=_SPEC_02),
    _count("data.vectors.rebuild_batch_rows", 50000, takes_effect="job", owner=_SPEC_02),
    _count("data.vectors.reuse_grace_hours", 24, takes_effect="job", owner=_SPEC_02),
    _count("data.vectors.sqlite_scan_rows", 20000, takes_effect="job", owner=_SPEC_02),
    # spec 02 section 20: the two hardware keys of vector search (STO-123; CFG-014's derived
    # default for `search_threads`).
    _count(
        "hardware.search_threads",
        Derived(SEARCH_THREADS_RULE, lambda ctx: 0),
        takes_effect="restart",
        owner=_SPEC_02_HARDWARE,
    ),
    _count("hardware.max_open_vector_files", 16, takes_effect="restart", owner=_SPEC_02_HARDWARE),
    # spec 02 section 20: the busy cap of a job (STO-347, D-110); the owner's range is at least
    # 1, narrower than CFG-102's. Read when the worker loop starts.
    _key(
        "data.worker.max_busy_s",
        "int",
        3600,
        takes_effect="restart",
        owner=_SPEC_02,
        minimum=1,
    ),
)
