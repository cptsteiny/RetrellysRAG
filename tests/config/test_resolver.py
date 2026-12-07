"""Layer resolution, broken files and logging (M0 plan Task 9; spec 12 sections 2, 6, 11)."""

from __future__ import annotations

import logging
import os
import socket
import sys
import time
from pathlib import Path

import pytest

from retrellysrag.config import service as service_module
from retrellysrag.config.service import ConfigService
from retrellysrag.config.userfile import IgnoredKey, load_user_file
from retrellysrag.model.errors import RagError
from retrellysrag.model.notices import NoticeLog
from tests.support.config_fixtures import config_test_registry, write_config


def _svc(data_home: Path, notices: NoticeLog | None = None, **kw: object) -> ConfigService:
    return ConfigService(
        data_home / "config.toml",
        config_test_registry(),
        notices or NoticeLog(),
        **kw,  # type: ignore[arg-type]
    )


def test_most_specific_layer_wins__CFG_001(data_home: Path) -> None:
    svc = _svc(data_home)
    snap = svc.snapshot()
    assert (snap.get("test.scalar"), snap.source("test.scalar")) == (5, "default")
    svc.write_user("test.scalar", 7, actor="t")
    snap = svc.snapshot()
    assert (snap.get("test.scalar"), snap.source("test.scalar")) == (7, "user")
    # A derived default follows the winning value of the key it derives from (CFG-014).
    assert (snap.get("test.derived"), snap.source("test.derived")) == (14, "derived")
    svc.unset_user("test.scalar", actor="t")
    snap = svc.snapshot()
    assert (snap.get("test.scalar"), snap.source("test.scalar")) == (5, "default")
    assert "scalar" not in (data_home / "config.toml").read_text(encoding="utf-8")  # no null


def test_default_and_user_layer_order__CFG_900(data_home: Path) -> None:
    svc = _svc(data_home)
    assert svc.snapshot().get("data.tmp.max_age_hours") == 24
    svc.write_user("data.tmp.max_age_hours", 2, actor="t")
    assert svc.snapshot().get("data.tmp.max_age_hours") == 2
    svc.unset_user("data.tmp.max_age_hours", actor="t")
    assert svc.snapshot().get("data.tmp.max_age_hours") == 24


def test_merge_scalar_list_table_unset__CFG_010__CFG_011__CFG_012__CFG_013(
    data_home: Path,
) -> None:
    svc = _svc(data_home)
    path = data_home / "config.toml"
    svc.write_user("test.scalar", 9, actor="t")  # CFG-010
    assert svc.snapshot().get("test.scalar") == 9
    svc.write_user("test.deflist", ["c"], actor="t")  # CFG-011
    assert svc.snapshot().get("test.deflist") == ["c"]
    svc.write_user("test.merge", {"a": 9}, actor="t")  # CFG-012
    assert svc.snapshot().get("test.merge") == {"a": 9, "b": 2}
    svc.unset_user("test.merge", actor="t")  # CFG-013
    svc.unset_user("test.deflist", actor="t")
    snap = svc.snapshot()
    assert snap.get("test.merge") == {"a": 1, "b": 2}
    assert snap.get("test.deflist") == ["a", "b"]
    text = path.read_text(encoding="utf-8")
    assert "deflist" not in text and "merge" not in text  # no default written


def test_merge_rules__CFG_901(data_home: Path) -> None:
    write_config(
        data_home,
        '[test]\nscalar = 7\ndeflist = ["z"]\nmerge = { a = 5 }\n',
    )
    snap = _svc(data_home).snapshot()
    assert snap.get("test.scalar") == 7
    assert snap.get("test.deflist") == ["z"]
    assert snap.get("test.merge") == {"a": 5, "b": 2}
    # The merged table is a copy: changing it never changes a default.
    snap.get("test.merge")["b"] = 99  # type: ignore[index]
    assert snap.get("test.merge") == {"a": 5, "b": 2}


def test_bad_key_falls_back_with_notice__CFG_110(
    data_home: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_config(
        data_home,
        "[data]\nunknown_thing = 1\nhome = 'elsewhere'\n"
        '[data.sqlite]\nsynchronous = "WRONG-VALUE"\n'
        "[test]\ncorpus_only = 3\nscalar = 7\n",
    )
    notices = NoticeLog()
    svc = _svc(data_home, notices, wrong_layer_keys={"data.home"})
    snap = svc.snapshot()
    assert snap.get("data.sqlite.synchronous") == "NORMAL"
    assert snap.get("test.corpus_only") == 1
    assert snap.get("data.home") is None
    assert snap.get("test.scalar") == 7  # a good key beside bad ones still applies
    layer = load_user_file(
        data_home / "config.toml", config_test_registry(), wrong_layer_keys={"data.home"}
    )
    assert set(layer.ignored) == {
        IgnoredKey("data.unknown_thing", "user", "unknown"),
        IgnoredKey("data.home", "user", "wrong_layer"),
        IgnoredKey("data.sqlite.synchronous", "user", "invalid_value"),
        IgnoredKey("test.corpus_only", "user", "wrong_layer"),
    }
    pending = svc.pending_notices()
    assert sorted(n.code for n in pending) == ["CFG_KEY_IGNORED"] * 4
    text = " ".join(n.message for n in pending)
    assert "WRONG-VALUE" not in text and "elsewhere" not in text
    assert "wrong_layer" in text and "invalid_value" in text and "unknown" in text
    assert "data.sqlite.synchronous" in text and "user" in text


def test_unparseable_file__CFG_112(data_home: Path) -> None:
    write_config(data_home, "[test]\nscalar = 7\nrestrictive = false\n")
    svc = _svc(data_home)
    snap = svc.snapshot()
    assert snap.get("test.restrictive") is False and not snap.held("test.restrictive")
    assert svc.pending_notices() == []

    write_config(data_home, "[test\nscalar = 7\nrestrictive = false\n")
    snap = svc.snapshot()
    # Non-restrictive keys take defaults; the restrictive key keeps the last valid value (CFG-118).
    assert snap.get("test.scalar") == 5
    assert snap.get("test.restrictive") is False and snap.held("test.restrictive")
    assert [n.code for n in svc.pending_notices()] == ["CFG_FILE_INVALID"]

    # A process that starts with the broken file has no last valid value: the held value applies.
    fresh = _svc(data_home).snapshot()
    assert fresh.get("test.restrictive") is True and fresh.held("test.restrictive")
    assert fresh.get("test.scalar") == 5 and not fresh.held("test.scalar")


def test_invalid_restrictive_value_is_held__CFG_110(data_home: Path) -> None:
    write_config(data_home, '[test]\nrestrictive = "no"\n')
    snap = _svc(data_home).snapshot()
    assert snap.get("test.restrictive") is True and snap.held("test.restrictive")


def test_unparseable_default_location_file__CFG_113() -> None:
    svc = ConfigService(None, config_test_registry(), NoticeLog(), data_home_known=False)
    with pytest.raises(RagError) as exc:
        svc.snapshot()
    assert exc.value.code == "CFG_FILE_INVALID"
    assert exc.value.retryable is False
    assert "RETRELLYSRAG_HOME" in exc.value.hint


@pytest.mark.skipif(
    sys.platform == "win32", reason="no portable deny-read in tests (CFG-351 on Windows)"
)
def test_unreadable_file_is_unparseable__CFG_351(data_home: Path) -> None:
    path = write_config(data_home, "[test]\nrestrictive = false\n")
    path.chmod(0)
    try:
        if os.access(path, os.R_OK):
            pytest.skip("the process can read a mode 000 file (running as root)")
        svc = _svc(data_home)
        snap = svc.snapshot()
        assert snap.get("test.restrictive") is True and snap.held("test.restrictive")
        assert snap.get("test.scalar") == 5
        assert [n.code for n in svc.pending_notices()] == ["CFG_FILE_INVALID"]
    finally:
        path.chmod(0o600)


def test_missing_file_is_no_error__CFG_351(data_home: Path) -> None:
    svc = _svc(data_home)
    snap = svc.snapshot()
    assert snap.get("test.restrictive") is False and not snap.held("test.restrictive")
    assert svc.pending_notices() == []


def test_broken_files_conformance__CFG_912(data_home: Path) -> None:
    # Unparseable: defaults for the keys that are not restrictive, and a notice.
    write_config(data_home, "not toml = = =\n[test]\nscalar = 7\n")
    svc = _svc(data_home)
    assert svc.snapshot().get("test.scalar") == 5
    assert [n.code for n in svc.pending_notices()] == ["CFG_FILE_INVALID"]
    # Default location with no argument: CFG-113.
    with pytest.raises(RagError) as exc:
        ConfigService(None, config_test_registry(), NoticeLog(), data_home_known=False).snapshot()
    assert exc.value.code == "CFG_FILE_INVALID"
    # A bad key falls back to the layer below.
    write_config(data_home, '[test]\nscalar = "seven"\nlist = ["x"]\n')
    snap = svc.snapshot()
    assert snap.get("test.scalar") == 5 and snap.get("test.list") == ["x"]


def test_config_problem_never_fails_a_call__CFG_350(data_home: Path) -> None:
    registry = config_test_registry()
    lines = []
    for spec in registry.keys():
        if "<" in spec.key:
            continue
        head, _, leaf = spec.key.rpartition(".")
        lines.append(
            f'[{head}]\n{leaf} = "bad value"\n'
            if spec.type != "text"
            else f"[{head}]\n{leaf} = 5\n"
        )
    write_config(data_home, "\n".join(lines))
    snap = _svc(data_home).snapshot()
    for spec in registry.keys():
        if "<" in spec.key:
            continue
        snap.get(spec.key)  # never raises
    assert snap.get("data.tmp.max_age_hours") == 24
    assert snap.get("test.restrictive") is True


# `serial`: a mean bound of 5 ms is a wall-clock bound under 1 s (RDM-223, U2-F11).
@pytest.mark.serial
def test_warm_resolution_one_stat__CFG_353(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_config(data_home, "[data.tmp]\nmax_age_hours = 3\n")
    svc = _svc(data_home)
    svc.snapshot()  # cold read
    stats = 0
    reads = 0
    real_stat = os.stat
    real_load = service_module.load_user_file

    def counting_stat(p, *a, **k):  # type: ignore[no-untyped-def]
        nonlocal stats
        if isinstance(p, str | os.PathLike) and os.fspath(p) == os.fspath(path):
            stats += 1
        return real_stat(p, *a, **k)

    def counting_load(*a, **k):  # type: ignore[no-untyped-def]
        nonlocal reads
        reads += 1
        return real_load(*a, **k)

    def no_socket(*a: object, **k: object) -> None:
        raise AssertionError("the resolver opened a socket")

    monkeypatch.setattr(os, "stat", counting_stat)
    monkeypatch.setattr(service_module, "load_user_file", counting_load)
    monkeypatch.setattr(socket, "socket", no_socket)
    n = 1000
    start = time.perf_counter()
    for _ in range(n):
        assert svc.snapshot().get("data.tmp.max_age_hours") == 3
    mean_ms = (time.perf_counter() - start) / n * 1000
    assert stats == n and reads == 0
    assert mean_ms < 5

    path.write_text("[data.tmp]\nmax_age_hours = 33\n", encoding="utf-8")
    assert svc.snapshot().get("data.tmp.max_age_hours") == 33
    assert reads == 1


def test_load_logging__CFG_354(data_home: Path, caplog: pytest.LogCaptureFixture) -> None:
    write_config(
        data_home,
        '[data.sqlite]\nsynchronous = "SECRET-LOOKING-VALUE"\n[test]\nscalar = 7\n'
        "[future]\nkey = 1\n",
    )
    svc = _svc(data_home)
    with caplog.at_level(logging.DEBUG, logger="retrellysrag.config"):
        svc.snapshot()
        svc.write_user("data.tmp.max_age_hours", 41, actor="the-actor")
    records = [r for r in caplog.records if r.name.startswith("retrellysrag.config")]
    info = [r.getMessage() for r in records if r.levelno == logging.INFO]
    warn = [r.getMessage() for r in records if r.levelno == logging.WARNING]
    assert any("user" in m and "1" in m and "keys" in m for m in info)  # count per layer
    assert any("default" in m and "keys" in m for m in info)
    assert any(
        "data.sqlite.synchronous" in m and "user" in m and "invalid_value" in m for m in warn
    )
    assert any("future.key" in m and "unknown" in m for m in warn)
    write_lines = [m for m in info if "data.tmp.max_age_hours" in m]
    assert write_lines and all(
        "scope=user" in m and "actor=the-actor" in m and "outcome=applied" in m for m in write_lines
    )
    everything = " ".join(r.getMessage() for r in records)
    assert "SECRET-LOOKING-VALUE" not in everything
    assert "41" not in " ".join(write_lines)
    assert str(data_home) not in everything


def test_cfg_notices_once_per_cause__CFG_355(data_home: Path) -> None:
    write_config(data_home, "[broken\n")
    svc = _svc(data_home)
    svc.snapshot()
    svc.snapshot()
    assert [n.code for n in svc.pending_notices()] == ["CFG_FILE_INVALID"]
    write_config(data_home, "[broken again\nx = 1\n")  # same cause, new content
    svc.snapshot()
    assert svc.pending_notices() == []
    # The session's notice log is shared: another service on the same log admits nothing new.
    shared = NoticeLog()
    first = _svc(data_home, shared)
    first.snapshot()
    second = _svc(data_home, shared)
    second.snapshot()
    assert len(first.pending_notices()) + len(second.pending_notices()) == 1


def test_other_process_sees_change__CFG_007(data_home: Path) -> None:
    a = _svc(data_home)
    b = _svc(data_home)
    assert b.snapshot().get("data.tmp.max_age_hours") == 24
    a.write_user("data.tmp.max_age_hours", 3, actor="t")
    assert b.snapshot().get("data.tmp.max_age_hours") == 3
    a.write_user("data.tmp.max_age_hours", 4, actor="t")
    assert b.snapshot().get("data.tmp.max_age_hours") == 4


# --- Review fixes (M0 review R2-F2, R3-F16) ------------------------------------------------------


def test_running_process_keeps_default_of_unset_restrictive_key__CFG_118__D_070(
    data_home: Path,
) -> None:
    # A valid file that never sets the key: its effective value is the default, false.
    write_config(data_home, "[test]\nscalar = 7\n")
    svc = _svc(data_home)
    assert svc.snapshot().get("test.restrictive") is False
    # The file breaks: the key is held at its last valid value, the default, not the held value.
    write_config(data_home, "[test\nscalar = 7\n")
    snap = svc.snapshot()
    assert snap.held("test.restrictive") and snap.get("test.restrictive") is False
    assert snap.get("test.scalar") == 5
    # A process that starts with the broken file has no valid value: the held value (D-062).
    fresh = _svc(data_home).snapshot()
    assert fresh.held("test.restrictive") and fresh.get("test.restrictive") is True


def test_last_valid_value_survives_invalid_then_broken__CFG_118__D_070(data_home: Path) -> None:
    write_config(data_home, "[test]\nscalar = 7\n")
    svc = _svc(data_home)
    assert svc.snapshot().get("test.restrictive") is False
    # An invalid value in a file that parses: still the last valid value, the default.
    write_config(data_home, '[test]\nrestrictive = "no"\n')
    snap = svc.snapshot()
    assert snap.held("test.restrictive") and snap.get("test.restrictive") is False
    write_config(data_home, "this is [ not toml")
    assert svc.snapshot().get("test.restrictive") is False
    # A valid explicit value replaces it, and is kept in turn.
    write_config(data_home, "[test]\nrestrictive = true\n")
    assert svc.snapshot().get("test.restrictive") is True
    write_config(data_home, "this is [ not toml either")
    assert svc.snapshot().get("test.restrictive") is True


def test_key_never_valid_keeps_held_value__CFG_116__CFG_118(data_home: Path) -> None:
    # At start the key's value is invalid: no valid value exists, so the held value applies,
    # and it stays so while no load gives the key a valid value.
    write_config(data_home, '[test]\nrestrictive = "no"\n')
    svc = _svc(data_home)
    assert svc.snapshot().get("test.restrictive") is True
    write_config(data_home, '[test]\nrestrictive = "still no"\nscalar = 6\n')
    assert svc.snapshot().get("test.restrictive") is True
    write_config(data_home, "[test\n")
    assert svc.snapshot().get("test.restrictive") is True
    # Once a load leaves the key out, its default is the last valid value.
    write_config(data_home, "[test]\nscalar = 6\n")
    assert svc.snapshot().get("test.restrictive") is False
    write_config(data_home, "[test\nbroken again\n")
    assert svc.snapshot().get("test.restrictive") is False


def _unreadable(monkeypatch: pytest.MonkeyPatch, path: Path, error: OSError) -> None:
    """Make reading ``path`` raise ``error``, as a permission or sharing fault would."""
    real = Path.read_bytes

    def read_bytes(self: Path) -> bytes:
        if os.path.normcase(str(self)) == os.path.normcase(str(path)):
            raise error
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)


_UNREADABLE = [
    PermissionError(13, "Permission denied"),
    # Windows: a sharing violation (winerror 32) while an editor holds the file.
    OSError(13, "The process cannot access the file", None, 32),
]


@pytest.mark.parametrize("error", _UNREADABLE, ids=["permission", "sharing-violation"])
def test_unreadable_file_at_start_is_held__CFG_351__D_062(
    data_home: Path, monkeypatch: pytest.MonkeyPatch, error: OSError
) -> None:
    path = write_config(data_home, "[test]\nrestrictive = false\nscalar = 7\n")
    _unreadable(monkeypatch, path, error)
    svc = _svc(data_home)
    snap = svc.snapshot()
    assert snap.held("test.restrictive") and snap.get("test.restrictive") is True
    assert snap.get("test.scalar") == 5
    assert [n.code for n in svc.pending_notices()] == ["CFG_FILE_INVALID"]


@pytest.mark.parametrize("error", _UNREADABLE, ids=["permission", "sharing-violation"])
def test_unreadable_file_in_running_process_keeps_last_valid__CFG_351__CFG_118(
    data_home: Path, monkeypatch: pytest.MonkeyPatch, error: OSError
) -> None:
    write_config(data_home, "[test]\nscalar = 7\n")
    svc = _svc(data_home)
    assert svc.snapshot().get("test.restrictive") is False
    path = write_config(data_home, "[test]\nscalar = 8\n# changed\n")
    _unreadable(monkeypatch, path, error)
    snap = svc.snapshot()
    assert snap.held("test.restrictive") and snap.get("test.restrictive") is False
    assert snap.get("test.scalar") == 5
    assert [n.code for n in svc.pending_notices()] == ["CFG_FILE_INVALID"]


# --- Re-review fixes (FIXAPI-F1, FIXAPI-F2) ------------------------------------------------------


def test_held_table_key_keeps_its_effective_leaves__CFG_118__D_070(data_home: Path) -> None:
    # The valid file sets one leaf; the effective value merges it with the default leaves.
    write_config(data_home, "[test.caps]\na = 5\n")
    svc = _svc(data_home)
    assert svc.snapshot().get("test.caps") == {"a": 5, "b": 0}
    # The file breaks: the key keeps its whole effective value, leaf ``b`` included.
    write_config(data_home, "[test.caps\na = 5\n")
    snap = svc.snapshot()
    assert snap.held("test.caps")
    assert snap.get("test.caps") == {"a": 5, "b": 0}
    assert snap.source("test.caps") == "user"


def test_held_derived_key_keeps_its_effective_value__CFG_118__CFG_112__D_070(
    data_home: Path,
) -> None:
    # The valid file sets the key that is not restrictive, so the derived default is strict.
    write_config(data_home, "[test]\nbase = true\n")
    svc = _svc(data_home)
    assert svc.snapshot().get("test.strict") is True
    # The file breaks: ``test.base`` is absent (CFG-112), but the restrictive key keeps its
    # last effective value rather than a default recomputed from the broken file.
    write_config(data_home, "[test\nbase = true\n")
    snap = svc.snapshot()
    assert snap.get("test.base") is False
    assert snap.held("test.strict") and snap.get("test.strict") is True
    assert snap.source("test.strict") == "derived"


def test_held_derived_key_invalid_in_parsed_file_keeps_last_value__CFG_118__D_070(
    data_home: Path,
) -> None:
    write_config(data_home, "[test]\nbase = true\n")
    svc = _svc(data_home)
    assert svc.snapshot().get("test.strict") is True
    # A file that parses, drops ``test.base`` and gives the restrictive key an invalid value:
    # the key keeps its last effective value, not a default recomputed from this file.
    write_config(data_home, '[test]\nstrict = "no"\n')
    snap = svc.snapshot()
    assert snap.held("test.strict") and snap.get("test.strict") is True
    # Then the file breaks: still the last effective value.
    write_config(data_home, "[test\n")
    assert svc.snapshot().get("test.strict") is True


def test_value_removed_from_valid_file_is_not_kept__CFG_118__D_070(data_home: Path) -> None:
    # Set loose, then removed in a valid file (back to the default), then broken: the value
    # kept is the default, never the loose value an earlier file stated.
    write_config(data_home, "[test]\nrestrictive = true\n[test.caps]\na = 99\nb = 99\n")
    svc = _svc(data_home)
    snap = svc.snapshot()
    assert snap.get("test.restrictive") is True and snap.get("test.caps") == {"a": 99, "b": 99}
    write_config(data_home, "[test]\nscalar = 6\n")
    snap = svc.snapshot()
    assert snap.get("test.restrictive") is False and snap.get("test.caps") == {"a": 0, "b": 0}
    write_config(data_home, "[test\nbroken\n")
    snap = svc.snapshot()
    assert snap.held("test.restrictive") and snap.held("test.caps")
    assert snap.get("test.restrictive") is False
    assert snap.get("test.caps") == {"a": 0, "b": 0}
