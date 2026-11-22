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
from tests.support.config_fixtures import config_test_registry, write_config

HB = "data.worker.heartbeat_s"
LAPSE = "data.worker.lapse_s"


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
    for key, value in ((LAPSE, 29), (HB, 21)):
        err = _refused(svc, key, value)
        assert err.code == "CFG_VALUE_INVALID" and err.retryable is False
        assert "STO-199" in str((err.detail or {})["expected"])
        assert not path.exists()
    assert svc.snapshot().get(LAPSE) == 60 and svc.snapshot().get(HB) == 10
    # The boundary is allowed: exactly 3 times.
    svc.write_user(LAPSE, 30, actor="t")
    assert svc.snapshot().get(LAPSE) == 30
    # A valid pair, written heartbeat first, is accepted (the worker tests' 1 and 3).
    svc.write_user(HB, 1, actor="t")
    svc.write_user(LAPSE, 3, actor="t")
    snap = svc.snapshot()
    assert (snap.get(HB), snap.get(LAPSE)) == (1, 3)
    # Against the stored pair, each side is checked on the value the write would produce.
    before = path.read_bytes()
    assert _refused(svc, HB, 2).code == "CFG_VALUE_INVALID"
    assert _refused(svc, LAPSE, 2).code == "CFG_VALUE_INVALID"
    assert path.read_bytes() == before


def test_registry_validate_reads_the_view__STO_199() -> None:
    class View:
        def __init__(self, values: dict[str, object]) -> None:
            self.values = values

        def get(self, key: str) -> object:
            return self.values.get(key)

    for reg in (default_registry(), config_test_registry()):
        view = View({HB: 5, LAPSE: 15})
        assert reg.validate(LAPSE, 15, "user", view=view) == 15
        assert reg.validate(HB, 5, "user", view=view) == 5
        with pytest.raises(RagError) as info:
            reg.validate(LAPSE, 14, "user", view=view)
        assert info.value.code == "CFG_VALUE_INVALID"
        with pytest.raises(RagError) as info:
            reg.validate(HB, 6, "user", view=view)
        assert info.value.code == "CFG_VALUE_INVALID"
        # Without a view the defaults stand in: lapse 60 needs heartbeat at most 20.
        assert reg.validate(HB, 20, "user") == 20
        with pytest.raises(RagError):
            reg.validate(HB, 21, "user")


@pytest.mark.parametrize(
    ("text", "ignored"),
    [
        # Both set and the pair breaks: both are ignored, including the lapse value that would
        # pass against the default heartbeat on its own (50 >= 3 * 10).
        ("[data.worker]\nheartbeat_s = 20\nlapse_s = 50\n", {HB, LAPSE}),
        ("[data.worker]\nheartbeat_s = 30\nlapse_s = 60\n", {HB, LAPSE}),
        # Only one key set in the layer: only that key is ignored; the other was not set there.
        ("[data.worker]\nlapse_s = 20\n", {LAPSE}),
        ("[data.worker]\nheartbeat_s = 25\n", {HB}),
    ],
)
def test_load_breaking_pair_ignores_both__STO_199(
    data_home: Path, text: str, ignored: set[str]
) -> None:
    write_config(data_home, text + "[data.jobs]\nretention_days = 7\n")
    svc = _svc(data_home)
    snap = svc.snapshot()
    # The layer below (the defaults) supplies both; the unrelated key is applied.
    assert (snap.get(HB), snap.get(LAPSE)) == (10, 60)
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
    write_config(data_home, "[data.worker]\nheartbeat_s = 1\nlapse_s = 3\n")
    svc = _svc(data_home)
    snap = svc.snapshot()
    assert (snap.get(HB), snap.get(LAPSE)) == (1, 3)
    assert snap.user_layer.ignored == ()
    assert svc.pending_notices() == []


def test_write_whose_result_breaks_the_pair_refused__STO_199(data_home: Path) -> None:
    """The stored pair 30 and 80 is ignored at load (effective 10 and 60). Writing lapse 35
    passes against the effective heartbeat 10, but the file it would produce holds 30 and 35,
    whose pair is ignored again: the write would not take effect, so it is refused."""
    path = write_config(data_home, "[data.worker]\nheartbeat_s = 30\nlapse_s = 80\n")
    before = path.read_bytes()
    svc = _svc(data_home)
    err = _refused(svc, LAPSE, 35)
    assert err.code == "CFG_VALUE_INVALID"
    assert path.read_bytes() == before
    # Writing a lapse time that repairs the stored pair is accepted and applies both.
    svc.write_user(LAPSE, 90, actor="t")
    snap = svc.snapshot()
    assert (snap.get(HB), snap.get(LAPSE)) == (30, 90)


def test_unset_that_would_break_the_rule_refused__STO_199__CFG_120(data_home: Path) -> None:
    # Every writer validates (CFG-120): an unset that leaves the pair broken is refused too.
    svc = _svc(data_home)
    svc.write_user("data.worker.lapse_s", 90, actor="cli")
    svc.write_user("data.worker.heartbeat_s", 30, actor="cli")
    before = (data_home / "config.toml").read_bytes()
    with pytest.raises(RagError) as info:
        svc.unset_user("data.worker.lapse_s", actor="cli")  # default 60 < 3 x 30
    assert info.value.code == "CFG_VALUE_INVALID"
    assert (data_home / "config.toml").read_bytes() == before
    svc.unset_user("data.worker.heartbeat_s", actor="cli")  # default 10: 90 >= 30, fine


def test_write_that_repairs_a_stored_broken_pair_accepted__STO_199__CFG_103(
    data_home: Path,
) -> None:
    """Review S2-F3: the rule is checked on the values the write would produce (CFG-103). The
    stored 30 and 80 is broken and ignored at load; writing heartbeat 25 produces 25 and 80,
    which holds (80 >= 75), so it is accepted and both apply."""
    write_config(data_home, "[data.worker]\nheartbeat_s = 30\nlapse_s = 80\n")
    svc = _svc(data_home)
    svc.write_user(HB, 25, actor="t")
    snap = svc.snapshot()
    assert (snap.get(HB), snap.get(LAPSE)) == (25, 80)
    assert snap.user_layer.ignored == ()


def test_unset_checked_again_under_the_lock__STO_199__CFG_120(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review S2-F2: another process writes heartbeat 30 between the unset's first check and
    the lock. The unset of lapse 90 would leave 30 against the default 60, so it is refused
    under the lock and the other process's write stays in effect."""
    import retrellysrag.config.service as service_mod

    svc = _svc(data_home)
    svc.write_user(LAPSE, 90, actor="cli")
    path = data_home / "config.toml"
    real_lock_for = service_mod.lock_for

    class Racing:
        def __init__(self, inner: object) -> None:
            self.inner = inner

        def acquire(self, timeout: float) -> bool:
            path.write_text("[data.worker]\nlapse_s = 90\nheartbeat_s = 30\n", encoding="utf-8")
            return self.inner.acquire(timeout)  # type: ignore[attr-defined]

        def release(self) -> None:
            self.inner.release()  # type: ignore[attr-defined]

    monkeypatch.setattr(service_mod, "lock_for", lambda p: Racing(real_lock_for(p)))
    with pytest.raises(RagError) as info:
        svc.unset_user(LAPSE, actor="cli")
    assert info.value.code == "CFG_VALUE_INVALID"
    monkeypatch.undo()
    snap = _svc(data_home).snapshot()
    assert (snap.get(HB), snap.get(LAPSE)) == (30, 90)
