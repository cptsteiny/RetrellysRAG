"""The keys of milestone M0 (spec 12 section 5.1, spec 02 section 20, CFG-060, CFG-061).

A key enters the registry in the milestone of the subsystem that reads it (spec 12 section
13). These are the `data.*` keys of spec 02's M0 parts. Every one is user-level (`U`), class
`A`, and `Aq` is `n`, except `data.home` (class `L`). Defaults are `[CAL]` unless the row says
`[LIT]`.
"""

from __future__ import annotations

from retrellysrag.config.keys import KeyType
from retrellysrag.config.registry import CrossKeyRule, Derived, EffectiveView, KeySpec, TakesEffect

_USER = frozenset({"default", "user"})
_SPEC_02 = "spec 02 section 20; spec 12 section 5.1"

LAPSE_HEARTBEAT_FACTOR = 3  # STO-199 [CAL]


def _lapse_covers_heartbeats(view: EffectiveView) -> bool:
    """STO-199: `data.worker.lapse_s` is at least 3 times `data.worker.heartbeat_s`."""
    heartbeat = view.get("data.worker.heartbeat_s")
    lapse = view.get("data.worker.lapse_s")
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (heartbeat, lapse)):
        return True  # a value that is not a count is refused by its own key's check
    return lapse >= LAPSE_HEARTBEAT_FACTOR * heartbeat  # type: ignore[operator]


LAPSE_RULE = CrossKeyRule(
    keys=("data.worker.heartbeat_s", "data.worker.lapse_s"),
    holds=_lapse_covers_heartbeats,
    expected=(
        f"data.worker.lapse_s at least {LAPSE_HEARTBEAT_FACTOR} times "
        "data.worker.heartbeat_s (STO-199)"
    ),
    owner="STO-199",
)


def _key(
    key: str,
    type_: KeyType,
    default: object,
    *,
    lit: bool = False,
    takes_effect: TakesEffect = "call",
    klass: str = "A",
    **kw: object,
) -> KeySpec:
    numeric = isinstance(default, int | float) and not isinstance(default, bool)
    basis = ("LIT" if lit else "CAL") if numeric else "none"
    return KeySpec(
        key=key,
        type=type_,
        default=default,
        basis=basis,
        layers=_USER,
        klass=klass,  # type: ignore[arg-type]
        aq=False,
        takes_effect=takes_effect,
        owner=_SPEC_02,
        **kw,  # type: ignore[arg-type]
    )


def _count(key: str, default: int, *, takes_effect: TakesEffect = "call", **kw: object) -> KeySpec:
    # CFG-102: counts, sizes and durations are finite and at least 0.
    return _key(key, "int", default, takes_effect=takes_effect, minimum=0, **kw)


M0_SPECS: tuple[KeySpec, ...] = (
    # `data.home` is read only from the config.toml at the default location (CFG-053). The
    # platform default is the storage subsystem's (STO-010); config does not import storage,
    # so the derived rule returns None and the data-home resolver supplies the path.
    _key(
        "data.home",
        "text",
        Derived("platform default (STO-010)", lambda ctx: None),
        klass="L",
    ),
    _key("data.allow_unsafe_paths", "bool", False),
    _key(
        "data.sqlite.synchronous",
        "enum",
        "NORMAL",
        takes_effect="connection",
        enum=("NORMAL", "FULL"),
    ),
    _count("data.sqlite.busy_timeout_ms", 30000, takes_effect="connection", lit=True),
    _key(
        "data.sqlite.read_txn_max_s",
        "number",
        2,
        takes_effect="connection",
        minimum=0,
    ),
    _count("data.sqlite.wal_truncate_bytes", 268435456, takes_effect="connection"),
    # zlib levels run 0 to 9.
    _key(
        "data.text.compression_level",
        "int",
        6,
        takes_effect="job",
        minimum=0,
        maximum=9,
    ),
    _count("data.tmp.max_age_hours", 24),
    _count("data.worker.heartbeat_s", 10, takes_effect="restart", rules=(LAPSE_RULE,)),
    _count("data.worker.lapse_s", 60, takes_effect="restart", rules=(LAPSE_RULE,)),
    _count("data.worker.election_poll_s", 30, takes_effect="restart"),
    _count("data.worker.max_running_jobs", 1, takes_effect="restart"),
    _count("data.worker.max_cpu_heavy_jobs", 1, takes_effect="restart"),
    _count("data.worker.max_crash_resumes", 3, takes_effect="restart"),
    _count("data.jobs.retention_days", 30),
    _count("data.migrations.keep_backups", 2),
    _key("data.check.sample_pct", "int", 5, minimum=0, maximum=100),
    _count("data.querylog.busy_timeout_ms", 250, takes_effect="connection"),
)
