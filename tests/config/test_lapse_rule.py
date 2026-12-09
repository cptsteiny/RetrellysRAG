"""The lapse-time rule of spec 02 section 20 (STO-199), a cross-key rule of the configuration
registry (spec 12 CFG-103): `data.worker.lapse_s` is at least 3 times `data.worker.heartbeat_s`
on the effective values. Defaults are 10 and 60."""

from __future__ import annotations

from pathlib import Path

import pytest

from retrellysrag.config.registry import default_registry
from retrellysrag.config.service import ConfigService
from retrellysrag.model.errors import RagError
from retrellysrag.model.notices import NoticeLog
from tests.support import timing
from tests.support.config_fixtures import config_test_registry, write_config

HB = "data.worker.heartbeat_s"
LAPSE = "data.worker.lapse_s"

# The values of these tests come from the rule (lapse at least `FACTOR` heartbeats) and from the
# production defaults, which the registry holds; the test timings and the named invalid values
# come from `tests/support/timing.py` (RDM-224).
FACTOR = timing.LAPSE_FACTOR
D_HB = int(default_registry().lookup(HB).default)  # type: ignore[union-attr,arg-type]
D_LAPSE = int(default_registry().lookup(LAPSE).default)  # type: ignore[union-attr,arg-type]
BAD_LAPSE = timing.lapse_below_rule(D_HB)  # refused alone against the default heartbeat
BAD_HB = timing.heartbeat_above_rule(D_LAPSE)  # refused alone against the default lapse
EDGE_LAPSE = FACTOR * D_HB  # exactly the rule against the default heartbeat
# A stored pair that breaks the rule, each of whose values passes against the other's default.
STORED_HB = FACTOR * D_HB
STORED_LAPSE = timing.lapse_below_rule(STORED_HB)
REPAIRED_LAPSE = FACTOR * STORED_HB  # a lapse that repairs the stored pair
REPAIRED_HB = STORED_LAPSE // FACTOR  # a heartbeat that repairs it


def _toml(heartbeat: int | None = None, lapse: int | None = None) -> str:
    lines = ["[data.worker]"]
    if heartbeat is not None:
        lines.append(f"heartbeat_s = {heartbeat}")
    if lapse is not None:
        lines.append(f"lapse_s = {lapse}")
    return "\n".join(lines) + "\n"


def _svc(data_home: Path) -> ConfigService:
    data_home.mkdir(parents=True, exist_ok=True)
    return ConfigService(data_home / "config.toml", default_registry(), NoticeLog())


def _refused(svc: ConfigService, key: str, value: int) -> RagError:
    with pytest.raises(RagError) as info:
        svc.write_user(key, value, actor="t")
    return info.value


def test_write_breaking_the_rule_refused__STO_199(data_home: Path) -> None:
    svc = _svc(data_home)
    path = data_home / "config.toml"
    # Either key written alone against the defaults (10, 60): refused, nothing written.
    for key, value in ((LAPSE, BAD_LAPSE), (HB, BAD_HB)):
        err = _refused(svc, key, value)
        assert err.code == "CFG_VALUE_INVALID" and err.retryable is False
        assert "STO-199" in str((err.detail or {})["expected"])
        assert not path.exists()
    assert svc.snapshot().get(LAPSE) == D_LAPSE and svc.snapshot().get(HB) == D_HB
    # The boundary is allowed: exactly 3 times.
    svc.write_user(LAPSE, EDGE_LAPSE, actor="t")
    assert svc.snapshot().get(LAPSE) == EDGE_LAPSE
    # A valid pair, written heartbeat first, is accepted (the test timings of the worker tests).
    svc.write_user(HB, timing.HEARTBEAT_S, actor="t")
    svc.write_user(LAPSE, timing.LAPSE_S, actor="t")
    snap = svc.snapshot()
    assert (snap.get(HB), snap.get(LAPSE)) == (timing.HEARTBEAT_S, timing.LAPSE_S)
    # Against the stored pair, each side is checked on the value the write would produce.
    before = path.read_bytes()
    heartbeat_too_slow = timing.heartbeat_above_rule(timing.LAPSE_S)
    lapse_too_short = timing.lapse_below_rule(timing.HEARTBEAT_S)
    assert _refused(svc, HB, heartbeat_too_slow).code == "CFG_VALUE_INVALID"
    assert _refused(svc, LAPSE, lapse_too_short).code == "CFG_VALUE_INVALID"
    assert path.read_bytes() == before


def test_registry_validate_reads_the_view__STO_199() -> None:
    class View:
        def __init__(self, values: dict[str, object]) -> None:
            self.values = values

        def get(self, key: str) -> object:
            return self.values.get(key)

    for reg in (default_registry(), config_test_registry()):
        beat, lapse = timing.HEARTBEAT_S, timing.LAPSE_S
        view = View({HB: beat, LAPSE: lapse})
        assert reg.validate(LAPSE, lapse, "user", view=view) == lapse
        assert reg.validate(HB, beat, "user", view=view) == beat
        with pytest.raises(RagError) as info:
            reg.validate(LAPSE, timing.lapse_below_rule(beat), "user", view=view)
        assert info.value.code == "CFG_VALUE_INVALID"
        with pytest.raises(RagError) as info:
            reg.validate(HB, timing.heartbeat_above_rule(lapse), "user", view=view)
        assert info.value.code == "CFG_VALUE_INVALID"
        # Without a view the defaults stand in: the default lapse allows a heartbeat of at most
        # a third of it.
        assert reg.validate(HB, D_LAPSE // FACTOR, "user") == D_LAPSE // FACTOR
        with pytest.raises(RagError):
            reg.validate(HB, BAD_HB, "user")


@pytest.mark.parametrize(
    ("text", "ignored"),
    [
        # Both set and the pair breaks: both are ignored, including the lapse value that would
        # pass against the default heartbeat on its own (a lapse of 5 default heartbeats against
        # a heartbeat of 2 default heartbeats).
        (_toml(2 * D_HB, 5 * D_HB), {HB, LAPSE}),
        (_toml(FACTOR * D_HB, D_LAPSE), {HB, LAPSE}),
        # Only one key set in the layer: only that key is ignored; the other was not set there.
        (_toml(lapse=BAD_LAPSE), {LAPSE}),
        (_toml(heartbeat=BAD_HB), {HB}),
    ],
)
def test_load_breaking_pair_ignores_both__STO_199(
    data_home: Path, text: str, ignored: set[str]
) -> None:
    write_config(data_home, text + "[data.jobs]\nretention_days = 7\n")
    svc = _svc(data_home)
    snap = svc.snapshot()
    # The layer below (the defaults) supplies both; the unrelated key is applied.
    assert (snap.get(HB), snap.get(LAPSE)) == (D_HB, D_LAPSE)
    assert snap.source(HB) == "default" and snap.source(LAPSE) == "default"
    assert snap.get("data.jobs.retention_days") == 7
    found = {(i.key, i.layer, i.reason) for i in snap.user_layer.ignored}
    assert found == {(k, "user", "invalid_value") for k in ignored}
    notices = svc.pending_notices()
    assert sorted(n.message for n in notices) == sorted(
        f"The setting {k} in the user layer was ignored (invalid_value)." for k in ignored
    )
    assert {n.code for n in notices} == {"CFG_KEY_IGNORED"}


def test_load_valid_pair_applied__STO_199(data_home: Path) -> None:
    write_config(data_home, _toml(timing.HEARTBEAT_S, timing.LAPSE_S))
    svc = _svc(data_home)
    snap = svc.snapshot()
    assert (snap.get(HB), snap.get(LAPSE)) == (timing.HEARTBEAT_S, timing.LAPSE_S)
    assert snap.user_layer.ignored == ()
    assert svc.pending_notices() == []


def test_write_whose_result_breaks_the_pair_refused__STO_199(data_home: Path) -> None:
    """The stored pair is ignored at load (the defaults are effective). Writing a lapse that
    passes against the effective default heartbeat, but whose file would hold the stored heartbeat
    with it, whose pair is ignored again: the write would not take effect, so it is refused."""
    path = write_config(data_home, _toml(STORED_HB, STORED_LAPSE))
    before = path.read_bytes()
    svc = _svc(data_home)
    err = _refused(svc, LAPSE, EDGE_LAPSE + 1)  # passes the default heartbeat, not the stored
    assert err.code == "CFG_VALUE_INVALID"
    assert path.read_bytes() == before
    # Writing a lapse time that repairs the stored pair is accepted and applies both.
    svc.write_user(LAPSE, REPAIRED_LAPSE, actor="t")
    snap = svc.snapshot()
    assert (snap.get(HB), snap.get(LAPSE)) == (STORED_HB, REPAIRED_LAPSE)


def test_unset_that_would_break_the_rule_refused__STO_199__CFG_120(data_home: Path) -> None:
    # Every writer validates (CFG-120): an unset that leaves the pair broken is refused too.
    svc = _svc(data_home)
    svc.write_user(LAPSE, REPAIRED_LAPSE, actor="cli")
    svc.write_user(HB, STORED_HB, actor="cli")
    before = (data_home / "config.toml").read_bytes()
    with pytest.raises(RagError) as info:
        svc.unset_user(LAPSE, actor="cli")  # the default lapse is below 3 x the stored heartbeat
    assert info.value.code == "CFG_VALUE_INVALID"
    assert (data_home / "config.toml").read_bytes() == before
    svc.unset_user(HB, actor="cli")  # the default heartbeat: the rule holds again


def test_write_that_repairs_a_stored_broken_pair_accepted__STO_199__CFG_103(
    data_home: Path,
) -> None:
    """Review S2-F3: the rule is checked on the values the write would produce (CFG-103). The
    stored pair is broken and ignored at load; writing a heartbeat that fits the stored lapse
    produces a pair that holds, so it is accepted and both apply."""
    write_config(data_home, _toml(STORED_HB, STORED_LAPSE))
    svc = _svc(data_home)
    svc.write_user(HB, REPAIRED_HB, actor="t")
    snap = svc.snapshot()
    assert (snap.get(HB), snap.get(LAPSE)) == (REPAIRED_HB, STORED_LAPSE)
    assert snap.user_layer.ignored == ()


def test_unset_checked_again_under_the_lock__STO_199__CFG_120(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review S2-F2: another process writes a heartbeat between the unset's first check and the
    lock. The unset of the lapse would leave that heartbeat against the default lapse, which is
    too short, so it is refused under the lock and the other process's write stays in effect."""
    import retrellysrag.config.service as service_mod

    svc = _svc(data_home)
    svc.write_user(LAPSE, REPAIRED_LAPSE, actor="cli")
    path = data_home / "config.toml"
    real_lock_for = service_mod.lock_for

    class Racing:
        def __init__(self, inner: object) -> None:
            self.inner = inner

        def acquire(self, timeout: float) -> bool:
            path.write_text(_toml(STORED_HB, REPAIRED_LAPSE), encoding="utf-8")
            return self.inner.acquire(timeout)  # type: ignore[attr-defined]

        def release(self) -> None:
            self.inner.release()  # type: ignore[attr-defined]

    monkeypatch.setattr(service_mod, "lock_for", lambda p: Racing(real_lock_for(p)))
    with pytest.raises(RagError) as info:
        svc.unset_user(LAPSE, actor="cli")
    assert info.value.code == "CFG_VALUE_INVALID"
    monkeypatch.undo()
    snap = _svc(data_home).snapshot()
    assert (snap.get(HB), snap.get(LAPSE)) == (STORED_HB, REPAIRED_LAPSE)
